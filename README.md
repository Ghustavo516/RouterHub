# RouterHub

Um único painel para controlar toda a sua rede local, sem depender da interface de cada fabricante.

## O que é e para que serve

Em redes com mais de um equipamento, cada fabricante costuma exigir um painel, fluxo de login e formato de dados diferente. O **RouterHub** reúne esses equipamentos em um único lugar para:

- Cadastrar, editar e remover roteadores e pontos de acesso (com teste rápido de resposta nas portas 80 e 443).
- Consultar informações consolidadas: IP WAN, tempo ligado, clientes ativos, redes Wi-Fi, reservas de IP e histórico da última leitura.
- Aplicar controles compatíveis por modelo (quando suportados pelo firmware), como bloqueio/liberação de MAC, renomear clientes, limite de banda e reservas DHCP.
- Fazer backup e restauração cifrados do cadastro de roteadores, com autenticação local por usuário e sessão em cookie HTTP-only (30 dias).

## Como usar com Docker (recomendado)

1. Suba o serviço:

```bash
docker-compose up --build -d
```

2. Acesse `http://127.0.0.1:8787` e crie o usuário administrador na primeira abertura.
3. Cadastre seus roteadores na aba correspondente. Por padrão, a publicação fica restrita ao computador local; para expor na rede, ajuste `docker-compose.yml` e proteja o acesso.

Comandos úteis:

```bash
docker-compose logs -f hub
docker-compose down        # mantém os dados no volume
docker-compose down -v     # apaga o volume e os dados persistidos
```

### Persistência e backups

- O volume `hub_data` (`/data`) guarda `hub.sqlite3` (cadastros, histórico e hash do admin) e `master.key` (chave usada para cifrar as senhas dos roteadores). Mantenha os dois arquivos juntos em cópias manuais.
- Em **Backups**, você exporta/importa os cadastros em arquivo cifrado com senha própria (importar substitui a lista atual; sem a senha não há restauração).

## Desenvolvimento local

Frontend (Angular):

```bash
cd frontend/roteadorhub-angular
npm ci
npm start
```

Backend (FastAPI):

```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt
ROTEADORHUB_DATA_DIR=/tmp/roteadorhub-dev \
backend/.venv/bin/uvicorn main:app --app-dir backend --reload --port 8787
```

- Em produção (no contêiner), o próprio FastAPI entrega o build do Angular.
- A documentação interativa da API fica em `/docs` (aceita cookie de sessão ou HTTP Basic).
- Testes unitários dos payloads Huawei:

```bash
PYTHONPATH=backend python3 -m unittest discover -s backend/tests -v
```

## Compatibilidade e estado atual

| Equipamento | Protocolo | Leitura | Escrita / Controles | Limitações conhecidas |
| :--- | :--- | :--- | :--- | :--- |
| **Huawei AX2** | SCRAM / HTTP API | WAN, uptime, clientes, SSIDs, MAC, DHCP | Bloqueio MAC, renomear cliente, limite de banda, DHCP (com confirmação e releitura) | Sem CPU/RAM neste conector |
| **TP-Link Archer C60** *(modo AP)* | LuCI cifrado | Clientes, SSIDs, CPU, RAM, rede de convidados | Toggle de rede de convidados (com leitura de confirmação) | Validado em leitura; comandos de escrita restritos ao escopo acima |

- **Status dos testes:** autenticação e leitura foram validadas nos aparelhos reais; comandos de escrita foram testados contra respostas simuladas para não derrubar ou alterar a rede em produção.
- **Pendentes:** integração com **Home Assistant** ainda não implementada. Use a tela **Todas as funções** para checar o suporte real de cada recurso por modelo.
- **Modo offline:** se o equipamento não responder, o painel exibe a última leitura salva no volume e rotula o dado como histórico (sem fingir conexão ativa).

## Arquitetura em resumo

- **Adaptação por marca**: `huawei_service.py` (adaptador `huawei_ax2.py`) e `tplink_service.py` (adaptador `tplink_luci.py`) convertem respostas de cada firmware para o mesmo contrato (`clients`, `devices`, `wifiNetworks`, `wanIp`, `cpu`, `memory`, `capabilities`).
- **Armazenamento**: SQLite dispensa serviço extra, suporta transações e fica isolado em `backend/app/services`, permitindo trocar o banco sem refazer a interface.

```text
backend/
  app/api/v1/endpoints/    Rotas HTTP
  app/core/                Configuração e autenticação
  app/schemas/             Contratos de entrada e saída
  app/services/            Persistência, backup e serviços/adaptadores por marca
frontend/roteadorhub-angular/src/app/
  core/models/             Tipos da aplicação
  core/services/           Comunicação com a API
  features/dashboard/      Telas e interface principal
  shared/                  Componentes compartilhados
```
