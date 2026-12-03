#!/usr/bin/env python3
"""Teste ponta a ponta da plataforma, executado contra um ambiente em execução.

Percorre o fluxo de negócio completo pelo ponto de entrada, como o frontend faria:

  1. Administrador faz login e cadastra veículos
  2. Administrador edita um veículo
  3. Listagem de veículos à venda (ordenada por preço)
  4. Tentativa de compra sem cadastro (deve ser recusada)
  5. Cadastro de um comprador e login
  6. Compra de um veículo (reserva)
  7. Segunda tentativa de compra do mesmo veículo (deve ser recusada)
  8. Notificação de pagamento aprovado (efetivação da compra)
  9. Listagem de vendidos e consulta das compras do comprador

Usa somente a biblioteca padrão do Python, para rodar em qualquer máquina e no CI.

Variáveis de ambiente:
  URL_BASE                      endereço do ponto de entrada (padrão http://localhost:8080)
  URL_IDENTIDADE / URL_VENDAS   opcionais, para apontar direto para cada serviço
  ADMIN_EMAIL / ADMIN_SENHA
  SEGREDO_WEBHOOK_PAGAMENTO
"""

import hashlib
import hmac
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request
from typing import Any

URL_BASE = os.getenv("URL_BASE", "http://localhost:8080").rstrip("/")
URL_IDENTIDADE = os.getenv("URL_IDENTIDADE", URL_BASE).rstrip("/")
URL_VENDAS = os.getenv("URL_VENDAS", URL_BASE).rstrip("/")
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@revenda.com")
ADMIN_SENHA = os.getenv("ADMIN_SENHA", "Admin12345")
SEGREDO_WEBHOOK = os.getenv("SEGREDO_WEBHOOK_PAGAMENTO", "segredo-webhook-desenvolvimento")

VERDE, VERMELHO, CINZA, NORMAL = "\033[32m", "\033[31m", "\033[2m", "\033[0m"


def chamar(
    metodo: str,
    url: str,
    corpo: Any = None,
    token: str | None = None,
    cabecalhos: dict[str, str] | None = None,
    bruto: bytes | None = None,
) -> tuple[int, Any]:
    dados = bruto if bruto is not None else (json.dumps(corpo).encode() if corpo is not None else None)
    requisicao = urllib.request.Request(url, data=dados, method=metodo)  # noqa: S310
    requisicao.add_header("Content-Type", "application/json")
    if token:
        requisicao.add_header("Authorization", f"Bearer {token}")
    for chave, valor in (cabecalhos or {}).items():
        requisicao.add_header(chave, valor)
    try:
        with urllib.request.urlopen(requisicao, timeout=15) as resposta:  # noqa: S310
            return resposta.status, ler_corpo(resposta.read())
    except urllib.error.HTTPError as erro:
        return erro.code, ler_corpo(erro.read())


def ler_corpo(conteudo: bytes) -> Any:
    """Converte a resposta em JSON. Páginas de erro do nginx vêm em HTML e são devolvidas como texto."""
    if not conteudo:
        return None
    try:
        return json.loads(conteudo)
    except ValueError:
        return conteudo.decode(errors="replace")


def etapa(titulo: str) -> None:
    print(f"\n{VERDE}==>{NORMAL} {titulo}")


def conferir(condicao: bool, mensagem: str, detalhe: Any = None) -> None:
    if not condicao:
        print(f"  {VERMELHO}FALHOU{NORMAL} {mensagem}")
        if detalhe is not None:
            print(f"  {CINZA}{json.dumps(detalhe, indent=2, ensure_ascii=False)}{NORMAL}")
        sys.exit(1)
    print(f"  {VERDE}ok{NORMAL} {mensagem}")


def cpf_aleatorio() -> str:
    digitos = [random.randint(0, 9) for _ in range(9)]  # noqa: S311
    for tamanho in (9, 10):
        soma = sum(d * (tamanho + 1 - i) for i, d in enumerate(digitos[:tamanho]))
        digitos.append((soma * 10) % 11 % 10)
    return "".join(map(str, digitos))


def aguardar_servicos(limite_segundos: int = 180) -> None:
    prazo = time.time() + limite_segundos
    alvos = [f"{URL_IDENTIDADE}/identidade/saude/pronto", f"{URL_VENDAS}/saude/pronto"]
    ultimo: Any = None
    while time.time() < prazo:
        try:
            respostas = [chamar("GET", alvo) for alvo in alvos]
            if all(status == 200 for status, _ in respostas):
                return
            ultimo = respostas
        except OSError as erro:
            ultimo = str(erro)
        time.sleep(2)
    conferir(False, f"serviços não ficaram prontos em {limite_segundos}s", ultimo)


def notificar_pagamento(codigo_pagamento: str, status: str) -> tuple[int, Any]:
    corpo = json.dumps({"codigo_pagamento": codigo_pagamento, "status": status}).encode()
    instante = str(int(time.time()))
    resumo = hmac.new(
        SEGREDO_WEBHOOK.encode(), instante.encode() + b"." + corpo, hashlib.sha256
    ).hexdigest()
    return chamar(
        "POST",
        f"{URL_VENDAS}/webhooks/pagamentos",
        bruto=corpo,
        cabecalhos={"X-Webhook-Instante": instante, "X-Webhook-Assinatura": f"sha256={resumo}"},
    )


def principal() -> None:
    print(f"Ambiente: identidade={URL_IDENTIDADE} vendas={URL_VENDAS}")
    aguardar_servicos()
    rodada = f"{int(time.time())}{random.randint(100, 999)}"  # noqa: S311

    etapa("1. Login do administrador da revenda")
    status, corpo = chamar(
        "POST", f"{URL_IDENTIDADE}/identidade/login", {"email": ADMIN_EMAIL, "senha": ADMIN_SENHA}
    )
    conferir(status == 200, "administrador autenticado", corpo)
    token_admin = corpo["access_token"]

    etapa("2. Cadastro de veículos")
    catalogo = [
        ("Volkswagen", "Polo Highline", 2023, "Branco", "98990.00"),
        ("Fiat", "Mobi Like", 2021, "Vermelho", "52500.00"),
        ("Toyota", "Corolla Cross XRE", 2024, "Prata", "164900.00"),
    ]
    veiculos = []
    for marca, modelo, ano, cor, preco in catalogo:
        status, corpo = chamar(
            "POST",
            f"{URL_VENDAS}/veiculos",
            {"marca": marca, "modelo": f"{modelo} #{rodada}", "ano": ano, "cor": cor, "preco": preco},
            token_admin,
        )
        conferir(status == 201, f"{marca} {modelo} cadastrado por R$ {preco}", corpo)
        veiculos.append(corpo)
    polo, mobi, corolla = veiculos

    etapa("3. Edição de veículo (cor e preço do Polo)")
    status, corpo = chamar(
        "PATCH",
        f"{URL_VENDAS}/veiculos/{polo['id']}",
        {"cor": "Cinza", "preco": "95500.00"},
        token_admin,
    )
    conferir(
        status == 200 and corpo["preco"] == "95500.00" and corpo["cor"] == "Cinza",
        "Polo atualizado",
        corpo,
    )

    etapa("4. Listagem de veículos à venda (mais barato primeiro)")
    status, corpo = chamar("GET", f"{URL_VENDAS}/veiculos/disponiveis?limite=100")
    precos = [float(v["preco"]) for v in corpo["itens"]]
    conferir(
        status == 200 and precos == sorted(precos),
        f"{corpo['total']} veículo(s), ordenados por preço",
        corpo,
    )
    nossos = [v["id"] for v in corpo["itens"] if v["id"] in {x["id"] for x in veiculos}]
    conferir(nossos == [mobi["id"], polo["id"], corolla["id"]], "ordem Mobi, Polo, Corolla")

    etapa("5. Compra sem cadastro é recusada")
    status, corpo = chamar("POST", f"{URL_VENDAS}/compras", {"veiculo_id": polo["id"]})
    conferir(status == 401, "sem token retorna 401", corpo)

    etapa("6. Cadastro do comprador")
    email = f"comprador.{rodada}@example.com"
    status, corpo = chamar(
        "POST",
        f"{URL_IDENTIDADE}/identidade/cadastro",
        {"nome": "Comprador de Teste", "email": email, "cpf": cpf_aleatorio(), "senha": "SenhaForte123"},
    )
    conferir(status == 201 and corpo["papel"] == "COMPRADOR", f"comprador {email} cadastrado", corpo)
    status, corpo = chamar(
        "POST", f"{URL_IDENTIDADE}/identidade/login", {"email": email, "senha": "SenhaForte123"}
    )
    conferir(status == 200, "comprador autenticado", corpo)
    token_comprador = corpo["access_token"]

    etapa("7. Compra do Polo (veículo fica reservado)")
    status, compra = chamar(
        "POST", f"{URL_VENDAS}/compras", {"veiculo_id": polo["id"]}, token_comprador
    )
    conferir(
        status == 201 and compra["status"] == "AGUARDANDO_PAGAMENTO",
        "compra criada aguardando pagamento",
        compra,
    )
    conferir(compra["preco"] == "95500.00", "valor da compra igual ao preço editado")
    conferir(compra["veiculo"]["status"] == "RESERVADO", "veículo reservado")
    print(f"  {CINZA}codigo_pagamento={compra['codigo_pagamento']}{NORMAL}")

    etapa("8. Segunda compra do mesmo veículo é recusada")
    status, corpo = chamar(
        "POST", f"{URL_VENDAS}/compras", {"veiculo_id": polo["id"]}, token_comprador
    )
    conferir(status == 409, "veículo indisponível retorna 409", corpo)

    etapa("9. Notificação de pagamento com assinatura inválida é recusada")
    status, corpo = chamar(
        "POST",
        f"{URL_VENDAS}/webhooks/pagamentos",
        {"codigo_pagamento": compra["codigo_pagamento"], "status": "aprovado"},
        cabecalhos={
            "X-Webhook-Instante": str(int(time.time())),
            "X-Webhook-Assinatura": "sha256=forjada",
        },
    )
    conferir(status == 401, "assinatura forjada retorna 401", corpo)

    etapa("10. Pagamento aprovado (efetivação da compra)")
    status, corpo = notificar_pagamento(compra["codigo_pagamento"], "aprovado")
    conferir(status == 200 and corpo["status"] == "CONCLUIDA", "compra efetivada", corpo)
    conferir(corpo["veiculo"]["status"] == "VENDIDO", "veículo marcado como vendido")
    status, de_novo = notificar_pagamento(compra["codigo_pagamento"], "aprovado")
    conferir(
        status == 200 and de_novo["status"] == "CONCLUIDA",
        "reenvio da notificação é idempotente",
    )

    etapa("11. Listagem de vendidos e histórico do comprador")
    status, corpo = chamar("GET", f"{URL_VENDAS}/veiculos/vendidos?limite=100")
    precos_vendidos = [float(v["preco"]) for v in corpo["itens"]]
    conferir(
        status == 200 and precos_vendidos == sorted(precos_vendidos),
        "vendidos ordenados por preço",
        corpo,
    )
    conferir(polo["id"] in {v["id"] for v in corpo["itens"]}, "Polo aparece entre os vendidos")
    status, corpo = chamar("GET", f"{URL_VENDAS}/veiculos/disponiveis?limite=100")
    conferir(
        polo["id"] not in {v["id"] for v in corpo["itens"]}, "Polo saiu da lista de disponíveis"
    )
    status, corpo = chamar("GET", f"{URL_VENDAS}/compras", token=token_comprador)
    conferir(
        status == 200 and corpo["total"] == 1 and corpo["itens"][0]["status"] == "CONCLUIDA",
        "comprador vê sua compra concluída",
        corpo,
    )

    print(f"\n{VERDE}Fluxo ponta a ponta concluído com sucesso.{NORMAL}")


if __name__ == "__main__":
    principal()
