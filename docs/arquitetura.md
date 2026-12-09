# Arquitetura

## 1. Visão de componentes

```mermaid
flowchart TB
    subgraph sgEntrada [namespace revenda-entrada]
        GW["Ponto de entrada (nginx)"]
    end

    subgraph sgIdentidade [namespace revenda-identidade]
        AS[identidade]
        ADB[(identidade-db)]
    end

    subgraph sgVendas [namespace revenda-vendas]
        SS[vendas]
        SDB[(vendas-db)]
    end

    Internet((Internet)) --> GW
    GW -->|/identidade/*| AS
    GW -->|demais rotas| SS
    AS --> ADB
    SS --> SDB
    SS -.->|JWKS, cache 5 min| AS
```

| Regra de rede (NetworkPolicy no Kubernetes, redes no compose) | Efeito |
|---|---|
| `identidade-db` aceita conexão só de `identidade` | Dados pessoais acessíveis apenas pelo serviço de identidade |
| `vendas-db` aceita conexão só de `vendas` | Dados de venda acessíveis apenas pelo serviço de vendas |
| `identidade` aceita tráfego só do ponto de entrada e do namespace de vendas | Vendas consegue buscar a chave pública, e nada mais além disso é exposto |
| `vendas` aceita tráfego só do ponto de entrada | Nenhum acesso lateral |

## 2. Camadas dentro de cada serviço

```mermaid
flowchart LR
    HTTP[adaptadores/http<br/>FastAPI] --> UC[aplicacao<br/>casos de uso]
    UC --> D[dominio<br/>entidades e regras]
    UC --> P[aplicacao/portas<br/>interfaces]
    PERS[adaptadores/persistencia<br/>SQLAlchemy] -.implementa.-> P
    SEC[adaptadores/seguranca ou autenticacao<br/>JWT, bcrypt] -.implementa.-> P
    C[infraestrutura/conteiner<br/>raiz de composição] --> HTTP
    C --> PERS
    C --> SEC
```

A regra de dependência é sempre de fora para dentro. O domínio não conhece nenhuma outra camada. Os casos de uso conhecem o domínio e as portas. Os adaptadores implementam as portas. A raiz de composição (`infraestrutura/conteiner.py`) é o único ponto que monta tudo.

Isso permite testar o núcleo do sistema sem banco e sem HTTP (testes unitários com repositórios em memória) e trocar detalhes técnicos sem mexer em regra de negócio. 

## 3. Autenticação e autorização

```mermaid
sequenceDiagram
    participant C as Cliente
    participant A as identidade
    participant S as vendas

    C->>A: POST /identidade/login (e-mail, senha)
    A->>A: bcrypt.verify
    A-->>C: JWT RS256 {sub, papel, iss, aud, exp, kid}
    C->>S: requisição com Authorization: Bearer
    alt chave não está em cache
        S->>A: GET /identidade/.well-known/jwks.json
        A-->>S: chave pública
    end
    S->>S: valida assinatura, iss, aud, exp
    S->>S: autoriza pelo papel (ADMINISTRADOR ou COMPRADOR)
```

* **RS256 e não HS256.** Com chave assimétrica, o serviço de vendas valida tokens sem possuir nada que permita emiti-los. Um vazamento no serviço de vendas não compromete a emissão de tokens.
* **Token mínimo.** Somente `sub` (UUID) e `papel`. Nenhum dado pessoal viaja para o contexto de vendas.

## 4. Consistência e concorrência

A compra altera duas entidades (veículo e venda). Ambas vivem no mesmo banco, então a consistência é garantida por uma transação local, controlada pela unidade de trabalho.

Para concorrência entre requisições há duas barreiras.

1. **Concorrência otimista na aplicação.** O `UPDATE` do veículo inclui `WHERE versao = :versao_lida`. Se outra transação mudou o veículo antes, nenhuma linha é atualizada e a operação falha com `409 conflito_concorrencia`.
2. **Índice único parcial no banco.** `uq_vendas_veiculo_ativo` impede duas vendas `AGUARDANDO_PAGAMENTO` ou `CONCLUIDA` para o mesmo veículo, mesmo que alguma falha passe pela aplicação.

## 5. Integração com o meio de pagamento

O meio de pagamento não usa token de usuário. Ele se autentica assinando cada notificação.

```
X-Webhook-Instante: <epoch em segundos>
X-Webhook-Assinatura: sha256=HMAC_SHA256(segredo, "<instante>.<corpo bruto>")
```

* A assinatura cobre o corpo da requisição exato, logo qualquer alteração invalida a mensagem.
* O instante tem tolerância de 5 minutos, o que impede reaproveitar uma notificação antiga capturada.
* A comparação usa `hmac.compare_digest` (tempo constante).
* O processamento é idempotente. Reenvios da mesma notificação devolvem o estado atual sem novo efeito.

## 6. Repositórios e implantação

### Um repositório por componente

| Repositório | Contém | Implanta |
|---|---|---|
| `revenda-identidade` | Código, testes, migrações, Dockerfile e manifests da identidade | Namespace `revenda-identidade`, banco `identidade-db` e Deployment `identidade` |
| `revenda-vendas` | Código, testes, migrações, Dockerfile e manifests de vendas | Namespace `revenda-vendas`, banco `vendas-db` e Deployment `vendas` |
| `revenda-plataforma` | Ponto de entrada, docker compose, configuração do kind, teste ponta a ponta e documentação geral | Namespace `revenda-entrada` e Deployment `entrada` |

* Cada repositório tem o próprio pipeline.
* Uma mudança no serviço de vendas não passa pelo repositório da identidade, e vice-versa. 

### Local (docker compose)

Sete contêineres. Dois bancos, duas tarefas de migração que rodam uma vez e terminam, dois serviços e o ponto de entrada. Os serviços só sobem depois que as migrações terminam com sucesso, e o ponto de entrada só sobe quando os serviços estão saudáveis.

### Kubernetes

| Recurso | Detalhe |
|---|---|
| Namespaces | `revenda-identidade`, `revenda-vendas`, `revenda-entrada` |
| Bancos | StatefulSet com volume persistente (pode ser trocado por banco gerenciado) |
| Serviços | Deployment com 2 réplicas, rolling update sem indisponibilidade (`maxUnavailable: 0`), probes de startup, readiness e liveness |
| Migrações | initContainer com a mesma imagem. Várias réplicas não conflitam porque o Alembic obtém um advisory lock no PostgreSQL |
| Segredos | Cada serviço cria o seu Secret pelo script `scripts/criar-segredos-k8s.sh` do próprio repositório, a partir dos GitHub Secrets. Nada é versionado |
| Escala | HPA por CPU no ambiente de produção |
| Exposição | Service do ponto de entrada como LoadBalancer (produção) ou NodePort (kind) |
| Endurecimento | Usuário não-root, rootfs somente leitura, sem capabilities, seccomp RuntimeDefault, sem token de service account montado, Pod Security Admission no namespace do ponto de entrada em `restricted` |

## 7. Observabilidade

* Logs em stdout com método, rota, status, duração e `X-Request-ID`. O ponto de entrada gera o identificador e os serviços o devolvem na resposta, permitindo correlacionar a mesma requisição nos logs do nginx e da aplicação.
* `/saude/vivo` indica que o processo está de pé. `/saude/pronto` verifica a conexão com o banco e tira a réplica do balanceamento quando o banco está indisponível.
