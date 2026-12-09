#!/usr/bin/env bash
# ECS Express Mode のサービスを、指定したイメージに更新し、/ping が応答するまで待ちます
# 使う環境変数：IMAGE、SERVICE_ARN、SECRET_ARN
set -euo pipefail

digest="${IMAGE##*@}"
container=$(printf '{"image":"%s","containerPort":8080,"environment":[{"name":"APP_VERSION","value":"%s"}],"secrets":[{"name":"SECRET_KEY","valueFrom":"%s"}]}' \
  "$IMAGE" "$digest" "$SECRET_ARN")

aws ecs update-express-gateway-service \
  --service-arn "$SERVICE_ARN" \
  --health-check-path /ping \
  --primary-container "$container" \
  --no-cli-pager > /dev/null

endpoint=$(aws ecs describe-express-gateway-service --service-arn "$SERVICE_ARN" \
  --query 'service.activeConfigurations[0].ingressPaths[0].endpoint' --output text)
case "$endpoint" in http*) url="$endpoint" ;; *) url="https://$endpoint" ;; esac
echo "配置先：$url"

for i in $(seq 1 60); do
  body=$(curl -fsS --max-time 5 "$url/ping" || true)
  if echo "$body" | grep -q "${digest:7:12}"; then
    echo "新しいイメージで応答しました：$body"; exit 0
  fi
  echo "待っています（$i/60）：${body:-応答なし}"
  sleep 10
done
echo "10分待っても新しいイメージで応答しませんでした"; exit 1
