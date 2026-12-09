# Guia de instalação e roteiro de testes

Este guia leva o projeto do zero até o teste completo, na ordem em que as coisas devem ser feitas. O caminho recomendado no Windows é o WSL2 com Ubuntu, porque os scripts, o Makefile e o CI rodam em Linux.

## 1. Instalação

### 1.1 Windows (PowerShell como administrador)

```powershell
wsl --install -d Ubuntu-24.04          # reinicie o computador quando pedir
winget install -e --id Docker.DockerDesktop
winget install -e --id Microsoft.VisualStudioCode   # opcional
```

Depois de reiniciar, abra o Docker Desktop e ative a integração com o Ubuntu em **Settings > Resources > WSL integration**. Sem isso o comando `docker` não funciona dentro do WSL.

O cluster kind com os dois serviços e os dois bancos precisa de cerca de 4 GB de memória livres para o WSL. Se a máquina tiver pouca memória, crie o arquivo `%UserProfile%\.wslconfig` com o conteúdo abaixo e rode `wsl --shutdown`.

```ini
[wsl2]
memory=6GB
```

### 1.2 Dentro do Ubuntu (WSL) ou em um Linux nativo

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip make git unzip curl openssl

# kind (Kubernetes local em contêineres)
curl -Lo ./kind https://kind.sigs.k8s.io/dl/v0.33.0/kind-linux-amd64
chmod +x ./kind && sudo mv ./kind /usr/local/bin/kind

# kubectl
curl -LO "https://dl.k8s.io/release/$(curl -Ls https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl"
chmod +x kubectl && sudo mv kubectl /usr/local/bin/kubectl
```

No VS Code, as extensões **WSL**, **Python** e **REST Client** são opcionais, mas ajudam a abrir o projeto dentro do Ubuntu e a usar o arquivo `requisicoes.http`.

### 1.3 Conferência

| Comando | Esperado |
|---|---|
| `python3 --version` | 3.12 ou superior |
| `docker version` | mostra Client **e** Server (Server ausente indica integração WSL desligada) |
| `docker compose version` | v2 ou superior |
| `kind version` | v0.33.0 |
| `kubectl version --client` | qualquer versão recente |
| `make --version` | GNU Make |

## 2. Preparar o projeto

A solução tem três repositórios, e eles precisam ficar **lado a lado na mesma pasta**, porque a plataforma constrói os serviços a partir das pastas vizinhas.

```
~/projetos/revenda/
├── revenda-identidade/
├── revenda-vendas/
└── revenda-plataforma/
```

Trabalhe **dentro do sistema de arquivos do Ubuntu** (`~/projetos`), e não em `/mnt/c/...`. Dentro do Linux o desempenho do Docker é bem melhor e as permissões dos scripts são preservadas.

Se você recebeu as três pastas em um zip ou em uma pasta do Windows, copie para o Ubuntu.

```bash
mkdir -p ~/projetos/revenda && cd ~/projetos/revenda
unzip /mnt/c/Users/<seu-usuario>/Downloads/revenda-repositorios.zip
# ou, a partir de uma pasta do Windows:
# cp -r /mnt/c/Users/<seu-usuario>/<pasta>/revenda-{identidade,vendas,plataforma} .
```

Se os repositórios já estiverem no GitHub, clone os três.

```bash
mkdir -p ~/projetos/revenda && cd ~/projetos/revenda
git clone https://github.com/<seu-usuario>/revenda-identidade.git
git clone https://github.com/<seu-usuario>/revenda-vendas.git
git clone https://github.com/<seu-usuario>/revenda-plataforma.git
```

Crie um único ambiente Python para os dois serviços e instale as dependências a partir da plataforma.

```bash
cd ~/projetos/revenda
python3 -m venv .venv
source .venv/bin/activate          # repita este comando em cada terminal novo
cd revenda-plataforma
make instalar-tudo
```

**Todos os comandos `make` do roteiro abaixo rodam dentro de `revenda-plataforma`**, a não ser quando indicado.

Se aparecer `Permission denied` ao rodar um script, devolva a permissão de execução nos três repositórios.

```bash
chmod +x ~/projetos/revenda/*/scripts/*.sh ~/projetos/revenda/revenda-plataforma/scripts/*.py
```

## 3. Roteiro de testes

Siga as etapas em ordem. Cada uma depende da anterior ter passado.

### Etapa 1. Testes automatizados (sem Docker)

```bash
make verificar-tudo
make testar-tudo
```

Esses comandos rodam a verificação de estilo (ruff) e os testes de cada serviço, um depois do outro. Para rodar só um serviço, entre na pasta dele e use `make verificar` e `make testar`.

A verificação de estilo termina com `All checks passed!` nos dois serviços. Os testes terminam com **50 passed** no serviço de identidade e **62 passed** no de vendas, com cobertura de 96% e 97%. Esta etapa testa regras de negócio, casos de uso, API HTTP completa e validação de JWT, usando SQLite em memória.

### Etapa 2. Subir o ambiente com docker compose

```bash
make subir
docker compose ps
```

A primeira execução constrói as imagens e leva alguns minutos. O comando termina com `Ambiente pronto em http://localhost:8080`.

No `docker compose ps`, `identidade-db`, `vendas-db`, `identidade`, `vendas` e `entrada` aparecem como **running (healthy)**. Já `identidade-migracao` e `vendas-migracao` aparecem como **exited (0)**. Isso é o esperado, porque são tarefas que aplicam as migrações do banco uma vez e terminam.

Confira os endereços no navegador.

| Endereço | Esperado |
|---|---|
| http://localhost:8080/saude | `ok` |
| http://localhost:8080/saude/pronto | `{"status":"ok","banco":"ok"}` |
| http://localhost:8080/identidade/saude/pronto | `{"status":"ok","banco":"ok"}` |
| http://localhost:8080/docs | Swagger do serviço de vendas |
| http://localhost:8080/identidade/docs | Swagger do serviço de identidade |

### Etapa 3. Teste ponta a ponta automatizado

```bash
make ponta-a-ponta
```

O script imprime 11 etapas, todas com `ok`, e termina com **Fluxo ponta a ponta concluído com sucesso.** Pode ser rodado quantas vezes quiser, porque cada execução cria dados novos.

### Etapa 4. Teste manual pelo Swagger

No Swagger, depois de cada login, copie o `access_token`, clique em **Authorize** e cole o token.

| # | Ação | Onde | Resultado esperado |
|---|---|---|---|
| 1 | Login do administrador (`admin@revenda.com` / `Admin12345`) | `/identidade/docs` > `POST /identidade/login` | 200 com `access_token` |
| 2 | Cadastrar 3 veículos com preços diferentes (token do admin) | `/docs` > `POST /veiculos` | 201, `status` `DISPONIVEL` |
| 3 | Editar o preço de um deles | `PATCH /veiculos/{id}` | 200 com o preço novo |
| 4 | Listar à venda | `GET /veiculos/disponiveis` | do mais barato para o mais caro |
| 5 | Tentar comprar sem token (clique em **Logout** no Authorize) | `POST /compras` | 401 `token_invalido` |
| 6 | Cadastrar cliente com CPF `529.982.247-25` | `POST /identidade/cadastro` | 201, `papel` `COMPRADOR`, CPF mascarado |
| 7 | Cadastrar outro cliente com CPF `111.111.111-11` | `POST /identidade/cadastro` | 422 `cpf_invalido` |
| 8 | Login do cliente e Authorize com o token dele | `POST /identidade/login` | 200 |
| 9 | Cliente tenta cadastrar veículo | `POST /veiculos` | 403 `acesso_negado` |
| 10 | Comprar um veículo | `POST /compras` com `{"veiculo_id": "..."}` | 201, `AGUARDANDO_PAGAMENTO`, veículo `RESERVADO`, anote o `codigo_pagamento` |
| 11 | Comprar o mesmo veículo de novo | `POST /compras` | 409 `veiculo_indisponivel` |
| 12 | Admin tenta editar o veículo reservado | `PATCH /veiculos/{id}` | 409 `veiculo_nao_editavel` |
| 13 | Conferir que ele saiu da lista | `GET /veiculos/disponiveis` | o veículo não aparece |
| 14 | Efetivar a compra (no terminal) | `python3 scripts/simular_pagamento.py <codigo_pagamento> aprovado` | 200, `CONCLUIDA`, veículo `VENDIDO` |
| 15 | Ver as compras do cliente | `GET /compras` | 1 compra `CONCLUIDA` |
| 16 | Listar vendidos | `GET /veiculos/vendidos` | o veículo aparece, ordenado por preço |
| 17 | Comprar outro veículo e recusar o pagamento | `simular_pagamento.py <codigo> recusado` | `CANCELADA`, veículo volta para `DISPONIVEL` |
| 18 | Comprar outro veículo e cancelar | `POST /compras/{id}/cancelar` | `CANCELADA`, veículo volta para `DISPONIVEL` |

O arquivo `requisicoes.http` tem a mesma sequência para quem prefere o REST Client do VS Code.

### Etapa 5. Conferir a separação dos dados de clientes

Estes testes mostram, na prática, que o serviço de vendas não tem acesso aos dados de clientes.

```bash
# 1. O serviço de vendas não alcança o banco de clientes (falha de nome ou conexão)
docker compose exec vendas python -c "import socket; socket.create_connection(('identidade-db', 5432), 2)"

# 2. O serviço de identidade alcança o próprio banco (sem erro)
docker compose exec identidade python -c "import socket; socket.create_connection(('identidade-db', 5432), 2); print('conectou')"

# 3. O banco de vendas guarda apenas o identificador do comprador
docker compose exec vendas-db psql -U vendas -d vendas -c "SELECT id, comprador_id, preco, status FROM vendas;"

# 4. O token não carrega dados pessoais (troque <TOKEN> pelo access_token de um cliente)
python3 -c "import base64,json,sys; p=sys.argv[1].split('.')[1]; print(json.dumps(json.loads(base64.urlsafe_b64decode(p+'=='*2)), indent=2))" <TOKEN>
```

O primeiro comando termina com erro, que é o resultado correto. O último mostra só `sub`, `papel`, emissor, audiência e datas, sem nome, e-mail ou CPF.

Ao terminar, derrube o ambiente para liberar a porta 8080.

```bash
make derrubar
```

### Etapa 6. Kubernetes local (kind)

```bash
make kind-subir
kubectl get pods -A -l app.kubernetes.io/part-of=revenda
kubectl get networkpolicy -A
make ponta-a-ponta
```

O `make kind-subir` cria o cluster, constrói e carrega as imagens dos dois serviços, gera os Secrets de cada um, aplica os manifests dos três repositórios e espera tudo ficar pronto. Ele termina com `Plataforma no ar em http://localhost:8080`.

No `kubectl get pods`, os pods aparecem distribuídos em três namespaces (`revenda-identidade`, `revenda-vendas`, `revenda-entrada`), todos em **Running** e com **READY 1/1**. O `make ponta-a-ponta` termina com sucesso, igual à etapa 3.

Para ver os logs com o identificador de cada requisição, use os comandos abaixo.

```bash
kubectl -n revenda-vendas logs deploy/vendas --tail=20
kubectl -n revenda-identidade logs deploy/identidade --tail=20
```

Para remover o cluster, rode `make kind-remover`.

