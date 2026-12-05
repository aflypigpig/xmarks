"""Render structured X posts as Obsidian Markdown."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

from xmarks_api import TCO_RE


MEDIA_LINK_RE = re.compile(r"https?://(?:www\.)?(?:x|twitter)\.com/\S+/(?:photo|video)/\d+")
HEADINGS = {f"header-{word}": "#" * level for level, word in enumerate(
    ("one", "two", "three", "four", "five", "six"), start=1)}
LIST_TYPES = {"ordered-list-item", "unordered-list-item"}
STYLE_MARKS = {"BOLD": ("**", "strong"), "ITALIC": ("*", "em"), "STRIKETHROUGH": ("~~", "del")}
INLINE_PUNCTUATION = re.compile(r"([\\\[\]`*_~<])")


def _escape(text):
    return INLINE_PUNCTUATION.sub(r"\\\1", text)


def markdown_url(url):
    if not isinstance(url, str):
        return ""
    try:
        parsed = urlsplit(url)
        if parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username:
            return quote(url, safe=":/?#[]@!$&'*+,;=%")
    except ValueError:
        pass
    return ""


def plain_body(text):
    return MEDIA_LINK_RE.sub("", text or "").strip()


def entity_map(content):
    entities = (content or {}).get("entityMap") or {}
    if isinstance(entities, list):
        return {str(entry.get("key")): entry["value"] for entry in entities
                if isinstance(entry, dict) and isinstance(entry.get("value"), dict)}
    if isinstance(entities, dict):
        return {str(key): value for key, value in entities.items() if isinstance(value, dict)}
    return {}


def tweet_blocks(tweet):
    return (tweet.get("articleContent") or {}).get("blocks") or []


def _block_entities(block, entities):
    for entity_range in block.get("entityRanges") or []:
        entity = entities.get(str(entity_range.get("key"))) or {}
        yield str(entity.get("type") or "").upper(), entity.get("data") or {}


def _entity_media(data, media_by_id):
    for entry in data.get("mediaItems") or []:
        if media := media_by_id.get(str(entry.get("mediaId") or entry.get("media_id"))):
            yield media


def _inline_note_media(tweet):
    items = {media.get("mediaId"): media for media in tweet.get("media", []) if media.get("mediaId")}
    positions = []
    for entry in tweet.get("noteInlineMedia") or []:
        index = entry.get("index")
        if isinstance(index, int) and (media := items.get(str(entry.get("media_id") or entry.get("mediaId")))):
            positions.append((index, media))
    return sorted(positions, key=lambda position: position[0])


def _note_text(tweet):
    if tweet.get("hasArticleText") or not (tweet.get("noteRichtext") or tweet.get("noteInlineMedia")):
        return ""
    return tweet.get("noteText") or tweet.get("fullText") or ""


def body_tweets(item):
    thread = item.get("threadTweets") or []
    return thread if len(thread) > 1 else [item]


def remaining_media(tweet):
    yield from tweet.get("articleMedia") or (tweet.get("articleMediaById") or {}).values()
    yield from tweet.get("media") or []


def _tweet_media(tweet):
    if cover := tweet.get("articleCoverMedia"):
        yield cover
    blocks = tweet_blocks(tweet)
    if blocks:
        entities = entity_map(tweet.get("articleContent"))
        for block in blocks:
            if block.get("type") == "atomic":
                for kind, data in _block_entities(block, entities):
                    if kind == "MEDIA":
                        yield from _entity_media(data, tweet.get("articleMediaById") or {})
    elif _note_text(tweet):
        for _, media in _inline_note_media(tweet):
            yield media
    yield from remaining_media(tweet)
    if quoted := tweet.get("quotedTweet"):
        yield from _tweet_media(quoted)


def note_media(item):
    for tweet in body_tweets(item):
        yield from _tweet_media(tweet)
    yield from item.get("media") or []


@dataclass(frozen=True)
class _Span:
    start: int
    end: int
    kind: str
    value: str = ""


def _utf16_indices(text):
    indices = {0: 0}
    offset = 0
    for index, character in enumerate(text, start=1):
        offset += 1 + (ord(character) > 0xFFFF)
        indices[offset] = index
    return indices


def _utf16_range(data, indices):
    start, length = data.get("offset"), data.get("length")
    if isinstance(start, int) and isinstance(length, int):
        if start in indices and start + length in indices and length > 0:
            return indices[start], indices[start + length]
    return None


def _fence(text, minimum):
    return "`" * max(minimum, 1 + max((len(run) for run in re.findall(r"`+", text)), default=0))


def _quote(text):
    return "\n".join(f"> {line}" if line else ">" for line in text.split("\n"))


def _trim_span(text, span):
    fragment = text[span.start:span.end]
    start = span.start + len(fragment) - len(fragment.lstrip())
    end = span.start + len(fragment.rstrip())
    return _Span(start, end, span.kind, span.value) if start < end else None


def _cross(first, second):
    return (first.start < second.start < first.end < second.end or
            second.start < first.start < second.end < first.end)


def _span_order(span):
    priority = {"LINK": 0, "BOLD": 1, "ITALIC": 2, "STRIKETHROUGH": 3, "CODE": 4}
    return span.start, -span.end, priority[span.kind]


def _punct(character):
    return (character.isascii() and not character.isalnum() and not character.isspace()
            or unicodedata.category(character).startswith("P"))


def _span_marks(text, span, use_html):
    if span.kind == "LINK":
        return "[", f"]({span.value})"
    if span.kind == "CODE":
        fragment = text[span.start:span.end]
        fence = _fence(fragment, 1)
        return (fence + " ", " " + fence) if fragment.startswith("`") or fragment.endswith("`") else (fence, fence)
    mark, tag = STYLE_MARKS[span.kind]
    previous = text[span.start - 1] if span.start else " "
    following = text[span.end:span.end + 1] or " "
    if (use_html or (_punct(text[span.start]) and previous.isalnum())
                 or (_punct(text[span.end - 1]) and following.isalnum())):
        return f"<{tag}>", f"</{tag}>"
    return mark, mark


def _merge_spans(spans):
    merged = []
    for span in sorted(spans, key=lambda entry: (entry.kind, entry.value, entry.start, entry.end)):
        previous = merged[-1] if merged else None
        if (previous and span.kind != "LINK" and span.kind == previous.kind and span.start <= previous.end):
            merged[-1] = _Span(previous.start, max(previous.end, span.end), span.kind)
        else:
            merged.append(span)
    return merged


def _inline(text, spans, render_text=_escape):
    spans = {trimmed for span in _merge_spans(spans) if (trimmed := _trim_span(text, span))}
    links_and_code = [span for span in spans if span.kind in {"LINK", "CODE"}]
    split = set()
    for span in spans:
        if span.kind == "LINK":
            split.add(span)
            continue
        cuts = {span.start, span.end}
        for other in links_and_code:
            if span.kind != "CODE" or other.kind == "LINK":
                if _cross(span, other):
                    cuts.update(point for point in (other.start, other.end) if span.start < point < span.end)
        points = sorted(cuts)
        for start, end in zip(points, points[1:]):
            if trimmed := _trim_span(text, _Span(start, end, span.kind, span.value)):
                split.add(trimmed)
    spans = sorted(split, key=_span_order)
    use_html = {span for span in spans if span.kind in STYLE_MARKS
                and any(other.kind in STYLE_MARKS and _cross(span, other) for other in spans)}
    marks = {span: _span_marks(text, span, span in use_html) for span in spans}
    points = sorted({0, len(text), *(point for span in spans for point in (span.start, span.end))})
    output = []
    active = []
    for start, end in zip(points, points[1:]):
        upcoming = [span for span in spans if span.start <= start and end <= span.end]
        if code := next((span for span in upcoming if span.kind == "CODE"), None):
            upcoming = [span for span in upcoming if span != code and span.start <= code.start and code.end <= span.end]
            upcoming.append(code)
        common = 0
        for old, new in zip(active, upcoming):
            if old != new:
                break
            common += 1
        output.extend(marks[span][1] for span in reversed(active[common:]))
        output.extend(marks[span][0] for span in upcoming[common:])
        fragment = text[start:end]
        output.append(fragment if code else render_text(fragment))
        active = upcoming
    output.extend(marks[span][1] for span in reversed(active))
    return "".join(output)


def _draft_inline(block, entities, targets):
    text = block.get("text") or ""
    indices = _utf16_indices(text)
    spans = []
    for entry in block.get("inlineStyleRanges") or []:
        style = str(entry.get("style") or "").upper()
        if (style in STYLE_MARKS or style == "CODE") and (bounds := _utf16_range(entry, indices)):
            spans.append(_Span(*bounds, style))
    for entry in block.get("entityRanges") or []:
        entity = entities.get(str(entry.get("key"))) or {}
        if str(entity.get("type") or "").upper() == "LINK" and (bounds := _utf16_range(entry, indices)):
            if target := markdown_url((entity.get("data") or {}).get("url")):
                spans.append(_Span(*bounds, "LINK", target))
    def render_text(fragment):
        output = []
        start = 0
        for match in TCO_RE.finditer(fragment):
            output.append(_escape(fragment[start:match.start()]))
            output.append(targets.get(match.group(), match.group()))
            start = match.end()
        output.append(_escape(fragment[start:]))
        return "".join(output)

    return _inline(text, spans, render_text)


def _embedded_tweet(tweet_id, embedded):
    if not tweet_id.isdecimal():
        return ""
    if summary := embedded.get(tweet_id):
        name = _escape(summary.get("authorName") or summary.get("authorHandle") or "未知作者")
        target = markdown_url(summary.get("url")) or f"https://x.com/i/status/{tweet_id}"
        body = plain_body(summary.get("fullText"))
        header = f"**嵌入推文：{name}**（[原推]({target})）"
        return _quote(f"{header}\n\n{body}" if body else header)
    return f"> 嵌入推文：https://x.com/i/status/{tweet_id}"


def _atomic(kind, data, tweet, embedded, render_media):
    if kind == "MEDIA":
        lines = [line for media in _entity_media(data, tweet.get("articleMediaById") or {})
                 for line in render_media(media).splitlines()]
        caption = str(data.get("caption") or "").strip()
        if caption and lines:
            last_image = max((index for index, line in enumerate(lines) if line.startswith("![")), default=-1)
            lines.insert(last_image + 1, f"*{_escape(' '.join(caption.splitlines()))}*")
        return "\n".join(lines)
    if kind == "MARKDOWN":
        return (data.get("markdown") or "").strip()
    if kind == "TWEET":
        return _embedded_tweet(str(data.get("tweetId") or ""), embedded)
    if kind == "DIVIDER":
        return "---"
    if kind == "LINK" and (target := markdown_url(data.get("url"))):
        title = _escape(str(data.get("title") or "").strip())
        return f"[{title}]({target})" if title else target
    return ""


def _draft_body(tweet, blocks, embedded, render_media):
    entities = entity_map(tweet.get("articleContent"))
    targets = tweet.get("articleLinkTargets") or {}
    output = []
    group = []
    group_kind = ""
    language = ""
    counts = {}

    def flush():
        if group:
            content = "\n".join(group)
            if group_kind == "code-block":
                fence = _fence(content, 3)
                content = f"{fence}{language}\n{content}\n{fence}"
            output.append(content)
        group.clear()
        counts.clear()

    for block in blocks:
        kind = block.get("type") or "unstyled"
        if kind == "unstyled" and not (block.get("text") or "").strip():
            continue
        category = "list" if kind in LIST_TYPES else kind
        if category != group_kind:
            flush()
            group_kind, language = category, ""
        if kind == "code-block":
            declared = (block.get("data") or {}).get("language") or (block.get("data") or {}).get("lang") or ""
            if not language and re.fullmatch(r"[\w+#.-]+", declared):
                language = declared
            group.append(block.get("text") or "")
            continue
        if kind == "atomic":
            output.extend(rendered for entity_kind, data in _block_entities(block, entities)
                          if (rendered := _atomic(entity_kind, data, tweet, embedded, render_media)))
            continue
        text = _draft_inline(block, entities, targets).strip()
        if kind in LIST_TYPES:
            depth = block.get("depth") or 0
            counts = {level: count for level, count in counts.items() if level <= depth}
            if kind == "ordered-list-item":
                counts[depth] = counts.get(depth, 0) + 1
                bullet = f"{counts[depth]}."
            else:
                counts.pop(depth, None)
                bullet = "-"
            indent = "  " * depth
            first, *continuation = text.split("\n")
            group.append(f"{indent}{bullet} {first}")
            group.extend(f"{indent}  {line}" for line in continuation)
        elif kind == "blockquote":
            group.append(_quote(text))
        elif text:
            output.append(f"{HEADINGS[kind]} {text}" if kind in HEADINGS else text)
    flush()
    return output


def _note_body(tweet, text, render_media):
    spans = []
    for entry in tweet.get("noteRichtext") or []:
        start, end = entry.get("from_index"), entry.get("to_index")
        if isinstance(start, int) and isinstance(end, int) and 0 <= start < end <= len(text):
            spans.extend(_Span(start, end, str(style).upper()) for style in entry.get("richtext_types") or []
                         if str(style).upper() in {"BOLD", "ITALIC"})
    targets = tweet.get("noteLinkTargets") or {}

    def render_text(fragment):
        expanded = TCO_RE.sub(lambda match: targets.get(match.group(), match.group()), fragment)
        return MEDIA_LINK_RE.sub("", expanded)

    output = []
    start = 0
    for end, media in [*_inline_note_media(tweet), (len(text), None)]:
        end = min(len(text), max(start, end))
        relative = [_Span(max(span.start, start) - start, min(span.end, end) - start, span.kind)
                    for span in spans if span.start < end and start < span.end]
        if rendered := _inline(text[start:end], relative, render_text).strip():
            output.append(rendered)
        if media and (rendered := render_media(media)):
            output.append(rendered)
        start = end
    return output


def render_tweet(tweet, embedded, render_media):
    output = []
    if title := (tweet.get("articleTitle") or "").strip():
        output.append(f"## {_escape(' '.join(title.splitlines()))}")
    if (cover := tweet.get("articleCoverMedia")) and (rendered := render_media(cover)):
        output.append(rendered)
    if blocks := tweet_blocks(tweet):
        content = _draft_body(tweet, blocks, embedded, render_media)
        output.extend(content or [plain_body(tweet.get("fullText") or tweet.get("text"))])
    elif text := _note_text(tweet):
        output.extend(_note_body(tweet, text, render_media))
    else:
        output.append(plain_body(tweet.get("fullText") or tweet.get("text")))
    output.extend(rendered for media in remaining_media(tweet) if (rendered := render_media(media)))
    if quoted := tweet.get("quotedTweet"):
        name = _escape(quoted.get("authorName") or quoted.get("authorHandle") or "未知作者")
        url = markdown_url(quoted.get("url"))
        header = f"**引用 {name}**" + (f"（[原推]({url})）" if url else "")
        body = render_tweet(quoted, embedded, render_media)
        output.append(_quote(f"{header}\n\n{body}" if body else header))
    return "\n\n".join(block for block in output if block)
