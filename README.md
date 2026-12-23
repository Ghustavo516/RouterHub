# RoteadorHub

Central para cadastrar roteadores e pontos de acesso de marcas diferentes em uma única interface. O painel usa Angular; a API usa Python/FastAPI. A organização segue a divisão em `core`, `features` e `shared` no frontend e `api`, `core`, `schemas` e `services` no backend, como no SynapseLink.

## Estado atual

- Painel único, responsivo, com temas claro e escuro, telas de visão geral, roteadores, clientes, Wi-Fi, reservas de IP, backups e Home Assistant.
- Cadastro de roteadores por nome, marca, modelo, host, senha e função na rede. Para o Huawei AX2, o usuário interno `admin` é aplicado automaticamente e não aparece no formulário; outras marcas podem exigir usuário.
- Edição e remoção de cadastros, preservando a senha atual quando o campo fica vazio na edição.
- Teste de acesso às portas 80 e 443 do host cadastrado; esse teste confirma somente que a interface responde.
- Conector Huawei AX2 com login SCRAM: usa a senha cifrada no servidor, verifica as assinaturas de resposta e lê IP WAN, tempo ligado, dispositivos ativos, SSIDs, filtros MAC e reservas DHCP. O painel reconecta uma vez a cada roteador ao entrar, recarregar ou usar **Atualizar**; também há conexão manual por equipamento.
- Tela **Todas as funções** com recursos residenciais, empresariais e da central, indicando quais estão operacionais e quais ainda precisam de implementação para o equipamento selecionado.
- Inventário histórico e última leitura de WAN, Wi-Fi, dispositivos e reservas persistidos no mesmo volume Docker. O painel identifica os dados recuperados como última leitura, sem afirmar que o roteador está conectado no momento.
- Controles do Huawei AX2: bloquear ou liberar MAC em ambas as bandas Wi-Fi, renomear clientes, limitar upload e download por cliente e criar, editar ou remover reservas DHCP. Cada comando exige uma sessão autenticada no roteador, recebe confirmação do firmware e faz uma nova leitura para confirmar o resultado.
- Serviço TP-Link com protocolo LuCI cifrado, validado no Archer C60 em modo ponto de acesso: login, clientes ativos, SSIDs, CPU, RAM e estado da rede de convidados. O comando de ativar ou desativar convidados está implementado com leitura de confirmação; seu payload foi testado em isolamento, sem alterar o AP real durante o teste.
- Os serviços `huawei_service.py` e `tplink_service.py` são os pontos de entrada por marca. Cada um traduz a resposta do firmware para o mesmo contrato de dados usado pela API e pelo painel. Hoje cada serviço possui um adaptador de protocolo; outros podem ser adicionados dentro da marca sem criar uma segunda interface.
- Credenciais e cadastros persistidos em `/data` por um volume Docker. A senha de cada roteador é cifrada antes de ser gravada no SQLite; a chave também fica no volume e deve ser protegida junto com ele.
- Exportação e importação dos cadastros, incluindo credenciais, em arquivo cifrado com uma senha escolhida na hora do backup. Importar substitui a lista cadastrada.
- A primeira abertura mostra uma tela para criar o administrador; as próximas mostram uma tela de login antes do painel. A senha da central é salva como hash no banco local. A sessão fica em cookie HTTP-only assinado por 30 dias e sobrevive ao reinício do contêiner.

**O login e a leitura foram validados no Huawei AX2 e no TP-Link Archer C60 deste ambiente.** Os comandos de escrita foram testados contra respostas simuladas do firmware; ainda não foram executados nos equipamentos reais, para evitar alterações na rede em uso durante o teste. O Huawei AX2 ainda não informa CPU e RAM neste conector. A integração com Home Assistant ainda não foi implementada. Outros firmwares da mesma marca podem exigir adaptadores adicionais. A tela de funções marca os recursos ainda não operacionais. Funções ausentes no firmware exigem outro meio técnico disponível na rede.

## Adaptadores por fabricante

O Angular e as rotas HTTP são únicos. `huawei_service.py` concentra as ações Huawei e usa o protocolo SCRAM/API HTTP observado no AX2. `tplink_service.py` concentra as ações TP-Link e usa o protocolo LuCI cifrado observado no Archer C60. O retorno de cada serviço segue os mesmos campos (`clients`, `devices`, `wifiNetworks`, `wanIp`, `cpu`, `memory`, `capabilities`). O painel só habilita uma ação quando o conector confirma a capacidade para aquele equipamento.

Uma marca pode usar protocolos diferentes entre modelos e versões de firmware. Para ampliar a cobertura, adicionamos um adaptador para o protocolo identificado e o registramos no serviço da marca, mantendo a mesma API e a mesma tela. A marca por si só não prova compatibilidade com todos os seus modelos; a autenticação e a leitura precisam ser verificadas em cada família de firmware.

## Executar com Docker

```bash
docker-compose up --build -d
```

Abra `http://127.0.0.1:8787` e crie o primeiro usuário na própria tela inicial. Os roteadores já cadastrados no volume continuam disponíveis depois desse cadastro. O acesso está restrito ao computador local por padrão. Para acessar de outro dispositivo, ajuste o endereço publicado em `docker-compose.yml` e proteja o acesso à aplicação na rede.

O volume `hub_data` mantém `hub.sqlite3` e `master.key` após reinícios e recriações do contêiner. Preserve os dois arquivos juntos se fizer cópia manual do volume. Para portar somente os roteadores cadastrados, use **Backups** no painel e guarde a senha do arquivo exportado. Sem essa senha, o arquivo não pode ser importado.

```bash
docker-compose logs -f hub
docker-compose down
```

`docker-compose down` mantém o volume. `docker-compose down -v` apaga os dados persistidos.

## Desenvolvimento

```bash
cd frontend/roteadorhub-angular
npm ci
npm start
```

```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt
ROTEADORHUB_DATA_DIR=/tmp/roteadorhub-dev \
backend/.venv/bin/uvicorn main:app --app-dir backend --reload --port 8787
```

O build de produção do Angular é servido pelo mesmo processo FastAPI no contêiner. Isso evita um servidor web adicional. A API documentada fica em `/docs`; as rotas de cadastro e backup aceitam o cookie de sessão ou HTTP Basic com o usuário criado na instalação.

Os testes de payload dos controles Huawei podem ser executados com `PYTHONPATH=backend python3 -m unittest discover -s backend/tests -v`.

## Por que SQLite?

SQLite não exige outro serviço ou processo e já está disponível na biblioteca padrão do Python. É um arquivo pequeno no volume Docker, com transações para alterações e importações. JSON seria possível para poucos cadastros, mas exigiria implementar escrita atômica, bloqueio e recuperação de falhas. Podemos trocar o armazenamento depois sem alterar a interface, pois o acesso aos dados está concentrado em `backend/app/services`.

## Estrutura

```text
backend/
  app/api/v1/endpoints/    Rotas HTTP
  app/core/                Configuração e autenticação
  app/schemas/             Contratos de entrada e saída
  app/services/            Persistência e backup
    huawei_service.py       Fachada da marca Huawei
    huawei_ax2.py           Protocolo SCRAM e APIs compatíveis
    tplink_service.py       Fachada da marca TP-Link
    tplink_luci.py          Protocolo cifrado LuCI
frontend/roteadorhub-angular/src/app/
  core/models/             Tipos da aplicação
  core/services/           Comunicação com a API
  features/dashboard/      Interface central
  shared/                  Componentes compartilhados futuros
```
