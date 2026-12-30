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
Git. A configuração exige `read_only: true`; os controles também ficam desativados por padrão e só habilitam com
`controls_enabled: true` no roteador e `read_only: false` no cadastro global.

## MQTT e estado

- Uma única descoberta é publicada ao iniciar o serviço; as leituras seguintes atualizam somente estados e
  disponibilidade. Isso evita recriar entidades e alternar registros a cada consulta.
- O Home Assistant mantém três dispositivos Bridge, um por roteador. Um sensor de catálogo sem dispositivo contém
  os dados usados pelo painel.
- O inventário fica nos atributos do sensor de clientes ou concessões DHCP e no tópico `bridge/<id>/attributes`.
  Nenhum cliente é publicado como dispositivo ou entidade MQTT individual.
- O status usa uma conexão TCP com a porta administrativa cadastrada, separada da autenticação. `online` significa
  que o roteador responde nessa porta; as métricas podem continuar indisponíveis se o login falhar.
- O serviço detecta quedas e retomadas em cada ciclo. Após falha de autenticação, evita repetir logins até observar
  uma desconexão e o retorno do roteador.
- A mensagem Last Will publica o Bridge como indisponível se o processo perder a conexão com o broker.

O Archer C60 continua com tentativas de autenticação suspensas até o serviço observar sua desconexão e retorno,
devido ao bloqueio anterior de login. Enquanto isso, seu status TCP pode aparecer `online`, com métricas indisponíveis.

## Compatibilidade verificada

| Aparelho / protocolo | Estado |
| --- | --- |
| Huawei AX2 | Leitura autenticada validada no aparelho real; controles testados apenas com respostas simuladas. |
| TP-Link TL-WR849N | Login e leitura validados no aparelho real; controles testados apenas com respostas simuladas. |
| TP-Link Archer C60 | Login via TP-Link ID validado; acesso local está suspenso após bloqueio de tentativas. |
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

Última validação: `49 passed, 3 skipped`. As três verificações ignoradas são testes de rede opcionais. As portas
administrativas dos três roteadores responderam ao teste TCP; nenhum comando de escrita foi enviado aos aparelhos.
