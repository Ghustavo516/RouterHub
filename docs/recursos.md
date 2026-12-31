# Recursos e compatibilidade

Pesquisa em documentação oficial, realizada em 30/12/2026. A lista abaixo cobre as famílias pesquisadas;
não é uma certificação de todos os fabricantes, modelos, versões ou licenças existentes.
As funções anunciadas por um fabricante não são automaticamente funções implementadas pelo Bridge.

## Recursos implementados pelo próprio Bridge

- Inventário persistente por roteador e MAC, com primeira e última observação.
- Histórico de entrada, saída e retorno quando a leitura confirma clientes ativos.
- Diferenciação entre clientes ativos e concessões DHCP, que não comprovam conexão.
- Registro de mudanças de nome, endereço IP, bloqueio e reserva quando os campos são fornecidos.
- Detecção de novos clientes após o inventário inicial; o cadastro inicial é rotulado separadamente.
- Aprovação administrativa de clientes. Aprovar não muda firewall, isolamento nem acesso no roteador.
- Contagem de clientes ainda não aprovados para automações Home Assistant.
- Registro de queda e retorno do roteador pela resposta de sua porta administrativa.
- Registro de redução de uptime, que indica reinício do contador; não prova o motivo de uma reinicialização.
- Possíveis conflitos quando dois clientes ativos do mesmo roteador informam o mesmo IP.
- Auditoria de comandos assinados: ação e confirmação/falha, sem parâmetros ou credenciais.
- Eventos MQTT não retidos em `bridge/<id-hex>/events` para automações e notificações no Home Assistant.
- Notificações persistentes Home Assistant para novos clientes e quedas; aprovação/retorno encerram o aviso.
- Exportação CSV do inventário exibido e JSON do histórico e eventos exibidos.
- Painel restrito a administradores, confirmação de senha, expiração e proteção contra replay de comandos.

Dados persistem no volume Docker `bridge_bridge-history`, separado do broker e do guardian.
São mantidos até 2.000 clientes e 500 eventos por roteador. O painel recebe os 300 clientes mais recentes e
100 eventos por roteador, e mostra até 200 eventos combinados. Exportações têm o mesmo recorte exibido.
A retenção limita espaço e tráfego MQTT; não é armazenamento de auditoria imutável nem backup do roteador.

Presença é observada a cada coleta, não em tempo real. Quedas e retornos entre duas coletas podem passar
sem registro. Um MAC pode ser aleatório ou falsificado; aprovação não autentica a identidade física do cliente.
O status online se refere à porta administrativa, não à conectividade da operadora com a Internet.
Histórico anterior à instalação não pode ser reconstruído sem registros fornecidos pelo aparelho.

## Escopo da lista solicitada

| Categoria | Disponível hoje | Ainda não implementado no Bridge |
| --- | --- | --- |
| Rede | Reserva IPv4 AX2; DHCP/DNS C60; leitura IP WAN e concessões | WAN/LAN, IP estático, NAT/PAT, configuração IPv4/IPv6, VLAN, rotas estáticas, modos router/bridge/repetidor/AP, multi-WAN, failover, balanceamento |
| Wi-Fi | SSID, habilitação, ocultação e largura nos três; canal C60/WR849N; potência C60; convidados AX2/C60 | Senha Wi-Fi principal, 6 GHz, isolamento, band steering, beamforming, mesh, roaming, WPA2/WPA3 |
| Dispositivos | MAC/IP/nome, histórico, presença, vínculo ao roteador, bloqueio, nome e limite individual AX2 | Fabricante por OUI, prioridade, consumo individual, RSSI, tempo contínuo de conexão |
| Segurança | Senha administrativa Bridge, aprovação local, desconhecidos por cadastro, auditoria | Firewall, filtro IP, domínios, parental, isolamento, DoS, IDS/IPS, VPN server/client, portas, DMZ, UPnP, DoH/DoT |
| Desempenho | CPU/RAM conforme conector, uptime, TCP/ping/traceroute/DNS, estados e histórico | Velocidade real, tráfego, jitter/perda contínuos, portas físicas, velocidade Ethernet, temperatura, RSSI, interferência, QoS geral, SQM |
| Administração | Painel autenticado, reinicialização individual/grupo, diagnósticos e auditoria | Atualizar firmware, backup/restauração do aparelho, reset, usuários/permissões do aparelho, syslog, data/hora/NTP, SSH/SNMP |
| Integração | Home Assistant, MQTT, eventos, agendamento único, central de múltiplos roteadores | Webhooks externos, teste de Internet por link, reboot por falha e agendamentos recorrentes |

Os controles atuais têm testes simulados; os novos recursos de observação não exigem alterações nos roteadores.
Não existem botões funcionais para operações da coluna "ainda não implementado".
O login local C60 via TP-Link ID foi validado em 30/12/2026, com leitura de clientes, CPU e memória.
Os controles de escrita continuam validados apenas com respostas simuladas.

## Famílias de produtos pesquisadas

| Fabricante / plataforma | Referência de recursos | Situação no Bridge |
| --- | --- | --- |
| Huawei AX2 | Wi-Fi, controle parental, limite por cliente, mesh e interfaces WAN/LAN | Leitura física validada; controles parciais implementados |
| TP-Link Archer C60 | Wi-Fi, convidados, controle de acesso, NAT; variações entre V1/V2/V3 | Conector parcial; login e leitura física validados |
| TP-Link WR849N | Cadastro DHCP, SSID e rádio | Leitura física validada; controles parciais implementados |
| TP-Link Omada | Inventário, autorização e gestão centralizada de clientes | Sem conector Omada |
| Ubiquiti UniFi | Identificação de tráfego/dispositivos, VLAN e isolamento | Sem conector UniFi |
| Cisco Meraki | Inventário, eventos, monitoramento e políticas de clientes | Sem conector Meraki |
| MikroTik RouterOS | Roteamento, firewall, filas, VPN, hotspot e APIs | REST de leitura testado com mocks |
| HPE Aruba Instant On | Gestão de rede, convidados e VLAN | Sem conector Aruba |
| HPE Juniper SRX | Roteamento, NAT, políticas, VPN e telemetria | Sem conector Junos |
| Fortinet FortiGate | Firewall, VPN, SD-WAN e gestão centralizada | Sem conector FortiOS |
| Netgate pfSense | Firewall, VPN, captive portal, roteamento e relatórios | Sem conector pfSense |
| AVM FRITZ!Box | Administração por serviços TR-064 | Sem conector TR-064 |
| ASUS | Dual-WAN com failover e balanceamento em modelos compatíveis | Sem conector ASUS |
| GL.iNet | Multi-WAN, VPN, AdGuard e administração local/nuvem | Sem conector específico GL.iNet |
| NETGEAR Insight / PR60X | Gestão centralizada, dual-WAN, VLAN e VPN | Sem conector Insight |
| OpenWrt | ubus para leitura de sistema e concessões | Adaptador testado com mocks |

Funções de encaminhamento e inspeção precisam de suporte no firmware ou de um gateway pelo qual o tráfego passe.
Um servidor que apenas consulta roteadores não consegue aplicar VLAN, SQM, IDS/IPS ou VPN ao tráfego deles.
Nenhuma mudança de topologia ou instalação de firmware foi feita.

As novas funções de administração e suas limitações estão descritas em [execução e administração](bridge.md).

## Fontes oficiais

- [Huawei AX2](https://consumer.huawei.com/en/routers/ax2/)
- [Especificações AX2](https://consumer.huawei.com/sa-en/routers/ax2/specs/)
- [Archer C60 V2](https://static.tp-link.com/2018/201809/20180917/Archer%20C60%20Datasheet%202.0.pdf)
- [Archer C60 V3](https://static.tp-link.com/2019/201906/20190614/Archer%20C60%28EU%26US%293.0_Datasheet.pdf)
- [Omada: clientes](https://static.tp-link.com/upload/configuration-guides/2023/202303/20230323/%E3%80%90Omada%20SDN%20Controller%E3%80%91Monitor%20and%20Managed%20the%20Clients.pdf)
- [UniFi: identificação](https://help.ui.com/hc/en-us/articles/12570783535383-UniFi-Gateway-Traffic-and-Device-Identification)
- [UniFi: VLAN](https://help.ui.com/hc/en-us/articles/9761080275607-Creating-Virtual-Networks-VLANs)
- [Meraki: eventos](https://documentation.meraki.com/Platform_Management/Dashboard_Administration/Operate_and_Maintain/Monitoring_and_Reporting/Meraki_Event_Log)
- [RouterOS](https://manual.mikrotik.com/docs/introduction/)
- [Aruba Instant On](https://arubanetworking.hpe.com/techdocs/instanton/3.2.1/HPE-Networking-Instant-On-3.2.1-User-Guide-Web-Application-Version.pdf)
- [Juniper SRX](https://www.juniper.net/documentation/us/en/software/junos/srx400-series-configuration-essentials/config-essentials-user-guide-srx4xx/topics/concept/srx4xx-firewall-key-features.html)
- [Fortinet](https://www.fortinet.com/solutions/small-business/firewall)
- [pfSense](https://www.netgate.com/pfsense-features)
- [FRITZ! interfaces](https://fritz.com/en/pages/interfaces)
- [ASUS Dual WAN](https://www.asus.com/support/faq/1011719/)
- [GL.iNet multi-WAN](https://static.gl-inet.com/www/images/products/datasheet/b3000_datasheet_20240102.pdf)
- [NETGEAR PR60X](https://docs.enterprise.netgear.com/en/security/pr60x/user-manual/introduction)
