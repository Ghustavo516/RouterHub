import { CommonModule } from '@angular/common';
import { Component, OnInit, computed, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { HttpErrorResponse } from '@angular/common/http';
import { RouterService } from '../../core/services/router.service';

import { Page, ManagedRouter, ClientDevice, Reservation, RouterDiagnostics, RouterConnection } from '../../core/models/router.model';
import { FEATURE_GROUPS, HubFeature } from './feature-catalog';

@Component({
  selector: 'app-dashboard',
  imports: [CommonModule, FormsModule],
  templateUrl: './dashboard.component.html',
  styleUrl: './dashboard.component.css'
})
export class DashboardComponent implements OnInit {
  constructor(private readonly routerService: RouterService) {}

  readonly nav: { id: Page; text: string; icon: string }[] = [
    { id: 'overview', text: 'Visão geral', icon: '▦' },
    { id: 'routers', text: 'Roteadores', icon: '◈' },
    { id: 'clients', text: 'Dispositivos', icon: '▤' },
    { id: 'wifi', text: 'Redes Wi-Fi', icon: '◉' },
    { id: 'reservations', text: 'Reservas de IP', icon: '⌗' },
    { id: 'functions', text: 'Todas as funções', icon: '▦' },
    { id: 'backups', text: 'Backups', icon: '⇪' },
    { id: 'assistant', text: 'Home Assistant', icon: '⌂' }
  ];

  readonly page = signal<Page>('overview');
  readonly apiOnline = signal(false);
  readonly loading = signal(true);
  readonly routers = signal<ManagedRouter[]>([]);
  readonly clients = signal<ClientDevice[]>([]);
  readonly reservations = signal<Reservation[]>([]);
  readonly selectedRouterId = signal<string | null>(null);
  readonly query = signal('');
  readonly filterRouter = signal('all');
  readonly featureRouterId = signal('');
  readonly featureGroups = FEATURE_GROUPS;
  readonly showAddRouter = signal(false);
  readonly editingRouterId = signal<string | null>(null);
  readonly confirmDeleteId = signal<string | null>(null);
  readonly diagnostics = signal<RouterDiagnostics | null>(null);
  readonly connection = signal<RouterConnection | null>(null);
  readonly checking = signal(false);
  readonly autoConnecting = signal(false);
  readonly showAddReservation = signal(false);
  readonly editingReservation = signal<Reservation | null>(null);
  readonly editingDevice = signal<ClientDevice | null>(null);
  readonly editingBandwidth = signal<ClientDevice | null>(null);
  readonly changingDevice = signal<string | null>(null);
  readonly needsSetup = signal(false);
  readonly authError = signal('');
  readonly backupMode = signal<'export' | 'import' | null>(null);
  readonly notice = signal('');
  readonly saving = signal(false);
  readonly theme = signal<'light' | 'dark'>('light');

  routerForm = { name: '', brand: 'Huawei', model: '', host: '', username: '', password: '', role: 'Roteador' };
  loginForm = { username: '', password: '' };
  setupForm = { username: '', password: '', confirmation: '' };
  backupPassphrase = '';
  backupFile: File | null = null;
  reservationForm = { name: '', mac: '', ip: '', routerId: '' };
  deviceName = '';
  bandwidthForm = { uploadKbps: 0, downloadKbps: 0 };

  readonly title = computed(() => this.nav.find(item => item.id === this.page())?.text ?? 'Visão geral');
  readonly onlineCount = computed(() => this.routers().filter(router => router.status === 'online').length);
  readonly clientCount = computed(() => {
    const counts = this.routers().map(router => router.clients).filter((count): count is number => count !== null);
    if (counts.length) return counts.reduce((total, count) => total + count, 0);
    return this.clients().length ? this.clients().filter(client => client.status === 'online').length : null;
  });
  readonly selectedRouter = computed(() => this.routers().find(router => router.id === this.selectedRouterId()) ?? null);
  readonly filteredClients = computed(() => {
    const text = this.query().trim().toLowerCase();
    return this.clients().filter(client =>
      (this.filterRouter() === 'all' || client.routerId === this.filterRouter()) &&
      (!text || [client.name, client.kind, client.ip, client.mac].some(value => value.toLowerCase().includes(text)))
    );
  });

  async ngOnInit(): Promise<void> {
    const saved = localStorage.getItem('roteadorhub-theme');
    const preferred = saved === 'dark' || saved === 'light'
      ? saved
      : window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    this.setTheme(preferred);
    try {
      const status = await this.routerService.sessionStatus();
      this.needsSetup.set(status.setupRequired);
      if (status.authenticated) await this.refreshAndConnect();
      else this.loading.set(false);
    } catch {
      this.authError.set('Não foi possível acessar o servidor da central.');
      this.loading.set(false);
    }
  }

  toggleTheme(): void {
    this.setTheme(this.theme() === 'light' ? 'dark' : 'light');
  }

  private setTheme(value: 'light' | 'dark'): void {
    this.theme.set(value);
    document.documentElement.classList.toggle('theme-dark', value === 'dark');
    localStorage.setItem('roteadorhub-theme', value);
  }

  async refresh(): Promise<void> {
    this.loading.set(true);
    try {
      const data = await this.routerService.list();
      this.routers.set(data);
      if (!data.some(item => item.id === this.featureRouterId())) this.featureRouterId.set(data[0]?.id ?? '');
      await this.loadInventory();
      this.restoreReservations(data);
      this.apiOnline.set(true);
    } catch {
      this.apiOnline.set(false);
      this.routers.set([]);
      this.clients.set([]);
      this.reservations.set([]);
      try { this.needsSetup.set((await this.routerService.sessionStatus()).setupRequired); } catch { /* servidor indisponível */ }
    } finally {
      this.loading.set(false);
    }
  }

  async refreshAndConnect(): Promise<void> {
    if (this.autoConnecting()) return;
    await this.refresh();
    if (!this.apiOnline() || this.routers().length === 0) return;
    this.autoConnecting.set(true);
    try {
      for (const router of this.routers()) {
        if (!this.apiOnline()) break;
        await this.connectRouter(router.id, true);
      }
    } finally {
      this.autoConnecting.set(false);
    }
  }

  async login(): Promise<void> {
    if (!this.loginForm.username || !this.loginForm.password) {
      this.authError.set('Informe usuário e senha.');
      return;
    }
    try {
      await this.routerService.login(this.loginForm.username, this.loginForm.password);
      await this.refreshAndConnect();
      this.authError.set('');
      this.loginForm.password = '';
    } catch (error) {
      this.authError.set(this.errorDetail(error, 'Usuário ou senha incorretos.'));
    }
  }

  async setup(): Promise<void> {
    const form = this.setupForm;
    if (form.username.trim().length < 3) {
      this.authError.set('O usuário precisa ter pelo menos 3 caracteres.');
      return;
    }
    if (form.password.length < 8) {
      this.authError.set('A senha precisa ter pelo menos 8 caracteres.');
      return;
    }
    if (form.password !== form.confirmation) {
      this.authError.set('As senhas não coincidem.');
      return;
    }
    try {
      await this.routerService.setup(form.username.trim(), form.password);
      this.setupForm = { username: '', password: '', confirmation: '' };
      this.needsSetup.set(false);
      await this.refreshAndConnect();
      this.authError.set('');
    } catch (error) {
      this.authError.set(this.errorDetail(error, 'Não foi possível criar o administrador.'));
    }
  }

  async logout(): Promise<void> {
    await this.routerService.logout();
    this.apiOnline.set(false);
    this.routers.set([]);
    this.clients.set([]);
    this.reservations.set([]);
    this.showAddRouter.set(false);
    this.loginForm.password = '';
  }

  navigate(page: Page): void {
    this.page.set(page);
    this.selectedRouterId.set(null);
  }

  showRouter(id: string): void {
    this.page.set('routers');
    this.selectedRouterId.set(id);
    this.diagnostics.set(null);
    this.connection.set(null);
  }

  openAddRouter(): void {
    this.editingRouterId.set(null);
    this.routerForm = { name: '', brand: 'Huawei', model: '', host: '', username: 'admin', password: '', role: 'Roteador' };
    this.showAddRouter.set(true);
  }

  onBrandChange(brand: string): void {
    if (brand === 'Huawei' || brand === 'TP-Link') this.routerForm.username = 'admin';
    else if (this.routerForm.username === 'admin') this.routerForm.username = '';
  }

  editRouter(router: ManagedRouter): void {
    this.editingRouterId.set(router.id);
    this.routerForm = {
      name: router.name, brand: router.brand, model: router.model, host: router.host,
      username: router.username, password: '', role: router.role
    };
    this.showAddRouter.set(true);
  }

  async removeRouter(): Promise<void> {
    const id = this.confirmDeleteId();
    if (!id) return;
    this.saving.set(true);
    try {
      await this.routerService.remove(id);
      this.confirmDeleteId.set(null);
      this.selectedRouterId.set(null);
      this.diagnostics.set(null);
      this.connection.set(null);
      await this.refresh();
      this.notify('Roteador removido da central.');
    } catch {
      this.notify('Não foi possível remover o roteador.');
    } finally {
      this.saving.set(false);
    }
  }

  async checkRouter(id: string): Promise<void> {
    this.checking.set(true);
    try {
      const result = await this.routerService.diagnostics(id);
      if (this.selectedRouterId() === id) this.diagnostics.set(result);
    } catch {
      this.notify('Não foi possível testar o endereço do roteador.');
    } finally {
      this.checking.set(false);
    }
  }

  async connectRouter(id: string, quiet = false): Promise<void> {
    if (!quiet) {
      this.checking.set(true);
      this.connection.set(null);
    }
    try {
      const result = await this.routerService.connect(id);
      if (this.selectedRouterId() === id) this.connection.set(result);
      this.routers.update(items => items.map(item => item.id === id ? {
        ...item, connectionStatus: result.status, connectionMessage: result.message
      } : item));
      if (result.status === 'authenticated' && result.telemetry) {
        const telemetry = result.telemetry;
        this.routers.update(items => items.map(item => item.id === id ? {
          ...item, status: 'online', clients: telemetry.clients, uptime: telemetry.uptime,
          cpu: telemetry.cpu, memory: telemetry.memory,
          wanIp: telemetry.wanIp, wifiNetworks: telemetry.wifiNetworks,
          guestEnabled: telemetry.guestEnabled, lastReadAt: new Date().toISOString(), snapshot: telemetry,
          capabilities: telemetry.capabilities
        } : item));
        await this.loadInventory();
        this.reservations.update(items => [
          ...items.filter(item => item.routerId !== id),
          ...telemetry.reservations.map(item => ({ name: item.name, mac: item.mac, ip: item.ip, routerId: id, enabled: item.enabled }))
        ]);
      }
      if (!quiet) this.notify(result.message);
    } catch {
      const message = 'Não foi possível concluir o teste de autenticação.';
      if (this.selectedRouterId() === id) this.connection.set({ status: 'protocol_error', message });
      this.routers.update(items => items.map(item => item.id === id ? {
        ...item, connectionStatus: 'protocol_error', connectionMessage: message
      } : item));
      if (!quiet) this.notify(message);
    } finally {
      if (!quiet) this.checking.set(false);
    }
  }

  routerStatusLabel(router: ManagedRouter): string {
    if (router.connectionStatus === 'authenticated') return 'Autenticado';
    if (router.connectionStatus === 'auth_failed') return 'Senha recusada';
    if (router.connectionStatus === 'protocol_error') return 'Falha ao conectar';
    if (router.connectionStatus === 'unsupported') return 'Sem conector';
    return router.lastReadAt ? 'Última leitura' : 'Não verificado';
  }

  routerName(id: string): string {
    return this.routers().find(router => router.id === id)?.name ?? 'Não identificado';
  }

  canControl(routerId: string, capability?: string): boolean {
    const router = this.routers().find(item => item.id === routerId);
    return router?.status === 'online'
      && (!capability || router.capabilities.includes(capability));
  }

  async toggleDeviceAccess(client: ClientDevice): Promise<void> {
    if (!this.canControl(client.routerId, 'Bloqueio de clientes')) return;
    const blocked = !client.blocked;
    if (blocked && !window.confirm(`Bloquear ${client.name} (${client.mac}) no Wi-Fi deste roteador?`)) return;
    this.changingDevice.set(client.mac);
    try {
      await this.routerService.setDeviceBlocked(client.routerId, client.mac, blocked);
      this.clients.update(items => items.map(item => item.routerId === client.routerId && item.mac === client.mac ? { ...item, blocked } : item));
      await this.connectRouter(client.routerId, true);
      this.notify(blocked ? 'Dispositivo bloqueado no Wi-Fi.' : 'Bloqueio removido.');
    } catch (error) {
      this.notify(this.errorDetail(error, 'Não foi possível alterar o acesso do dispositivo.'));
    } finally {
      this.changingDevice.set(null);
    }
  }

  editDevice(client: ClientDevice): void {
    this.editingDevice.set(client);
    this.deviceName = client.name;
  }

  async saveDeviceName(): Promise<void> {
    const client = this.editingDevice();
    const name = this.deviceName.trim();
    if (!client || !name || !this.canControl(client.routerId, 'Renomeação de clientes')) return;
    this.saving.set(true);
    try {
      await this.routerService.renameDevice(client.routerId, client.mac, name);
      this.editingDevice.set(null);
      await this.connectRouter(client.routerId, true);
      this.notify('Nome atualizado no roteador.');
    } catch (error) {
      this.notify(this.errorDetail(error, 'Não foi possível renomear o dispositivo.'));
    } finally {
      this.saving.set(false);
    }
  }

  editBandwidth(client: ClientDevice): void {
    this.editingBandwidth.set(client);
    this.bandwidthForm = {
      uploadKbps: client.bandwidthLimited ? client.uploadLimitKbps ?? 0 : 0,
      downloadKbps: client.bandwidthLimited ? client.downloadLimitKbps ?? 0 : 0
    };
  }

  async saveBandwidth(): Promise<void> {
    const client = this.editingBandwidth();
    if (!client || !this.canControl(client.routerId, 'Limite de velocidade')) return;
    const { uploadKbps, downloadKbps } = this.bandwidthForm;
    if ([uploadKbps, downloadKbps].some(value => !Number.isInteger(value) || value < 0 || value > 1_000_000 || (value > 0 && value < 100))) {
      this.notify('Use 0 para ilimitado ou um valor entre 100 e 1.000.000 Kbps.');
      return;
    }
    this.saving.set(true);
    try {
      await this.routerService.setBandwidth(client.routerId, client.mac, uploadKbps, downloadKbps);
      this.editingBandwidth.set(null);
      await this.connectRouter(client.routerId, true);
      this.notify('Limite de velocidade aplicado no roteador.');
    } catch (error) {
      this.notify(this.errorDetail(error, 'Não foi possível alterar o limite de velocidade.'));
    } finally {
      this.saving.set(false);
    }
  }

  private async loadInventory(): Promise<void> {
    try {
      const devices = await this.routerService.inventory();
      this.clients.set(devices.map(item => {
        const snapshot = this.routers().find(router => router.id === item.routerId)?.snapshot;
        const live = snapshot?.devices.find(device => device.mac.toUpperCase() === item.mac.toUpperCase());
        return {
        name: item.name, ip: item.ip, mac: item.mac, medium: item.medium,
        routerId: item.routerId, kind: 'Dispositivo',
        status: item.active ? 'online' : 'offline',
        firstSeen: item.firstSeen, lastSeen: item.lastSeen,
        blocked: snapshot?.blockedMacs?.includes(item.mac.toUpperCase()) ?? false,
        uploadLimitKbps: live?.uploadLimitKbps ?? 0,
        downloadLimitKbps: live?.downloadLimitKbps ?? 0,
        bandwidthLimited: live?.bandwidthLimited ?? false
      }; }));
    } catch {
      this.clients.set([]);
    }
  }

  private restoreReservations(routers: ManagedRouter[]): void {
    this.reservations.set(routers.flatMap(router =>
      (router.snapshot?.reservations ?? []).map(item => ({
        name: item.name, mac: item.mac, ip: item.ip,
        routerId: router.id, enabled: item.enabled
      }))
    ));
  }

  featureStatus(feature: HubFeature): 'available' | 'verify' | 'pending' {
    if (feature.central) return 'available';
    const router = this.routers().find(item => item.id === this.featureRouterId());
    if (feature.capability && router?.capabilities.includes(feature.capability)) return 'available';
    if (feature.capability && router?.status === 'pending') return 'verify';
    return 'pending';
  }

  openFeature(feature: HubFeature): void {
    if (!feature.page || this.featureStatus(feature) !== 'available') return;
    this.navigate(feature.page);
    if (feature.page === 'routers') this.selectedRouterId.set(this.featureRouterId());
  }

  async addRouter(): Promise<void> {
    const form = this.routerForm;
    form.host = this.normalizedHost(form.host);
    if ((form.brand === 'Huawei' || form.brand === 'TP-Link') && !form.username.trim()) form.username = 'admin';
    if (!form.name.trim() || !this.validHost(form.host) || !form.username.trim() || (!this.editingRouterId() && !form.password)) {
      this.notify('Informe nome, host e senha do roteador. Para outras marcas, informe também o usuário.');
      return;
    }
    if (!this.apiOnline()) {
      this.notify('Entre na central para salvar o roteador.');
      return;
    }
    this.saving.set(true);
    let saved: ManagedRouter;
    try {
      if (this.editingRouterId()) {
        saved = await this.routerService.update(this.editingRouterId()!, form);
      } else {
        saved = await this.routerService.create(form);
      }
    } catch (error) {
      const message = this.errorDetail(error, 'Não foi possível salvar o roteador.');
      if (error instanceof HttpErrorResponse && error.status === 409) {
        const existing = this.routers().find(item => item.host === form.host);
        if (existing) {
          this.showAddRouter.set(false);
          this.showRouter(existing.id);
        }
      }
      this.notify(message);
      this.saving.set(false);
      return;
    }
    const edited = !!this.editingRouterId();
    this.editingRouterId.set(null);
    this.routerForm = { name: '', brand: 'Huawei', model: '', host: '', username: 'admin', password: '', role: 'Roteador' };
    this.showAddRouter.set(false);
    await this.refresh();
    this.page.set('routers');
    this.selectedRouterId.set(saved.id);
    this.diagnostics.set(null);
    this.notify(edited ? 'Cadastro atualizado. Verificando o acesso ao roteador.' : 'Cadastro salvo. Verificando o acesso ao roteador.');
    await this.connectRouter(saved.id);
    this.saving.set(false);
  }

  async toggleGuest(router: ManagedRouter): Promise<void> {
    if (!this.apiOnline()) {
      this.notify('Entre na central para gerenciar este roteador.');
      return;
    }
    try {
      await this.routerService.setGuest(router.id, !router.guestEnabled);
      await this.connectRouter(router.id, true);
      this.notify('Rede de convidados atualizada.');
    } catch (error) {
      this.notify(this.errorDetail(error, 'Não foi possível alterar a rede de convidados.'));
    }
  }

  async addReservation(): Promise<void> {
    const form = this.reservationForm;
    if (!this.validIp(form.ip) || !/^([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}$/.test(form.mac)) {
      this.notify('Informe IPv4 e MAC no formato AA:BB:CC:DD:EE:FF.');
      return;
    }
    if (!this.apiOnline()) {
      this.notify('O backend ainda não está conectado. A reserva não foi salva.');
      return;
    }
    this.saving.set(true);
    try {
      if (this.editingReservation()) await this.routerService.updateReservation(form);
      else await this.routerService.addReservation(form);
      this.showAddReservation.set(false);
      this.editingReservation.set(null);
      await this.connectRouter(form.routerId, true);
      this.notify('Reserva aplicada no servidor DHCP.');
    } catch (error) {
      this.notify(this.errorDetail(error, 'Não foi possível aplicar a reserva ao servidor DHCP.'));
    } finally {
      this.saving.set(false);
    }
  }

  openReservation(reservation?: Reservation): void {
    this.editingReservation.set(reservation ?? null);
    this.reservationForm = reservation
      ? { name: reservation.name, mac: reservation.mac, ip: reservation.ip, routerId: reservation.routerId }
      : { name: '', mac: '', ip: '', routerId: this.routers().find(router => this.canControl(router.id, 'Reservas de IP'))?.id ?? '' };
    this.showAddReservation.set(true);
  }

  async removeReservation(item: Reservation): Promise<void> {
    if (!window.confirm(`Remover a reserva ${item.mac} → ${item.ip} do roteador?`)) return;
    this.saving.set(true);
    try {
      await this.routerService.removeReservation(item);
      await this.connectRouter(item.routerId, true);
      this.notify('Reserva removida do roteador.');
    } catch (error) {
      this.notify(this.errorDetail(error, 'Não foi possível remover a reserva.'));
    } finally {
      this.saving.set(false);
    }
  }

  startExport(): void {
    if (!this.apiOnline()) return;
    this.backupMode.set('export');
  }

  startImport(): void {
    if (!this.apiOnline()) {
      this.notify('Conecte o backend antes de importar um backup.');
      return;
    }
    this.backupMode.set('import');
  }

  onBackupFile(event: Event): void {
    this.backupFile = (event.target as HTMLInputElement).files?.[0] ?? null;
  }

  async runBackup(): Promise<void> {
    if (this.backupPassphrase.length < 12) {
      this.notify('Use uma senha de backup com pelo menos 12 caracteres.');
      return;
    }
    this.saving.set(true);
    try {
      if (this.backupMode() === 'export') {
        const archive = await this.routerService.exportBackup(this.backupPassphrase);
        const blob = new Blob([JSON.stringify(archive, null, 2)], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `roteadorhub-backup-${new Date().toISOString().slice(0, 10)}.json`;
        link.click();
        URL.revokeObjectURL(url);
        this.notify('Backup cifrado exportado.');
      } else {
        if (!this.backupFile || this.backupFile.size > 7_000_000) {
          this.notify('Selecione um arquivo de backup válido.');
          return;
        }
        const archive = JSON.parse(await this.backupFile.text()) as Record<string, unknown>;
        const result = await this.routerService.importBackup(this.backupPassphrase, archive);
        await this.refresh();
        this.notify(`Backup restaurado: ${result.routers} roteador(es).`);
      }
      this.backupMode.set(null);
    } catch {
      this.notify('Falha no backup. Confira a senha e o formato do arquivo.');
    } finally {
      this.backupPassphrase = '';
      this.backupFile = null;
      this.saving.set(false);
    }
  }

  private validHost(value: string): boolean {
    return /^([a-zA-Z0-9.-]+|\[[a-fA-F0-9:]+\])(?::\d{1,5})?$/.test(value.trim());
  }

  private normalizedHost(value: string): string {
    const input = value.trim();
    if (!/^https?:\/\//i.test(input)) return input;
    try {
      return new URL(input).hostname;
    } catch {
      return input;
    }
  }

  private validIp(value: string): boolean {
    const parts = value.split('.');
    return parts.length === 4 && parts.every(part => /^\d{1,3}$/.test(part) && Number(part) <= 255);
  }

  private notify(message: string): void {
    this.notice.set(message);
    setTimeout(() => { if (this.notice() === message) this.notice.set(''); }, 5000);
  }

  private errorDetail(error: unknown, fallback: string): string {
    if (error instanceof HttpErrorResponse) {
      const detail = error.error?.detail;
      if (typeof detail === 'string') return detail;
      if (Array.isArray(detail)) return detail.map(item => item.msg).filter(Boolean).join(' ') || fallback;
      if (error.status === 0) return 'Servidor indisponível. Tente novamente.';
    }
    return fallback;
  }
}
