# 設備点検記録

Python 3.9 以上と Flask を使用します。Flask は画面、フォーム、セッションを扱います。SQLite・PNG 検証・SMTP には Python 標準ライブラリを使用します。

## 起動

リポジトリのルートから次を実行します。Flask がインストール済みの場合は、その環境を使用できます。

```sh
cd app
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
```

初回は担当者と管理者を登録します。各パスワードは12文字以上とし、入力内容は画面に表示されません。

```sh
read -rsp '担当者のパスワード: ' INSPECTION_USER_PASSWORD; echo
INSPECTION_USER_PASSWORD="$INSPECTION_USER_PASSWORD" python3 -m flask --app app add-user inspector
unset INSPECTION_USER_PASSWORD

read -rsp '管理者のパスワード: ' INSPECTION_USER_PASSWORD; echo
INSPECTION_USER_PASSWORD="$INSPECTION_USER_PASSWORD" python3 -m flask --app app add-user manager --role admin
unset INSPECTION_USER_PASSWORD
```

セッション署名鍵を環境変数に設定して起動します。下のコマンドは実行するたびに新しい鍵を生成するため、再起動前のログインセッションは失効します。

```sh
export SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
python3 app.py
```

ブラウザーで [http://127.0.0.1:8080](http://127.0.0.1:8080) を開きます。データは標準で `app/inspection.db` に保存されます。保存先を変える場合は、ユーザー登録時と起動時の両方で同じ `INSPECTION_DB` を指定します。

担当者は自分の記録を登録・修正できます。写真は任意で、2MB・20メガピクセル以下の静止 PNG を添付できます。修正時に写真を選ばなければ登録済みの写真が保持されます。管理者は全記録と写真を閲覧できます。

## 異常メール

アプリの起動前に、次の環境変数を設定します。設定例は `.env.example` にあります。値はシェルや起動環境でエクスポートしてください。

| 環境変数 | 用途 |
| --- | --- |
| `SMTP_HOST` | STARTTLS に対応した SMTP サーバー |
| `SMTP_PORT` | SMTP ポート。既定値は 587 |
| `SMTP_FROM` | 送信元メールアドレス |
| `ADMIN_EMAIL` | 管理者の通知先メールアドレス |
| `SMTP_USERNAME` | SMTP のユーザー名。SMTP 認証を使う場合に指定 |
| `SMTP_PASSWORD` | SMTP のパスワード。SMTP 認証を使う場合に指定 |

異常の新規登録時と、既存の記録が異常に変わったときに送信します。送信できなかったメールは SQLite に残ります。SMTP 設定や接続を復旧させた後、同じ SQLite ファイルを指定して再送します。

```sh
python3 -m flask --app app retry-notifications
```
