import { Page } from '../../core/models/router.model';

export interface HubFeature {
  name: string;
  description: string;
  capability?: string;
  central?: boolean;
  page?: Page;
}

export interface FeatureGroup {
  title: string;
  description: string;
  features: HubFeature[];
}

export const FEATURE_GROUPS: FeatureGroup[] = [
  {
    title: 'Monitoramento', description: 'Estado de todos os equipamentos em um lugar.', features: [
      { name: 'Dispositivos conectados', description: 'Contagem e lista de clientes ativos.', capability: 'Leitura de clientes', page: 'clients' },
      { name: 'IP WAN', description: 'Endereço recebido na conexão de internet.', capability: 'Leitura de WAN', page: 'routers' },
      { name: 'Tempo ligado', description: 'Tempo desde a última inicialização.', capability: 'Leitura de WAN', page: 'routers' },
      { name: 'Uso de CPU e RAM', description: 'Carga e memória disponíveis no Archer C60.', capability: 'Leitura CPU e RAM', page: 'routers' },
      { name: 'Tráfego e velocidade', description: 'Taxas de upload, download e histórico.' },
      { name: 'Qualidade da conexão', description: 'Latência, perda de pacotes e disponibilidade.' },
      { name: 'Teste de portas do host', description: 'Verifica a interface administrativa do roteador.', central: true, page: 'routers' },
    ],
  },
  {
    title: 'Wi-Fi e acesso', description: 'Redes sem fio e políticas dos dispositivos.', features: [
      { name: 'Redes e SSIDs', description: 'Lista de redes ativas no equipamento.', capability: 'Leitura de Wi-Fi', page: 'wifi' },
      { name: 'Rede de convidados', description: 'Ativar ou desativar as bandas de convidados no Archer C60.', capability: 'Convidados', page: 'wifi' },
      { name: 'Canais e potência', description: 'Canal, largura, banda e potência do rádio.' },
      { name: 'Wi-Fi programado', description: 'Horários para ligar ou desligar a rede.' },
      { name: 'Mesh e pontos de acesso', description: 'Topologia, uplink e clientes por AP.' },
      { name: 'Filtro MAC e bloqueio', description: 'Bloquear ou liberar clientes Wi-Fi no Huawei AX2.', capability: 'Bloqueio de clientes', page: 'clients' },
      { name: 'Limite por dispositivo', description: 'Definir upload e download máximos em Kbps no Huawei AX2.', capability: 'Limite de velocidade', page: 'clients' },
      { name: 'WPS e isolamento', description: 'Controle de WPS e isolamento de clientes.' },
      { name: 'Portal de visitantes', description: 'Página de acesso e tempo de sessão.' },
    ],
  },
  {
    title: 'LAN, DHCP e internet', description: 'Endereços, rotas e publicação de serviços.', features: [
      { name: 'Reservas de IP', description: 'Consultar, criar, editar e remover reservas no Huawei AX2.', capability: 'Reservas de IP', page: 'reservations' },
      { name: 'Faixa DHCP e DNS', description: 'Servidor DHCP, concessões e DNS entregue aos clientes.' },
      { name: 'IPv6', description: 'Prefixos, anúncios e endereços IPv6.' },
      { name: 'VLANs e redes', description: 'Separação de redes e portas associadas.' },
      { name: 'Rotas estáticas', description: 'Rotas definidas pelo administrador.' },
      { name: 'Multi-WAN e failover', description: 'Vários links, prioridade e troca automática.' },
      { name: 'NAT e portas', description: 'Redirecionamento, UPnP, DMZ e gatilhos de porta.' },
      { name: 'DDNS', description: 'Nomes dinâmicos para acesso externo.' },
    ],
  },
  {
    title: 'Segurança e recursos empresariais', description: 'Políticas avançadas em uma interface única.', features: [
      { name: 'Firewall', description: 'Regras, serviços permitidos e bloqueios.' },
      { name: 'VPN', description: 'Túneis e acesso remoto conforme o firmware.' },
      { name: 'QoS e prioridade', description: 'Limites e prioridade por dispositivo ou serviço.' },
      { name: 'Controle parental', description: 'Horários e restrições de acesso.' },
      { name: 'RADIUS e 802.1X', description: 'Autenticação corporativa de rede.' },
      { name: 'SNMP e syslog', description: 'Coleta de métricas e logs centralizados.' },
      { name: 'Políticas por grupo', description: 'Regras aplicadas a grupos de dispositivos.' },
      { name: 'Auditoria de mudanças', description: 'Histórico de alterações executadas pela central.' },
    ],
  },
  {
    title: 'Recursos da central', description: 'Funções do RoteadorHub além do painel de cada marca.', features: [
      { name: 'Inventário histórico', description: 'Dispositivos vistos nas últimas leituras, preservados após reinícios.', central: true, page: 'clients' },
      { name: 'Backup cifrado', description: 'Exportar e importar os cadastros e credenciais.', central: true, page: 'backups' },
      { name: 'Busca entre roteadores', description: 'Pesquisar clientes por nome, IP ou MAC.', central: true, page: 'clients' },
      { name: 'Alertas de novos dispositivos', description: 'Avisos quando um MAC aparecer na rede.' },
      { name: 'Histórico de disponibilidade', description: 'Linha do tempo de quedas e recuperações.' },
      { name: 'Home Assistant', description: 'Entidades e ações expostas ao Home Assistant.', page: 'assistant' },
    ],
  },
];
