# HANDOFF.md — xMarks 跨电脑开发交接指南

> **最后更新**：2026-12-27 15:45
> **当前阶段**：v0.1.0，功能完成，稳定维护态。`main` 与 `origin/main` 一致（`e167784`，2026-12-06），工作区干净，84 个测试通过。

---

## 1. 一句话定位

xMarks（基于 [birdseed](https://github.com/kirozeng/birdseed) 改造）把个人 X（Twitter）收藏增量同步为 Obsidian 本地 Markdown 笔记，图片保存到本地。只读收藏、不改账号、不调用 AI、不需要 API Key。

## 2. 仓库与代码地图

| 项 | 值 |
|---|---|
| 代码仓库 | `https://github.com/aflypigpig/xmarks`（Public，MIT） |
| 本机工程 | `/Users/winston/Documents/Codes/Projects/xMarks` |
| 开发基线 | `main` @ `e167784`；`aflypigpig/xmarks-*`、`public-main` 为改造过程分支，已全部合入 main，可忽略 |
| 上游 | `upstream` remote → `kirozeng/birdseed` |
| CI | `.github/workflows/test.yml`：push / PR 到 main，`ubuntu-latest` + Python 3.11 / 3.12 / 3.13 |

| 文件 | 职责 |
|---|---|
| `sync.py` | CLI 与编排：读配置 → 选条 → 富化 → 逐条写盘 → 原子更新 `state.json` |
| `xmarks_api.py` | 只读 GraphQL 客户端（Bookmarks / TweetDetail）、代理、429/5xx 退避重试 |
| `xmarks_markdown.py` | X Article Draft.js `content_state` → Markdown，UTF-16 下标还原富文本 |
| `xmarks_notes.py` | 文件名、frontmatter、附件目录解析、图片下载、MOC |
| `login.py` | 独立 Chrome 登录，Cookie 写入 `data/storage_state.json` |
| `test_sync.py` | 50 个测试函数 / 84 个用例 |

## 3. 另一台 Mac 接手步骤

```sh
git clone https://github.com/aflypigpig/xmarks.git
cd xmarks
python3 -m venv .venv
.venv/bin/python -m pip install '.[login]'
cp config.example.json data/config.json    # 改 vault_dir / output_dir 为新机路径
./scripts/login.sh                         # 独立 Chrome 登录 X，回终端按回车
.venv/bin/xmarks                           # 首次手动验证
```

### 不在 GitHub 上、需要在新机重建或同步的内容

| 内容 | 说明 | 新机处理 |
|---|---|---|
| `data/config.json` | `vault_dir`、`output_dir`、`attachment_dir`、`since_days`、`proxy` | 从 `config.example.json` 复制并修改 |
| `data/storage_state.json`、`data/chrome-profile/` | X 登录 Cookie（敏感） | 重新运行 `./scripts/login.sh`，**不要**提交 |
| `data/state.json` | 已同步记录 | 通常无需迁移：`scan_note_ids()` 会从笔记 frontmatter 的 `tweet_id` 重建去重 |
| Obsidian Vault（笔记 + 附件） | 不在本仓库 | 用 Obsidian Sync / iCloud / 其他方式同步到新机；不同步则新机按 180 天窗口重新生成 |
| launchd 定时任务 | 仓库只有模板 `launchd/com.xmarks.sync.plist.example` | 新机按 README 安装并替换 plist 中 3 处路径 |

## 4. 本机当前运行状态（2026-12-27）

- `data/config.json`：`vault_dir=/Users/winston/Documents/Obsidian Vault/winston`，`output_dir=01-Raw/bookmarks`，`since_days=180`，`proxy` 为空（`attachment_dir` 未设置，走 Obsidian 规则自动解析）。
- `data/state.json`：`seen=657`，`lastRun=2026-12-26T13:47:22+08:00`。
- Vault 输出目录 `01-Raw/bookmarks`：651 篇笔记。
- 同步日志 `logs/sync.log`：2026-12-23 ~ 12-26 每日 13:47 左右运行，均 `exit=0`，每日新增 1–7 篇。
- **定时来源待确认**：`~/Library/LaunchAgents/com.winston.xmarks.plist` 现为 `.disabled`（原指向 `~/Library/Application Support/xMarks/xMarksSync.app`，13:45 触发），`launchctl list` 中也没有 xMarks 任务，但日志显示 12-26 前仍在运行。

## 5. 当前卡点 / 已知偏差

1. **Python 版本口径不一致**：README 写「3.9 或更新」，CI 只验证 3.11–3.13，`pyproject.toml` classifier 只到 3.12；3.9/3.10 属未验证区间。
2. **日志噪音**：每次同步出现 urllib3 `SOCKS support ... requires PySocks` 的 DependencyWarning（环境代理变量被继承），不影响结果但污染 `logs/sync.log`。
3. **无索引**：`--generate-moc` 默认关闭，651 篇笔记暂无 `X Bookmarks Index.md`。
4. **定时同步状态不明**：见上一节。

## 6. 接下来立刻要做的 3 件事

1. 在新 Mac 按第 3 节完成 clone → venv → config → 登录 → 手动同步验证一次，并确认 Obsidian Vault 已同步到位。
2. 拍板并统一 Python 最低版本口径：改 README 为 3.11+，或补 3.9/3.10 到 CI。
3. 确认本机自动同步的触发来源（xMarksSync.app 或 xMarksSync.app 之外的调度），决定恢复/替换 launchd；顺手决定是否默认 `--generate-moc`。

## 7. 常用命令

```sh
.venv/bin/xmarks                              # 日常增量同步
.venv/bin/xmarks --full-scan --since-days 30  # 关闭提前停止，排查漏同步
./scripts/run-sync.sh                         # 写 logs/sync.log（2 MiB 轮转）
.venv/bin/python -m pytest -q                 # 测试
./scripts/login.sh                            # 重新登录
```

## 8. 相关文档

- `DECISIONS.md`：已拍板决策（日期倒序）
- `DEVLOG.md`：精确时间倒排开发日志
- Obsidian 产品线：`03-Projects/company/02-产品线/xMarks/`（`00-项目概览.md` + 三件套镜像）
