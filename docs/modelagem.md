# Modelagem do domínio

Este documento registra como o problema foi entendido e modelado antes da implementação. 

## 1. Requisitos 

| Requisito | O que está implícito |
|---|---|
| Cadastrar veículo (marca, modelo, ano, cor, preço) | Alguém precisa ter permissão para cadastrar. O comprador não pode cadastrar carros. Surge o perfil **ADMINISTRADOR** (equipe da revenda). |
| Editar dados do veículo | Editar um carro com compra em andamento mudaria o preço já acordado. A edição só é permitida enquanto o veículo está disponível. |
| Compra pela internet por pessoas cadastradas, com cadastro prévio | A compra precisa identificar o comprador, que precisa estar autenticado. Compra pela internet envolve pagamento, que não é instantâneo. Surgem **reserva** e **efetivação**. |
| Listagem de veículos à venda, ordenada por preço | O veículo precisa de um **estado** que diga se está à venda. |
| Listagem de vendidos, ordenada por preço | O mesmo estado distingue vendidos. O preço exibido é o da venda, que é congelado no momento da compra. |
| Registro e autorização de compradores separados dos dados de venda | Dois **contextos delimitados** com bancos diferentes. O contexto de vendas conhece o comprador apenas pelo identificador. |

## 2. Contextos delimitados

```mermaid
flowchart LR
    subgraph ID [Identidade]
        U[Usuário<br/>comprador ou admin]
    end
    subgraph VE [Vendas]
        V[Veículo]
        S[Venda]
    end
    ID -- "token JWT<br/>(sub, papel)" --> VE
    S -- veiculo_id --> V
    S -. "comprador_id<br/>(apenas o identificador)" .-> U
```

**Identidade** é dono dos dados pessoais. Responde "quem é você" e emite um token assinado com o identificador (`sub`) e o papel (`papel`). Não sabe nada de veículos.

**Vendas** é dono do catálogo e das transações. Confia no token por validar a assinatura com a chave pública publicada pela Identidade. 

A relação entre os contextos é de **fornecedor e consumidor** (o JWKS é a interface publicada). Não há chamada síncrona da Vendas para a Identidade a cada requisição, só a busca periódica da chave pública (com cache).

## 3. Linguagem do domínio

| Termo | Significado | No código |
|---|---|---|
| Comprador | Pessoa cadastrada que pode comprar veículos | `Papel.COMPRADOR` |
| Administrador | Funcionário da revenda que mantém o catálogo | `Papel.ADMINISTRADOR` |
| Veículo | Carro anunciado para venda | `Veiculo` |
| Disponível / Reservado / Vendido | Estados do veículo | `StatusVeiculo` |
| Compra / Venda | Intenção de compra de um veículo por um comprador | `Venda` |
| Aguardando pagamento / Concluída / Cancelada | Estados da compra | `StatusVenda` |
| Código de pagamento | Identificador que liga a compra à cobrança no meio de pagamento | `Venda.codigo_pagamento` |
| Efetivação | Conclusão da compra após a aprovação do pagamento | `Venda.concluir()` |

## 4. Entidades e campos

### Identidade

**Usuario** (tabela `usuarios`)

| Campo | Tipo | Regra |
|---|---|---|
| id | UUID | gerado |
| nome | texto | 3 a 120 caracteres, espaços normalizados |
| email | texto | único, normalizado para minúsculas |
| cpf | texto | obrigatório para comprador, único, validado pelos dígitos verificadores |
| telefone | texto | opcional |
| hash_senha | texto | bcrypt; senha com 8 a 72 bytes, letras e números |
| papel | COMPRADOR ou ADMINISTRADOR | API pública só cria COMPRADOR |
| criado_em | data e hora UTC | |

### Vendas

**Veiculo** (tabela `veiculos`)

| Campo | Tipo | Regra |
|---|---|---|
| id | UUID | gerado |
| marca, modelo | texto | 1 a 60 caracteres |
| ano | inteiro | de 1900 até o ano seguinte ao atual |
| cor | texto | 1 a 30 caracteres |
| preco | decimal(12,2) | maior que zero, arredondado para centavos |
| status | DISPONIVEL, RESERVADO, VENDIDO | nasce DISPONIVEL |
| criado_em, atualizado_em | data e hora UTC | |
| versao | inteiro | controle de concorrência otimista |

**Venda** (tabela `vendas`)

| Campo | Tipo | Regra |
|---|---|---|
| id | UUID | gerado |
| veiculo_id | UUID | chave estrangeira para o veículo |
| comprador_id | UUID | vem do token, sem chave estrangeira (outro serviço) |
| preco | decimal(12,2) | copiado do veículo no momento da compra |
| status | AGUARDANDO_PAGAMENTO, CONCLUIDA, CANCELADA | |
| codigo_pagamento | texto | único, enviado ao meio de pagamento |
| concluida_em, cancelada_em, motivo_cancelamento | | preenchidos na transição |
| versao | inteiro | controle de concorrência otimista |

## 5. Ciclos de vida

### Veículo

```mermaid
stateDiagram-v2
    [*] --> DISPONIVEL: cadastro
    DISPONIVEL --> DISPONIVEL: edição
    DISPONIVEL --> RESERVADO: compra iniciada
    RESERVADO --> VENDIDO: pagamento aprovado
    RESERVADO --> DISPONIVEL: pagamento recusado ou cancelamento
    VENDIDO --> [*]
```

### Compra

```mermaid
stateDiagram-v2
    [*] --> AGUARDANDO_PAGAMENTO: comprador inicia
    AGUARDANDO_PAGAMENTO --> CONCLUIDA: webhook aprovado
    AGUARDANDO_PAGAMENTO --> CANCELADA: webhook recusado
    AGUARDANDO_PAGAMENTO --> CANCELADA: cancelamento (comprador ou admin)
    CONCLUIDA --> [*]
    CANCELADA --> [*]
```

As duas máquinas andam juntas. Toda transição da compra altera o veículo na mesma transação de banco, então nunca existe uma compra concluída com o carro ainda disponível, nem um carro reservado sem compra pendente.

## 6. Regras 

| Regra | Onde é garantida |
|---|---|
| Um veículo só pode ser reservado se estiver disponível | `Veiculo.reservar()` |
| Um veículo tem no máximo uma compra ativa | Controle de versão no `UPDATE` do veículo e índice único parcial `uq_vendas_veiculo_ativo` no banco |
| Só é possível concluir ou cancelar compra pendente | `Venda._garantir_pendente()` |
| Veículo reservado ou vendido não é editado | `Veiculo.atualizar()` |
| Preço da venda não muda depois da compra | Cópia do preço em `Venda.iniciar()` |
| Comprador só vê e cancela as próprias compras | Casos de uso `ObterCompra`, `CancelarCompra`, `ListarCompras` |
| Notificação de pagamento repetida não gera efeito duplicado | `ProcessarNotificacaoPagamento` (idempotente) |

