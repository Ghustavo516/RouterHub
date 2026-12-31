# Operação do Bridge

A instalação, as variáveis de ambiente, a descoberta de roteadores, a compatibilidade e os testes estão descritos
no [README](../README.md).

O dashboard usa somente cartões nativos do Home Assistant. O arquivo é gerado no volume `bridge-dashboard` a cada
inicialização com cartões de informações por roteador configurado e um cartão global de clientes online. Sensores e
dispositivos são publicados por MQTT Discovery. O componente `bridge_admin` registra a ação administrativa que assina
os comandos MQTT executados pelos botões do dashboard.

O cadastro pode ser feito em `.env` com `BRIDGE_ROUTER_N_HOST`, `BRIDGE_ROUTER_N_USERNAME` e
`BRIDGE_ROUTER_N_PASSWORD`, usando qualquer índice positivo. O YAML privado continua aceito para instalações já
configuradas. Ao alterar o cadastro, reinicie o serviço Bridge para atualizar o catálogo e o dashboard.
