"""Read-only X bookmark and TweetDetail requests, adapted from birdseed."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from time import sleep
from urllib.error import HTTPError
from urllib.parse import unquote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener, getproxies_environment


SHANGHAI = timezone(timedelta(hours=8), "Asia/Shanghai")
BEARER_TOKEN = (
    "AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs"
    "%3D1Zv7ttfk8LF81IUq16cHjhLTvJu4FA33AGWWjCpTnA"
)
GRAPHQL_QUERY_ID = "fjf5b5Lu82lYMSBRhppK2g"
TWEET_DETAIL_QUERY_ID = "dQDdKtt882nl-Km98FJGSQ"
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

GRAPHQL_FEATURES = {
    "rweb_video_screen_enabled": False,
    "rweb_cashtags_enabled": True,
    "profile_label_improvements_pcf_label_in_post_enabled": True,
    "responsive_web_profile_redirect_enabled": True,
    "rweb_tipjar_consumption_enabled": False,
    "verified_phone_label_enabled": False,
    "creator_subscriptions_tweet_preview_api_enabled": True,
    "responsive_web_graphql_timeline_navigation_enabled": True,
    "premium_content_api_read_enabled": False,
    "communities_web_enable_tweet_community_results_fetch": True,
    "c9s_tweet_anatomy_moderator_badge_enabled": True,
    "responsive_web_grok_analyze_button_fetch_trends_enabled": False,
    "responsive_web_grok_analyze_post_followups_enabled": True,
    "rweb_cashtags_composer_attachment_enabled": True,
    "responsive_web_jetfuel_frame": True,
    "rweb_sports_post_context_enabled": True,
    "x_elections_post_context_enabled": True,
    "responsive_web_grok_share_attachment_enabled": True,
    "responsive_web_grok_annotations_enabled": True,
    "articles_preview_enabled": True,
    "responsive_web_edit_tweet_api_enabled": True,
    "rweb_conversational_replies_downvote_enabled": False,
    "graphql_is_translatable_rweb_tweet_is_translatable_enabled": True,
    "view_counts_everywhere_api_enabled": True,
    "longform_notetweets_consumption_enabled": True,
    "responsive_web_twitter_article_tweet_consumption_enabled": True,
    "content_disclosure_indicator_enabled": True,
    "content_disclosure_ai_generated_indicator_enabled": True,
    "responsive_web_grok_show_grok_translated_post": True,
    "responsive_web_grok_analysis_button_from_backend": True,
    "post_ctas_fetch_enabled": True,
    "freedom_of_speech_not_reach_fetch_enabled": True,
    "standardized_nudges_misinfo": True,
    "tweet_with_visibility_results_prefer_gql_limited_actions_policy_enabled": True,
    "longform_notetweets_rich_text_read_enabled": True,
    "longform_notetweets_inline_media_enabled": False,
    "responsive_web_nested_quote_preview_enabled": True,
    "responsive_web_grok_image_annotation_enabled": True,
    "responsive_web_grok_imagine_annotation_enabled": True,
    "responsive_web_made_on_x_label_enabled": False,
    "responsive_web_grok_community_note_auto_translation_is_enabled": True,
    "responsive_web_enhance_cards_enabled": False,
}
X_ARTICLE_RE = re.compile(r"https?://(?:www\.)?x\.com/i/article/\d+")
THREAD_RE = re.compile(r"🧵|👇|(?:^|\s)1\s*/(?=\s|\d|$)")
TCO_RE = re.compile(r"https?://t\.co/\w+")


class SyncError(Exception):
    pass


class AuthError(SyncError):
    pass


class DetailUnavailable(SyncError):
    pass


def parse_timestamp(value: str) -> datetime:
    if not value:
        raise ValueError("missing timestamp")
    try:
        timestamp = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError:
        timestamp = datetime.strptime(value, "%a %b %d %H:%M:%S %z %Y")
    return timestamp.astimezone(SHANGHAI) if timestamp.tzinfo else timestamp.replace(tzinfo=SHANGHAI)


def cookie_values(cookie_string):
    return dict(pair.strip().split("=", 1) for pair in cookie_string.split(";") if "=" in pair)


def is_video_url(url):
    parsed = urlsplit(url)
    return parsed.hostname == "video.twimg.com" or unquote(parsed.path).lower().endswith((".mp4", ".m3u8", ".mov", ".webm"))


class PreserveHeadRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, stream, code, message, headers, url):
        if request.get_method() != "HEAD" and is_video_url(url):
            return None
        redirect = super().redirect_request(request, stream, code, message, headers, url)
        if redirect is not None and request.get_method() == "HEAD":
            redirect.method = "HEAD"
        return redirect


def build_network(proxy):
    proxies = getproxies_environment()
    if proxy:
        proxies.update(http=proxy, https=proxy)
    return build_opener(ProxyHandler(proxies), PreserveHeadRedirect()).open


class XClient:
    def __init__(self, cookie, open_url, pause, retry_sleep=sleep):
        self.cookie = cookie
        self.open_url = open_url
        self.pause = pause
        self.retry_sleep = retry_sleep
        self.requested = False

    def _fetch(self, operation, query_id, **params):
        if self.requested:
            self.pause()
        self.requested = True
        query = urlencode({key: json.dumps(value, separators=(",", ":")) for key, value in params.items()})
        request = Request(f"https://x.com/i/api/graphql/{query_id}/{operation}?{query}", headers={
            "User-Agent": USER_AGENT,
            "x-twitter-active-user": "yes",
            "x-twitter-auth-type": "OAuth2Session",
        })
        request.add_unredirected_header("Authorization", f"Bearer {BEARER_TOKEN}")
        request.add_unredirected_header("Cookie", self.cookie)
        request.add_unredirected_header("x-csrf-token", unquote(cookie_values(self.cookie)["ct0"]))
        for retry_delay in (1.5, 3.5, None):
            try:
                with self.open_url(request, timeout=30) as response:
                    payload = json.load(response)
                break
            except HTTPError as error:
                if error.code == 404 and operation == "TweetDetail":
                    raise DetailUnavailable("X TweetDetail 返回 HTTP 404；可能是原推不可用或 queryId 已变更") from error
                if error.code in (401, 403):
                    raise AuthError(f"X 拒绝登录凭据（{operation} HTTP {error.code}）；请运行 scripts/login.sh") from error
                if retry_delay is None or not (error.code == 429 or 500 <= error.code < 600):
                    raise SyncError(f"X {operation} 请求失败（HTTP {error.code}）；若持续失败，请检查 queryId 和网络") from error
                error.close()
            except OSError as error:
                if retry_delay is None:
                    raise SyncError(f"X {operation} 请求失败；请检查网络或代理") from error
            except ValueError as error:
                raise SyncError(f"X {operation} 请求失败；请检查网络或代理") from error
            self.retry_sleep(retry_delay)
        if not isinstance(payload, dict):
            raise SyncError(f"X {operation} 返回了无法识别的响应")
        errors = payload.get("errors") or []
        codes = {str(error.get("code")) for error in errors if isinstance(error, dict)}
        if codes & {"32", "89", "135", "215"}:
            raise AuthError("X 登录凭据失效；请运行 scripts/login.sh")
        if errors and not payload.get("data"):
            raise SyncError(f"X {operation} 返回错误；请检查 queryId 和网络")
        return payload

    def bookmarks(self, count, cursor):
        variables = {"count": count, "includePromotedContent": False}
        if cursor:
            variables["cursor"] = cursor
        payload = self._fetch("Bookmarks", GRAPHQL_QUERY_ID, variables=variables, features=GRAPHQL_FEATURES)
        return bookmark_tweets(payload)

    def detail(self, tweet_id):
        payload = self._fetch("TweetDetail", TWEET_DETAIL_QUERY_ID, variables={
            "focalTweetId": tweet_id,
            "referrer": "home",
            "with_rux_injections": False,
            "rankingMode": "Relevance",
            "includePromotedContent": False,
            "withCommunity": True,
            "withQuickPromoteEligibilityTweetFields": True,
            "withBirdwatchNotes": True,
            "withVoice": True,
        }, features=GRAPHQL_FEATURES, fieldToggles={
            "withPayments": False,
            "withDmBlocks": False,
            "withArticlePlainText": True,
            "withArticleRichContentState": True,
            "withArticleSummaryText": True,
            "withArticleVoiceOver": True,
            "withGrokAnalyze": False,
            "withDisallowedReplyControls": False,
        })
        return detail_tweets(payload)


def nested(mapping, *keys):
    for key in keys:
        mapping = mapping.get(key) if isinstance(mapping, dict) else None
    return mapping


def _timeline_instructions(payload, path, operation):
    instructions = nested(payload, "data", *path, "instructions")
    if not isinstance(instructions, list):
        raise SyncError(f"X {operation} 响应结构已变更；请检查 queryId")
    return instructions


def _entry_items(node):
    for key in ("entries", "items", "moduleItems"):
        for child in node.get(key) or []:
            yield from _entry_items(child)
    for key in ("entry", "content", "item", "itemContent"):
        child = node.get(key)
        if isinstance(child, dict):
            yield from _entry_items(child)
    if node.get("tweet_results") and "promotedMetadata" not in node:
        yield node
    elif node.get("cursorType") == "Bottom" or (node.get("entryId") or "").startswith("cursor-bottom"):
        yield node


def _tweets(instructions):
    return (
        parse_tweet(nested(entry, "tweet_results", "result"))
        for instruction in instructions for entry in _entry_items(instruction)
        if entry.get("tweet_results")
    )


def bookmark_tweets(payload):
    instructions = _timeline_instructions(payload, ("bookmark_timeline_v2", "timeline"), "Bookmarks")
    items = [item for item in _tweets(instructions) if item]
    cursor = None
    for instruction in instructions:
        for entry in _entry_items(instruction):
            value = entry.get("value") or nested(entry, "content", "value")
            if value and not entry.get("tweet_results"):
                cursor = value
    return items, cursor


def detail_tweets(payload):
    path = ("threaded_conversation_with_injections_v2",)
    instructions = _timeline_instructions(payload, path, "TweetDetail")
    return [item for item in _tweets(instructions) if item]


def _video_url(media):
    variants = (media.get("video_info") or {}).get("variants") or media.get("variants") or []
    mp4s = [variant for variant in variants if variant.get("content_type") == "video/mp4" and variant.get("url")]
    if mp4s:
        return max(mp4s, key=lambda variant: variant.get("bitrate") or 0)["url"]
    return ""


def _media_item(media):
    if not isinstance(media, dict):
        return None
    media = nested(media, "media_result", "result") or media.get("media") or media
    info = media.get("media_info") or {}
    url = (media.get("media_url_https") or info.get("original_img_url") or
           media.get("original_img_url") or info.get("preview_image_url") or info.get("image_url"))
    video = _video_url(media) or _video_url(info)
    return {"url": url, "videoUrl": video} if url or video else None


def _article_media(article):
    entities = article.get("media_entities") or []
    if isinstance(entities, dict):
        entities = entities.get("media") or list(entities.values())
    return [entry for entry in [article.get("cover_media"), *entities] if isinstance(entry, dict)]


def _expand_entity_urls(text, *entity_sets):
    mapping = {
        entity["url"]: entity["expanded_url"] for entities in entity_sets
        for entity in (entities or {}).get("urls", []) if entity.get("url") and entity.get("expanded_url")
    }
    return TCO_RE.sub(lambda match: mapping.get(match.group(), match.group()), text)


def parse_tweet(result, include_quote=True):
    if not result:
        return None
    if result.get("__typename") == "TweetWithVisibilityResults":
        result = result.get("tweet") or {}
    legacy = result.get("legacy") or {}
    tweet_id = result.get("rest_id") or legacy.get("id_str")
    if not legacy or not tweet_id:
        return None
    user = nested(result, "core", "user_results", "result") or {}
    user_core = user.get("core") or {}
    user_legacy = user.get("legacy") or {}
    handle = user_core.get("screen_name") or user_legacy.get("screen_name") or ""
    name = user_core.get("name") or user_legacy.get("name") or ""
    note = nested(result, "note_tweet", "note_tweet_results", "result") or {}
    article = nested(result, "article", "article_results", "result") or {}
    entities = legacy.get("entities") or {}
    text = _expand_entity_urls(note.get("text") or legacy.get("full_text") or "", entities, note.get("entity_set"))
    article_url = X_ARTICLE_RE.search(text)
    article_id = str(article.get("rest_id") or "")
    blocks = nested(article, "content_state", "blocks") or []
    article_text = article.get("plain_text") or "\n\n".join(block.get("text", "") for block in blocks).strip()
    media_entries = (legacy.get("extended_entities") or {}).get("media") or entities.get("media") or []
    media = [item for entry in [*media_entries, *_article_media(article)] if (item := _media_item(entry))]
    quote = parse_tweet(nested(result, "quoted_status_result", "result"), include_quote=False) if include_quote else None
    if quote:
        media.extend(quote["media"])
    reply_handle = legacy.get("in_reply_to_screen_name") or ""
    parent = legacy.get("in_reply_to_status_id_str")
    return {
        "tweetId": str(tweet_id),
        "url": f"https://x.com/{handle or 'i'}/status/{tweet_id}",
        "authorName": name,
        "authorHandle": handle,
        "postedAt": legacy.get("created_at") or "",
        "fullText": article_text or text or article.get("preview_text") or "",
        "articleTitle": article.get("title") or "",
        "articleSourceUrl": article_url.group() if article_url else (f"https://x.com/i/article/{article_id}" if article_id.isdecimal() else ""),
        "hasArticle": bool(article),
        "hasArticleText": bool(article_text),
        "hasLongText": bool(note.get("text")),
        "media": media,
        "metrics": {"likes": legacy.get("favorite_count", 0), "retweets": legacy.get("retweet_count", 0), "replies": legacy.get("reply_count", 0)},
        "quotedTweet": {"text": quote["fullText"], "url": quote["url"], "authorHandle": quote["authorHandle"]} if quote else None,
        "isReplyToSelf": bool(parent and handle and reply_handle.casefold() == handle.casefold()),
        "inReplyToStatusId": str(parent) if parent else None,
        "conversationId": str(legacy.get("conversation_id_str") or tweet_id),
    }


def needs_detail(item):
    text = item["fullText"].strip()
    return bool(
        item.get("isReplyToSelf") or (item.get("metrics", {}).get("replies") and THREAD_RE.search(text))
        or item.get("hasArticle") or X_ARTICLE_RE.search(text) or TCO_RE.fullmatch(text)
    )


def merge_detail(item, tweets):
    focal_id = item["tweetId"]
    by_id = {tweet["tweetId"]: tweet for tweet in tweets}
    focal = by_id.get(focal_id)
    if focal is not None:
        media = {(entry.get("url"), entry.get("videoUrl")): entry for entry in [*item["media"], *focal["media"]]}
        item["media"] = list(media.values())
        for key in ("articleTitle", "articleSourceUrl", "quotedTweet", "inReplyToStatusId", "conversationId", "authorHandle"):
            if focal.get(key):
                item[key] = focal[key]
        if focal["hasArticleText"] or (focal["hasLongText"] and not item.get("hasArticleText")) or not item["fullText"]:
            item["fullText"] = focal["fullText"]
    handle = item.get("authorHandle", "").casefold()
    if not handle or not item.get("conversationId"):
        return
    candidates = {
        tweet_id: tweet for tweet_id, tweet in by_id.items()
        if tweet["conversationId"] == item["conversationId"] and tweet["authorHandle"].casefold() == handle
    }
    candidates[focal_id] = item
    first = focal_id
    ancestors = {first}
    while (parent := candidates[first].get("inReplyToStatusId")) in candidates and parent not in ancestors:
        first = parent
        ancestors.add(first)
    connected = {first}
    while True:
        additions = {tweet_id for tweet_id, tweet in candidates.items() if tweet.get("inReplyToStatusId") in connected} - connected
        if not additions:
            break
        connected.update(additions)
    def timestamp(tweet):
        try:
            return parse_timestamp(tweet["postedAt"]), int(tweet["tweetId"])
        except ValueError:
            return parse_timestamp(item["postedAt"]), int(tweet["tweetId"])

    thread = sorted((candidates[tweet_id] for tweet_id in connected), key=timestamp)
    item["fullText"] = "\n\n".join(tweet["fullText"] for tweet in thread if tweet["fullText"])
    item["media"] = [media for tweet in thread for media in tweet["media"]]
