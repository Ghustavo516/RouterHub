import { HttpClient } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { environment } from '../../../environments/environment';
import { ManagedRouter, Reservation, RouterDiagnostics, RouterConnection, InventoryDevice } from '../models/router.model';

export interface RouterRegistration {
  name: string;
  brand: string;
  model: string;
  host: string;
  username: string;
  password: string;
  role: string;
}

@Injectable({ providedIn: 'root' })
export class RouterService {
  private readonly baseUrl = environment.apiUrl;

  constructor(private readonly http: HttpClient) {}

  sessionStatus(): Promise<{ setupRequired: boolean; authenticated: boolean }> {
    return firstValueFrom(this.http.get<{ setupRequired: boolean; authenticated: boolean }>(`${this.baseUrl}/session/status`));
  }

  setup(username: string, password: string): Promise<void> {
    return firstValueFrom(this.http.post<void>(`${this.baseUrl}/session/setup`, { username, password }));
  }

  login(username: string, password: string): Promise<void> {
    return firstValueFrom(this.http.post<void>(`${this.baseUrl}/session`, { username, password }));
  }

  logout(): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${this.baseUrl}/session`));
  }

  private options() {
    return {};
  }

  list(): Promise<ManagedRouter[]> {
    return firstValueFrom(this.http.get<ManagedRouter[]>(`${this.baseUrl}/routers`, this.options()));
  }

  inventory(): Promise<InventoryDevice[]> {
    return firstValueFrom(this.http.get<InventoryDevice[]>(`${this.baseUrl}/inventory`));
  }

  create(registration: RouterRegistration): Promise<ManagedRouter> {
    return firstValueFrom(this.http.post<ManagedRouter>(`${this.baseUrl}/routers`, registration, this.options()));
  }

  update(id: string, registration: RouterRegistration): Promise<ManagedRouter> {
    return firstValueFrom(this.http.put<ManagedRouter>(
      `${this.baseUrl}/routers/${encodeURIComponent(id)}`,
      { ...registration, password: registration.password || null }, this.options()
    ));
  }

  remove(id: string): Promise<void> {
    return firstValueFrom(this.http.delete<void>(
      `${this.baseUrl}/routers/${encodeURIComponent(id)}`, this.options()
    ));
  }

  diagnostics(id: string): Promise<RouterDiagnostics> {
    return firstValueFrom(this.http.get<RouterDiagnostics>(
      `${this.baseUrl}/routers/${encodeURIComponent(id)}/diagnostics`, this.options()
    ));
  }

  connect(id: string): Promise<RouterConnection> {
    return firstValueFrom(this.http.post<RouterConnection>(
      `${this.baseUrl}/routers/${encodeURIComponent(id)}/connect`, {}, this.options()
    ));
  }

  setDeviceBlocked(routerId: string, mac: string, blocked: boolean): Promise<{ blocked: boolean }> {
    return firstValueFrom(this.http.put<{ blocked: boolean }>(`${this.baseUrl}/routers/${encodeURIComponent(routerId)}/devices/${encodeURIComponent(mac)}/access`, { blocked }));
  }

  renameDevice(routerId: string, mac: string, name: string): Promise<{ name: string }> {
    return firstValueFrom(this.http.put<{ name: string }>(`${this.baseUrl}/routers/${encodeURIComponent(routerId)}/devices/${encodeURIComponent(mac)}/name`, { name }));
  }

  setBandwidth(routerId: string, mac: string, uploadKbps: number, downloadKbps: number): Promise<void> {
    return firstValueFrom(this.http.put<void>(`${this.baseUrl}/routers/${encodeURIComponent(routerId)}/devices/${encodeURIComponent(mac)}/bandwidth`, { uploadKbps, downloadKbps }));
  }

  setGuest(id: string, enabled: boolean): Promise<void> {
    return firstValueFrom(this.http.put<void>(`${this.baseUrl}/routers/${encodeURIComponent(id)}/guest`, { enabled }, this.options()));
  }

  addReservation(reservation: Reservation): Promise<void> {
    return firstValueFrom(this.http.post<void>(`${this.baseUrl}/routers/${encodeURIComponent(reservation.routerId)}/reservations`, reservation));
  }

  updateReservation(reservation: Reservation): Promise<void> {
    return firstValueFrom(this.http.put<void>(`${this.baseUrl}/routers/${encodeURIComponent(reservation.routerId)}/reservations/${encodeURIComponent(reservation.mac)}`, { ip: reservation.ip }));
  }

  removeReservation(reservation: Reservation): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${this.baseUrl}/routers/${encodeURIComponent(reservation.routerId)}/reservations/${encodeURIComponent(reservation.mac)}`));
  }

  exportBackup(passphrase: string): Promise<Record<string, unknown>> {
    return firstValueFrom(this.http.post<Record<string, unknown>>(
      `${this.baseUrl}/backups/export`, { passphrase }, this.options()
    ));
  }

  importBackup(passphrase: string, archive: Record<string, unknown>): Promise<{ routers: number }> {
    return firstValueFrom(this.http.post<{ routers: number }>(
      `${this.baseUrl}/backups/import`, { passphrase, archive }, this.options()
    ));
  }
}
