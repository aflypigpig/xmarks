# xMarks

[简体中文](README.md) | **English** | [日本語](README.ja.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [العربية](README.ar.md) | [हिन्दी](README.hi.md)

## Overview

xMarks builds on [birdseed](https://github.com/kirozeng/birdseed) to incrementally sync your X (Twitter) bookmarks to local Markdown notes in Obsidian, with images saved as local attachments. No AI API key is required.

## What's improved over birdseed

- **Original formatting and image placement are preserved.** The layout follows the reading experience of Obsidian Web Clipper. xMarks reads the Draft.js `article.content_state` of X Articles directly and uses UTF-16 offsets to preserve formatting around emoji. It restores heading levels (`#`, `##`, `###`, and so on), **bold**, italics, strikethrough, inline code, numbered and bulleted lists, quotes, and links. It also keeps `MARKDOWN` prompts and code blocks and `TWEET` embeds that `plain_text` would lose. The cover goes at the top; images and captions (`caption`) stay in place. In threads, each image stays with its post, and images from a quoted post stay inside the quote block.
- **Choose where attachments are saved.** Images and video thumbnails are saved in reading order. They can follow Obsidian's attachment rules, sit beside their Markdown notes, or go in a custom directory. xMarks requests the original image first (`name=orig`, equivalent to `:orig`), falling back to the original link if needed. The default filename is `{noteFileName}-{YYYYMMDD-HHmm}[ sequence number].{ext}`, with the optional sequence number in brackets. Notes embed attachments with `![[filename]]`. Only links and thumbnails are kept for videos. MP4 files aren't downloaded, keeping large videos out of Git backups.
- **Filter by publication date and avoid duplicating manually clipped posts.** By default, xMarks keeps posts published in the last 180 days in your system's local time, with no item limit. Routine syncs can stop after a run of already synced bookmarks (`--stop-after-seen`). The sync history and the `tweet_id`, `source`, and `tweet_url` fields in the notes directory are used to avoid duplicates, including posts already saved with Obsidian Web Clipper.
- **Retry temporary failures and resume from saved progress.** `XClient` retries temporary network or SSL errors and HTTP 429 or 5xx responses with backoff. Once bookmarks are selected, xMarks fills in and writes each note in full, updating `state.json` immediately. If `TweetDetail` cannot be retrieved for one bookmark, xMarks keeps the original post text and moves on. If the session is no longer valid, it stops. When an X Article already has its full text, xMarks doesn't fetch the text of external links in it.
- **macOS support and optional daily sync.** Filenames omit supplementary characters and unassigned Unicode code points that can trigger APFS `Errno 92`, without changing the note's `title` property or body. New Markdown files use `0644` permissions. xMarks provides a separate Chrome login, log rotation at 2 MiB, a `launchd` template, and failure notifications.
- **Consistent note properties, without AI.** YAML frontmatter records the title, original URL, author, post ID, publication and sync times, and engagement counts. Each note receives the `x`, `Twitter`, and `bookmark` tags. xMarks does not use AI to generate summaries, translations, or tags.

## Quick start

You need Python 3.9 or later and Google Chrome or Chromium. These commands work on macOS and Linux:

```sh
git clone https://github.com/aflypigpig/xmarks.git
cd xmarks
python3 -m venv .venv
.venv/bin/python -m pip install '.[login]'
test -f data/config.json || cp config.example.json data/config.json
```

In `data/config.json`, set `vault_dir` to the root of your Obsidian vault. If unset, it defaults to `~/Documents/Obsidian Vault`. The default `output_dir` is `Clippings`. Relative paths are resolved from the vault root; absolute paths also work. Leave `proxy` empty to use environment variables such as `HTTP_PROXY` and `HTTPS_PROXY`. If none are set, xMarks connects directly.

Leave `attachment_dir` empty (the default) to use the Custom Attachment Location plugin's settings in `.obsidian/plugins/obsidian-custom-attachment-location/data.json`. If the plugin doesn't specify a folder or is set to follow Obsidian, xMarks uses `attachmentFolderPath` in `.obsidian/app.json`. With no attachment rule, including outside of Obsidian, attachments go beside their Markdown notes.

Set `attachment_dir`, or use `--attachment-dir` for one run, to choose a folder: `.` puts files next to the note, `./assets` puts them in a subfolder of the note's directory, and `Attachments/{YYYY-MM}` groups them by sync month under the vault root. Absolute paths and placeholders such as `{YYYY}`, `{MM}`, `{DD}`, `{YYYY-MM}`, `{note}`, `{{date:YYYY-MM}}`, and `{{noteFileName}}` also work.

```sh
./scripts/login.sh
```

Sign in to X in the separate Chrome window. Once the bookmarks page appears, return to the terminal and press Enter. Your credentials are stored locally in `data/storage_state.json`; do not share this file. If Chrome is not found, set `CHROME_BIN` to the browser executable's absolute path.

## Manual sync

```sh
.venv/bin/xmarks
.venv/bin/xmarks --full-scan --since-days 30
```

To write the output to a log instead, run:

```sh
./scripts/run-sync.sh
```

The script writes the sync results to `logs/sync.log`. If the log already exceeds 2 MiB before a run, it moves the old log to `logs/sync.log.1`. Running `xmarks` directly shows the results in the terminal instead. `fetched` is the number of bookmarks checked before stopping, `skipped_seen` counts only duplicates within the date range, and `wrote` is the number of new notes written.

| Option | Description |
| --- | --- |
| `--since-days N` | Filter by publication date in your system's local time. Defaults to the last 180 days, including the start date. Use `0` to disable date filtering. |
| `--limit N` | Check at most N bookmarks. Defaults to `0` (no item limit). |
| `--max-pages N` | Check at most N pages. Defaults to 100. |
| `--stop-after-seen N` | Stop after N consecutive bookmarks that have already been synced. Defaults to 5; use `0` to disable. |
| `--stop-after-old N` | Stop after N consecutive bookmarks that are older than the date cutoff. Defaults to `0` (disabled). X sorts by bookmark time, not publication time, so enabling this may miss recently published posts. |
| `--full-scan` | Disable both early-stopping rules. Date filtering, duplicate checks, and item and page limits still apply. Use this to catch up on the first sync or investigate missing bookmarks. |
| `--fetch-articles` / `--no-fetch-articles` | Enable or disable text extraction from external pages. On by default; does not affect X Articles. |
| `--download-media` / `--no-download-media` | Enable or disable downloads of images and video thumbnails. On by default. |
| `--vault-dir PATH` / `--output-dir PATH` | Override the Obsidian vault or notes directory for this run. |
| `--attachment-dir PATH` | Override the attachment folder for this run. Use `.` to save beside the note, or an empty string to follow Obsidian's rules and fall back to the note's folder. |
| `--generate-moc` | Generate `X Bookmarks Index.md`, grouped by month, in the notes directory. Off by default. |
| `--no-notify` | Disable macOS failure notifications. |
| `--verbose` / `-v` | Show diagnostic output. |
| `--cookie COOKIE` | Supply the login cookie manually. A separate browser login is recommended so credentials don't end up in your command history. |
| `--no-delay` | Disable delays between requests and before retries. For testing only. |
| `--help` / `-h` | Show the full help. |

## Scheduled sync on macOS (launchd)

After signing in and confirming that manual sync works, copy the [schedule template](launchd/com.xmarks.sync.plist.example) to your user's `LaunchAgents` directory:

```sh
mkdir -p logs "$HOME/Library/LaunchAgents"
cp launchd/com.xmarks.sync.plist.example "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
```

In the copied file, replace `/path/to/xMarks` in the script path and both log paths with the absolute project path shown by `pwd`. The template uses `09:00` every day in your Mac's local time as an example. To run it at any other time of day, change `Hour` and `Minute` in `StartCalendarInterval`. Save the file, then validate and enable it:

```sh
plutil -lint "$HOME/Library/LaunchAgents/com.xmarks.sync.plist" &&
  launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
```

Scheduled jobs usually don't inherit the terminal's proxy settings. If you need a proxy, set `proxy` in `data/config.json`. Sync results are logged to `logs/sync.log`. If the script fails to start, check `logs/launchd.err.log`.

Removing the scheduled job does not delete notes or attachments:

```sh
launchctl bootout "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
rm "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
```

## FAQ and important notes

- **Does xMarks change my X bookmarks?** No. It only reads bookmarks and their content from the signed-in account. It doesn't post, remove bookmarks, or change your X account. By default, it tries to extract the text from some external links; use `--no-fetch-articles` to turn that off.
- **What does sync exit code `2` mean?** The login cookie is missing, expired, or was rejected. Run `./scripts/login.sh` again. Exit code `1` indicates a different sync failure; check the log.
- **Why are some bookmarks missing?** Check whether the publication date is in range and whether the post was already synced or manually clipped. If you suspect the scan stopped too early, use `--full-scan`. Existing notes are not rewritten. Only `.md` files directly in the destination notes directory are checked for duplicates.
- **Does xMarks download videos?** No. Notes contain video links and, when available, thumbnails. Use `--no-download-media` to disable local media downloads.
- **Why are some articles or threads incomplete?** X's web API may change. xMarks only joins posts returned by the API that are connected by replies from the same author to their own posts. It cannot recover posts the API did not return.
- **Which files should I keep private?** `data/storage_state.json`, `data/chrome-profile/`, `data/state.json`, `data/config.json`, and `logs/` contain local data. Remove cookies, proxy credentials, and personal paths before sharing an error report.

---

## License

[MIT](./LICENSE)

- Original work (`birdseed`): Copyright (c) 2026 Kiro Zeng
- Modifications and enhancements (`xMarks`): Copyright (c) 2026 aflypigpig

## Credits

Based on [birdseed](https://github.com/kirozeng/birdseed) by **Kiro Zeng** (MIT License), which took inspiration from [x2o](https://github.com/kiki123124/x2o) for its use of the GraphQL API.
