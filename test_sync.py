import errno
import io
import json
import os
import plistlib
import shutil
import stat
import subprocess
import time
from datetime import datetime
from email.message import Message
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

import sync
from xmarks_api import AuthError, DetailUnavailable, SyncError, XClient


NOW = datetime(2026, 12, 5, 10, 25, 36).astimezone()
COOKIE = "ct0=fixture; auth_token=fixture"


def tweet(tweet_id, **fields):
    return {
        "tweetId": str(tweet_id), "fullText": "你好，世界！ Good notes",
        "authorName": "某位 作者", "authorHandle": "writer",
        "postedAt": "2026-12-05T04:00:00", "metrics": {}, "media": [],
        "url": f"https://x.com/writer/status/{tweet_id}", **fields,
    }


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="requires a process-local time zone")
@pytest.mark.parametrize("zone, winter_date, summer_offset", [
    ("UTC0", "2026-12-05", "+0000"),
    ("EST5EDT,M3.2.0,M11.1.0", "2026-12-04", "-0400"),
])
def test_local_dates_use_system_timezone_and_season(monkeypatch, zone, winter_date, summer_offset):
    from xmarks_api import parse_timestamp

    try:
        with monkeypatch.context() as patch:
            patch.setenv("TZ", zone)
            time.tzset()
            assert sync.parse_twitter_date("Sat Dec 05 02:00:00 +0000 2026") == winter_date
            assert sync.parse_twitter_date("2026-12-05T02:00:00Z") == winter_date
            assert parse_timestamp("2026-07-01T12:00:00").strftime("%H%M %z") == f"1200 {summer_offset}"
            assert parse_timestamp("2026-07-01T12:00:00Z").strftime("%z") == summer_offset
            assert sync.local_now().strftime("%z") == datetime.now().astimezone().strftime("%z")
    finally:
        time.tzset()


def test_readable_title():
    assert sync.clean_title("https://t.co/abc\n回复 @writer: 中文，标题！ hello  world") == "中文，标题！ hello world"
    assert sync.clean_title("好！") == "好！"
    assert sync.sanitize_filename(" -a#^[]|*\\<>:?/\n\x00\u200b-  好，- ") == "a-好，"


def test_default_vault_is_relative_to_home():
    assert sync.DEFAULT_VAULT == Path.home() / "Documents" / "Obsidian Vault"


def test_filename_omits_unsupported_unicode():
    assert sync.sanitize_filename("\U0001faea\U0001faea人才啊！！！") == "人才啊！！！"
    unsupported = "\x01\u200d\ud800\ue000\u0378\u2028\u2029\U0001f600"
    assert sync.sanitize_filename(f"中文 {unsupported} English 2026！") == "中文 English 2026！"


def test_filename_title_skips_lines_without_usable_letters(tmp_path):
    item = tweet(1, fullText="\U00020000\n普通标题")
    (note,), failed = sync.write_notes([item], tmp_path, tmp_path, NOW, None)

    assert failed == 0
    assert note.name == "2026-12-05-某位 作者-普通标题.md"
    assert sync.read_frontmatter(note)["title"] == "\U00020000"


def test_notes_collide_without_overwriting_and_use_fixed_properties(tmp_path):
    output = tmp_path / "clips"
    first = tweet(100, authorName="\u200b★ /#", articleTitle='中文，"标题"',
                  metrics={"likes": 4}, articleSourceUrl="https://example.org/article")
    second = tweet(101, authorName="\u200b★ /#", articleTitle='中文，"标题"')
    paths, failed = sync.write_notes([first, second], output, tmp_path, NOW, None)
    assert failed == 0
    assert [path.name for path in paths] == ["2026-12-05-writer-中文，-标题.md", "2026-12-05-writer-中文，-标题-2.md"]
    text = paths[0].read_text()
    assert "\ntags:\n  - x\n  - Twitter\n  - bookmark\n---\n" in text
    assert 'title: "中文，\\"标题\\""' in text
    assert sync.read_frontmatter(paths[0]) == {
        "title": '中文，"标题"', "source": first["url"], "author": "@writer", "author_name": first["authorName"],
        "tweet_id": "100", "published": "2026-12-05", "created": "2026-12-05",
        "synced_at": NOW.isoformat(), "likes": 4, "retweets": 0, "replies": 0,
        "article_url": "https://example.org/article", "tags": ["x", "Twitter", "bookmark"],
    }
    long = tweet(102, authorName="😺" + "名" * 100, articleTitle="题" * 100)
    (longest,), failed = sync.write_notes([long], output, tmp_path, NOW, None)
    assert failed == 0
    assert len(longest.name.encode()) <= 200
    assert len(longest.stem.rsplit("-", 1)[-1]) <= 50
    (unknown,), failed = sync.write_notes([tweet(103, authorName="★", authorHandle="\u200b")], output, tmp_path, NOW, None)
    assert failed == 0
    assert "-unknown-" in unknown.name
    assert {path.name for path in output.iterdir()} == {path.name for path in [*paths, longest, unknown]}


def test_scan_reads_old_and_new_frontmatter_shapes(tmp_path):
    (tmp_path / "renamed.md").write_text("---\ntitle: 'A --- B'\nsource: 'https://x.com/person/status/101?s=20'\n---\n")
    (tmp_path / "legacy.md").write_text('---\nsource: x-bookmarks\ntweet_url: "https://twitter.com/person/status/102"\n---\n')
    (tmp_path / "manual.md").write_text("---\ntweet_id: 103\n---\n")
    (tmp_path / "other.md").write_text("---\nsource: https://example.org/status/999\n---\n")
    assert sync.scan_note_ids(tmp_path) == {"101", "102", "103"}


def raw_tweet(tweet_id, *, parent=None, author="writer", text=None, media=(), **fields):
    return {
        "rest_id": str(tweet_id),
        "core": {"user_results": {"result": {"core": {"screen_name": author, "name": f"{author} 名"}}}},
        "legacy": {
            "created_at": f"2026-12-05T04:{int(tweet_id) % 60:02}:00",
            "full_text": text or f"Text {tweet_id}", "conversation_id_str": "1",
            "in_reply_to_status_id_str": str(parent) if parent is not None else None,
            "in_reply_to_screen_name": author if parent is not None else None,
            "extended_entities": {"media": list(media)},
        }, **fields,
    }


def content(result):
    return {"tweet_results": {"result": result}}


def timeline_entry(result):
    return {"entryId": f"tweet-{result['rest_id']}", "content": {"itemContent": content(result)}}


def image(name, **fields):
    return {"media_url_https": f"https://pbs.twimg.com/media/{name}.jpg?name=small", **fields}


def obsidian_config(vault, settings, *, plugin=False):
    folder = vault / ".obsidian"
    path = (folder / "plugins/obsidian-custom-attachment-location/data.json") if plugin else folder / "app.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings), encoding="utf-8")
    return path


def open_sample_image(request, timeout):
    return Response(b"\xff\xd8\xffimage", "image/jpeg", request.full_url)


@pytest.mark.parametrize("rule, expected", [("./", "Clippings"), ("./assets", "Clippings/assets"),
                                            ("Attachments", "Attachments"), ("/", ".")])
def test_native_obsidian_attachment_rule(tmp_path, rule, expected):
    obsidian_config(tmp_path, {"attachmentFolderPath": rule})
    item = tweet(1, media=[{"url": image("photo")["media_url_https"]}])

    (note,), failed = sync.write_notes([item], tmp_path / "Clippings", tmp_path, NOW, open_sample_image)

    assert failed == 0
    attachment, = tmp_path.rglob("*.jpg")
    assert attachment.parent == tmp_path / expected
    assert attachment.name == f"{note.stem}-20261205-1025.jpg"
    assert f"![[{attachment.name}]]" in note.read_text()


@pytest.mark.parametrize("follow_native", [False, True])
def test_obsidian_plugin_folder_and_filename_rules(tmp_path, follow_native):
    obsidian_config(tmp_path, {"attachmentFolderPath": "./assets"})
    obsidian_config(tmp_path, {
        "shouldFollowObsidianAttachmentLocation": follow_native,
        "attachmentFolderPath": "Attachments/images/{{date:{momentJsFormat:'YYYY-MM'}}}",
        "generatedAttachmentFileName": "{{noteFileName}}-{{date:{momentJsFormat:'YYYYMMDD-HHmm'}}}",
        "duplicateNameSeparator": " ",
    }, plugin=True)
    item = tweet(1, media=[{"url": image(name)["media_url_https"]} for name in ("first", "second")])

    (note,), failed = sync.write_notes([item], tmp_path / "Clippings", tmp_path, NOW, open_sample_image)

    assert failed == 0
    expected = note.parent / "assets" if follow_native else tmp_path / "Attachments/images/2026-12"
    names = [f"{note.stem}-20261205-1025{suffix}.jpg" for suffix in ("", " 1")]
    assert set(tmp_path.rglob("*.jpg")) == {expected / name for name in names}
    assert all(f"![[{name}]]" in note.read_text() for name in names)


def test_obsidian_plugin_legacy_tokens_and_special_characters(tmp_path):
    obsidian_config(tmp_path, {
        "attachmentFolderPath": "./${notename}/${date:YY-MM-DD}",
        "generatedAttachmentFileName": "${noteFileName}@{{date:HHmmss}}@?\u200b\U0001faea",
        "duplicateNameSeparator": "_",
        "specialCharacters": "@?_",
        "specialCharactersReplacement": "+",
    }, plugin=True)
    item = tweet(1, fullText="title@example", media=[{"url": image(name)["media_url_https"]} for name in ("a", "b")])

    (note,), failed = sync.write_notes([item], tmp_path / "Clippings", tmp_path, NOW, open_sample_image)

    assert failed == 0
    expected = note.parent / note.stem.replace("@", "+") / "26-12-05"
    basename = f"{note.stem.replace('@', '+')}+102536+"
    assert set(tmp_path.rglob("*.jpg")) == {expected / f"{basename}.jpg", expected / f"{basename}_1.jpg"}


@pytest.mark.parametrize("plugin", [False, True])
@pytest.mark.parametrize("rule", ["../outside", "./../../outside", "linked-outside"])
def test_obsidian_attachment_path_cannot_escape_vault(tmp_path, plugin, rule):
    vault = tmp_path / "vault"
    obsidian_config(vault, {"attachmentFolderPath": rule}, plugin=plugin)
    (vault / "linked-outside").symlink_to(tmp_path / "outside", target_is_directory=True)
    item = tweet(1, media=[{"url": image("photo")["media_url_https"]}])

    (note,), failed = sync.write_notes([item], vault / "Clippings", vault, NOW, open_sample_image)

    assert failed == 0
    attachment, = vault.rglob("*.jpg")
    assert attachment.parent == note.parent
    assert not (tmp_path / "outside").exists()


def test_invalid_obsidian_plugin_json_uses_native_rule(tmp_path):
    obsidian_config(tmp_path, {"attachmentFolderPath": "Attachments"})
    obsidian_config(tmp_path, {}, plugin=True).write_text("{", encoding="utf-8")
    item = tweet(1, media=[{"url": image("photo")["media_url_https"]}])

    (note,), failed = sync.write_notes([item], tmp_path / "Clippings", tmp_path, NOW, open_sample_image)

    assert failed == 0
    assert (tmp_path / "Attachments" / f"{note.stem}-20261205-1025.jpg").is_file()


@pytest.mark.parametrize("absolute", [False, True])
def test_explicit_attachment_path_supports_date_and_note_templates(tmp_path, absolute):
    vault = tmp_path / "vault"
    output = vault / "Clippings"
    template = "media/{YYYY}/{MM}/{DD}/{YYYY-MM}/{{date:YY-MM}}/{note}/{{noteFileName}}"
    if absolute:
        template = str(tmp_path / template)
    item = tweet(1, media=[{"url": image("photo")["media_url_https"]}])

    (note,), failed = sync.write_notes([item], output, vault, NOW, open_sample_image, attachment_dir=template)

    assert failed == 0
    expected = (tmp_path if absolute else vault) / "media/2026/12/05/2026-12/26-12" / note.stem / note.stem
    assert (expected / f"{note.stem}-20261205-1025.jpg").is_file()


def test_detail_combines_connected_self_replies_and_all_media():
    from xmarks_api import merge_detail, parse_tweet, detail_tweets

    root = raw_tweet(1, text="1/ 主题 🧵")
    root["legacy"]["reply_count"] = 3
    note = {"note_tweet_results": {"result": {"text": "完整长推正文"}}}
    quote = raw_tweet(9, media=[image("quote")])
    quote["legacy"]["full_text"] = ""
    focal = raw_tweet(2, parent=1, note_tweet=note, quoted_status_result={"result": quote})
    article = {"article_results": {"result": {
        "title": "长文", "plain_text": "完整长文章节",
        "cover_media": {"media_info": {"original_img_url": image("cover")["media_url_https"]}},
        "media_entities": [{"media_info": {"original_img_url": image("inline")["media_url_https"]}}],
    }}}
    reply = raw_tweet(3, parent=2, media=[image("reply")], article=article, author="WRITER")
    stranger = raw_tweet(4, parent=2, author="other")
    disconnected = raw_tweet(5, parent=4, text="不应拼接")
    promoted = raw_tweet(6, parent=2, text="广告")
    payload = {"data": {"threaded_conversation_with_injections_v2": {"instructions": [
        {"type": "TimelineAddEntries", "entries": [timeline_entry(focal), timeline_entry(root)]},
        {"type": "TimelineAddToModule", "moduleItems": [
            {"item": {"itemContent": content(value)}} for value in (disconnected, stranger, reply, promoted)
        ]},
    ]}}}
    payload["data"]["threaded_conversation_with_injections_v2"]["instructions"][1]["moduleItems"][-1]["item"]["itemContent"]["promotedMetadata"] = {}
    bookmark = parse_tweet(focal)
    merge_detail(bookmark, detail_tweets(payload))
    assert bookmark["fullText"] == "1/ 主题 🧵\n\n完整长推正文\n\n完整长文章节"
    assert [url[:url.index(".jpg")].rsplit("/", 1)[1] for url in (media["url"] for media in bookmark["media"])] == ["reply", "cover", "inline"]
    assert bookmark["quotedTweet"]["url"].endswith("/status/9")
    assert bookmark["quotedTweet"]["media"][0]["url"] == image("quote")["media_url_https"]
    assert [item["tweetId"] for item in bookmark["threadTweets"]] == ["1", "2", "3"]


def test_detail_uses_focal_article_and_detects_thread_signals():
    from xmarks_api import merge_detail, needs_detail, parse_tweet

    short = raw_tweet(1, text="Read https://t.co/xyz")
    short["legacy"]["entities"] = {"urls": [{"url": "https://t.co/xyz", "expanded_url": "https://x.com/i/article/25"}]}
    bookmark = parse_tweet(short)
    assert needs_detail(bookmark)
    detail = raw_tweet(1, article={"article_results": {"result": {"title": "长文", "plain_text": "全文"}}})
    merge_detail(bookmark, [parse_tweet(raw_tweet(2, author="other", text="不相关")), parse_tweet(detail)])
    assert bookmark["articleTitle"] == "长文"
    assert bookmark["articleSourceUrl"] == "https://x.com/i/article/25"
    assert bookmark["fullText"] == "全文"
    article_without_link = raw_tweet(3, article={"article_results": {"result": {"rest_id": "42", "plain_text": "全文"}}})
    assert parse_tweet(article_without_link)["articleSourceUrl"] == "https://x.com/i/article/42"
    for signal in ("🧵 主题", "1/ 主题", "更多内容👇"):
        assert needs_detail(tweet(10, fullText=signal, metrics={"replies": 1}))
        assert not needs_detail(tweet(10, fullText=signal, metrics={"replies": 0}))


def test_article_cover_and_inline_gif_wrappers():
    from xmarks_api import parse_tweet

    mp4 = "https://video.twimg.com/animation.mp4"
    inline = {"media_result": {"result": {"media_info": {"original_img_url": "https://pbs.twimg.com/tweet_video_thumb/clip.jpg",
              "variants": [{"content_type": "video/mp4", "url": mp4}]}}}}
    result = raw_tweet(10, article={"article_results": {"result": {"title": "文章", "preview_text": "预览",
        "cover_media": {"media_info": {"original_img_url": "https://pbs.twimg.com/media/cover.jpg"}},
        "media_entities": {"media": [inline]}, "content_state": {"blocks": [{"text": "第一段"}, {"text": "第二段"}]},
    }}})
    item = parse_tweet(result)
    assert item["fullText"] == "第一段\n\n第二段"
    assert item["media"][1]["videoUrl"] == mp4


class Response(io.BytesIO):
    def __init__(self, payload, content_type="application/json", url="https://x.com/"):
        super().__init__(json.dumps(payload).encode() if isinstance(payload, dict) else payload)
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        self.url = url

    def geturl(self):
        return self.url


def draft_range(text, fragment, **fields):
    start = text.index(fragment)
    return {"offset": len(text[:start].encode("utf-16-le")) // 2,
            "length": len(fragment.encode("utf-16-le")) // 2, **fields}


def test_article_renders_draft_blocks_and_downloads_in_reading_order(tmp_path):
    from xmarks_api import merge_detail, parse_tweet

    paragraph = "😀 中文 Bold  Italic strike code 链接"
    nested_link = "Link Bold and bold link"
    def block(text, kind="unstyled", **fields):
        return {"type": kind, "text": text, **fields}

    def atomic(*keys):
        return block(" ", "atomic", entityRanges=[{"key": key} for key in keys])

    target = "https://example.org/reference"
    entities = [
        ("LINK", {"url": target, "title": "资料"}),
        ("MEDIA", {"mediaItems": [{"mediaId": "12"}], "caption": "中文图注"}),
        ("MEDIA", {"mediaItems": [{"mediaId": "11"}]}),
        ("MARKDOWN", {"markdown": " \n```text\n完整提示词\n```\n "}),
        ("TWEET", {"tweetId": "90"}),
        ("TWEET", {"tweetId": "91"}),
        ("DIVIDER", {}),
    ]
    state = {
        "entityMap": [{"key": str(index), "value": {"type": kind, "data": data}}
                      for index, (kind, data) in enumerate(entities)],
        "blocks": [
            block("一级", "header-one"), block("二级", "header-two"), block("三级", "header-three"),
            block(paragraph, inlineStyleRanges=[draft_range(paragraph, fragment, style=style) for fragment, style in
                  [("Bold ", "Bold"), (" Italic", "ITALIC"), ("strike", "STRIKETHROUGH"), ("code", "CODE"), (" ", "BOLD")]],
                  entityRanges=[draft_range(paragraph, "链接", key=0)]),
            block(nested_link, inlineStyleRanges=[draft_range(nested_link, fragment, style="BOLD") for fragment in
                  ("Bold", "bold link")], entityRanges=[draft_range(nested_link, fragment, key=0) for fragment in ("Link Bold", "link")]),
            atomic(1), block("列表"), block("项目甲", "unordered-list-item"),
            block("项目乙", "unordered-list-item", depth=1), block("编号甲", "ordered-list-item"),
            block("子项", "ordered-list-item", depth=1), block("编号乙", "ordered-list-item"),
            block("新子项", "ordered-list-item", depth=1), block("引文甲", "blockquote"), block("引文乙", "blockquote"),
            block("print(1)", "code-block", data={"language": "python"}), block("print(2)", "code-block"),
            atomic(2), atomic(3), atomic(4), atomic(5), atomic(6), atomic(0), block("收尾"),
        ],
    }
    video_url = "https://video.twimg.com/example.mp4"
    video = {"media_id": "11", "media_info": {"__typename": "ApiVideo",
             "preview_image": {"original_img_url": "https://pbs.twimg.com/ext_tw_video_thumb/example.jpg"},
             "variants": [{"content_type": "video/mp4", "url": video_url}]}}
    article = {"title": "文章标题", "plain_text": "仅用于回退", "content_state": state,
               "cover_media": image("cover", media_id="10"),
               "media_entities": [video, image("unused", media_id="13"), image("inline", media_id="12")]}
    item = parse_tweet(raw_tweet(1, media=[image("main"), {
                       "media_url_https": "https://pbs.twimg.com/media/inline?format=jpg&name=large"}],
                       article={"article_results": {"result": article}}))
    assert item["articleContent"] == state
    assert item["fullText"] == "仅用于回退"
    assert item["articleMediaById"]["11"]["type"] == "video"
    merge_detail(item, [parse_tweet(raw_tweet(90, author="guest", text="嵌入正文"))])
    requests = []

    def open_image(request, timeout):
        requests.append(Path(urlsplit(request.full_url).path).stem)
        assert request.full_url != video_url
        return Response(b"\xff\xd8\xffimage", "image/jpeg", request.full_url)

    (path,), failed = sync.write_notes([item], tmp_path / "notes", tmp_path, NOW, open_image)
    assert failed == 0
    assert requests == ["cover", "inline", "example", "unused", "main"]
    note = path.read_text()
    names = [f"{path.stem}-20261205-1025{suffix}.jpg" for suffix in ("", " 1", " 2", " 3", " 4")]
    cover, illustration, preview, unused, main = [f"![[{name}]]" for name in names]
    assert f"## 文章标题\n\n{cover}\n\n# 一级\n\n## 二级\n\n### 三级" in note
    assert f"😀 中文 **Bold**  *Italic* ~~strike~~ `code` [链接]({target})" in note
    assert f"[Link **Bold**]({target}) and **bold [link]({target})**" in note
    assert f"{illustration}\n*中文图注*\n\n列表" in note
    assert "- 项目甲\n  - 项目乙\n1. 编号甲\n  1. 子项\n2. 编号乙\n  1. 新子项" in note
    assert "> 引文甲\n> 引文乙\n\n```python\nprint(1)\nprint(2)\n```" in note
    assert f"{preview}\n> 视频原链接：{video_url}\n\n```text\n完整提示词\n```" in note
    assert "guest" in note and "> 嵌入正文" in note
    assert f"> 嵌入推文：https://x.com/i/status/91\n\n---\n\n[资料]({target})\n\n收尾\n\n{unused}\n\n{main}" in note
    assert all(note.count(f"![[{name}]]") == 1 for name in names)


def test_thread_and_quoted_article_keep_their_own_images(tmp_path):
    from xmarks_api import merge_detail, parse_tweet

    first = parse_tweet(raw_tweet(1, text="第一条", media=[image("first", id_str="42")]))
    quote = raw_tweet(8, author="guest", media=[image("quote")], article={"article_results": {"result": {
        "title": "引用长文", "content_state": {"blocks": [{"text": "引用正文"}]},
        "cover_media": image("quote-cover"),
    }}})
    second = parse_tweet(raw_tweet(2, parent=1, text="第二条", media=[image("second")], quoted_status_result={"result": quote}))
    merge_detail(first, [second, first])
    requests = []

    def open_image(request, timeout):
        requests.append(Path(urlsplit(request.full_url).path).stem)
        return Response(b"\xff\xd8\xffimage", "image/jpeg", request.full_url)

    (path,), failed = sync.write_notes([first], tmp_path / "notes", tmp_path, NOW, open_image)
    assert failed == 0
    assert requests == ["first", "second", "quote-cover", "quote"]
    base = f"{path.stem}-20261205-1025"
    note = path.read_text()
    assert f"第一条\n\n![[{base}.jpg]]\n\n---\n\n第二条\n\n![[{base} 1.jpg]]" in note
    assert f"> ## 引用长文\n>\n> ![[{base} 2.jpg]]\n>\n> 引用正文\n>\n> ![[{base} 3.jpg]]" in note
    assert all(note.count(f"![[{base}{suffix}.jpg]]") == 1 for suffix in ("", " 1", " 2", " 3"))


def test_note_tweet_inline_media_and_styles_survive_short_link_expansion(tmp_path):
    from xmarks_api import parse_tweet

    text = "😀 https://t.co/ref 粗体\n\n第二段斜体"
    item = parse_tweet(raw_tweet(1, note_tweet={"note_tweet_results": {"result": {
        "text": text, "entity_set": {"urls": [{"url": "https://t.co/ref", "expanded_url": "https://example.org/reference"}]},
        "richtext": {"richtext_tags": [{"from_index": text.index(word), "to_index": text.index(word) + len(word),
                                      "richtext_types": [style]} for word, style in [("粗体", "Bold"), ("斜体", "Italic")]]},
        "media": {"inline_media": [{"media_id": "45", "index": text.index("第二段")}]},
    }}}, media=[image("other", id_str="46"), image("inline", id_str="45")]))
    requests = []

    def open_image(request, timeout):
        requests.append(Path(urlsplit(request.full_url).path).stem)
        return Response(b"\xff\xd8\xffimage", "image/jpeg", request.full_url)

    (path,), failed = sync.write_notes([item], tmp_path / "notes", tmp_path, NOW, open_image)
    assert failed == 0
    assert requests == ["inline", "other"]
    base = f"{path.stem}-20261205-1025"
    assert f"😀 https://example.org/reference **粗体**\n\n![[{base}.jpg]]\n\n第二段*斜体*\n\n![[{base} 1.jpg]]" in path.read_text()


def test_sync_expands_structured_links_without_fetching_external_article(monkeypatch):
    from xmarks_api import needs_detail, parse_tweet

    short = "https://t.co/ref"
    target = "https://example.org/actual"
    state = {"blocks": [{"text": "参考", "entityRanges": [{"offset": 0, "length": 2, "key": 0}]},
                        {"text": f"附录 {short}"}, {"type": "code-block", "text": short}],
             "entityMap": {"0": {"type": "LINK", "data": {"url": short}}}}
    bookmark = parse_tweet(raw_tweet(1, article={"article_results": {"result": {"title": "文章", "plain_text": target}}}))
    assert needs_detail(bookmark)
    detail = parse_tweet(raw_tweet(1, article={"article_results": {"result": {"title": "文章", "content_state": state}}}))
    reply = parse_tweet(raw_tweet(2, parent=1, text=f"回复 {short}", quoted_status_result={"result": raw_tweet(8, text=f"引文 {short}")}))
    client = XClient(COOKIE, None, None)
    monkeypatch.setattr(client, "detail", lambda _id: [detail, reply])
    calls = []

    def open_url(request, timeout):
        calls.append((request.get_method(), request.full_url))
        return Response(b"", url=target)

    def fail_fetch(*args):
        pytest.fail("不应抓取 X 长文提及的外链正文")

    monkeypatch.setattr(sync, "fetch_external_article", fail_fetch)
    sync.enrich_items([bookmark], client, open_url, fetch_articles=True)
    from xmarks_notes import build_note
    note = build_note(bookmark, NOW, {})
    assert calls == [("HEAD", short)]
    assert f"[参考]({target})" in note and f"回复 {target}" in note and f"> 引文 {target}" in note
    assert f"附录 {target}\n\n```\n{short}\n```" in note
    assert "外链正文" not in note and note.count(short) == 1


def test_draft_handles_crossing_styles_adjacent_ranges_and_unsafe_links():
    from xmarks_notes import build_note

    state = {"blocks": [
        {"text": "abcdef", "inlineStyleRanges": [
            {"offset": 0, "length": 4, "style": "BOLD"}, {"offset": 2, "length": 4, "style": "ITALIC"}]},
        {"text": "OneTwo", "inlineStyleRanges": [
            {"offset": 0, "length": 3, "style": "BOLD"}, {"offset": 3, "length": 3, "style": "Bold"}]},
        {"text": "不打开", "entityRanges": [{"offset": 0, "length": 3, "key": 0}]},
        {"type": "code-block", "text": "```"},
    ], "entityMap": {"0": {"type": "LINK", "data": {"url": "javascript:alert(1)"}}}}
    note = build_note(tweet(1, articleContent=state), NOW, ["legacy.jpg", "legacy.jpg"])
    assert "<strong>ab<em>cd</em></strong><em>ef</em>" in note
    assert "\n\n**OneTwo**\n\n不打开\n\n````\n```\n````" in note
    assert "javascript:" not in note and note.count("![[legacy.jpg]]") == 1


@pytest.mark.parametrize("download", [True, False])
def test_article_keeps_original_placement_if_attachment_is_unavailable(tmp_path, download):
    url = image("figure")["media_url_https"]
    state = {"blocks": [{"text": "上段"}, {"type": "atomic", "entityRanges": [{"key": 0}]}, {"text": "下段"}],
             "entityMap": {"0": {"type": "MEDIA", "data": {"mediaItems": [{"mediaId": "1"}], "caption": "说明"}}}}
    item = tweet(1, articleContent=state, articleMediaById={"1": {"url": url}})

    def unavailable(request, timeout):
        raise URLError("unavailable")

    (path,), failed = sync.write_notes([item], tmp_path / "notes", tmp_path, NOW, unavailable if download else None)
    assert failed == 0 and list(tmp_path.rglob("*.jpg")) == []
    assert f"上段\n\n![]({url})\n*说明*\n\n下段" in path.read_text()


def test_apfs_note_and_attachment_names_preserve_original_tweet_title(tmp_path):
    title = "\U0001faea\U0001faea人才啊！！！@Stellakjbk"
    item = tweet(1, authorName="Lonely", postedAt="2026-11-30T00:00:00", fullText=f" {title} \n\n原文！",
                 media=[{"url": image("photo")["media_url_https"]}])
    output = tmp_path / "clips"

    def open_image(request, timeout):
        return Response(b"\xff\xd8\xffimage", "image/jpeg", request.full_url)

    sync.write_notes([item], output, tmp_path, NOW, open_image)
    note = output / "2026-11-30-Lonely-人才啊！！！@Stellakjbk.md"
    attachment = "2026-11-30-Lonely-人才啊！！！@Stellakjbk-20261205-1025.jpg"
    assert (output / attachment).read_bytes() == b"\xff\xd8\xffimage"
    assert sync.read_frontmatter(note)["title"] == title
    assert f"{title} \n\n原文！" in note.read_text()
    assert f"![[{attachment}]]" in note.read_text()


def test_note_uses_handle_for_emoji_author_and_trims_article_title(tmp_path):
    item = tweet(1, authorName="\U0001faea😺★", articleTitle=" How the Claude Code team does code review ")

    sync.write_notes([item], tmp_path, tmp_path, NOW, None)
    note, = tmp_path.glob("*.md")
    assert note.name == "2026-12-05-writer-How the Claude Code team does code review.md"
    assert sync.read_frontmatter(note)["title"] == "How the Claude Code team does code review"


def test_new_markdown_note_is_readable_by_other_users(tmp_path):
    sync.write_notes([tweet(1)], tmp_path, tmp_path, NOW, None)
    note, = tmp_path.glob("*.md")
    assert stat.S_IMODE(note.stat().st_mode) == 0o644


def test_images_try_orig_fallback_and_never_save_video(tmp_path):
    from xmarks_api import parse_tweet

    mp4 = "https://video.twimg.com/high.mp4"
    variants = [{"content_type": "video/mp4", "bitrate": bitrate, "url": url}
                for bitrate, url in [(60, "https://video.twimg.com/low.mp4"), (120, mp4)]]
    item = parse_tweet(raw_tweet(1, media=[image("video", type="video", video_info={"variants": variants}), image("photo"),
                                          {"media_url_https": mp4}, image("wrong-content")]))
    attachment_dir = tmp_path / "Attachments" / "images" / "2026-12"
    attachment_dir.mkdir(parents=True)
    original = attachment_dir / "2026-12-05-writer 名-Text 1-20261205-1025.jpg"
    original.write_bytes(b"untouched")
    requests = []

    def open_url(request, timeout):
        requests.append(request.full_url)
        assert request.full_url != mp4
        if "video.jpg" in request.full_url and "name=orig" in request.full_url:
            raise URLError("unavailable")
        if "wrong-content" in request.full_url:
            return Response(b"\x00\x00\x00\x18ftypmp42", "image/jpeg", request.full_url)
        return Response(b"\xff\xd8\xffimage", "image/jpeg", request.full_url)

    output = tmp_path / "Clippings"
    (path,), failed = sync.write_notes([item], output, tmp_path, NOW, open_url, "Attachments/images/{YYYY-MM}")
    assert failed == 0
    text = path.read_text()
    assert original.read_bytes() == b"untouched"
    assert sorted(path.name for path in attachment_dir.iterdir()) == sorted([
        original.name, original.stem + " 1.jpg", original.stem + " 2.jpg",
    ])
    assert f"![[{original.stem} 1.jpg]]" in text and f"![[{original.stem} 2.jpg]]" in text
    assert mp4 in text and item["url"] in text and "low.mp4" not in text
    assert requests[:3] == [image("video")["media_url_https"].replace("small", "orig"), image("video")["media_url_https"], image("photo")["media_url_https"].replace("small", "orig")]
    assert list(output.iterdir()) == [path]


def bookmark_page(items, cursor=None):
    entries = [timeline_entry(value) for value in items]
    if cursor is not None:
        entries.append({"entryId": "cursor-bottom-1", "content": {"cursorType": "Bottom", "value": cursor}})
    return {"data": {"bookmark_timeline_v2": {"timeline": {"instructions": [{"type": "TimelineAddEntries", "entries": entries}]}}}}


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    vault = tmp_path / "vault"
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"vault_dir": str(vault)}))
    monkeypatch.setattr(sync, "CONFIG_PATH", config)
    monkeypatch.setattr(sync, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(sync, "STORAGE_STATE_PATH", tmp_path / "storage_state.json")
    monkeypatch.setattr(sync, "local_now", lambda: NOW)
    monkeypatch.setattr(sync, "sleep", lambda seconds: pytest.fail(f"unexpected delay {seconds}"))
    monkeypatch.setattr(sync, "notify_failure", lambda reason: pytest.fail(f"unexpected notification: {reason}"))
    monkeypatch.delenv("XMARKS_COOKIE", raising=False)
    monkeypatch.delenv("BIRDSEED_COOKIE", raising=False)
    return vault / "Clippings"


@pytest.mark.parametrize("configured, cli, expected", [
    (".", [], "Clippings"), ("./", [], "Clippings"), ("./media", [], "Clippings/media"),
    ("media/{YYYY-MM}", [], "media/2026-12"),
    ("media/{YYYY-MM}", ["--attachment-dir", "./override"], "Clippings/override"),
    ("media/{YYYY-MM}", ["--attachment-dir", ""], "plugin-media"),
])
def test_sync_explicit_attachment_config_and_cli_override(isolated, monkeypatch, configured, cli, expected):
    config = json.loads(sync.CONFIG_PATH.read_text())
    config["attachment_dir"] = configured
    sync.CONFIG_PATH.write_text(json.dumps(config))
    vault = isolated.parent
    obsidian_config(vault, {"attachmentFolderPath": "native-media"})
    obsidian_config(vault, {"attachmentFolderPath": "plugin-media", "generatedAttachmentFileName": "{{noteFileName}}"}, plugin=True)

    def open_url(request, timeout):
        if "/Bookmarks?" in request.full_url:
            return Response(bookmark_page([raw_tweet(1, media=[image("photo")])]))
        return open_sample_image(request, timeout)

    monkeypatch.setattr(sync, "build_network", lambda proxy: open_url)

    assert sync.main(["--cookie", COOKIE, "--no-delay", *cli]) == 0
    note, = isolated.glob("*.md")
    attachment, = vault.rglob("*.jpg")
    name = f"{note.stem}.jpg" if expected == "plugin-media" else f"{note.stem}-20261205-1025.jpg"
    assert attachment == vault / expected / name
    assert f"![[{attachment.name}]]" in note.read_text()


def test_bookmarks_reach_newer_items_after_old_and_stop_after_combined_known(isolated, monkeypatch, capsys):
    isolated.mkdir(parents=True)
    (isolated / "old import.md").write_text("---\nsource: https://x.com/writer/status/10\n---\n")
    sync.STATE_PATH.write_text(json.dumps({"seen": {str(value): {} for value in (11, 12, 13, 14)}}))
    old = raw_tweet(1)
    old["legacy"]["created_at"] = "2026-01-01"
    on_cutoff = raw_tweet(2)
    on_cutoff["legacy"]["created_at"] = "2026-06-08T00:00:00"
    pages = iter([
        bookmark_page([old, raw_tweet(10), on_cutoff], "page2"),
        bookmark_page([raw_tweet(value) for value in (10, 11, 12, 13, 14, 15)], "stop"),
    ])
    variables = []

    def open_url(request, timeout):
        variables.append(json.loads(parse_qs(urlsplit(request.full_url).query)["variables"][0]))
        return Response(next(pages))

    monkeypatch.setattr(sync, "build_network", lambda proxy: open_url)
    assert sync.main(["--cookie", COOKIE, "--no-delay"]) == 0
    assert [value.get("cursor") for value in variables] == [None, "page2"]
    assert capsys.readouterr().out == "xMarks: fetched=8 in_window=7 skipped_old=1 skipped_seen=6 wrote=1\n"
    assert {path.name for path in isolated.glob("*.md")} == {"old import.md", "2026-06-08-writer 名-Text 2.md"}
    assert set(json.loads(sync.STATE_PATH.read_text())["seen"]) == {"2", "11", "12", "13", "14"}


@pytest.mark.parametrize("options, counts, expected", [
    (["--limit", "1"], [1], ["1"]),
    (["--max-pages", "1"], [20], ["1", "2"]),
    (["--stop-after-old", "1", "--since-days", "180"], [20], []),
    (["--stop-after-seen", "1", "--full-scan", "--generate-moc"], [20, 20], ["1", "3"]),
])
def test_pagination_controls(isolated, monkeypatch, options, counts, expected):
    sync.STATE_PATH.write_text(json.dumps({"seen": {"2": {}}}) if "--full-scan" in options else "{}")
    old = raw_tweet(1)
    old["legacy"]["created_at"] = "2026-01-01"
    pages = iter([bookmark_page([old, raw_tweet(2)], "again"), bookmark_page([raw_tweet(2), raw_tweet(3)], "again")])
    actual_counts = []

    def open_url(request, timeout):
        actual_counts.append(json.loads(parse_qs(urlsplit(request.full_url).query)["variables"][0])["count"])
        return Response(next(pages))

    monkeypatch.setattr(sync, "build_network", lambda proxy: open_url)
    assert sync.main(["--cookie", COOKIE, "--no-delay", "--since-days", "0", *options]) == 0
    assert actual_counts == counts
    assert sorted(sync.scan_note_ids(isolated)) == expected
    assert (isolated / "X Bookmarks Index.md").exists() == ("--generate-moc" in options)


def test_network_proxy_pacing_and_external_article_failure(isolated, monkeypatch):
    config = json.loads(sync.CONFIG_PATH.read_text())
    sync.CONFIG_PATH.write_text(json.dumps({**config, "proxy": "http://127.0.0.1:7890"}))
    focal = raw_tweet(1, text="1/ topic 🧵 https://example.org/article https://example.org/backup")
    focal["legacy"]["reply_count"] = 1
    detail = {"data": {"threaded_conversation_with_injections_v2": {"instructions": [
        {"type": "TimelineAddEntries", "entries": [timeline_entry(focal), timeline_entry(raw_tweet(2, parent=1))]},
    ]}}}
    calls = []

    def open_url(request, timeout):
        calls.append(request.full_url)
        if "/Bookmarks?" in request.full_url:
            return Response(bookmark_page([], "next") if len(calls) == 1 else bookmark_page([focal]))
        if "/TweetDetail?" in request.full_url:
            return Response(detail)
        raise AssertionError(request.full_url)

    proxies, waits, articles = [], [], []
    monkeypatch.setattr(sync, "build_network", lambda proxy: proxies.append(proxy) or open_url)
    monkeypatch.setattr(sync, "sleep", waits.append)

    def fetch_article(url, _open):
        articles.append(url)
        if url.endswith("/article"):
            raise URLError("unavailable")
        return "外链正文"

    monkeypatch.setattr(sync, "fetch_external_article", fetch_article)
    assert sync.main(["--cookie", COOKIE]) == 0
    assert len(calls) == 3 and len(waits) == 2 and all(0.4 <= delay <= 1.1 for delay in waits)
    assert proxies == ["http://127.0.0.1:7890"]
    assert articles == ["https://example.org/article", "https://example.org/backup"]
    note, = isolated.glob("*.md")
    assert "Text 2" in note.read_text() and "外链正文" in note.read_text()


@pytest.mark.parametrize("failure, code", [(401, 2), (403, 2), (404, 1), (429, 1), (None, 1), ("graphql", 2), ("shape", 1)])
def test_failures_notify_once_and_do_not_update_state(isolated, monkeypatch, capsys, failure, code):
    notifications = []
    monkeypatch.setattr(sync, "notify_failure", notifications.append)

    def open_url(request, timeout):
        if failure == "graphql":
            return Response({"errors": [{"code": 32}]})
        if failure == "shape":
            return Response({"data": {}})
        if failure is None:
            raise URLError("offline")
        raise HTTPError(request.full_url, failure, "error", {}, io.BytesIO())

    monkeypatch.setattr(sync, "build_network", lambda proxy: open_url)
    assert sync.main(["--cookie", COOKIE, "--no-delay"]) == code
    assert len(notifications) == 1
    assert ("login.sh" in notifications[0]) == (code == 2)
    assert not isolated.exists() and not sync.STATE_PATH.exists()
    assert capsys.readouterr().out == ""
    assert sync.main(["--cookie", COOKIE, "--no-notify", "--no-delay"]) == code
    assert len(notifications) == 1


def test_macos_notification_is_called_safely(monkeypatch):
    calls = []
    monkeypatch.setattr(sync.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(sync.subprocess, "run", lambda args, **options: calls.append((args, options)))
    sync.notify_failure('reason "quoted"')
    assert len(calls) == 1
    args, options = calls[0]
    assert Path(args[0]).name == "osascript" and '"xMarks 同步异常"' in args[2]
    assert args[-1] == 'reason "quoted"' and options["check"] is False
    monkeypatch.setattr(sync.platform, "system", lambda: "Linux")
    sync.notify_failure("ignored")
    assert len(calls) == 1


@pytest.mark.parametrize("status, expected_attempts", [(404, 1), (503, 3)])
def test_failed_detail_preserves_bookmark_and_continues(isolated, monkeypatch, caplog, status, expected_attempts):
    result = raw_tweet(80, text="分享文章 https://x.com/i/article/80")
    attempts = []

    def open_url(request, timeout):
        if "/TweetDetail?" in request.full_url:
            attempts.append(request.full_url)
            raise HTTPError(request.full_url, status, "unavailable", {}, io.BytesIO())
        return Response(bookmark_page([result, raw_tweet(81)]))

    monkeypatch.setattr(sync, "build_network", lambda proxy: open_url)
    assert sync.main(["--cookie", COOKIE, "--no-delay", "--no-notify"]) == 0
    assert len(attempts) == expected_attempts
    assert any(record.levelname == "WARNING" and "已保留原推 80" in record.message for record in caplog.records)
    state = json.loads(sync.STATE_PATH.read_text())
    assert set(state["seen"]) == {"80", "81"}
    assert "分享文章 https://x.com/i/article/80" in Path(state["seen"]["80"]["notePath"]).read_text()
    assert "Text 81" in Path(state["seen"]["81"]["notePath"]).read_text()


def test_sync_checkpoints_note_and_attachment_before_next_detail(isolated, monkeypatch):
    items = [raw_tweet(1, media=[image("first-photo")]), raw_tweet(2, text="文章 https://x.com/i/article/2"), raw_tweet(3)]
    image_bytes = b"\xff\xd8\xffimage"
    checkpoints = []

    def open_url(request, timeout):
        if "/Bookmarks?" in request.full_url:
            return Response(bookmark_page(items))
        if "/TweetDetail?" in request.full_url:
            checkpoints.append(sync.STATE_PATH.read_text() if sync.STATE_PATH.exists() else None)
            raise HTTPError(request.full_url, 401, "unauthorized", {}, io.BytesIO())
        return Response(image_bytes, "image/jpeg", request.full_url)

    monkeypatch.setattr(sync, "build_network", lambda proxy: open_url)
    assert sync.main(["--cookie", COOKIE, "--no-delay", "--no-notify"]) == 2
    assert len(checkpoints) == 1 and checkpoints[0] is not None
    assert sync.STATE_PATH.read_text() == checkpoints[0]
    state = json.loads(checkpoints[0])
    assert set(state["seen"]) == {"1"}
    note = Path(state["seen"]["1"]["notePath"])
    assert list(isolated.glob("*.md")) == [note]
    attachment, = isolated.glob("*.jpg")
    assert attachment.read_bytes() == image_bytes
    assert f"![[{attachment.name}]]" in note.read_text()


def test_sync_saves_last_run_when_all_bookmarks_already_have_notes(isolated, monkeypatch):
    isolated.mkdir(parents=True)
    note = isolated / "existing.md"
    existing_text = '---\ntweet_id: "1"\n---\n原笔记\n'
    note.write_text(existing_text)
    monkeypatch.setattr(sync, "build_network", lambda proxy: lambda request, timeout: Response(bookmark_page([raw_tweet(1)])))

    assert sync.main(["--cookie", COOKIE, "--no-delay"]) == 0
    assert json.loads(sync.STATE_PATH.read_text()) == {"version": 1, "lastRun": NOW.isoformat(), "seen": {}}
    assert list(isolated.iterdir()) == [note] and note.read_text() == existing_text


def test_cookie_selection_prefers_x_and_invalid_login_preserves_previous(isolated, monkeypatch):
    import login
    from playwright import sync_api
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    payload = {"cookies": [
        {"domain": "fake-x.com", "name": "auth_token", "value": "wrong"},
        {"domain": ".x.com", "name": "ct0", "value": "x-token"},
        {"domain": ".twitter.com", "name": "ct0", "value": "old-token"},
        {"domain": ".x.com", "name": "auth_token", "value": "valid"},
    ]}
    assert sync.has_login(sync.storage_cookies(payload))
    assert sync.cookie_values(sync.storage_cookies(payload)) == {"ct0": "x-token", "auth_token": "valid"}
    cookie_path = sync.STORAGE_STATE_PATH
    sync.atomic_json(cookie_path, payload)
    assert sync.load_cookie_string() == "ct0=x-token; auth_token=valid"
    assert cookie_path.stat().st_mode & 0o777 == 0o600

    monkeypatch.setattr(login, "STORAGE_STATE_PATH", cookie_path)
    monkeypatch.setattr(login, "launch_real_chrome", lambda: SimpleNamespace(pid=-1))
    monkeypatch.setattr(login, "wait_for_port", lambda *args: True)
    monkeypatch.setattr(login, "wait_for_cdp_json", lambda: True)
    monkeypatch.setattr(login.os, "getpgid", lambda _: -1)
    monkeypatch.setattr(login.os, "killpg", lambda *args: None)
    monkeypatch.setattr("builtins.input", lambda prompt: "")
    socket = MagicMock()
    socket.__enter__.return_value.connect_ex.return_value = 61
    monkeypatch.setattr(login.socket, "socket", lambda: socket)
    play = MagicMock()
    browser = play.__enter__.return_value.chromium.connect_over_cdp.return_value
    context = MagicMock()
    browser.contexts = [context]
    monkeypatch.setattr(sync_api, "sync_playwright", lambda: play)

    context.cookies.return_value = []
    assert login.main() == 1
    assert json.loads(cookie_path.read_text()) == payload
    context.cookies.return_value = [payload["cookies"][1], payload["cookies"][3]]
    assert login.main() == 0
    assert json.loads(cookie_path.read_text()) == {"cookies": context.cookies.return_value}
    context.cookies.assert_called_with(["https://x.com/"])


def test_short_links_share_cache_and_proxy(isolated, monkeypatch):
    first = raw_tweet(101, text="参考 https://t.co/shared")
    second = raw_tweet(102, text="同一地址 https://t.co/shared")
    short_requests = []

    def open_url(request, timeout):
        if request.full_url == "https://t.co/shared":
            short_requests.append(request.get_method())
            return Response(b"", url="https://example.org/after")
        return Response(bookmark_page([first, second]))

    monkeypatch.setattr(sync, "build_network", lambda proxy: open_url)
    assert sync.main(["--cookie", COOKIE, "--no-delay", "--no-fetch-articles"]) == 0
    assert short_requests == ["HEAD"]
    assert all("https://example.org/after" in note.read_text() for note in isolated.glob("*.md"))


def test_network_uses_environment_proxy_or_config_override(monkeypatch):
    from xmarks_api import build_network

    monkeypatch.setenv("HTTP_PROXY", "http://env-http.local:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://env-https.local:8443")
    monkeypatch.delenv("http_proxy", raising=False)
    monkeypatch.delenv("https_proxy", raising=False)
    handler, = [handler for handler in build_network("").__self__.handlers if hasattr(handler, "proxies")]
    assert handler.proxies["http"] == "http://env-http.local:8080"
    assert handler.proxies["https"] == "http://env-https.local:8443"
    handler, = [handler for handler in build_network("http://config.local:7890").__self__.handlers if hasattr(handler, "proxies")]
    assert handler.proxies["http"] == handler.proxies["https"] == "http://config.local:7890"


def test_never_follow_get_redirect_to_video():
    from xmarks_api import PreserveHeadRedirect

    redirector = PreserveHeadRedirect()
    video = "https://example.org/movie.mp4?token=123"
    head = Request("https://t.co/clip", method="HEAD")
    get = Request("https://example.org/asset")
    assert redirector.redirect_request(head, None, 302, "Found", {}, video).get_method() == "HEAD"
    assert redirector.redirect_request(get, None, 302, "Found", {}, video) is None
    assert list(sync.external_urls(f"视频 {video}")) == []


def test_default_pagination_has_no_200_bookmark_limit(isolated, monkeypatch, capsys):
    def open_url(request, timeout):
        variables = json.loads(parse_qs(urlsplit(request.full_url).query)["variables"][0])
        assert variables["count"] == 20
        page = int(variables.get("cursor", 0))
        items = [raw_tweet(tweet_id) for tweet_id in range(page * 20 + 1, page * 20 + 21)]
        for item in items:
            item["legacy"]["created_at"] = "2026-01-01"
        return Response(bookmark_page(items, str(page + 1) if page < 10 else None))

    monkeypatch.setattr(sync, "build_network", lambda proxy: open_url)
    assert sync.main(["--cookie", COOKIE, "--no-delay"]) == 0
    assert capsys.readouterr().out == "xMarks: fetched=220 in_window=0 skipped_old=220 skipped_seen=0 wrote=0\n"
    assert not isolated.exists()


def test_queries_use_current_request_shape_without_forwarding_cookies():
    requests = []

    def open_url(request, timeout):
        requests.append(request)
        if "/Bookmarks?" in request.full_url:
            return Response(bookmark_page([]))
        return Response({"data": {"threaded_conversation_with_injections_v2": {"instructions": []}}})

    client = XClient(COOKIE, open_url, lambda: None)
    client.bookmarks(20, None)
    client.detail("123")
    bookmarks, detail = requests
    assert urlsplit(bookmarks.full_url).path.endswith("/fjf5b5Lu82lYMSBRhppK2g/Bookmarks")
    assert urlsplit(detail.full_url).path.endswith("/dQDdKtt882nl-Km98FJGSQ/TweetDetail")
    assert "Cookie" not in bookmarks.headers and bookmarks.unredirected_hdrs["Cookie"] == COOKIE
    details = parse_qs(urlsplit(detail.full_url).query)
    assert json.loads(details["features"][0])["articles_preview_enabled"]
    assert json.loads(details["fieldToggles"][0])["withArticlePlainText"]


@pytest.mark.parametrize("failure", [URLError, OSError, 503, 429])
def test_fetch_retries_temporary_errors(failure):
    attempts, waits = [], []

    def open_url(request, timeout):
        attempts.append(request.full_url)
        if len(attempts) <= 2:
            if isinstance(failure, int):
                raise HTTPError(request.full_url, failure, "temporary failure", {}, io.BytesIO())
            raise failure("temporary failure")
        return Response({"data": {"ok": True}})

    client = XClient(COOKIE, open_url, lambda: None, retry_sleep=waits.append)
    assert client._fetch("TweetDetail", "fixture") == {"data": {"ok": True}}
    assert waits == [1.5, 3.5]
    assert len(attempts) == 3 and len(set(attempts)) == 1


@pytest.mark.parametrize("operation, status, expected", [
    ("TweetDetail", 401, AuthError),
    ("TweetDetail", 403, AuthError),
    ("TweetDetail", 404, DetailUnavailable),
    ("Bookmarks", 404, SyncError),
    ("TweetDetail", 400, SyncError),
])
def test_fetch_does_not_retry_permanent_http_errors(operation, status, expected):
    attempts = []

    def open_url(request, timeout):
        attempts.append(request.full_url)
        raise HTTPError(request.full_url, status, "permanent failure", {}, io.BytesIO())

    def no_wait(seconds):
        pytest.fail(f"unexpected retry delay: {seconds}")

    client = XClient(COOKIE, open_url, lambda: None, retry_sleep=no_wait)
    with pytest.raises(expected) as raised:
        client._fetch(operation, "fixture")
    assert type(raised.value) is expected and len(attempts) == 1


def test_note_directory_failure_counts_each_failed_write(tmp_path):
    output = tmp_path / "clips"
    output.write_text("existing file")

    assert sync.write_notes([tweet(1), tweet(2)], output, tmp_path, NOW, None) == ([], 2)
    assert output.read_text() == "existing file"


def test_note_write_failure_leaves_no_partial_note(tmp_path, monkeypatch):
    import xmarks_notes

    def fail(*args):
        raise OSError("simulated disk failure")

    monkeypatch.setattr(xmarks_notes.os, "link", fail)
    output = tmp_path / "clips"
    item = tweet(1, media=[{"url": image("test")["media_url_https"]}])

    def open_image(request, timeout):
        return Response(b"\xff\xd8\xffimage", "image/jpeg", request.full_url)

    assert sync.write_notes([item], output, tmp_path, NOW, open_image) == ([], 1)
    assert not list(output.iterdir())


def test_temp_cleanup_failure_does_not_remove_published_notes_attachments(tmp_path, monkeypatch, caplog):
    item = tweet(1, media=[{"url": image("test")["media_url_https"]}])
    unlink = Path.unlink

    def deny_temp_cleanup(path, *args, **kwargs):
        if path.name.startswith(".xmarks-"):
            raise PermissionError(path)
        return unlink(path, *args, **kwargs)

    def open_image(request, timeout):
        return Response(b"\xff\xd8\xffimage", "image/jpeg", request.full_url)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", deny_temp_cleanup)
        (note,), failed = sync.write_notes([item], tmp_path / "clips", tmp_path, NOW, open_image)

    assert failed == 0
    attachment, = note.parent.glob("*.jpg")
    assert f"![[{attachment.name}]]" in note.read_text()
    assert any("无法清理临时笔记" in message for message in caplog.messages)


def test_sync_saves_state_and_continues_after_attachment_write_failure(isolated, monkeypatch, capsys, caplog):
    items = [raw_tweet(tweet_id, media=[image(f"{tweet_id}-photo")]) for tweet_id in (1, 2, 3)]
    items[1]["legacy"]["extended_entities"]["media"].append(image("2-failing"))
    state_path = isolated.parents[1] / "data" / "state.json"
    monkeypatch.setattr(sync, "STATE_PATH", state_path)
    notifications = []
    monkeypatch.setattr(sync, "notify_failure", notifications.append)

    def open_url(request, timeout):
        if "/Bookmarks?" in request.full_url:
            return Response(bookmark_page(items))
        return Response(b"\xff\xd8\xffimage", "image/jpeg", request.full_url)

    monkeypatch.setattr(sync, "build_network", lambda proxy: open_url)
    original_open = Path.open

    def fail_second_attachment(path, mode="r", *args, **kwargs):
        if mode == "xb" and "Text 2" in path.name and path.stem.endswith(" 1"):
            raise OSError(errno.EILSEQ, "Illegal byte sequence", str(path))
        return original_open(path, mode, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", fail_second_attachment)
        assert sync.main(["--cookie", COOKIE, "--no-delay"]) == 1

    summary = capsys.readouterr()
    assert "wrote=2 failed=1" in summary.out
    assert "--full-scan" in summary.err
    assert len(notifications) == 1 and "--full-scan" in notifications[0]
    assert any("推文 2" in message and "Illegal byte sequence" in message for message in caplog.messages)
    state = json.loads(state_path.read_text())
    assert set(state["seen"]) == {"1", "3"}
    assert {Path(entry["notePath"]) for entry in state["seen"].values()} == set(isolated.glob("*.md"))
    assert sorted(path.name for path in isolated.glob("*.jpg")) == [
        "2026-12-05-writer 名-Text 1-20261205-1025.jpg", "2026-12-05-writer 名-Text 3-20261205-1025.jpg",
    ]

    assert sync.main(["--cookie", COOKIE, "--no-delay", "--full-scan"]) == 0
    assert set(json.loads(state_path.read_text())["seen"]) == {"1", "2", "3"}


def test_external_article_extracts_html_and_ignores_binary():
    passage = "This is a full sentence with words and punctuation and enough context to extract. " * 10
    html = f"<html><head><title>Example</title></head><body><article><p>{passage}</p></article></body></html>".encode()
    assert passage.strip() in sync.fetch_external_article("https://example.org", lambda *_args, **_kwargs: Response(html, "text/html"))
    assert sync.fetch_external_article("https://example.org", lambda *_args, **_kwargs: Response(html, "video/mp4")) == ""


def test_scripts_use_project_python_rotate_logs_and_return_exit_code(tmp_path):
    root = Path(__file__).resolve().parent
    project = tmp_path / "project with spaces"
    (project / "scripts").mkdir(parents=True)
    (project / "logs").mkdir()
    (project / ".venv" / "bin").mkdir(parents=True)
    for name in ("run-sync.sh", "login.sh"):
        shutil.copy2(root / "scripts" / name, project / "scripts" / name)
    executable = project / ".venv" / "bin" / "python"
    executable.write_text('#!/bin/sh\nprintf "%s:%s:%s\\n" "$XMARKS_HOME" "$1" "$2"\nexit 2\n')
    executable.chmod(0o700)
    log = project / "logs" / "sync.log"
    log.write_bytes(b"x" * (2 * 1024 * 1024 + 1))
    environment = {**os.environ, "XMARKS_HOME": "", "TZ": "UTC0"}
    result = subprocess.run([project / "scripts/run-sync.sh", "--no-notify"], capture_output=True, env=environment)
    assert result.returncode == 2 and result.stdout == b""
    assert log.with_suffix(".log.1").stat().st_size > 2 * 1024 * 1024
    assert f"{project.resolve()}:sync.py:--no-notify" in log.read_text()
    assert "+0000] xMarks start" in log.read_text()
    assert "xMarks exit=2" in log.read_text()
    result = subprocess.run([project / "scripts/login.sh", "example"], capture_output=True, text=True, env=environment)
    assert result.returncode == 2 and result.stdout.strip() == f"{project.resolve()}:login.py:example"


def test_launchd_template_matches_schedule_and_paths():
    root = Path(__file__).resolve().parent
    with (root / "launchd/com.xmarks.sync.plist.example").open("rb") as stream:
        config = plistlib.load(stream)
    project = "/path/to/xMarks"
    assert config["Label"] == "com.xmarks.sync"
    assert config["StartCalendarInterval"] == {"Hour": 9, "Minute": 0}
    assert config["ProgramArguments"] == [f"{project}/scripts/run-sync.sh"]
    assert config["StandardOutPath"] == f"{project}/logs/launchd.out.log"
    assert config["StandardErrorPath"] == f"{project}/logs/launchd.err.log"
    assert "/usr/bin" in config["EnvironmentVariables"]["PATH"].split(":")
