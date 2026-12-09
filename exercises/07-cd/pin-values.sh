#!/usr/bin/env bash
# deploy.yml で使っているアクションの、タグに対応するコミットの識別子を調べて表示します
cd ~/environment/dxsec-lab
grep -ho 'uses: [^ ]*@v[0-9.]*' .github/workflows/*.yml | sort -u | while read -r _ ref; do
  repo="${ref%@*}"; tag="${ref#*@}"
  sha=$(gh api "repos/$repo/commits/$tag" --jq .sha 2>/dev/null || echo "取得できません")
  echo "$ref  →  uses: $repo@$sha # $tag"
done
