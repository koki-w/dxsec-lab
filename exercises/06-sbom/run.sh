#!/usr/bin/env bash
# 演習3：アプリの写しを作って部品を古い版にし、SBOM の作成、照合、KEV と EPSS の付与まで行います
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
L=~/environment/dxsec-lab
W=~/environment/sbom-work
rm -rf "$W" && cp -r "$L/app" "$W"
cp "$L/exercises/06-sbom/sample/requirements-old.txt" "$W/requirements.txt"
cp "$L/exercises/06-sbom/判定シート.csv" "$L/exercises/06-sbom/vex-template.json" "$W/"
cd "$W"
echo "== 1 SBOM を作ります（Syft）"
syft dir:. -o cyclonedx-json=sbom.cdx.json -o table
echo "== 2 脆弱性の情報と照らし合わせます（Grype。EPSS と KEV の列も出ます）"
grype sbom:sbom.cdx.json -o json --file grype.json
grype sbom:sbom.cdx.json -o table
echo "== 3 判定の材料を表にまとめます"
python3 "$L/exercises/06-sbom/enrich.py" grype.json > 判定の材料.csv
echo
echo "できました。左のファイルの一覧で sbom-work を開き、判定の材料.csv と 判定シート.csv を見てください"
