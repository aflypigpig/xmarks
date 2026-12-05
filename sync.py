#!/usr/bin/env python3
"""Sync X bookmarks into an Obsidian vault."""

from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import random
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep
from urllib.parse import urlsplit
from urllib.request import Request

from xmarks_api import (
    TCO_RE, USER_AGENT, AuthError, DetailUnavailable, SyncError, XClient, build_network,
    cookie_values, is_video_url, merge_detail, needs_detail,
)
from xmarks_markdown import body_tweets, entity_map, tweet_blocks
from xmarks_notes import (
    URL_RE, X_DOMAINS, clean_title, generate_moc, parse_twitter_date,
    read_frontmatter, sanitize_filename, scan_note_ids, write_notes,
)


log = logging.getLogger("xmarks")
PROJECT_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("XMARKS_HOME") or (PROJECT_DIR if (PROJECT_DIR / "pyproject.toml").is_file() else Path.cwd())) / "data"
STATE_PATH = DATA_DIR / "state.json"
CONFIG_PATH = DATA_DIR / "config.json"
STORAGE_STATE_PATH = DATA_DIR / "storage_state.json"
DEFAULT_VAULT = Path.home() / "Documents" / "Obsidian Vault"
DEFAULT_OUTPUT = Path("Clippings")
MAX_ARTICLE_BYTES = 5 * 1024 * 1024
SKIP_ARTICLE_DOMAINS = X_DOMAINS | {"t.co", "youtube.com", "youtu.be", "instagram.com", "github.com", "twimg.com"}


def local_now():
    return datetime.now().astimezone()


def load_config():
    if not CONFIG_PATH.exists():
        return {}
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise ValueError
        return config
    except (OSError, ValueError) as error:
        raise SyncError("无法读取 data/config.json；请检查 JSON 格式和文件权限") from error


def load_state():
    if STATE_PATH.exists():
        try:
            state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(state, dict) and isinstance(state.setdefault("seen", {}), dict):
                return state
        except ValueError:
            pass
        log.warning("data/state.json 无效；根据现有笔记恢复去重记录")
    return {"version": 1, "seen": {}}


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def storage_cookies(payload):
    pairs = {}
    for entry in payload.get("cookies", []):
        domain = entry.get("domain", "").lstrip(".").lower()
        if domain in X_DOMAINS and entry.get("name") and entry.get("value"):
            if domain == "x.com" or entry["name"] not in pairs:
                pairs[entry["name"]] = entry["value"]
    return "; ".join(f"{name}={value}" for name, value in pairs.items())


def has_login(cookie):
    values = cookie_values(cookie)
    return bool(values.get("ct0") and values.get("auth_token"))


def load_cookie_string(cli_cookie=None):
    cookie = cli_cookie or os.environ.get("XMARKS_COOKIE") or os.environ.get("BIRDSEED_COOKIE")
    if not cookie and STORAGE_STATE_PATH.exists():
        try:
            cookie = storage_cookies(json.loads(STORAGE_STATE_PATH.read_text(encoding="utf-8")))
        except (AttributeError, OSError, ValueError, TypeError):
            pass
    if not cookie or not has_login(cookie):
        raise AuthError("没有有效的 X 登录 Cookie；请运行 scripts/login.sh")
    return cookie.strip()


@dataclass
class Selection:
    items: list = field(default_factory=list)
    fetched: int = 0
    in_window: int = 0
    skipped_old: int = 0
    skipped_seen: int = 0


def select_bookmarks(client, args, known_ids, cutoff):
    selection = Selection()
    cursor = None
    cursors = set()
    encountered = set()
    consecutive_seen = consecutive_old = 0
    for _ in range(args.max_pages):
        count = min(20, args.limit - selection.fetched) if args.limit else 20
        items, next_cursor = client.bookmarks(count, cursor)
        for item in items:
            selection.fetched += 1
            tweet_id = item["tweetId"]
            known = tweet_id in known_ids
            consecutive_seen = consecutive_seen + 1 if known else 0
            try:
                item["published"] = parse_twitter_date(item["postedAt"])
            except ValueError as error:
                raise SyncError(f"X 推文 {tweet_id} 的发布日期无法识别") from error
            old = cutoff is not None and item["published"] < cutoff
            consecutive_old = consecutive_old + 1 if old else 0
            if old:
                selection.skipped_old += 1
            else:
                selection.in_window += 1
                if known or tweet_id in encountered:
                    selection.skipped_seen += 1
                else:
                    selection.items.append(item)
            encountered.add(tweet_id)
            if args.limit and selection.fetched >= args.limit:
                return selection
            if not args.full_scan and (
                (args.stop_after_seen and consecutive_seen >= args.stop_after_seen)
                or (args.stop_after_old and consecutive_old >= args.stop_after_old)
            ):
                return selection
        if not next_cursor:
            return selection
        if next_cursor in cursors:
            log.warning("X 重复返回同一分页位置，已停止翻页")
            return selection
        cursors.add(next_cursor)
        cursor = next_cursor
    log.warning("已达到分页上限（%d 页）", args.max_pages)
    return selection


def _usable_url(url):
    try:
        parsed = urlsplit(url)
        return parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username
    except ValueError:
        return False


def resolve_short_links(text, open_url, cache):
    def resolve(match):
        url = match.group()
        if url not in cache:
            cache[url] = url
            try:
                request = Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
                with open_url(request, timeout=10) as response:
                    target = response.geturl()
                    if _usable_url(target):
                        cache[url] = target
            except (OSError, ValueError):
                pass
        return cache[url]

    return TCO_RE.sub(resolve, text)


def external_urls(text):
    seen = set()
    for match in URL_RE.finditer(text):
        url = match.group().rstrip(",.;:!?)>」）】")
        if url in seen or not _usable_url(url) or is_video_url(url):
            continue
        host = urlsplit(url).hostname
        if any(host == domain or host.endswith("." + domain) for domain in SKIP_ARTICLE_DOMAINS):
            continue
        seen.add(url)
        yield url


def fetch_external_article(url, open_url):
    import trafilatura

    request = Request(url, headers={"User-Agent": USER_AGENT})
    with open_url(request, timeout=12) as response:
        if response.headers.get_content_type() not in {"text/html", "application/xhtml+xml", "text/plain"}:
            return ""
        page = response.read(MAX_ARTICLE_BYTES + 1)
    if len(page) > MAX_ARTICLE_BYTES:
        return ""
    return trafilatura.extract(page, include_comments=False, output_format="txt") or ""


def enrich_items(items, client, open_url, fetch_articles):
    cache = {}
    for item in items:
        _enrich_item(item, client, open_url, fetch_articles, cache)


def _expand_tweet_links(tweet, open_url, cache):
    for key in ("fullText", "text"):
        if tweet.get(key):
            tweet[key] = resolve_short_links(tweet[key], open_url, cache)
    if note_text := tweet.get("noteText"):
        targets = tweet.get("noteLinkTargets") or {}
        tweet["noteLinkTargets"] = {
            url: resolve_short_links(targets.get(url, url), open_url, cache)
            for url in dict.fromkeys(TCO_RE.findall(note_text))
        }
    for entity in entity_map(tweet.get("articleContent")).values():
        if str(entity.get("type") or "").upper() == "LINK":
            data = entity.get("data") or {}
            if data.get("url"):
                data["url"] = resolve_short_links(data["url"], open_url, cache)
    if blocks := tweet_blocks(tweet):
        tweet["articleLinkTargets"] = {
            url: resolve_short_links(url, open_url, cache)
            for url in dict.fromkeys(url for block in blocks if block.get("type") not in {"atomic", "code-block"}
                                     for url in TCO_RE.findall(block.get("text") or ""))
        }
    if quote := tweet.get("quotedTweet"):
        _expand_tweet_links(quote, open_url, cache)


def _enrich_item(item, client, open_url, fetch_articles, cache):
    details = needs_detail(item)
    item["fullText"] = resolve_short_links(item["fullText"], open_url, cache)
    if details or needs_detail(item):
        try:
            detail = client.detail(item["tweetId"])
        except AuthError:
            raise
        except SyncError as error:
            log.warning("%s，已保留原推 %s", error, item["tweetId"])
        else:
            merge_detail(item, detail)
    _expand_tweet_links(item, open_url, cache)
    for tweet in item.get("threadTweets") or []:
        _expand_tweet_links(tweet, open_url, cache)
    for tweet in (item.get("embeddedTweets") or {}).values():
        _expand_tweet_links(tweet, open_url, cache)
    if not fetch_articles or item.get("hasArticleText") or item.get("articleContent"):
        return
    text = "\n\n".join(tweet["fullText"] for tweet in body_tweets(item)
                       if not (tweet.get("hasArticleText") or tweet.get("articleContent")))
    for index, url in enumerate(external_urls(text)):
        if index == 3:
            break
        try:
            article = fetch_external_article(url, open_url)
        except Exception as error:
            log.debug("外链正文提取失败：%s", error)
            continue
        if article:
            item["articleText"] = article
            if not item.get("articleSourceUrl"):
                item["articleSourceUrl"] = url
            break


def notify_failure(reason):
    if platform.system() != "Darwin":
        return
    script = 'on run argv\ndisplay notification (item 1 of argv) with title "xMarks 同步异常"\nend run'
    try:
        subprocess.run(["/usr/bin/osascript", "-e", script, "--", reason], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


def _nonnegative(value):
    try:
        if isinstance(value, bool) or not re.fullmatch(r"[0-9]+", str(value)):
            raise ValueError
        return int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("必须是非负整数") from error


def _positive(value):
    number = _nonnegative(value)
    if not number:
        raise argparse.ArgumentTypeError("必须大于 0")
    return number


def _parser():
    parser = argparse.ArgumentParser(description="xMarks：将 X 收藏增量同步到 Obsidian")
    parser.add_argument("--cookie", help="手动提供 X Cookie；推荐使用 scripts/login.sh")
    parser.add_argument("--vault-dir", help="Obsidian 仓库根目录")
    parser.add_argument("--output-dir", help="笔记目录，相对路径基于仓库根目录")
    parser.add_argument("--attachment-dir", help="附件目录，留空时自动关联 Obsidian 附件设置")
    parser.add_argument("--since-days", type=_nonnegative, help="按本地发布日期筛选，默认 180；0 不筛选")
    parser.add_argument("--limit", type=_nonnegative, default=0, help="最多读取的收藏数，0 不限（默认）")
    parser.add_argument("--max-pages", type=_positive, default=100, help="分页上限，默认 100")
    parser.add_argument("--stop-after-seen", type=_nonnegative, default=5, help="连续遇到多少条已同步收藏后停止，默认 5；0 禁用")
    parser.add_argument("--stop-after-old", type=_nonnegative, default=0, help="连续遇到多少条过期推文后停止，默认 0（禁用）")
    parser.add_argument("--full-scan", action="store_true", help="关闭提前停止，仍然去重和筛选日期")
    parser.add_argument("--fetch-articles", action=argparse.BooleanOptionalAction, default=True, help="尝试提取外链正文，默认开启")
    parser.add_argument("--download-media", action=argparse.BooleanOptionalAction, default=True, help="下载图片和视频封面，默认开启")
    parser.add_argument("--generate-moc", action="store_true", help="额外生成 X Bookmarks Index.md")
    parser.add_argument("--no-delay", action="store_true", help="关闭 X 请求之间的等待，供测试使用")
    parser.add_argument("--no-notify", action="store_true", help="失败时不发送 macOS 通知")
    parser.add_argument("--verbose", "-v", action="store_true", help="显示诊断信息")
    return parser


def run_sync(args):
    config = load_config()
    vault_dir = Path(args.vault_dir or config.get("vault_dir") or DEFAULT_VAULT).expanduser()
    output_dir = vault_dir / Path(args.output_dir or config.get("output_dir") or DEFAULT_OUTPUT).expanduser()
    attachment_dir = args.attachment_dir if args.attachment_dir is not None else config.get("attachment_dir", "")
    if not isinstance(attachment_dir, str):
        raise SyncError("attachment_dir 必须是目录路径或空字符串")
    try:
        since_days = args.since_days if args.since_days is not None else _nonnegative(config.get("since_days", 180))
        synced_at = local_now()
        cutoff = (synced_at.date() - timedelta(days=since_days)).isoformat() if since_days else None
    except (argparse.ArgumentTypeError, OverflowError) as error:
        raise SyncError("since_days 必须是有效的非负天数") from error
    cookie = load_cookie_string(args.cookie)
    state = load_state()
    known_ids = set(state["seen"]) | scan_note_ids(output_dir)
    open_url = build_network(config.get("proxy") or "")
    client = XClient(
        cookie, open_url, lambda: None if args.no_delay else sleep(random.uniform(0.4, 1.1)),
        retry_sleep=(lambda _: None) if args.no_delay else sleep,
    )
    selected = select_bookmarks(client, args, known_ids, cutoff)
    media_opener = open_url if args.download_media else None
    cache = {}
    synced_at_iso = synced_at.isoformat()
    state["version"] = 1
    wrote = failed = 0
    for item in selected.items:
        _enrich_item(item, client, open_url, args.fetch_articles, cache)
        written, item_failed = write_notes([item], output_dir, vault_dir, synced_at, media_opener, attachment_dir)
        failed += item_failed
        if written:
            wrote += 1
            state["seen"][item["tweetId"]] = {
                "url": item["url"], "syncedAt": synced_at_iso, "notePath": str(written[0]),
            }
            atomic_json(STATE_PATH, state)
    state["lastRun"] = synced_at_iso
    atomic_json(STATE_PATH, state)
    failure_summary = f" failed={failed}" if failed else ""
    print(f"xMarks: fetched={selected.fetched} in_window={selected.in_window} "
          f"skipped_old={selected.skipped_old} skipped_seen={selected.skipped_seen} wrote={wrote}{failure_summary}")
    if args.generate_moc:
        generate_moc(output_dir)
    if failed:
        raise SyncError(f"{failed} 条收藏写入失败，已保存成功条目的进度。请查看警告并使用 --full-scan 重试")


def main(argv=None):
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING)
    try:
        run_sync(args)
        return 0
    except AuthError as error:
        reason, exit_code = str(error), 2
    except SyncError as error:
        reason, exit_code = str(error), 1
    except Exception:
        log.debug("同步异常详情", exc_info=True)
        reason, exit_code = "同步失败；请检查配置、文件权限或使用 --verbose 查看详情", 1
    print(f"xMarks: {reason}", file=sys.stderr)
    if not args.no_notify:
        notify_failure(reason)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
