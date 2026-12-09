# Revenda de Veículos | Plataforma

API para uma plataforma de revenda de veículos. Permite cadastrar e editar veículos, listar os veículos à venda e os vendidos (do mais barato para o mais caro) e realizar a compra pela internet por compradores previamente cadastrados, incluindo a efetivação da compra após a confirmação do pagamento.

A solução é formada por dois microsserviços e esta plataforma, cada um no seu repositório. O cadastro e a autenticação dos compradores ficam em um serviço totalmente apartado, com repositório, banco, pipeline e namespace próprios. Assim, os dados pessoais dos clientes nunca se misturam com os dados transacionais das vendas.

| Repositório | Responsabilidade |
|---|---|
| [revenda-identidade](https://github.com/motathais/revenda-identidade) | Cadastro e autenticação de compradores, emissão de tokens JWT |
| [revenda-vendas](https://github.com/motathais/revenda-vendas) | Catálogo de veículos, compra, efetivação e listagens |
| **revenda-plataforma** | Ponto de entrada, ambiente completo (docker compose e Kubernetes local), teste ponta a ponta e documentação geral |

## Sumário

1. [O que é](#o-que-é)
2. [Como foi implementado](#como-foi-implementado)
3. [Como usar localmente](#como-usar-localmente)
4. [Como testar](#como-testar)
5. [CI/CD e Pull Requests](#cicd-e-pull-requests)
6. [Estrutura deste repositório](#estrutura-deste-repositório)
7. [Documentação complementar](#documentação-complementar)

## O que é

```mermaid
flowchart LR
    FE[Frontend / Cliente HTTP] --> GW["Ponto de entrada (nginx)<br/>revenda-plataforma"]
    PSP[Meio de pagamento] -->|webhook assinado HMAC| GW

    subgraph sgIdentidade [revenda-identidade]
        IDE[identidade<br/>cadastro, login, JWT]
        IDEDB[(identidade-db<br/>dados pessoais)]
        IDE --> IDEDB
    end

    subgraph sgVendas [revenda-vendas]
        VEN[vendas<br/>veículos, compras]
        VENDB[(vendas-db<br/>veículos e vendas)]
        VEN --> VENDB
    end

    GW -->|/identidade/*| IDE
    GW -->|/veiculos, /compras, /webhooks| VEN
    VEN -.->|busca chave pública JWKS| IDE
```

O serviço de vendas valida os tokens sozinho, usando a chave pública do serviço de identidade. Ele não acessa o banco de identidade, não conhece nenhum segredo de assinatura e não recebe nenhum dado pessoal no token (apenas `sub` e `papel`). No docker compose, o serviço de vendas não está na rede do banco de identidade. No Kubernetes, cada componente fica em um namespace próprio, com NetworkPolicy.

### Funcionalidades

A documentação (Swagger) fica disponível com o ambiente no ar, em http://localhost:8080/docs (vendas) e http://localhost:8080/identidade/docs (identidade).

| Necessidade do negócio | Endpoint | Acesso |
|---|---|---|
| Cadastrar comprador | `POST /identidade/cadastro` | público |
| Login | `POST /identidade/login` | público |
| Cadastrar veículo (marca, modelo, ano, cor, preço) | `POST /veiculos` | ADMINISTRADOR |
| Editar dados do veículo | `PATCH /veiculos/{id}` | ADMINISTRADOR |
| Listar veículos à venda, do mais barato para o mais caro | `GET /veiculos/disponiveis` | público |
| Listar veículos vendidos, do mais barato para o mais caro | `GET /veiculos/vendidos` | público |
| Comprar veículo (exige cadastro prévio) | `POST /compras` | comprador |
| Efetivar a compra (confirmação do pagamento) | `POST /webhooks/pagamentos` | assinatura HMAC |
| Consultar e cancelar compras | `GET /compras`, `GET /compras/{id}`, `POST /compras/{id}/cancelar` | dono ou ADMINISTRADOR |

A lista completa de rotas, regras e configurações de cada serviço está no README do respectivo repositório.

### Fluxo de compra

```mermaid
sequenceDiagram
    actor C as Comprador
    participant A as identidade
    participant S as vendas
    participant P as Meio de pagamento

    C->>A: POST /identidade/cadastro
    C->>A: POST /identidade/login
    A-->>C: access_token (JWT)
    C->>S: POST /compras {veiculo_id} + Bearer token
    S->>S: valida token (chave pública JWKS)
    S->>S: veículo DISPONIVEL -> RESERVADO, venda AGUARDANDO_PAGAMENTO
    S-->>C: codigo_pagamento
    C->>P: paga usando o codigo_pagamento
    P->>S: POST /webhooks/pagamentos {codigo_pagamento, aprovado} + assinatura HMAC
    S->>S: venda CONCLUIDA, veículo VENDIDO
```

Se o pagamento for recusado, ou se o comprador cancelar, a venda vai para `CANCELADA` e o veículo volta a `DISPONIVEL`.

## Como foi implementado

* **Estado do veículo** (`DISPONIVEL`, `RESERVADO`, `VENDIDO`). Utilizado para possibilitar a separação das duas listagens e impedir que o mesmo carro seja vendido duas vezes.
* **Compra em duas etapas** (reserva e efetivação). O pagamento online é assíncrono. A reserva bloqueia o carro enquanto o pagamento é processado, e a efetivação acontece quando o meio de pagamento confirma.
* **Preço congelado na venda**, para que editar o veículo depois não altere o histórico.
* **Veículo reservado ou vendido não pode ser editado**, para não mudar o preço de uma compra em andamento.
* **Perfis de acesso.** `ADMINISTRADOR` (equipe da revenda) cadastra e edita veículos. `COMPRADOR` compra. O primeiro administrador é criado na subida do serviço de identidade; a API pública só cadastra compradores.
* **CPF obrigatório e validado** no cadastro do comprador.
* **Concorrência.** Dois compradores tentando o mesmo carro ao mesmo tempo resultam em uma compra aceita e outra recusada.
* **Cancelamento** pelo comprador ou pela revenda enquanto o pagamento estiver pendente.

### Arquitetura

* **Microsserviços com um repositório por componente** Cada serviço tem banco, imagem, pipeline e namespace próprios e vai para produção sozinho.
* **Clean Architecture** dentro de cada serviço, com as camadas `dominio`, `aplicacao`, `adaptadores` e `infraestrutura`. As regras de negócio não dependem de FastAPI nem de banco.
* **Registro e autorização com implementação personalizada** Escolha de implantação personalizada. O serviço `revenda-identidade` emite tokens JWT RS256 e publica a chave pública em JWKS.
* **nginx como ponto de entrada único.** Ele resolve o endereço dos serviços a cada requisição, para não depender da ordem em que cada repositório é implantado.

Visão completa em [docs/arquitetura.md](docs/arquitetura.md).

### Tecnologias

| Item | Escolha |
|---|---|
| Linguagem | Python 3.12 |
| Framework HTTP | FastAPI + Uvicorn |
| Banco | PostgreSQL 16 (um por serviço) |
| ORM e migrações | SQLAlchemy 2 + Alembic |
| Autenticação | JWT RS256 com JWKS, senhas com bcrypt |
| Ponto de entrada | nginx (imagem sem privilégios) |
| Testes e qualidade | pytest, pytest-cov, ruff |
| Contêineres | Docker (multi-stage, usuário não-root) e docker compose |
| Orquestração | Kubernetes com Kustomize (bases e ambientes `kind` e `producao` em cada repositório) |
| CI/CD | GitHub Actions + GitHub Container Registry |

## Como usar localmente

O passo a passo completo, com tudo o que precisa ser instalado e o roteiro de testes, está em [docs/guia-de-instalacao-e-testes.md](docs/guia-de-instalacao-e-testes.md).

### 1. Clonar os três repositórios lado a lado

```bash
mkdir -p ~/projetos/revenda && cd ~/projetos/revenda
git clone https://github.com/motathais/revenda-identidade.git
git clone https://github.com/motathais/revenda-vendas.git
git clone https://github.com/motathais/revenda-plataforma.git
cd revenda-plataforma
```

### 2a. Subir com docker compose

```bash
make subir   # constrói as imagens dos dois serviços e sobe tudo
```

A API fica em **http://localhost:8080**. O administrador inicial é `admin@revenda.com` / `Admin12345` (configurável por `.env`, veja `.env.example`). Para derrubar e apagar os bancos, use `make derrubar`.

> Sem `CHAVE_PRIVADA_JWT` definida, o serviço de identidade gera uma chave temporária ao subir (apenas fora de produção). Os tokens emitidos deixam de valer se o contêiner reiniciar.

### 2b. Subir em Kubernetes local com kind

```bash
make kind-subir     # cria o cluster e aplica os manifests dos três repositórios
make kind-remover   # remove o cluster
```

O script constrói as imagens, carrega no cluster, cria os Secrets de cada serviço (gerados na hora, nada fica nos repositórios), aplica os manifests de cada repositório e espera tudo ficar pronto. A API fica em **http://localhost:8080**, igual ao compose.

## Como testar

### Testes de cada serviço

```bash
make instalar-tudo   # instala as dependências dos dois serviços
make verificar-tudo  # ruff nos dois serviços
make testar-tudo     # 50 testes na identidade e 62 em vendas, com cobertura de 96% e 97%
```

### Teste ponta a ponta

Com o ambiente no ar (compose ou kind), rode o fluxo de negócio completo.

```bash
make ponta-a-ponta
```

### Testes manuais

* **Swagger** em `/docs` e `/identidade/docs`. Faça login, copie o `access_token` e use o botão *Authorize*.
* **requisicoes.http** para a extensão REST Client do VS Code ou o cliente HTTP do IntelliJ.
* **Simular o pagamento**, já que o webhook exige assinatura.

```bash
python3 scripts/simular_pagamento.py <codigo_pagamento> aprovado   # ou recusado
```

## CI/CD e Pull Requests

Toda mudança, em qualquer um dos três repositórios, entra por Pull Request. A `main` de cada um é protegida e somente aceita merge com os checks verdes e uma revisão aprovada.

```mermaid
flowchart LR
    PR[Pull Request em<br/>qualquer repositório] --> CI{CI do repositório}
    CI --> Q[Qualidade, testes,<br/>migrações, imagem]
    CI --> PAP[Baixa os outros dois<br/>repositórios e roda o<br/>ponta a ponta em compose e kind]
    Q & PAP --> R[Revisão aprovada]
    R --> M[Merge na main]
    M --> CD{CD do repositório}
    CD --> IMG[Publica a imagem<br/>no GHCR]
    IMG --> DEP[Aplica só os manifests<br/>daquele repositório]
    DEP --> SMOKE[ponta a ponta no ambiente<br/>publicado]
```

| Repositório | CI em cada Pull Request | CD no merge para a `main` |
|---|---|---|
| revenda-identidade | Qualidade, testes, migrações, imagem, ponta a ponta (compose e kind) | Publica `ghcr.io/<dono>/revenda-identidade` e implanta a identidade |
| revenda-vendas | Qualidade, testes, migrações, imagem, ponta a ponta (compose e kind) | Publica `ghcr.io/<dono>/revenda-vendas` e implanta vendas |
| revenda-plataforma | Validação dos arquivos, ponta a ponta (compose e kind) | Implanta o ponto de entrada |

O CI de cada repositório baixa os outros dois e roda o fluxo de negócio inteiro. Uma mudança que quebre a integração é barrada no próprio PR, em qualquer repositório.

A implantação em produção funciona com qualquer cluster Kubernetes (EKS, AKS, GKE, k3s etc.). Basta cadastrar o kubeconfig e os segredos no Environment `producao` de cada repositório. Sem cluster configurado, o CD dos serviços publica as imagens e registra um aviso, e a validação de implantação continua sendo feita em kind a cada PR.

## Estrutura deste repositório

```
.
├── implantacao/
│   ├── k8s/base/                   Ponto de entrada: namespace, Deployment, Service e configuração do nginx
│   ├── k8s/ambientes/kind/         Ponto de entrada em NodePort para o cluster local e o CI
│   ├── k8s/ambientes/producao/     Ponto de entrada como LoadBalancer
│   └── kind/kind-config.yaml       Configuração do cluster kind
├── scripts/
│   ├── ponta_a_ponta.py            Teste ponta a ponta
│   ├── simular_pagamento.py        Simulador do meio de pagamento
│   ├── subir-kind.sh               Cria o cluster kind e implanta os três repositórios
│   ├── remover-kind.sh             Remove o cluster kind
│   └── definir-dono-github.sh      Troca o marcador OWNER pelo seu usuário nos três repositórios
├── docs/                           Arquitetura, modelagem, guia de instalação e testes
├── .github/                        Workflows, template de PR, CODEOWNERS e Dependabot
├── docker-compose.yml
├── Makefile
└── requisicoes.http
```

## Documentação complementar

* [docs/arquitetura.md](docs/arquitetura.md) com componentes, repositórios, implantação e decisões técnicas
* [docs/modelagem.md](docs/modelagem.md) com a modelagem do domínio, contextos delimitados e ciclos de vida
* [docs/guia-de-instalacao-e-testes.md](docs/guia-de-instalacao-e-testes.md) com o que instalar e o roteiro de testes passo a passo

