# Bridge

Bridge consulta roteadores locais e publica dispositivos e sensores via MQTT Discovery. O Home Assistant mostra cada
roteador como um dispositivo, com fabricante, modelo, IPs, firmware, tempo ligado, SSIDs, canais, segurança Wi-Fi,
rede de convidados, DNS, DHCP, estado WAN, parâmetros IPv6 e clientes online
quando o protocolo fornece esses dados. Um dashboard nativo reúne os roteadores e uma lista dos clientes conectados.

## Instalação

1. Copie o exemplo e preencha as credenciais em `.env`.

   ```bash
   cp .env-example .env
   ```

   Repita as variáveis para quantos roteadores quiser. Os índices podem ter lacunas.

   ```dotenv
   BRIDGE_ROUTER_1_HOST=192.168.1.1
   BRIDGE_ROUTER_1_USERNAME=admin
   BRIDGE_ROUTER_1_PASSWORD=sua-senha
   BRIDGE_ROUTER_1_MODEL=AX2
   BRIDGE_ROUTER_1_BRAND=huawei

   BRIDGE_ROUTER_7_HOST=192.168.1.7
   BRIDGE_ROUTER_7_USERNAME=admin
   BRIDGE_ROUTER_7_PASSWORD=outra-senha
   BRIDGE_ROUTER_7_PROTOCOL=openwrt_ubus
   ```

   `MODEL`, `BRAND` e `PROTOCOL` são opcionais quando a descoberta SSDP identifica o modelo com precisão. Se o
   roteador não anuncia o modelo, informe esses campos. O Bridge aceita também o cadastro privado
   `config/routers.local.yaml`, usado quando não há variáveis `BRIDGE_ROUTER_N_HOST`.

2. Inicie o Bridge e o broker MQTT exclusivo na porta `1884`.

   ```bash
   docker-compose up -d --build
   ```

3. Para iniciar também uma instância Home Assistant com o dashboard nativo, use:

   ```bash
   docker-compose --profile review up -d --build
   ```

   Acesse a porta `18123` do servidor e conclua o cadastro do administrador. Em **Configurações → Dispositivos e
   serviços**, adicione a integração **MQTT** com host `broker`, porta `1883`, usuário `bridge` e a senha exibida pelo
   comando abaixo. O dashboard fica em `/bridge-routers/roteadores`. A instância usa a autenticação do Home Assistant.

O broker gera uma senha própria. Para conectar outra instalação do Home Assistant ao broker Bridge, consulte a senha
localmente e configure a integração MQTT com o IP definido em `BRIDGE_MQTT_BIND_IP`, porta `1884` e usuário `bridge`.

```bash
docker-compose run --rm --no-deps --entrypoint cat broker-init /secrets/password
```

Defina `BRIDGE_MQTT_BIND_IP` com o IP do servidor se o Home Assistant estiver em outro equipamento. A instância
Home Assistant incluída no Compose usa o broker interno e o componente `bridge_admin` para assinar controles.
Uma instalação Home Assistant existente pode ser ligada a um único broker MQTT por vez. [Documentação do Home
Assistant](https://www.home-assistant.io/common-tasks/general/integrations/).

O perfil `review` já registra o recurso do card de clientes. Em uma instalação Home Assistant existente, copie
`home_assistant/www/bridge-clients-card.js` para `/config/www/bridge/` e registre
`/local/bridge/bridge-clients-card.js?v=3` como recurso JavaScript do Lovelace para usar o dashboard Bridge.

## Descoberta e compatibilidade

Na inicialização, o Bridge procura gateways que anunciam UPnP/SSDP na rede local e publica os endereços ainda sem
cadastro em `sensor.bridge_discovered_routers`. O Docker do Bridge usa a rede do host no Linux para receber essas
respostas. Roteadores que desativam UPnP, operam em outra sub-rede ou ocultam o modelo precisam de `HOST` e,
quando necessário, `MODEL` e `BRAND` ou `PROTOCOL` no `.env`.

| Protocolo | Leitura validada |
| --- | --- |
| Huawei AX2 | Aparelho físico |
| TP-Link Archer C60 | Aparelho físico, com autenticação TP-Link ID quando configurada |
| TP-Link TL-WR849N | Aparelho físico, após corrigir o endereço local cadastrado |
| MikroTik REST e OpenWrt ubus | Testes com respostas simuladas |

O firmware determina quais dados e controles existem. O Bridge cria sensores somente para os campos suportados pelo
conector do modelo. Os dados coletados ficam indisponíveis quando o roteador está offline. No TL-WR849N, concessões
DHCP não confirmam presença online, portanto seus clientes não entram no card de conectados.

## Controles

Os controles de alteração começam desativados. Para permitir convidados ou bloqueio no AX2, configure
`BRIDGE_READ_ONLY=false` e `BRIDGE_ROUTER_N_CONTROLS_ENABLED=true` para o roteador desejado. O C60 aceita alternar a
rede de convidados. O bloqueio e a liberação de clientes no AX2 usam o MAC informado no campo do dashboard. Os
botões do dashboard exigem conta administradora, confirmação e comandos MQTT assinados. Os adaptadores validam e
releem as alterações. Nenhum teste automatizado envia comandos de escrita aos aparelhos físicos.

O inventário registra primeira observação, conexão atual e eventos de entrada e saída. O card mostra somente
clientes cuja presença foi confirmada na leitura atual, com IP, MAC, nome e roteador. O broker e seus volumes são
independentes do Guardian. O arquivo `.env` e `config/routers.local.yaml` são ignorados pelo Git.

## Testes

```bash
.venv/bin/ruff check src tests home_assistant/custom_components/bridge_admin
.venv/bin/ruff format --check src tests home_assistant/custom_components/bridge_admin
.venv/bin/pytest -q
```
