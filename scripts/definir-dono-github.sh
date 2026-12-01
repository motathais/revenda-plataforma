#!/usr/bin/env bash
# Troca o marcador OWNER pelo seu usuário (ou organização) do GitHub nos três
# repositórios: CODEOWNERS, links dos READMEs e nome das imagens no GHCR.
#
# Uso: bash scripts/definir-dono-github.sh <usuario-do-github>
# Rode a partir de revenda-plataforma, com os outros dois repositórios ao lado.
set -euo pipefail
cd "$(dirname "$0")/.."

dono="${1:-}"
if [[ -z "$dono" || ! "$dono" =~ ^[A-Za-z0-9-]+$ ]]; then
  echo "Uso: bash scripts/definir-dono-github.sh <usuario-do-github>"
  exit 1
fi
minusculo="$(echo "$dono" | tr '[:upper:]' '[:lower:]')"

for repo in . "${DIR_IDENTIDADE:-../revenda-identidade}" "${DIR_VENDAS:-../revenda-vendas}"; do
  grep -rlE '@OWNER|github\.com/OWNER/|ghcr\.io/OWNER/' "$repo" \
    --include=CODEOWNERS --include='*.md' --include='*.yaml' 2>/dev/null |
    while read -r arquivo; do
      sed -i -e "s#@OWNER#@$dono#g" \
             -e "s#github\.com/OWNER/#github.com/$dono/#g" \
             -e "s#ghcr\.io/OWNER/#ghcr.io/$minusculo/#g" "$arquivo"
      echo "atualizado: $arquivo"
    done
done
