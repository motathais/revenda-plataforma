#!/usr/bin/env bash
set -euo pipefail
kind delete cluster --name "${NOME_CLUSTER_KIND:-revenda}"
