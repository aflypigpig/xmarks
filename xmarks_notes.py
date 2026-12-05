"""Obsidian note, attachment, and index formatting."""

from __future__ import annotations

import json
import logging
import os
import re
import unicodedata
from collections.abc import Mapping
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request

import yaml

from xmarks_api import is_video_url, parse_timestamp
from xmarks_markdown import body_tweets, markdown_url, note_media, render_tweet


log = logging.getLogger("xmarks")
INVALID_FILENAME = frozenset('#^[]|*\\<>:?/"')
INVALID_FILENAME_CATEGORIES = {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}
URL_RE = re.compile(r"https?://\S+")
REPLY_PREFIX_RE = re.compile(r"^(?:(?:Replying to|回复)\s+)?@\w+(?:[:：]\s*|\s+|$)", re.I)
IMAGE_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/gif": "gif", "image/webp": "webp", "image/avif": "avif"}
MAX_IMAGE_BYTES = 30 * 1024 * 1024
X_DOMAINS = {"x.com", "twitter.com"}
MOC_NAME = "X Bookmarks Index.md"
ATTACHMENT_PLUGIN_SETTINGS = Path("plugins/obsidian-custom-attachment-location/data.json")
ATTACHMENT_TEMPLATE = re.compile(
    r"\{\{date:\{\s*momentJsFormat:\s*(['\"])(?P<moment>[^{}]*?)\1\s*\}\}\}"
    r"|\{\{date:(?P<braced>[^{}]+)\}\}|\$\{date:(?P<legacy>[^{}]+)\}"
    r"|\{(?P<simple>YYYY-MM|YYYY|MM|DD)\}"
    r"|(?P<note>\{\{noteFileName\}\}|\$\{(?:notename|noteFileName)\}|\{note\})"
)
MOMENT_FORMATS = {"YYYY": "%Y", "YY": "%y", "MM": "%m", "DD": "%d", "HH": "%H", "mm": "%M", "ss": "%S"}
MOMENT_TOKEN = re.compile(r"\[[^\]]*\]|" + "|".join(MOMENT_FORMATS))


def parse_twitter_date(value):
    return parse_timestamp(value).date().isoformat()


def _safe_filename_characters(value):
    return "".join(
        "-" if character in INVALID_FILENAME else character
        for character in unicodedata.normalize("NFC", value or "")
        if ord(character) < 0x1F000 and unicodedata.category(character) not in INVALID_FILENAME_CATEGORIES
    )


def sanitize_filename(value):
    replaced = _safe_filename_characters(value)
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


def _image_key(candidates):
    original = candidates[0]
    parsed = urlsplit(original)
    if parsed.hostname == "pbs.twimg.com" and parsed.path.startswith("/media/"):
        path = re.sub(r"\.(?:jpe?g|png|webp|gif|avif)$", "", parsed.path, flags=re.I)
        return f"https://pbs.twimg.com{path}"
    return original


def _read_attachment_settings(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _setting_text(settings, name, default=""):
    value = settings.get(name)
    return value if isinstance(value, str) else default


def _expand_attachment_template(template, note, synced_at):
    def expand(match):
        if match.lastgroup == "note":
            return note.stem
        return MOMENT_TOKEN.sub(
            lambda token: synced_at.strftime(MOMENT_FORMATS[token[0]]) if token[0] in MOMENT_FORMATS else token[0][1:-1],
            match[match.lastgroup],
        )

    return ATTACHMENT_TEMPLATE.sub(expand, template)


def _resolve_attachment_folder(rule, note, vault_dir, *, explicit=False):
    if rule in {"", ".", "./"}:
        return note.parent
    if rule == "/" and not explicit:
        return vault_dir
    candidate = Path(rule)
    if explicit:
        candidate = candidate.expanduser()
    elif candidate.anchor:
        return note.parent
    base = note.parent if rule.startswith("./") else vault_dir
    folder = base / candidate
    if explicit:
        return folder
    try:
        resolved = folder.resolve()
        if resolved.is_relative_to(vault_dir.resolve()):
            return resolved
    except (OSError, RuntimeError, ValueError):
        pass
    return note.parent


def _attachment_destination(note, vault_dir, synced_at, attachment_dir):
    default_name = f"{note.stem}-{synced_at:%Y%m%d-%H%M}"
    if attachment_dir:
        rule = _expand_attachment_template(attachment_dir, note, synced_at)
        return _resolve_attachment_folder(rule, note, vault_dir, explicit=True), default_name, " "

    obsidian = vault_dir / ".obsidian"
    plugin = _read_attachment_settings(obsidian / ATTACHMENT_PLUGIN_SETTINGS)
    special = _setting_text(plugin, "specialCharacters")
    replacement = _setting_text(plugin, "specialCharactersReplacement")
    special_runs = re.compile(f"[{re.escape(special)}]+") if special else None

    def clean(value):
        if special_runs:
            value = special_runs.sub(lambda match: replacement, value)
        return _safe_filename_characters(value)

    rule = _setting_text(plugin, "attachmentFolderPath")
    if not rule or plugin.get("shouldFollowObsidianAttachmentLocation") is True:
        rule = _setting_text(_read_attachment_settings(obsidian / "app.json"), "attachmentFolderPath")
    else:
        expanded = _expand_attachment_template(rule, note, synced_at)
        rule = "/".join(part if part in {".", ".."} else clean(part) for part in expanded.split("/"))

    template = _setting_text(plugin, "generatedAttachmentFileName")
    basename = clean(_expand_attachment_template(template, note, synced_at)).strip().rstrip(" .") if template else ""
    separator = _safe_filename_characters(_setting_text(plugin, "duplicateNameSeparator", " "))
    return _resolve_attachment_folder(rule, note, vault_dir), basename or default_name, separator


def _save_attachments(item, note, vault_dir, synced_at, open_url, created_paths, attachment_dir):
    if open_url is None:
        return {}
    folder, basename, separator = _attachment_destination(note, vault_dir, synced_at, attachment_dir)
    images = {}
    attempted = set()
    counter = 0
    for media in note_media(item):
        url = media.get("url") or ""
        try:
            candidates = _image_candidates(url)
        except ValueError:
            continue
        if not candidates:
            continue
        key = _image_key(candidates)
        if key in images:
            images.update(dict.fromkeys(candidates, images[key]))
            continue
        new_candidates = [candidate for candidate in candidates if candidate not in attempted]
        if not new_candidates:
            continue
        attempted.update(new_candidates)
        image = _download_image(new_candidates, open_url)
        if not image:
            continue
        extension, data = image
        folder.mkdir(parents=True, exist_ok=True)
        while True:
            suffix = f"{separator}{counter}" if counter else ""
            counter += 1
            name = f"{basename}{suffix}.{extension}"
            try:
                path = folder / name
                with path.open("xb") as stream:
                    created_paths.append(path)
                    stream.write(data)
            except FileExistsError:
                continue
            images.update(dict.fromkeys([key, *candidates], name))
            break
    return images


def _render_note_body(item, images):
    saved = images if isinstance(images, Mapping) else {}
    names = saved.values() if isinstance(images, Mapping) else images
    bare_filenames = bool(images) and not isinstance(images, Mapping)
    used_images = set()
    used_urls = set()
    used_videos = set()

    def render_media(media):
        lines = []
        url = media.get("url") or ""
        try:
            candidates = _image_candidates(url)
        except ValueError:
            candidates = []
        if candidates:
            key = _image_key(candidates)
            filename = next((saved[alias] for alias in [key, *candidates] if alias in saved), None)
            if filename and filename not in used_images and key not in used_urls:
                lines.append(f"![[{filename}]]")
                used_images.add(filename)
                used_urls.add(key)
            elif not filename and not bare_filenames and key not in used_urls and (target := markdown_url(url)):
                lines.append(f"![]({target})")
                used_urls.add(key)
        if (video := markdown_url(media.get("videoUrl"))) and video not in used_videos:
            lines.append(f"> 视频原链接：{video}")
            used_videos.add(video)
        return "\n".join(lines)

    embedded = item.get("embeddedTweets") or {}
    tweets = [block for tweet in body_tweets(item) if (block := render_tweet(tweet, embedded, render_media))]
    body = ["\n\n---\n\n".join(tweets)]
    if item.get("articleText"):
        body.append(f"**外链正文**\n\n{item['articleText']}")
    body.extend(f"![[{name}]]" for name in dict.fromkeys(names or []) if name not in used_images)
    return "\n\n".join(block for block in body if block)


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

    return "\n".join(frontmatter) + "\n\n" + _render_note_body(item, images) + "\n"


def write_notes(items, output_dir, vault_dir, synced_at, open_url, attachment_dir=""):
    written = []
    failed = 0
    synced_at = synced_at.astimezone()
    for item in items:
        created_paths = []
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
            path = _note_path(output_dir, item)
            if path is None:
                continue
            images = _save_attachments(item, path, vault_dir, synced_at, open_url, created_paths, attachment_dir)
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
