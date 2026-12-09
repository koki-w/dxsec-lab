# DXとセキュリティ　演習用リポジトリ

講義「DXとセキュリティ」（4コマ×2日）の演習で使うリポジトリです。
CI/CD と AI エージェント（Codex）を使った開発を一通り体験いただき、そのうえでセキュリティの仕組みを加えていきます。
データはすべてダミーです。

## 進め方

講義の前に準備していただくことはありません。必要なものは、講義の中で一緒に作ります。

1. **第1コマ**：GitHub のアカウントを作り、このリポジトリのページで「Use this template」→「Create a new repository」を押して、自分のアカウントに `dxsec-lab` という名前の Public リポジトリを作ります。作ったユーザー名を講師に伝えてください
2. **第3コマ**：受講者カードで AWS にログインし、Cloud9 を開いて、`コマンド集.md` の最初のコマンドを貼り付けます

演習で使うコマンドは、すべて [コマンド集](コマンド集.md) にあります。手で打たずに、コピーのボタンで貼り付けてください。

## 演習の一覧

| コマ | 演習 | フォルダ |
|---|---|---|
| 1日目 第1コマ | 簡単なCIの体験 | `inspection/`、`tests/`、`.github/workflows/ci.yml` |
| 1日目 第3コマ | 脆弱な業務アプリの操作体験 | `exercises/03-vulnapp` |
| 1日目 第4コマ | 演習1　ハーネスなしでアプリを作る | `exercises/04-vibe` |
| 2日目 第5コマ | 演習2　ハーネス付きで作り直す | `exercises/05-harness` |
| 2日目 第6コマ | 演習3　SBOM と対応期限の割り振り | `exercises/06-sbom` |
| 2日目 第7コマ | 演習4　CD の組み立てと、ワークフローの検査 | `exercises/07-cd` |
| 2日目 第8コマ | 調達仕様書の要求事項 | `exercises/08-spec` |

## 使うもの

| 役割 | 使うもの |
|---|---|
| 開発環境 | AWS Cloud9（受講者ごとに1つ） |
| AI エージェント | Codex CLI（配布済みのアカウント） |
| コードの置き場所と CI/CD | GitHub（無料プラン、Public リポジトリ）と GitHub Actions |
| 配置先 | Amazon ECR、Amazon ECS（Express Mode） |
| 検査 | Betterleaks、Semgrep、CodeQL、Grype、Syft、zizmor、actionlint、pre-commit、Amazon Inspector |

講師用の構築の手順は `infra/README.md` にあります。
