"""Obsidian note, attachment, and index formatting."""

from __future__ import annotations

import logging
import os
import re
import unicodedata
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request

import yaml

from xmarks_api import SHANGHAI, is_video_url, parse_timestamp


log = logging.getLogger("xmarks")
INVALID_FILENAME = frozenset('#^[]|*\\<>:?/"')
INVALID_FILENAME_CATEGORIES = {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}
URL_RE = re.compile(r"https?://\S+")
MEDIA_LINK_RE = re.compile(r"https?://(?:www\.)?(?:x|twitter)\.com/\S+/(?:photo|video)/\d+")
REPLY_PREFIX_RE = re.compile(r"^(?:(?:Replying to|回复)\s+)?@\w+(?:[:：]\s*|\s+|$)", re.I)
IMAGE_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/gif": "gif", "image/webp": "webp", "image/avif": "avif"}
MAX_IMAGE_BYTES = 30 * 1024 * 1024
X_DOMAINS = {"x.com", "twitter.com"}
MOC_NAME = "X Bookmarks Index.md"


def parse_twitter_date(value):
    return parse_timestamp(value).date().isoformat()


def sanitize_filename(value):
    replaced = "".join(
        "-" if character in INVALID_FILENAME else character
        for character in unicodedata.normalize("NFC", value or "")
        if ord(character) < 0x1F000 and unicodedata.category(character) not in INVALID_FILENAME_CATEGORIES
    )
    return re.sub(r"\s*-+(?:\s*-+)*\s*", "-", re.sub(r"\s+", " ", replaced)).strip(" -")


def _title_lines(text):
    for line in (text or "").splitlines():
        title = REPLY_PREFIX_RE.sub("", URL_RE.sub("", line).strip()).strip()
        if title:
            yield title


def clean_title(text, limit=50):
    for line in _title_lines(text):
        title = sanitize_filename(line)
        if any(character.isalnum() for character in title):
            return title[:limit].rstrip(" -")
    return "未命名收藏"


def read_frontmatter(path):
    try:
        with path.open(encoding="utf-8-sig") as stream:
            if stream.readline().strip() != "---":
                return {}
            lines = []
            for line in stream:
                if line.rstrip() == "---":
                    data = yaml.safe_load("".join(lines))
                    return data if isinstance(data, dict) else {}
                lines.append(line)
    except (OSError, UnicodeError, ValueError, yaml.YAMLError) as error:
        log.debug("无法读取现有笔记属性 %s: %s", path.name, error)
    return {}


def _note_id(frontmatter):
    raw_id = str(frontmatter.get("tweet_id") or "")
    if re.fullmatch(r"[0-9]+", raw_id):
        return raw_id
    for key in ("source", "tweet_url"):
        try:
            url = urlsplit(str(frontmatter.get(key) or ""))
            host = (url.hostname or "").removeprefix("www.").removeprefix("mobile.")
        except ValueError:
            continue
        if host in X_DOMAINS and (match := re.search(r"/status/([0-9]+)(?:/|$)", url.path)):
            return match[1]
    return None


def scan_note_ids(output_dir):
    return {tweet_id for path in output_dir.glob("*.md") if (tweet_id := _note_id(read_frontmatter(path)))}


def _plain_body(text):
    return MEDIA_LINK_RE.sub("", text or "").strip()


def _note_title(item):
    if article_title := item.get("articleTitle", ""):
        return article_title.strip() or "未命名收藏"
    fallback = ""
    for title in _title_lines(item.get("fullText")):
        if any(character.isalnum() for character in title):
            return title
        fallback = fallback or title
    return fallback or "未命名收藏"


def _clip_utf8(text, limit):
    return text.encode("utf-8")[:limit].decode("utf-8", "ignore").rstrip(" -")


def _note_path(output_dir, item):
    date = item.get("published") or parse_twitter_date(item["postedAt"])
    author = "unknown"
    for value in (item.get("authorName"), item.get("authorHandle")):
        candidate = sanitize_filename(value)
        if any(character.isalnum() for character in candidate):
            author = _clip_utf8(candidate, 50)
            if author:
                break
    if article_title := item.get("articleTitle"):
        title = sanitize_filename(article_title)[:50].rstrip(" -") or "未命名收藏"
    else:
        title = clean_title(item.get("fullText"))
    base = f"{date}-{author}-"
    for counter in range(1, 100_000):
        suffix = f"-{counter}.md" if counter > 1 else ".md"
        stem = _clip_utf8(title, 200 - len(base.encode("utf-8")) - len(suffix))
        path = output_dir / f"{base}{stem}{suffix}"
        if not path.exists() and not path.is_symlink():
            return path
        if _note_id(read_frontmatter(path)) == item["tweetId"]:
            return None
    raise OSError("同名笔记过多，无法分配文件名")


def _image_candidates(url):
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return []
    if is_video_url(url):
        return []
    if parsed.hostname != "pbs.twimg.com" or not parsed.path.startswith("/media/"):
        return [url]
    path = re.sub(r":[a-z0-9]+$", "", parsed.path, flags=re.I)
    query = [(key, value) for key, value in parse_qsl(parsed.query) if key != "name"]
    original = urlunsplit(parsed._replace(path=path, query=urlencode([*query, ("name", "orig")])))
    return list(dict.fromkeys((original, url)))


def _download_image(urls, open_url):
    for url in urls:
        try:
            with open_url(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as response:
                extension = IMAGE_TYPES.get(response.headers.get_content_type())
                if not extension:
                    continue
                prefix = response.read(16)
                if prefix[4:8] in {b"ftyp", b"moov", b"mdat"} and prefix[8:12] not in {b"avif", b"avis"}:
                    continue
                data = prefix + response.read(MAX_IMAGE_BYTES + 1 - len(prefix))
                if data and len(data) <= MAX_IMAGE_BYTES:
                    return extension, data
        except (OSError, ValueError) as error:
            log.debug("图片下载失败：%s", error)
    return None


def _save_attachments(item, note, vault_dir, synced_at, open_url, created_paths):
    if open_url is None:
        return []
    folder = vault_dir / "100-Attachments" / "images" / synced_at.strftime("%Y-%m")
    basename = f"{note.stem}-{synced_at:%Y%m%d-%H%M}"
    used = set()
    names = []
    counter = 0
    for media in item.get("media", []):
        try:
            candidates = _image_candidates(media.get("url") or "")
        except ValueError:
            continue
        if not candidates or candidates[0] in used:
            continue
        used.add(candidates[0])
        image = _download_image(candidates, open_url)
        if not image:
            continue
        extension, data = image
        folder.mkdir(parents=True, exist_ok=True)
        while True:
            suffix = f" {counter}" if counter else ""
            counter += 1
            name = f"{basename}{suffix}.{extension}"
            try:
                path = folder / name
                with path.open("xb") as stream:
                    created_paths.append(path)
                    stream.write(data)
            except FileExistsError:
                continue
            names.append(name)
            break
    return names


def build_note(item, synced_at, images):
    metrics = item.get("metrics") or {}
    fields = {
        "title": _note_title(item),
        "source": item["url"],
        "author": f"@{item.get('authorHandle') or 'unknown'}",
        "author_name": item.get("authorName") or item.get("authorHandle") or "unknown",
        "tweet_id": item["tweetId"],
        "published": item.get("published") or parse_twitter_date(item["postedAt"]),
        "created": synced_at.date().isoformat(),
        "synced_at": synced_at.isoformat(),
        "likes": metrics.get("likes") or 0,
        "retweets": metrics.get("retweets") or 0,
        "replies": metrics.get("replies") or 0,
    }
    if item.get("articleSourceUrl"):
        fields["article_url"] = item["articleSourceUrl"]
    properties = []
    for key, value in fields.items():
        scalar = yaml.safe_dump(value, allow_unicode=True, default_style='"' if isinstance(value, str) else None, width=float("inf"))
        properties.append(f"{key}: {scalar.splitlines()[0]}")
    frontmatter = ["---", *properties, "tags:", "  - x", "  - Twitter", "  - bookmark", "---"]

    body = [_plain_body(item.get("fullText"))]
    if item.get("articleText"):
        body.append(f"**外链正文**\n\n{item['articleText']}")
    if (quote := item.get("quotedTweet")):
        quote_text = "\n".join(f"> {line}" for line in _plain_body(quote.get("text")).splitlines())
        body.append(f"**引用推文**\n\n> {quote['url']}" + (f"\n{quote_text}" if quote_text else ""))
    videos = list(dict.fromkeys(media["videoUrl"] for media in item.get("media", []) if media.get("videoUrl")))
    if videos:
        body.append("**视频 / GIF**\n\n" + "\n".join(f"- {link}" for link in [item["url"], *videos]))
    if images:
        body.append("\n\n".join(f"![[{name}]]" for name in images))
    return "\n".join(frontmatter) + "\n\n" + "\n\n".join(block for block in body if block) + "\n"


def write_notes(items, output_dir, vault_dir, synced_at, open_url):
    written = []
    failed = 0
    if items:
        output_dir.mkdir(parents=True, exist_ok=True)
    synced_at = synced_at.astimezone(SHANGHAI)
    for item in items:
        created_paths = []
        try:
            path = _note_path(output_dir, item)
            if path is None:
                continue
            images = _save_attachments(item, path, vault_dir, synced_at, open_url, created_paths)
            note = build_note(item, synced_at, images)
            _create_note(path, note)
        except Exception as error:
            failed += 1
            log.warning("推文 %s 写入失败：%s", item.get("tweetId", "unknown"), error)
            log.debug("笔记写入异常详情", exc_info=True)
            for image in created_paths:
                try:
                    image.unlink(missing_ok=True)
                except OSError as cleanup_error:
                    log.warning("无法清理未完成的附件 %s：%s", image, cleanup_error)
            continue
        written.append(path)
        item["notePath"] = str(path)
    return written, failed


def _create_note(path, note):
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix=".xmarks-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(note)
        os.chmod(temporary, 0o644)
        os.link(temporary, path)
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError as error:
                log.warning("无法清理临时笔记 %s：%s", temporary, error)


def generate_moc(output_dir):
    notes = {}
    for path in output_dir.glob("*.md"):
        frontmatter = read_frontmatter(path)
        if _note_id(frontmatter):
            date = str(frontmatter.get("published") or frontmatter.get("date") or path.stem[:10])
            notes.setdefault(date[:7], []).append((date, path.stem))
    output_dir.mkdir(parents=True, exist_ok=True)
    lines = ["# X Bookmarks Index"]
    for month, entries in sorted(notes.items(), reverse=True):
        lines.extend(("", f"## {month}", ""))
        lines.extend(f"- [[{stem}]]" for _, stem in sorted(entries, reverse=True))
    (output_dir / MOC_NAME).write_text("\n".join(lines) + "\n", encoding="utf-8")
