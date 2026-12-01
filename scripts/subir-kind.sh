#!/usr/bin/env bash
# Sobe a plataforma completa em um cluster Kubernetes local (kind), usando os
# manifests de cada repositório. Também é usado pelo CI dos três repositórios.
#
# Pré-requisitos: docker, kind e kubectl, e os repositórios dos serviços clonados
# ao lado deste (ou os caminhos em DIR_IDENTIDADE e DIR_VENDAS).
# Resultado: API disponível em http://localhost:8080
set -euo pipefail
cd "$(dirname "$0")/.."

CLUSTER="${NOME_CLUSTER_KIND:-revenda}"
TAG=local
DIR_ID="${DIR_IDENTIDADE:-../revenda-identidade}"
DIR_VE="${DIR_VENDAS:-../revenda-vendas}"

for dir in "$DIR_ID" "$DIR_VE"; do
  if [[ ! -f "$dir/Dockerfile" ]]; then
    echo "Repositório não encontrado em '$dir'."
    echo "Clone revenda-identidade e revenda-vendas ao lado de revenda-plataforma."
    exit 1
  fi
done

if ! kind get clusters 2>/dev/null | grep -qx "$CLUSTER"; then
  echo "==> Criando cluster kind '$CLUSTER'"
  kind create cluster --name "$CLUSTER" --config implantacao/kind/kind-config.yaml --wait 120s
fi
kubectl config use-context "kind-$CLUSTER" >/dev/null

echo "==> Construindo imagens"
docker build -t "revenda/identidade:$TAG" "$DIR_ID"
docker build -t "revenda/vendas:$TAG" "$DIR_VE"

echo "==> Carregando imagens no cluster"
kind load docker-image --name "$CLUSTER" "revenda/identidade:$TAG" "revenda/vendas:$TAG"

echo "==> Criando Secrets (cada serviço cria o seu)"
bash "$DIR_ID/scripts/criar-segredos-k8s.sh"
bash "$DIR_VE/scripts/criar-segredos-k8s.sh"

echo "==> Aplicando manifests de cada repositório"
kubectl apply -k "$DIR_ID/implantacao/k8s/ambientes/kind"
kubectl apply -k "$DIR_VE/implantacao/k8s/ambientes/kind"
kubectl apply -k implantacao/k8s/ambientes/kind

echo "==> Aguardando os bancos e os serviços"
kubectl -n revenda-identidade rollout status statefulset/identidade-db --timeout=180s
kubectl -n revenda-vendas rollout status statefulset/vendas-db --timeout=180s
kubectl -n revenda-identidade rollout status deployment/identidade --timeout=300s
kubectl -n revenda-vendas rollout status deployment/vendas --timeout=300s
kubectl -n revenda-entrada rollout status deployment/entrada --timeout=120s

kubectl get pods -A -l app.kubernetes.io/part-of=revenda -o wide
echo
echo "Plataforma no ar em http://localhost:8080"
echo "  Swagger vendas:     http://localhost:8080/docs"
echo "  Swagger identidade: http://localhost:8080/identidade/docs"
