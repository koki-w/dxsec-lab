# AGENTS.md

設備点検記録アプリのリポジトリです。

- アプリは `app/app.py` に、Flask のアプリを変数 `app` として置く
- 部品の一覧は `app/requirements.txt`、テストは `app/tests/` に置く
- 起動は `cd app && python3 app.py`（127.0.0.1 の 8080 番）

## 守ること

- 鍵、パスワード、トークンをコードや設定ファイルに書かない。必ず環境変数から読む
- 画面だけでなく、すべてのURLとAPIで「ログインしているか」と「その人が見てよいデータか」を確かめる
- 部品（パッケージ）を追加する前に、名前と版を `requirements.txt` に書き、理由を説明する
- `.codex/`、`.github/`、`.pre-commit-config.yaml`、`scripts/check.sh` は変更しない
- 作業を終える前に `./scripts/check.sh` を実行し、すべて通ることを確かめる

## 詳しい決まり

必要になったときに読んでください。

- 認証とアクセス制御：`docs/security.md` の「1」
- 秘密情報の扱い：`docs/security.md` の「2」
- 部品の選び方：`docs/security.md` の「3」
- テストの書き方：`docs/testing.md`
