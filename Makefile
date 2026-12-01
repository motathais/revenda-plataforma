# Atalhos da plataforma. Rode "make ajuda" para ver a lista.
# Os repositórios dos serviços devem estar clonados ao lado deste.
PYTHON ?= python3
DIR_IDENTIDADE ?= ../revenda-identidade
DIR_VENDAS ?= ../revenda-vendas
SERVICOS := $(DIR_IDENTIDADE) $(DIR_VENDAS)

.DEFAULT_GOAL := ajuda
.PHONY: ajuda instalar-tudo verificar-tudo testar-tudo subir derrubar logs ponta-a-ponta kind-subir kind-remover

ajuda: ## Lista os comandos disponíveis
	@grep -E '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-15s %s\n", $$1, $$2}'

instalar-tudo: ## Instala as dependências de desenvolvimento dos dois serviços
	@for s in $(SERVICOS); do $(MAKE) -C $$s instalar || exit 1; done

verificar-tudo: ## Roda a análise estática dos dois serviços
	@for s in $(SERVICOS); do $(MAKE) -C $$s verificar || exit 1; done

testar-tudo: ## Roda os testes dos dois serviços
	@for s in $(SERVICOS); do $(MAKE) -C $$s testar || exit 1; done

subir: ## Sobe a plataforma completa com docker compose (http://localhost:8080)
	docker compose up --build -d
	@echo "Aguardando os serviços ficarem prontos..."
	@for i in $$(seq 1 60); do curl -sf http://localhost:8080/saude >/dev/null && curl -sf http://localhost:8080/saude/pronto >/dev/null && curl -sf http://localhost:8080/identidade/saude/pronto >/dev/null && echo "Ambiente pronto em http://localhost:8080" && exit 0; sleep 3; done; echo "Ambiente não ficou pronto. Veja: docker compose ps / make logs"; exit 1

derrubar: ## Derruba o ambiente e apaga os volumes
	docker compose down -v

logs: ## Acompanha os logs dos serviços
	docker compose logs -f identidade vendas entrada

ponta-a-ponta: ## Executa o fluxo de negócio completo contra o ambiente em execução
	$(PYTHON) scripts/ponta_a_ponta.py

kind-subir: ## Sobe a plataforma em Kubernetes local (kind)
	bash ./scripts/subir-kind.sh

kind-remover: ## Remove o cluster kind
	bash ./scripts/remover-kind.sh
