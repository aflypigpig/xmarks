# xMarks

将自己的 X 收藏增量同步到 Obsidian 生活仓库。默认目标为 `/Users/winston/Documents/Obsidian Vault/winston`，笔记写入 `00-raw/Clippings`，图片与视频封面写入 `100-Attachments/images/YYYY-MM`。视频只保留链接，不下载视频文件。没有 AI 摘要、翻译或 AI 标签，不需要 AI API Key。

## 安装与登录

在项目目录执行（需要 Python 3.9+ 和 Google Chrome）：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[login]'
cp -n config.example.json data/config.json
./scripts/login.sh
```

在单独的 Chrome 窗口登录 X，看到收藏页后回终端按回车。登录凭据只保存在本机的 `data/storage_state.json`，请勿分享。改用非默认位置时，可在 `data/config.json` 修改 `vault_dir`，以及相对于仓库的 `output_dir`（也支持绝对路径）。`proxy` 留空时使用 `HTTP_PROXY`、`HTTPS_PROXY` 等标准代理设置；没有设置则直连。定时任务通常不继承终端环境变量，需要代理时建议写入配置文件。

## 手动同步

```sh
./scripts/run-sync.sh
.venv/bin/xmarks --help
```

脚本将结果写入 `logs/sync.log`，运行前发现日志超过 2 MiB 时轮转到 `logs/sync.log.1`。同步命令成功时在标准输出打印一行计数；`fetched` 是截至停止位置处理的收藏数，`skipped_seen` 只统计日期范围内的重复收藏。退出码 `2` 表示登录凭据缺失或被拒绝，通常需要重新运行 `scripts/login.sh`；退出码 `1` 表示其他失败。

| 参数 | 用途 |
| --- | --- |
| `--since-days N` | 默认最近 180 天，含起始日期；`0` 不按日期筛选。使用上海时间。 |
| `--limit N` / `--max-pages N` | 默认不限条数，最多翻 100 页。 |
| `--stop-after-seen N` | 连续遇到已同步的收藏时提前停止，默认 5 条；`0` 不按此条件停止。 |
| `--stop-after-old N` | 连续遇到过期推文才停止，默认 `0`。X 按收藏时间排序，启用后可能漏掉近期推文。 |
| `--full-scan` | 关闭两种提前停止，仍按日期筛选、去重并遵守分页上限。怀疑漏同步时使用。 |
| `--no-fetch-articles` / `--no-download-media` | 关闭外链正文提取或本地图片下载。 |
| `--generate-moc` / `--no-notify` | 生成 `X Bookmarks Index.md`，或关闭失败通知。默认不生成索引。 |
| `--vault-dir PATH` / `--output-dir PATH` | 临时覆盖仓库位置或笔记目录。 |

## macOS 每日 13:45 同步

模板使用固定路径 `/Users/winston/Documents/Codes/Projects/xMarks`。安装目录不同时，先修改模板中脚本与两个日志路径。`launchd` 使用 Mac 的本地时间；若要按上海时间运行，Mac 时区也应设为上海。

```sh
mkdir -p logs "$HOME/Library/LaunchAgents"
plutil -lint launchd/com.winston.xmarks.plist
cp launchd/com.winston.xmarks.plist "$HOME/Library/LaunchAgents/"
launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.winston.xmarks.plist"
```

卸载：

```sh
launchctl bootout "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.winston.xmarks.plist"
rm "$HOME/Library/LaunchAgents/com.winston.xmarks.plist"
```

## 兼容性

基于 [birdseed](https://github.com/kirozeng/birdseed)。X 网页的 `Bookmarks`、`TweetDetail` 不是公开稳定接口；原版的 `queryId` 与 [2026-11-20 的公开记录](https://github.com/fa0311/twitter-openapi/blob/8933d0df012a2b73e5eb315e01923d8611f5d6e0/src/config/placeholder.json) 已不同，本项目采用该记录中的编号，尚未用真实账号确认。若失效，可能需要同时更新请求字段。线程只拼接 `TweetDetail` 返回且能沿自回复关系连通的同作者楼层；未返回的楼层无法补齐。旧笔记不会被重写；已有 `tweet_id` 或 X 原文链接的笔记可用于去重。
