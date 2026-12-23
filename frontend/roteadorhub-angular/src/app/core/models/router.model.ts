export type Page = 'overview' | 'routers' | 'clients' | 'wifi' | 'reservations' | 'functions' | 'backups' | 'assistant';
export type RouterStatus = 'online' | 'offline' | 'pending';

export interface ManagedRouter {
  id: string;
  name: string;
  brand: string;
  model: string;
  host: string;
  username: string;
  role: string;
  status: RouterStatus;
  clients: number | null;
  cpu: number | null;
  memory: number | null;
  uptime: string;
  wanIp: string;
  guestEnabled: boolean;
  capabilities: string[];
  wifiNetworks?: string[];
  lastReadAt?: string | null;
  snapshot?: RouterConnection['telemetry'] | null;
  connectionStatus?: RouterConnection['status'];
  connectionMessage?: string;
}

export interface RouterDiagnostics {
  reachable: boolean;
  openPorts: number[];
  latencyMs: number | null;
  checkedAt: string;
  message: string;
}

export interface RouterConnection {
  status: 'authenticated' | 'auth_failed' | 'protocol_error' | 'unsupported';
  message: string;
  telemetry?: {
    clients: number | null;
    cpu: number | null;
    memory: number | null;
    uptime: string;
    wanIp: string;
    wifiNetworks: string[];
    guestEnabled: boolean;
    devices: { name: string; ip: string; mac: string; medium: string; uploadLimitKbps: number; downloadLimitKbps: number; bandwidthLimited: boolean }[];
    blockedMacs: string[];
    reservations: { name: string; ip: string; mac: string; enabled: boolean }[];
    capabilities: string[];
  };
}

export interface ClientDevice {
  name: string;
  kind: string;
  ip: string;
  mac: string;
  routerId: string;
  medium: string;
  status: 'online' | 'offline';
  firstSeen?: string;
  lastSeen?: string;
  blocked?: boolean;
  uploadLimitKbps?: number;
  downloadLimitKbps?: number;
  bandwidthLimited?: boolean;
}

export interface InventoryDevice {
  name: string;
  ip: string;
  mac: string;
  medium: string;
  routerId: string;
  active: boolean;
  firstSeen: string;
  lastSeen: string;
}

export interface Reservation {
  name: string;
  mac: string;
  ip: string;
  routerId: string;
  enabled?: boolean;
}
