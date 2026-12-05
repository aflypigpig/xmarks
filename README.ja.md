# xMarks

[简体中文](README.md) | [English](README.en.md) | **日本語** | [Français](README.fr.md) | [Deutsch](README.de.md) | [العربية](README.ar.md) | [हिन्दी](README.hi.md)

## 概要

xMarks は [birdseed](https://github.com/kirozeng/birdseed) をもとにしたツールです。X（Twitter）のブックマークを差分同期し、Obsidian で使えるローカルの Markdown ノートとして保存します。画像もローカルに添付ファイルとして保存します。AI の API キーは不要です。

## birdseed からの主な改善点

- **リッチテキストと画像の配置を維持。** Obsidian Web Clipper と同じような読み心地になるよう、ノートのレイアウトを整えます。X 記事の Draft.js `article.content_state` を直接読み取り、UTF-16 の位置情報で絵文字前後の書式を正しく復元します。見出し（`#`、`##`、`###` など）、**太字**、斜体、取り消し線、インラインコード、番号付きリスト、箇条書き、引用、リンクに対応します。`plain_text` では失われる `MARKDOWN` のプロンプトやコードブロック、`TWEET` の埋め込み投稿も保持します。カバーは先頭に置き、本文中の画像とキャプション（`caption`）は元の位置に残します。スレッドでは画像を該当する投稿に添え、引用投稿の画像は引用ブロック内に収めます。
- **添付ファイルの保存先を選べます。** 画像と動画のサムネイルを読む順番に保存します。Obsidian の添付設定に従うほか、Markdown ノートと同じフォルダーや任意のフォルダーにも保存できます。まず元画像（`:orig` に相当する `name=orig`）を取得し、失敗した場合は元のリンクを使用します。デフォルトのファイル名は `{noteFileName}-{YYYYMMDD-HHmm}[ 連番].{ext}` の形式で、連番は必要な場合に付きます。ノートからは `![[filename]]` で参照します。動画はリンクとサムネイルのみを残し、MP4 はダウンロードしません。大容量の動画が Git のバックアップに含まれるのを防げます。
- **投稿日で絞り込み、手動クリップとの重複も防止。** デフォルトではシステムのローカル時刻で直近180日以内に公開された投稿を対象とし、件数の上限は設けません。通常の同期では、同期済みのブックマークが続いた時点で終了できます（`--stop-after-seen`）。同期履歴とノートフォルダー内の `tweet_id`、`source`、`tweet_url` を使って重複を判定するため、Obsidian Web Clipper で保存済みの投稿は再度書き込みません。
- **一時的な通信エラーを再試行し、保存済みの進捗から再開。** `XClient` は一時的なネットワークエラーや SSL エラー、HTTP 429 や 5xx に対し、待ち時間を延ばしながら再試行します。同期対象を選んだ後は、投稿ごとに内容を補完してノート全体を書き込み、その都度 `state.json` を更新します。ある投稿の `TweetDetail` を取得できなければ元の本文を残して次へ進みますが、ログインが無効になった場合は停止します。X 記事の本文がそろっている場合は、外部リンク先の本文を取得しません。
- **macOS に対応し、毎日の自動同期も可能。** APFS の `Errno 92` を引き起こす可能性がある補助文字や未割り当ての Unicode コードポイントはファイル名から除きます。ノートの `title` プロパティや本文には手を加えません。新規 Markdown ファイルの権限は `0644` です。専用の Chrome ウィンドウでのログイン、2 MiB を基準とするログのローテーション、`launchd` のテンプレート、失敗時の通知を備えています。
- **AI に頼らず、ノートのプロパティを統一。** 冒頭の YAML（フロントマター）に、タイトル、元の URL、投稿者、投稿 ID、公開日時、同期日時、反応数を記録します。タグは `x`、`Twitter`、`bookmark` の3つです。要約・翻訳・タグの生成に AI は使いません。

## クイックスタート

Python 3.9 以降と Google Chrome または Chromium が必要です。以下のコマンドは macOS と Linux で使えます。

```sh
git clone https://github.com/aflypigpig/xmarks.git
cd xmarks
python3 -m venv .venv
.venv/bin/python -m pip install '.[login]'
test -f data/config.json || cp config.example.json data/config.json
```

`data/config.json` を開き、`vault_dir` に Obsidian の保管庫のルートを指定します。未指定の場合は `~/Documents/Obsidian Vault` が使われます。`output_dir` のデフォルトは `Clippings` です。相対パスは保管庫を基準とし、絶対パスも指定できます。`proxy` を空にすると `HTTP_PROXY` や `HTTPS_PROXY` などの環境変数が使われます。設定がなければ直接接続します。

`attachment_dir` が空の場合（デフォルト）、Custom Attachment Location プラグインの設定 `.obsidian/plugins/obsidian-custom-attachment-location/data.json` を優先します。プラグインに保存先がない場合や Obsidian の設定に従う場合は、`.obsidian/app.json` の `attachmentFolderPath` を使用します。添付設定がない場合や Obsidian の保管庫でない場合は、Markdown ノートと同じフォルダーに保存します。

保存先は `attachment_dir` で指定でき、`--attachment-dir` で今回の同期だけ変更できます。`.` はノートと同じフォルダー、`./assets` はノートのフォルダー内の `assets`、`Attachments/{YYYY-MM}` は保管庫内で同期月ごとに分けたフォルダーです。絶対パスのほか、`{YYYY}`、`{MM}`、`{DD}`、`{YYYY-MM}`、`{note}`、`{{date:YYYY-MM}}`、`{{noteFileName}}` などのプレースホルダーも使えます。

```sh
./scripts/login.sh
```

別に開く Chrome ウィンドウで X にログインします。ブックマークページが表示されたら、ターミナルに戻って Enter キーを押します。ログイン情報はローカルの `data/storage_state.json` に保存されるため、共有しないでください。Chrome が見つからない場合は、`CHROME_BIN` にブラウザーの実行ファイルの絶対パスを指定できます。

## 手動同期

```sh
.venv/bin/xmarks
.venv/bin/xmarks --full-scan --since-days 30
```

結果をログに残したい場合は、上記の代わりに次のスクリプトを実行します。

```sh
./scripts/run-sync.sh
```

スクリプトは同期結果を `logs/sync.log` に記録します。実行前にログが 2 MiB を超えている場合は、古いログを `logs/sync.log.1` に移します。`xmarks` を直接実行すると、結果はターミナルに表示されます。`fetched` は停止までに確認したブックマーク数、`skipped_seen` は日付範囲内で重複していた件数、`wrote` は今回新規に書き込んだノート数です。

| オプション | 説明 |
| --- | --- |
| `--since-days N` | システムのローカル時刻を基準に投稿日を絞り込みます。デフォルトは開始日を含む直近180日間です。`0` で日付による絞り込みを無効にします。 |
| `--limit N` | 確認するブックマークは最大 N 件です。デフォルトの `0` は件数無制限です。 |
| `--max-pages N` | 確認するページは最大 N ページです。デフォルトは100ページです。 |
| `--stop-after-seen N` | 同期済みのブックマークが N 件続いたら停止します。デフォルトは5件で、`0` にすると無効です。 |
| `--stop-after-old N` | 日付範囲より古い投稿が N 件続いたら停止します。デフォルトは `0`（無効）です。X は投稿日ではなくブックマークした日時で並べるため、有効にすると最近の投稿を見落とすことがあります。 |
| `--full-scan` | 上記2つの早期停止条件を無効にします。日付の絞り込み、重複チェック、件数とページ数の上限は適用されます。初回同期や同期漏れの確認に使えます。 |
| `--fetch-articles` / `--no-fetch-articles` | 外部ページの本文の抽出を切り替えます。デフォルトで有効です。X 記事には影響しません。 |
| `--download-media` / `--no-download-media` | 画像と動画サムネイルのダウンロードを切り替えます。デフォルトで有効です。 |
| `--vault-dir PATH` / `--output-dir PATH` | 今回の実行に限り、Obsidian の保管庫またはノートの保存先を上書きします。 |
| `--attachment-dir PATH` | 今回の添付ファイルの保存先を指定します。`.` はノートと同じフォルダー、空文字列は Obsidian の添付設定に従い、設定がなければノートと同じフォルダーです。 |
| `--generate-moc` | 月ごとにまとめた `X Bookmarks Index.md` をノートの保存先に生成します。デフォルトでは生成しません。 |
| `--no-notify` | macOS での失敗通知を無効にします。 |
| `--verbose` / `-v` | 診断情報を表示します。 |
| `--cookie COOKIE` | ログイン Cookie を手動で渡します。コマンド履歴に認証情報を残さないため、別ウィンドウでのブラウザーログインを推奨します。 |
| `--no-delay` | リクエスト間と再試行前の待機を無効にします。テスト専用です。 |
| `--help` / `-h` | 詳細なヘルプを表示します。 |

## macOS での定時同期（launchd）

ログイン後、手動同期が成功することを確認したら、[定時同期用テンプレート](launchd/com.xmarks.sync.plist.example) をユーザーの `LaunchAgents` フォルダーにコピーします。

```sh
mkdir -p logs "$HOME/Library/LaunchAgents"
cp launchd/com.xmarks.sync.plist.example "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
```

コピーしたファイルを開き、スクリプトと2つのログパスにある `/path/to/xMarks` を、`pwd` で表示されるプロジェクトの絶対パスに置き換えます。テンプレートの毎日 `09:00`（Mac の現地時刻）は一例です。`StartCalendarInterval` 内の `Hour` と `Minute` を変更すれば、毎日の実行時刻を自由に設定できます。保存したら、設定を検証して有効にします。

```sh
plutil -lint "$HOME/Library/LaunchAgents/com.xmarks.sync.plist" &&
  launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
```

定時タスクには通常、ターミナルのプロキシ設定は引き継がれません。プロキシが必要なら、`data/config.json` の `proxy` を設定してください。同期ログは `logs/sync.log` で確認できます。スクリプトが起動しない場合は `logs/launchd.err.log` を確認してください。

定時タスクを削除しても、ノートや添付ファイルは削除されません。

```sh
launchctl bootout "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
rm "$HOME/Library/LaunchAgents/com.xmarks.sync.plist"
```

## よくある質問と注意事項

- **X のブックマークは変更されますか？** いいえ。xMarks はログイン中のアカウントのブックマークと投稿内容を読み取るだけです。投稿したり、ブックマークを解除したり、X のアカウントを変更したりすることはありません。デフォルトでは一部の外部リンク先から本文の取得を試みます。不要なら `--no-fetch-articles` で無効にできます。
- **同期の終了コード `2` は何を意味しますか？** ログイン Cookie がない、期限切れ、または拒否されたことを示します。`./scripts/login.sh` を再実行してください。終了コード `1` はその他の同期失敗を表します。ログを確認してください。
- **一部のブックマークが保存されないのはなぜですか？** 投稿日が対象期間内か、同期済みまたは手動クリップ済みでないかを確認してください。早期停止による漏れが疑われる場合は `--full-scan` を使ってください。既存のノートは書き換えません。重複チェックの対象は、保存先フォルダー直下の `.md` ファイルだけです。
- **動画はダウンロードされますか？** いいえ。動画リンクをノートに残し、取得できた場合はサムネイルも保存します。`--no-download-media` でメディアのローカル保存を無効にできます。
- **記事やスレッドが途中までしか保存されないのはなぜですか？** X の Web API は変わることがあります。スレッドの復元に使うのは、API が返した投稿のうち、同じ投稿者が自分の投稿への返信でつないだものだけです。API が返さなかった投稿は補完できません。
- **公開してはいけないファイルはどれですか？** `data/storage_state.json`、`data/chrome-profile/`、`data/state.json`、`data/config.json`、`logs/` はローカルデータです。エラー報告を共有する前に、Cookie、プロキシの認証情報、個人のファイルパスを削除してください。

---

## ライセンス

[MIT](./LICENSE)

- 原著作物（`birdseed`）: Copyright (c) 2026 Kiro Zeng
- 変更・機能拡張（`xMarks`）: Copyright (c) 2026 aflypigpig

## クレジット

本プロジェクトは **Kiro Zeng** による [birdseed](https://github.com/kirozeng/birdseed)（MIT ライセンス）をもとにしています。birdseed は GraphQL API の利用方法について [x2o](https://github.com/kiki123124/x2o) を参考にしています。
