#!/usr/bin/env python3
"""Simula o meio de pagamento enviando a notificação assinada para o webhook.

Uso:
  python3 scripts/simular_pagamento.py <codigo_pagamento> [aprovado|recusado]

Variáveis: URL_BASE (padrão http://localhost:8080) e SEGREDO_WEBHOOK_PAGAMENTO.
"""

import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.request


def principal() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    codigo_pagamento = sys.argv[1]
    status = sys.argv[2] if len(sys.argv) > 2 else "aprovado"
    url_base = os.getenv("URL_BASE", "http://localhost:8080").rstrip("/")
    segredo = os.getenv("SEGREDO_WEBHOOK_PAGAMENTO", "segredo-webhook-desenvolvimento")

    corpo = json.dumps({"codigo_pagamento": codigo_pagamento, "status": status}).encode()
    instante = str(int(time.time()))
    assinatura = hmac.new(segredo.encode(), instante.encode() + b"." + corpo, hashlib.sha256)

    requisicao = urllib.request.Request(  # noqa: S310
        f"{url_base}/webhooks/pagamentos", data=corpo, method="POST"
    )
    requisicao.add_header("Content-Type", "application/json")
    requisicao.add_header("X-Webhook-Instante", instante)
    requisicao.add_header("X-Webhook-Assinatura", f"sha256={assinatura.hexdigest()}")
    try:
        with urllib.request.urlopen(requisicao, timeout=10) as resposta:  # noqa: S310
            conteudo = json.loads(resposta.read())
            print(resposta.status, json.dumps(conteudo, indent=2, ensure_ascii=False))
    except urllib.error.HTTPError as erro:
        print(erro.code, erro.read().decode())
        sys.exit(1)


if __name__ == "__main__":
    principal()
