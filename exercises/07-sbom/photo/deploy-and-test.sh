#!/usr/bin/env bash
# 演習4：デプロイ（第6コマのスクリプト。deploy-only.sh に名前を変えて残しています）のあとに、写真のテストをします
# デプロイ先の /photo-check を開き、写真を明るくする処理が動かなければ、ここで失敗にします
set -euo pipefail
log=$(mktemp); out=$(mktemp)
"$(dirname "$0")/deploy-only.sh" | tee "$log"
url=$(grep -oE 'https?://[^[:space:]]+' "$log" | head -n 1 || true)
[ -n "$url" ] || { echo "デプロイ先のURLが分からないため、写真のテストができません"; exit 1; }

echo "== 写真のテスト：$url/photo-check"
code=000
for _ in 1 2 3; do
  code=$(curl -sS --max-time 20 -o "$out" -w '%{http_code}' "$url/photo-check" || true)
  [ "$code" = "200" ] && { echo "写真のテストに通りました"; exit 0; }
  sleep 3
done
echo "写真のテストに失敗しました。次の行を Codex に渡してください"
cat "$out"; echo
echo "::error::写真のテストに失敗しました（$code）。この上の photo と書かれた行を、Codex に渡してください"
exit 1
