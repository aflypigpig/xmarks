# DEVLOG.md — xMarks 开发日志（精确时间倒排）

> **铁律**：按精确时间倒排（`YYYY-MM-DD HH:mm`，最新记录写在最上方），只追加不覆盖。
> `HANDOFF.md` 仅保留精简当前态快照；过程流水、验证证据与踩坑沉淀统一记录于本文件。
> Obsidian 产品线镜像：`03-Projects/company/02-产品线/xMarks/DEVLOG.md`。

---

## 2026-12-27 15:45 · 补建项目三件套，完成主分支接手对齐

- **当前状态**：`main` 稳定于 `e167784`（2026-12-06 03:07），本地与 `origin/main` 一致，工作区干净；84 个测试通过；GitHub Actions 最近 3 次 push 全部 success。本机 `data/state.json` 已记录 657 条收藏，最近一次同步 2026-12-26 13:47 成功（exit 0），Obsidian 输出目录 `winston/01-Raw/bookmarks` 现有 651 篇笔记。
- **本次产出与关键改动**：
  - 代码仓根目录补建 `DEVLOG.md` / `HANDOFF.md` / `DECISIONS.md` 三件套；
  - Obsidian 产品线 `03-Projects/company/02-产品线/xMarks/` 补建 `00-项目概览.md` 与三件套镜像；
  - 主分支对齐审查：确认无 AI 调用、无 birdseed 旧参数残留，去重、原子写入、附件规则等 README 描述均有代码实现。
- **踩过的坑**：
  - **现象**：换一台 Mac 仅 `git clone` 后无法直接跑。
  - **根因**：Cookie（`data/storage_state.json`）、`data/config.json`、`data/state.json`、Chrome profile、日志与 Obsidian Vault 均被 `.gitignore` 排除或位于仓库外，未随 GitHub 上传。
  - **解法**：在 `HANDOFF.md` 写清「不在 GitHub 上的清单」及新机重建步骤，不再依赖本机隐式状态。
- **下一步**：另一台 Mac 按 `HANDOFF.md` 完成拉取与登录验证；拍板并处理待决策项（Python 最低版本口径、定时同步触发来源、是否默认生成 MOC）。

## 2026-12-06 03:07 · e167784 附件位置遵循 Obsidian 规则，日期按本地时间

- **当前状态**：`main` 最新提交，CI 通过。
- **本次产出与关键改动**：提交 `e167784`。`attachment_dir` 默认留空时依次读取 Custom Attachment Location 插件配置 → `.obsidian/app.json` 的 `attachmentFolderPath` → 与笔记同目录，`--attachment-dir` 可临时覆盖；`since_days` 改为按本机本地时间计算日期边界；7 种语言 README 同步更新；`test_sync.py` 大幅扩充。
- **踩过的坑**：
  - **现象**：按 UTC 或固定时区换算「最近 180 天」时，日期边界会少/多一天。
  - **根因**：筛选边界没有使用运行机器的本地日期。
  - **解法**：统一用 `datetime.now().astimezone()` 的本地日期减 `since_days`。
  - **现象**：写死附件子目录会与用户现有 Obsidian 附件插件规则冲突。
  - **根因**：xMarks 曾经自行决定附件位置。
  - **解法**：默认读取 Obsidian 现有规则，无规则时才回退到笔记同目录。
- **下一步**：完成多语言 README 与 CI 口径收尾。

## 2026-12-06 00:22 · 98841ab 新增多语言 README，定时模板通用化

- **当前状态**：`main` 提交，CI 通过。
- **本次产出与关键改动**：提交 `98841ab`。新增 `README.en/de/fr/ja/ar/hi.md` 六种语言版本；`launchd/com.xmarks.sync.plist.example` 改为通用的每日 `09:00` 示例，不再绑定个人时间。
- **踩过的坑**：无。
- **下一步**：补充附件规则与本地时间筛选（见下一条）。

## 2026-12-06 00:02 · 3d2e67e CI 测试矩阵调整为 Python 3.11 / 3.12 / 3.13

- **当前状态**：CI 恢复绿色。
- **本次产出与关键改动**：提交 `3d2e67e`，把 `.github/workflows/test.yml` 的测试矩阵更新为 `ubuntu-latest` 上的 Python 3.11、3.12、3.13。
- **踩过的坑**：
  - **现象**：前一提交 `0a96770` 推送后 GitHub Actions 失败。
  - **根因**：旧测试矩阵包含无法通过新代码/依赖的 Python 版本。
  - **解法**：更新矩阵后 CI 通过；但 README（写 3.9+）与 `pyproject.toml`（classifier 到 3.12）尚未同步，列为待决策。
- **下一步**：更新多语言 README 与 launchd 模板。

## 2026-12-05 23:59 · 0a96770 由 birdseed 改造为 xMarks

- **当前状态**：xMarks 主线代码基线确立。
- **本次产出与关键改动**：提交 `0a96770`。
  - 新增 `xmarks_api.py`（只读 GraphQL：Bookmarks / TweetDetail）、`xmarks_markdown.py`（读取 X Article 的 Draft.js `article.content_state`，按 UTF-16 下标还原标题/加粗/斜体/列表/引用/代码块/`TWEET` 嵌入）、`xmarks_notes.py`（文件名、frontmatter、附件下载与 `![[filename]]` 引用）；
  - 改造 `sync.py` 为增量同步：180 天时间窗、frontmatter 去重（兼容 Obsidian Web Clipper）、临时网络错误重试、逐条落盘 checkpoint、APFS 文件名清洗、launchd 定时模板；
  - 移除 AI API Key 依赖；保留 MIT 协议与上游 `kirozeng/birdseed` 署名；新增 `config.example.json`、`scripts/login.sh`、`scripts/run-sync.sh`。
- **踩过的坑**：首次推送后 CI 失败（见 `3d2e67e` 条目）。
- **下一步**：修复 CI 并完善文档（见上两条）。

## 2026-03-28 18:09 – 2026-06-08 11:01 · 上游 birdseed 阶段（历史基线）

- **当前状态**：已被 `0a96770` 的 xMarks 改造整体取代，仅作来源追溯。
- **本次产出与关键改动**：birdseed v1.0（`ef55909`）实现 X 收藏 → Obsidian 的基础同步；期间加入 AI 模型配置、分页保护、TweetDetail 重试（`f9cf969`）、安全加固（`b994c65`、`a4b9745`）等，直至 `658a4c7`。
- **踩过的坑**：无（非 xMarks 主线）。
- **下一步**：由 xMarks 改造接管。
