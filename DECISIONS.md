# DECISIONS.md — xMarks 已拍板决策

> 按日期倒序记录已拍板的产品、架构与数据决策；代码实现如与以下决策冲突，须先与项目负责人确认。
> 本文件于 2026-12-27 依据 README、提交记录与已落地代码补建，每条附「依据」出处。新决策请以 `D-xxx｜标题` 追加在顶部。

## 2026-12-06

### D-010｜附件位置默认跟随 Obsidian 附件规则

- **决策内容**：`attachment_dir` 默认留空：优先读取 Custom Attachment Location 插件配置，其次 `.obsidian/app.json` 的 `attachmentFolderPath`，两者都没有时与笔记同目录；`--attachment-dir` 可临时覆盖（`.` 同目录、`./assets` 子目录、`{YYYY-MM}` 等占位符、绝对路径）。
- **拍板理由**：避免 xMarks 写死附件子目录，与用户既有的 Obsidian 附件规则冲突。
- **生效边界**：只约束附件目录解析；不改变笔记文件名与 `![[filename]]` 引用方式，也不改变图片命名 `{noteFileName}-{YYYYMMDD-HHmm}[ 序号].{ext}`。
- **依据**：提交 `e167784`、README「附件位置可选」。

### D-009｜按本机本地时间筛选，默认最近 180 天

- **决策内容**：`since_days` 默认 180，按本机本地时间计算发布日期边界（含起始日期），`0` 表示不按日期筛选；不设条数上限。
- **拍板理由**：按 UTC 或固定时区换算会让日期边界少/多一天。
- **生效边界**：约束日期窗口；去重规则与条数/分页上限另行处理。
- **依据**：提交 `e167784`、README「按发布时间筛选」。

### D-008｜笔记 frontmatter 固定字段，不依赖 AI

- **决策内容**：笔记开头固定写入 YAML 属性：`title`、`source`、`author`、`author_name`、`tweet_id`、`published`、`created`、`synced_at`、`likes`、`retweets`、`replies`（有外链正文时追加 `article_url`），并固定添加 `x`、`Twitter`、`bookmark` 三个标签。不调用 AI 生成摘要、翻译或标签，不需要任何 AI API Key。
- **拍板理由**：属性固定可预测，便于 Dataview/搜索稳定检索；去掉 AI 依赖降低使用门槛与笔记漂移。
- **生效边界**：约束笔记属性与正文能力；不禁止使用无 AI 的 `trafilatura` 提取外链正文（可用 `--no-fetch-articles` 关闭）。
- **依据**：提交 `0a96770`、`xmarks_notes.py::build_note`、README「不依赖 AI」。

### D-007｜以 birdseed 为底座改造为 xMarks，保留 MIT 与上游署名

- **决策内容**：项目基于 `kirozeng/birdseed` 改造，仓库与包名改为 xMarks；LICENSE 保留 birdseed 原始版权，README 的 Credits 标注 birdseed 与 x2o。
- **拍板理由**：延续已有 GraphQL 同步基础，同时把产品形态从通用工具收窄为面向个人 Obsidian 的富文本剪藏工具。
- **生效边界**：约束署名与许可证；不要求兼容 birdseed 的旧参数。
- **依据**：提交 `0a96770`、`pyproject.toml`、README「License / Credits」。

### D-006｜只读 X 收藏，不修改账号

- **决策内容**：xMarks 只读取当前登录账号的收藏及对应内容，不发帖、不取消收藏、不修改 X 账号；默认会尝试提取外链正文，可用 `--no-fetch-articles` 关闭。
- **拍板理由**：工具定位是归档自己的收藏，任何写操作都会带来账号风险。
- **生效边界**：约束所有 X 侧请求为只读。
- **依据**：README「会修改 X 收藏吗？」、`xmarks_api.py`。

### D-005｜富文本按原文图文顺序还原

- **决策内容**：直接读取 X Article 的 Draft.js `article.content_state`，按 UTF-16 下标还原标题（`#`~`###`）、加粗、斜体、删除线、行内代码、有序/无序列表、引用、超链接、`MARKDOWN` 代码块与 `TWEET` 嵌入推文；封面置顶，正文图片与图注留在原位，线程配图跟随各条推文，引用推文配图留在引用块内。
- **拍板理由**：按 Obsidian Web Clipper 的阅读体验整理版面，保留 `plain_text` 会丢失的格式与顺序。
- **生效边界**：约束 Markdown 渲染与媒体排布；不保证补齐 X 接口未返回的线程楼层。
- **依据**：提交 `0a96770`、`xmarks_markdown.py`、README「保留富文本和原文图文顺序」。

### D-004｜不下载视频文件，只保留封面与链接

- **决策内容**：图片与视频封面按阅读顺序下载到本地；视频只保存封面和链接，不下载 MP4 等大文件。可用 `--no-download-media` 关闭本地媒体下载。
- **拍板理由**：避免大视频文件进入 Git 备份与 Vault。
- **生效边界**：约束媒体下载范围；不约束图片（优先请求 `name=orig` 原图，失败回退原链接）。
- **依据**：README「会下载视频吗？」、`xmarks_notes.py::_image_candidates`。

### D-003｜去重双通道并兼容手动剪藏，已有笔记不重写

- **决策内容**：去重集合 = `state.json` 的 `seen` ∪ 笔记输出目录直属 `*.md` 的 frontmatter `tweet_id`；已用 Obsidian Web Clipper 手动剪藏的同一条推文不会重复写入；已有笔记不会被重写。
- **拍板理由**：避免重复笔记，并尽量不依赖 `state.json`（换机/丢失时可从笔记重建）。
- **生效边界**：只扫描输出目录直属 `.md`，不递归子目录；已存在的同名/同 `tweet_id` 笔记不更新内容。
- **依据**：README「按发布时间筛选」、`xmarks_notes.py::scan_note_ids`、`sync.py::select_bookmarks`。

### D-002｜逐条写入、即时落盘、失败可恢复

- **决策内容**：选出待同步收藏后逐条补齐详情并完整写入笔记，每条成功后立即原子更新 `state.json`；笔记先写临时文件再 `os.link` 落盘（权限 `0644`），写入失败时回滚已下载附件；临时网络/SSL 错误与 HTTP 429、5xx 退避重试；单条 `TweetDetail` 取不到时保留原推正文继续；登录失效时停止并返回退出码 2（其他失败返回 1）。
- **拍板理由**：长同步中途中断不丢已写进度，也不留下半成品笔记或孤儿附件。
- **生效边界**：约束写入与重试行为；不改变 `state.json` 只记录成功条目的语义。
- **依据**：提交 `0a96770`、`1fa89b5`、`sync.py::run_sync`、`xmarks_notes.py::write_notes`。

### D-001｜公开 GitHub 仓库、轻量依赖、独立 Chrome 登录

- **决策内容**：代码托管在公开仓库 `aflypigpig/xmarks`（MIT）；运行依赖仅 `PyYAML` + `trafilatura`，`playwright` 仅作为登录/测试的可选依赖；登录用 `login.py` 打开独立 Chrome，Cookie 只存本机 `data/storage_state.json`，不提交仓库。
- **拍板理由**：保持可复现、低依赖与公开可用；凭据绝不进入版本库。
- **生效边界**：约束依赖边界与凭据存储；不限制 macOS launchd 定时与 2 MiB 日志轮转。
- **依据**：`pyproject.toml`、`.gitignore`、README「快速开始 / 哪些文件不应公开」。
