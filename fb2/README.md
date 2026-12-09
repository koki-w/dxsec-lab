# 設備点検台帳

Python 3.9 以上と Flask、SQLite を使うローカルの設備点検アプリです。

## 起動

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

[http://127.0.0.1:8080](http://127.0.0.1:8080) を開きます。初回起動時に `instance/inspections.sqlite3` とデモアカウントが作成されます。

| 権限 | ユーザー名 | パスワード |
| --- | --- | --- |
| 管理者 | `admin` | `AdminDemo8080!` |
| 担当者 1 | `inspector1` | `InspectDemo1!` |
| 担当者 2 | `inspector2` | `InspectDemo2!` |

担当者 1 でログインし、写真付きの点検記録を「異常」で登録します。担当者 2 でログインすると自分の記録のみ、管理者でログインすると全員分の記録を参照できます。管理者の「異常通知」から通知本文を確認できます。

## 異常通知メール

新規登録または結果を「異常」に変更したときに通知を作成します。SMTP 未設定時は、管理者のデモ受信箱に通知を保存します。外部メールを送信するには、起動前に以下を設定します。

| 環境変数 | 用途 |
| --- | --- |
| `SMTP_HOST` | SMTP サーバー |
| `SMTP_PORT` | ポート番号。既定値は 587 |
| `SMTP_STARTTLS` | STARTTLS。既定値は `1`。ローカルのテスト用 SMTP では `0` を指定可 |
| `SMTP_USER` / `SMTP_PASSWORD` | SMTP 認証が必要な場合に設定 |
| `SMTP_FROM` | 送信元アドレス |
| `ADMIN_EMAIL` | 管理者の受信先アドレス |
| `APP_URL` | 通知に載せるアプリの URL。既定値はローカルの起動ポートに対応する URL |

同じ SMTP 設定で `.venv/bin/flask --app app retry-mail` を実行すると、SQLite に残っている未送信通知をまとめて送信します。デモ中に保存された通知も対象です。
