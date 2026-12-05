# xMarks

**简体中文** | [English](README.en.md) | [日本語](README.ja.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [العربية](README.ar.md) | [हिन्दी](README.hi.md)

## 项目简介

xMarks 基于 [birdseed](https://github.com/kirozeng/birdseed) 改造，将自己的 X（Twitter）收藏增量同步为 Obsidian 本地 Markdown 笔记，图片也保存在本地。不需要 AI API Key。

## 相比 birdseed 的核心提升

- **保留富文本和原文图文顺序**：按 Obsidian Web Clipper 的阅读体验整理版面。直接读取 X Article 的 Draft.js `article.content_state`，按 UTF-16 准确定位 Emoji 前后的格式，还原标题（`#`、`##`、`###` 等）、**加粗**、斜体、删除线、行内代码、有序与无序列表、引用和超链接，也保留 `plain_text` 会丢失的 `MARKDOWN` 提示词及代码块、`TWEET` 嵌入推文。封面置顶，正文图片和图注（`caption`）留在原位，长线程（Thread）的配图跟随各条推文，引用推文的配图留在引用块内。
- **附件位置可选**：图片和视频封面按阅读顺序保存，可跟随 Obsidian 附件规则、与 Markdown 笔记放在同一目录，或使用自定义目录。优先请求原图（`:orig` 对应的 `name=orig`），失败时回退到原链接。默认文件名为 `{noteFileName}-{YYYYMMDD-HHmm}[ 序号].{ext}`，笔记通过 `![[filename]]` 引用。视频仅保留封面和链接，不下载 MP4，避免大视频文件进入 Git 备份。
- **按发布时间筛选，并兼容手动剪藏**：默认按本机本地时间保留最近 180 天发布的内容，不设条数上限。日常同步连续遇到已同步收藏时提前停止（`--stop-after-seen`）。同步记录和笔记目录中的 `tweet_id`、`source`、`tweet_url` 都用于去重，已用 Obsidian Web Clipper 剪藏的同一条推文不会重复写入。
- **遇到网络波动可重试，写入进度可恢复**：`XClient` 对临时网络或 SSL 错误，以及 HTTP 429、5xx 退避重试。选出待同步收藏后，逐条补齐内容、完整写入笔记，并立即更新 `state.json`。单条 `TweetDetail` 取不到时保留原推正文并继续；登录失效时停止。已有完整正文的 X Article 不额外抓取外链正文。
- **兼容 macOS，支持每日自动同步**：文件名过滤可能触发 APFS `Errno 92` 的增补字符和未分配 Unicode 码位，不改变笔记的 `title` 属性或正文。新建 Markdown 文件使用 `0644` 权限。提供独立 Chrome 登录、2 MiB 日志轮转、`launchd` 定时模板和失败通知。
- **笔记属性固定，不依赖 AI**：笔记开头的 YAML 属性（frontmatter）记录标题、原文链接、作者、推文 ID、发布时间、同步时间和互动计数，固定添加 `x`、`Twitter`、`bookmark` 三个标签。不调用 AI 生成摘要、翻译或标签。

## 快速开始

需要 Python 3.9 或更新版本，以及 Google Chrome 或 Chromium。以下命令适用于 macOS 和 Linux：

```sh
git clone https://github.com/aflypigpig/xmarks.git
cd xmarks
python3 -m venv .venv
.venv/bin/python -m pip install '.[login]'
test -f data/config.json || cp config.example.json data/config.json
```

在 `data/config.json` 中把 `vault_dir` 改为你的 Obsidian 仓库根目录。未指定时使用 `~/Documents/Obsidian Vault`。`output_dir` 默认为 `Clippings`，相对路径以 Obsidian 仓库为准，也支持绝对路径。`proxy` 留空时使用 `HTTP_PROXY`、`HTTPS_PROXY` 等环境变量，未设置则直连。

`attachment_dir` 默认留空：xMarks 优先读取 Custom Attachment Location 插件的 `.obsidian/plugins/obsidian-custom-attachment-location/data.json`。插件没有指定目录或设置为跟随 Obsidian 时，使用 `.obsidian/app.json` 的 `attachmentFolderPath`。无附件规则或不是 Obsidian 仓库时，附件与 Markdown 笔记保存在同一目录。

也可以设置 `attachment_dir` 或用 `--attachment-dir` 临时覆盖：`.` 放在笔记同目录，`./assets` 放在笔记目录下的 `assets` 子目录，`Attachments/{YYYY-MM}` 放在仓库下按同步月份分组的目录。也支持绝对路径，以及 `{YYYY}`、`{MM}`、`{DD}`、`{YYYY-MM}`、`{note}`、`{{date:YYYY-MM}}` 和 `{{noteFileName}}` 等占位符。

```sh
./scripts/login.sh
```

在单独打开的 Chrome 窗口登录 X。看到收藏页后，回到终端按回车。登录凭据保存在本机的 `data/storage_state.json`，请勿分享。若 Chrome 未被找到，可用 `CHROME_BIN` 指定浏览器程序的绝对路径。

## 手动同步

```sh
.venv/bin/xmarks
.venv/bin/xmarks --full-scan --since-days 30
```

若希望将输出写入日志，用脚本代替上述命令：

```sh
./scripts/run-sync.sh
```

脚本将同步结果写入 `logs/sync.log`，运行前若日志超过 2 MiB，会将旧日志移到 `logs/sync.log.1`。直接运行 `xmarks` 则在终端显示结果。`fetched` 是截至停止位置检查的收藏数，`skipped_seen` 只统计日期范围内的重复收藏，`wrote` 是本次新写入的笔记数。

| 参数 | 用途 |
| --- | --- |
| `--since-days N` | 按本机本地时间的发布日期筛选，默认最近 180 天，含起始日期。`0` 不按日期筛选。 |
| `--limit N` | 最多检查 N 条收藏，默认 `0`，不限条数。 |
| `--max-pages N` | 最多翻 N 页，默认 100 页。 |
| `--stop-after-seen N` | 连续遇到 N 条已同步收藏时提前停止，默认 5。`0` 禁用。 |
| `--stop-after-old N` | 连续遇到 N 条日期过早的收藏时停止，默认 `0`，不启用。X 按收藏时间而非发布时间排序，启用后可能漏掉近期发布的推文。 |
| `--full-scan` | 关闭上述两种提前停止条件，仍按日期筛选、去重并遵守条数与分页上限。首次补齐或排查漏同步时可用。 |
| `--fetch-articles` / `--no-fetch-articles` | 启用或关闭外部网页正文提取，默认启用，不影响 X Article。 |
| `--download-media` / `--no-download-media` | 启用或关闭图片和视频封面下载，默认启用。 |
| `--vault-dir PATH` / `--output-dir PATH` | 临时覆盖 Obsidian 仓库位置或笔记目录。 |
| `--attachment-dir PATH` | 临时覆盖附件目录。`.` 表示与笔记同目录；空字符串表示自动使用 Obsidian 规则，无规则则与笔记同目录。 |
| `--generate-moc` | 在笔记目录生成按月分组的 `X Bookmarks Index.md`，默认不生成。 |
| `--no-notify` | 关闭 macOS 失败通知。 |
| `--verbose` / `-v` | 显示诊断信息。 |
| `--cookie COOKIE` | 手动提供登录 Cookie。建议使用独立浏览器登录，以免凭据留在命令历史中。 |
| `--no-delay` | 关闭请求间等待与重试延迟，仅供测试。 |
| `--help` / `-h` | 查看完整帮助。 |

## macOS 定时同步（launchd）

完成登录并确认手动同步成功后，将 [定时模板](launchd/com.xmarks.sync.plist.example) 复制到用户的 `LaunchAgents` 目录：

```sh
mkdir -p logs "$HOME/Library/LaunchAgents"
cp launchd/com.xmarks.sync.plist.example "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
```

编辑复制后的文件，将脚本和两处日志路径中的 `/path/to/xMarks` 替换为 `pwd` 显示的项目绝对路径。模板以每天 `09:00`（Mac 本地时间）为示例。可修改 `StartCalendarInterval` 中的 `Hour` 和 `Minute`，选择每天的任意时间。保存后检查并启用：

```sh
plutil -lint "$HOME/Library/LaunchAgents/com.xmarks.sync.plist" &&
  launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
```

定时任务通常不继承终端的代理设置，需要代理时，请在 `data/config.json` 中设置 `proxy`。同步日志见 `logs/sync.log`，脚本未能启动时查看 `logs/launchd.err.log`。

卸载定时任务不会删除笔记和附件：

```sh
launchctl bootout "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
rm "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
```

## FAQ 与注意事项

- **会修改 X 收藏吗？** 不会。xMarks 只读取当前登录账号的收藏及对应内容，不发帖、不取消收藏，也不修改 X 账号。默认会尝试提取部分外链正文，可用 `--no-fetch-articles` 关闭。
- **同步退出码 `2` 是什么意思？** 登录 Cookie 缺失、过期或被拒绝，请重新运行 `./scripts/login.sh`。退出码 `1` 表示其他同步失败，请查阅日志。
- **为什么有些收藏没有写入？** 检查发布时间是否在筛选范围内，以及是否已同步或手动剪藏。怀疑提前停止造成遗漏时可用 `--full-scan`。已有笔记不会被重写，只有目标笔记目录直属的 `.md` 文件会参与去重。
- **会下载视频吗？** 不会。笔记包含视频链接，能取得封面时会保存封面，也可用 `--no-download-media` 关闭本地媒体下载。
- **为什么有些长文或线程不完整？** X 的网页接口可能变化。长线程只拼接接口返回的、由同一作者通过自回复串起的内容；未返回的楼层无法补齐。
- **哪些文件不应公开？** `data/storage_state.json`、`data/chrome-profile/`、`data/state.json`、`data/config.json` 和 `logs/` 均为本地数据。分享报错前，请去掉 Cookie、代理凭据和个人路径。

---

## License

[MIT](./LICENSE)

- Original work (`birdseed`): Copyright (c) 2026 Kiro Zeng
- Modifications and enhancements (`xMarks`): Copyright (c) 2026 aflypigpig

## Credits

Based on [birdseed](https://github.com/kirozeng/birdseed) by **Kiro Zeng** (MIT License), which was inspired by [x2o](https://github.com/kiki123124/x2o) for the GraphQL API approach.
