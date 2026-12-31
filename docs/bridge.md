# Bridge

O serviço consulta roteadores locais, publica estados por MQTT e disponibiliza o painel administrativo no Home
Assistant. A descoberta MQTT agrupa sensores e controles sob o dispositivo do roteador. Clientes Wi-Fi aparecem no
inventário do painel, sem criar dispositivos Home Assistant individuais.

## Executar

```bash
docker-compose -f docker-compose.yml up -d --build
```

O broker Bridge usa a porta externa `1884` e volumes próprios. O broker do guardian na porta `1883` não é
utilizado. O Home Assistant do Bridge usa a porta `18123` quando iniciado pelo perfil `review` do Compose.
O painel fica em `/bridge`.

O cadastro está em `config/routers.local.yaml`. O arquivo é privado, montado como somente leitura e ignorado pelo
Git. Os controles ficam desativados por padrão e só habilitam com
`controls_enabled: true` no roteador e `read_only: false` no cadastro global.
O cadastro local foi habilitado a pedido do administrador. Isso permite executar os controles pelo painel autenticado;
a habilitação não envia comandos de alteração aos aparelhos.

## MQTT e estado

- Uma única descoberta é publicada ao iniciar o serviço; as leituras seguintes atualizam somente estados e
  disponibilidade. Isso evita recriar entidades e alternar registros a cada consulta.
- O Home Assistant mantém três dispositivos Bridge, um por roteador. Um sensor de catálogo sem dispositivo contém
  os dados usados pelo painel.
- O inventário fica nos atributos do sensor de clientes ou concessões DHCP e no tópico `bridge/<id>/attributes`.
  Nenhum cliente é publicado como dispositivo ou entidade MQTT individual.
- O status usa uma conexão TCP com a porta administrativa cadastrada, separada da autenticação. `online` significa
  que o roteador responde nessa porta; as métricas podem continuar indisponíveis se o login falhar.
- O sensor diagnóstico de leitura autenticada mostra `ok` após uma coleta completa e `pending` quando ela falha.
- O serviço detecta quedas e retomadas em cada ciclo. Após falha de autenticação, evita repetir logins até observar
  uma desconexão e o retorno do roteador.
- A mensagem Last Will publica o Bridge como indisponível se o processo perder a conexão com o broker.

O Archer C60 autenticou e retornou clientes, CPU e memória em 30/12/2026.
A suspensão temporária foi removida para retomar a coleta automática.

## Compatibilidade verificada

| Aparelho / protocolo | Estado |
| --- | --- |
| Huawei AX2 | Leitura autenticada validada no aparelho real; controles testados apenas com respostas simuladas. |
| TP-Link TL-WR849N | Login e leitura validados no aparelho real; controles testados apenas com respostas simuladas. |
| TP-Link Archer C60 | Login via TP-Link ID e leitura local de clientes, CPU e memória validados no aparelho. |
| MikroTik REST | Adaptador e leitura validados com mocks; sem roteador físico de teste. |
| OpenWrt ubus | Adaptador e leitura validados com mocks; sem roteador físico de teste. |

O Bridge usa adaptadores por protocolo e modelo. Reconhecer uma marca não significa compatibilidade automática com
todos os aparelhos dessa marca.

## Verificações

```bash
.venv/bin/ruff check src tests home_assistant/custom_components/bridge_admin
.venv/bin/ruff format --check src tests home_assistant/custom_components/bridge_admin
.venv/bin/pytest -q
```

Última validação: `85 passed, 3 skipped`, além de dez testes do painel e cinco do componente Home Assistant.
As três verificações ignoradas são testes de rede opcionais. As portas
administrativas dos três roteadores responderam ao teste TCP; nenhum comando de escrita foi enviado aos aparelhos.

## Histórico, alertas e aprovação

A aba **Histórico e aprovações** mantém primeira/última observação, mudanças de IP/nome, presença,
eventos e aprovação administrativa. O histórico persiste no volume `bridge_bridge-history`.
Aprovar um cliente é uma operação local no Bridge: não permite nem bloqueia tráfego no aparelho.

Notificações nativas do Home Assistant são criadas para clientes novos após o inventário inicial e para quedas
de roteador. Aprovar o cliente encerra sua notificação; o retorno do roteador encerra o alerta de queda.
Os eventos também ficam disponíveis para automações em `bridge/<id-hex>/events` e `bridge_network_event` no HA.
As notificações automáticas não são enviadas por email, aplicativo móvel ou webhook externo.

CSV exporta o inventário exibido; JSON exporta o inventário e os eventos exibidos. Consulte os limites de retenção,
as diferenças entre presença e DHCP e a pesquisa em [recursos e compatibilidade](recursos.md).

## Administração, diagnósticos e agendamentos

Na tela Roteadores, **Reiniciar todos** solicita confirmação digitada `REINICIAR TODOS`.
Cada roteador abre um popup com abas Informação, Wi-Fi, DHCP, DNS, Dispositivos, Diagnóstico e Automações.
O botão vermelho **Solicitar reiniciar** fica no cabeçalho e abre uma segunda confirmação Sim/Não.
O Bridge envia internamente o token `REINICIAR` somente após a confirmação Sim.
O popup conserva sua posição de rolagem ao atualizar dados ou concluir operações.
O grupo é validado integralmente antes de entrar na fila. As solicitações são sequenciais, com o cadastro
`principal` por último. Não são restaurações de fábrica. Os testes de reinicialização usam transportes simulados;
nenhum aparelho foi reiniciado durante o desenvolvimento.

Cada solicitação aceita aguarda um reinício do contador de uptime ou queda seguida de retorno.
Sem evidência em dez minutos, a operação é marcada como não confirmada. Não há repetição automática.
Cliques repetidos durante uma reinicialização pendente retornam a mesma operação, sem duplicá-la.
Uma solicitação aceita pelo aparelho não prova que ele concluiu o boot.

**Carregar Wi-Fi, DHCP e DNS** lê os campos disponíveis sem retornar senhas ao navegador.
AX2 permite SSID, habilitação, ocultação e largura; há também renomeação conjunta das duas bandas.
A aba Wi-Fi do AX2 permite configurar nome, senha e ativação da rede de convidados nas duas bandas.
Quando a senha fica em branco, o adaptador envia o marcador de preservação usado pela interface do fabricante;
se o firmware não devolver esse marcador, a operação é recusada antes da escrita. A senha nunca é relida pelo Bridge.
O formato e a releitura foram testados com respostas simuladas; a alteração real ainda exige validação no aparelho.
A unificação existente é preservada.
WR849N permite SSID, habilitação, ocultação, canal e largura. C60 acrescenta potência por banda e DHCP/DNS.
Canal/largura são validados contra a região anunciada quando disponível. Firmware incompatível falha antes da escrita.
As senhas existentes são preservadas na memória do adaptador; não são publicadas ou persistidas pelo Bridge.
Alterações de configuração são cobertas por testes simulados e releitura obrigatória, sem aplicação na rede real.

Diagnósticos TCP, ping e traceroute usam o roteador cadastrado como destino. A consulta DNS permite um domínio
informado pelo administrador, resolvido pelo sistema do servidor Bridge. São comandos sem shell, com limites de tempo.
TCP mede conexões à porta administrativa; não mede perda ICMP nem velocidade da operadora.

Agendamentos são de execução única, entre um minuto e 30 dias no futuro. Operações permitidas:
rádio WR849N, convidados C60 e AX2, e bloqueio/liberação/limite de banda AX2. O formulário oferece ações por contexto.
A ação e as permissões são revalidadas no horário da execução. Operações mais de cinco minutos atrasadas expiram.
Se o serviço parar após iniciar uma operação, ela é marcada como interrompida ao voltar e não é repetida.
Reinicializações usam a fila específica dos botões e não podem ser criadas como agendamentos comuns.
A fila persiste no mesmo volume do histórico e aparece como entidade do próprio roteador no MQTT.
