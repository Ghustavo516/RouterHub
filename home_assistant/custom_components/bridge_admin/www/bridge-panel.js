const html = (parts, ...values) => parts.reduce((out, part, i) => out + part + (values[i] ?? ""), "");
const css = (parts) => parts[0];
const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const icon = (name) => html`<ha-icon icon="mdi:${name}"></ha-icon>`;
class BridgeAdminPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.view = "overview";
    this.query = "";
    this.registry = [];
    this.session = null;
    this.expires = 0;
    this.selected = null;
    this.notice = "";
    this.loading = false;
    this.loaded = false;
    this.shadowRoot.addEventListener("click", (event) => this.click(event));
    this.shadowRoot.addEventListener("submit", (event) => {
      event.preventDefault();
      this.submit(event);
    });
    this.shadowRoot.addEventListener("input", (event) => {
      if (event.target.id === "search") {
        this.query = event.target.value;
        this.renderList();
      }
    });
  }
  set hass(value) {
    this._hass = value;
    if (!this.loaded && value.user?.is_admin) {
      this.loaded = true;
      value
        .callWS({ type: "config/entity_registry/list" })
        .then((items) => {
          this.registry = items;
          this.render();
        })
        .catch(() => {
          this.notice = "Não foi possível carregar as entidades.";
          this.render();
        });
    }
    if (!this.shadowRoot.activeElement?.matches("input")) this.render();
  }
  get hass() {
    return this._hass;
  }
  state(id) {
    return this.hass?.states[id];
  }
  entity(unique) {
    return this.registry.find((e) => e.platform === "mqtt" && e.unique_id === unique)?.entity_id;
  }
  value(node, key) {
    const state = this.state(this.entity(`bridge_${node}_${key}`));
    return state && !["unknown", "unavailable"].includes(state.state) ? state.state : null;
  }
  routers() {
    const id = this.entity("bridge_catalog") || "sensor.bridge_router_catalog";
    return this.state(id)?.attributes.routers || [];
  }
  devices() {
    const all = new Map();
    for (const router of this.routers()) {
      const id =
        this.entity(`bridge_${router.node}_connected_devices_count`) ||
        this.entity(`bridge_${router.node}_dhcp_leases_count`);
      for (const d of this.state(id)?.attributes.devices || []) {
        const previous = all.get(d.mac_address);
        const entry = { ...d, router, memberships: previous ? [...previous.memberships, router.name] : [router.name] };
        if (!previous || router.model.toLowerCase() === "ax2") all.set(d.mac_address, entry);
        else previous.memberships.push(router.name);
      }
    }
    return [...all.values()];
  }
  online(router) {
    return this.value(router.node, "status") === "online";
  }
  format(value, unit = "") {
    return value === null || value === undefined ? "—" : esc(value) + unit;
  }
  uptime(node) {
    const n = Number(this.value(node, "uptime_seconds"));
    return n > 0 ? `${Math.floor(n / 86400)}d ${Math.floor((n % 86400) / 3600)}h` : "—";
  }
  async api(path, body) {
    const response = await this.hass.fetchWithAuth(`/api/bridge_admin/${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Bridge-Session": this.session || "" },
      body: JSON.stringify(body),
    });
    let result = {};
    try {
      result = await response.json();
    } catch (_) {}
    if (!response.ok) throw new Error(result.error || "Acesso negado ou operação não confirmada.");
    return result;
  }
  async submit(event) {
    const form = event.target;
    const data = new FormData(form);
    if (form.id === "unlock") {
      const password = data.get("password");
      form.reset();
      this.loading = true;
      this.notice = "";
      this.render();
      try {
        const result = await this.api("unlock", { password });
        this.session = result.session;
        this.expires = Date.now() + result.expires_in * 1000;
      } catch (error) {
        this.notice = error.message;
      }
      this.loading = false;
      this.render();
      return;
    }
    const d = this.selected;
    if (!d) return;
    if (form.id === "name-form")
      await this.action(d.router, "rename_device", { mac: d.mac_address, name: data.get("name") });
    if (form.id === "bandwidth-form")
      await this.action(d.router, "limit_bandwidth", {
        mac: d.mac_address,
        upload_kbps: Number(data.get("upload")),
        download_kbps: Number(data.get("download")),
      });
    if (form.id === "reservation-form")
      await this.action(d.router, d.reserved_ip_address ? "update_ip_reservation" : "reserve_ip_address", {
        mac: d.mac_address,
        ip: data.get("ip"),
      });
    if (form.id === "ssid-form") await this.action(d, "rename_wifi_network", { ssid: data.get("ssid") });
  }
  async action(router, action, parameters = {}) {
    if (this.loading) return;
    if (action !== "refresh" && !router.controls_enabled) {
      this.notice = "Os controles deste roteador estão bloqueados na configuração do Bridge.";
      this.render();
      return;
    }
    this.loading = true;
    this.notice = "Enviando solicitação…";
    this.render();
    try {
      const result = await this.api("action", { node: router.node, action, parameters });
      this.notice = result.success ? "Operação confirmada pelo Bridge." : "A operação não foi confirmada.";
    } catch (error) {
      this.notice = error.message;
    }
    this.loading = false;
    this.render();
  }
  click(event) {
    const el = event.target.closest("[data-action]");
    if (!el) return;
    const action = el.dataset.action;
    if (action === "menu") {
      this.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true }));
      return;
    }
    if (action === "nav") {
      this.view = el.dataset.view;
      this.selected = null;
      this.notice = "";
      this.render();
      return;
    }
    if (action === "lock") {
      this.session = null;
      this.selected = null;
      this.notice = "";
      this.render();
      return;
    }
    if (action === "close") {
      this.selected = null;
      this.render();
      return;
    }
    if (action === "device") {
      this.selected = this.devices().find((d) => d.mac_address === el.dataset.mac);
      this.render();
      return;
    }
    const router = this.routers().find((r) => r.node === el.dataset.node) || this.selected?.router;
    if (!router) return;
    if (action === "refresh") this.action(router, "refresh");
    if (action === "router") {
      this.selected = router;
      this.render();
    }
    if (action === "block" && this.selected?.mac_address)
      this.action(router, this.selected.blocked ? "unblock_device" : "block_device", {
        mac: this.selected.mac_address,
      });
    if (action === "remove-reservation" && this.selected?.mac_address)
      this.action(router, "remove_ip_reservation", { mac: this.selected.mac_address });
    if (action === "guest") this.action(router, "set_guest_network", { enabled: el.dataset.enabled === "true" });
    if (action === "wifi") this.action(router, "set_wifi_enabled", { enabled: el.dataset.enabled === "true" });
  }
  routerCard(router) {
    const online = this.online(router),
      node = router.node;
    const count = this.value(node, "connected_devices_count") ?? this.value(node, "dhcp_leases_count");
    return html`<article class="router-card">
      <div class="card-top">
        <div class="router-symbol">${icon("router-wireless")}</div>
        <span class="pill ${online ? "green" : "amber"}"><i></i>${online ? "Online" : "Indisponível"}</span>
      </div>
      <h3>${esc(router.name)}</h3>
      <p class="muted model">${esc(router.brand)} <span>·</span> ${esc(router.model)}</p>
      <div class="router-metrics">
        <div>
          <strong>${this.format(count)}</strong
          ><span>${this.value(node, "connected_devices_count") !== null ? "clientes ativos" : "concessões DHCP"}</span>
        </div>
        <div><strong>${this.uptime(node)}</strong><span>tempo ligado</span></div>
      </div>
      <div class="card-bottom">
        <span class="lock-label">${this.controlLabel(router)}</span>
        <button class="plain" data-action="router" data-node="${esc(node)}">
          Administrar ${icon("arrow-top-right")}
        </button>
      </div>
    </article>`;
  }
  tableRows() {
    const q = this.query.toLowerCase();
    const rows = this.devices().filter((d) =>
      [d.name, d.ip_address, d.mac_address, ...d.memberships].some((v) =>
        String(v || "")
          .toLowerCase()
          .includes(q),
      ),
    );
    return rows.length
      ? rows
          .map(
            (d) =>
              html`<tr data-action="device" data-mac="${esc(d.mac_address)}">
                <td>
                  <div class="device-name">
                    <span class="device-symbol">${icon("devices")}</span>
                    <div><b>${esc(d.name || "Sem nome")}</b><small>${esc(d.mac_address)}</small></div>
                  </div>
                </td>
                <td class="mono">${esc(d.ip_address || "—")}</td>
                <td>${d.memberships.map((name) => html`<span class="tag">${esc(name)}</span>`).join("")}</td>
                <td>
                  <span class="pill ${d.blocked ? "red" : d.connection_type === "dhcp_lease" ? "neutral" : "green"}"
                    >${this.deviceStatus(d)}</span
                  >
                </td>
                <td class="row-end">${icon("chevron-right")}</td>
              </tr>`,
          )
          .join("")
      : html`<tr>
          <td colspan="5" class="empty">Nenhum dispositivo encontrado.</td>
        </tr>`;
  }
  controlLabel(router) {
    const label = router.controls_enabled ? "Controles habilitados" : "Controles bloqueados";
    const symbol = router.controls_enabled ? "shield-check-outline" : "lock-outline";
    return html`${icon(symbol)}${label}`;
  }
  deviceStatus(device) {
    if (device.blocked) return "Bloqueado";
    return device.connection_type === "dhcp_lease" ? "Concessão DHCP" : "Identificado";
  }
  blockLabel(device) {
    const label = device.blocked ? "Liberar dispositivo" : "Bloquear dispositivo";
    return html`${icon(device.blocked ? "lock-open-outline" : "block-helper")}${label}`;
  }
  lockNotice(router) {
    if (router.controls_enabled) return "";
    return html`<div class="info-box">${icon("lock-outline")} Controles desativados por padrão.</div>`;
  }
  emptyRouters() {
    return html`<div class="empty">Aguardando os roteadores via MQTT.</div>`;
  }
  renderList() {
    const body = this.shadowRoot.querySelector("tbody");
    if (body) body.innerHTML = this.tableRows();
  }
  drawer() {
    const d = this.selected;
    if (!d) return "";
    const router = d.router || d,
      enabled = router.controls_enabled && !this.loading,
      disabled = enabled ? "" : "disabled";
    let content = "";
    if (!d.mac_address) {
      const guest = this.value(router.node, "guest_network_enabled");
      content = html`<div class="detail-grid">
          <div><label>Modelo</label><b>${esc(router.model)}</b></div>
          <div><label>Estado</label><b>${this.online(router) ? "Online" : "Indisponível"}</b></div>
          <div><label>IP WAN</label><b>${this.format(this.value(router.node, "wan_ip_address"))}</b></div>
          <div><label>Tempo ligado</label><b>${this.uptime(router.node)}</b></div>
        </div>
        <button class="primary full" data-action="refresh" data-node="${router.node}" ${this.loading ? "disabled" : ""}>
          ${icon("refresh")} Atualizar dados
        </button>`;
      if (/c60/i.test(router.model))
        content += html`<section class="action-section">
          <h4>Rede de convidados</h4>
          <p>Ative ou desative a rede de visitantes.</p>
          <div class="button-row">
            <button ${disabled} data-action="guest" data-node="${router.node}" data-enabled="true">Ativar</button
            ><button ${disabled} data-action="guest" data-node="${router.node}" data-enabled="false">Desativar</button>
          </div>
        </section>`;
      if (/wr849n/i.test(router.model))
        content += html`<section class="action-section">
          <h4>Rádio Wi-Fi</h4>
          <div class="button-row">
            <button ${disabled} data-action="wifi" data-node="${router.node}" data-enabled="true">Ligar Wi-Fi</button
            ><button ${disabled} data-action="wifi" data-node="${router.node}" data-enabled="false">
              Desligar Wi-Fi
            </button>
          </div>
          <form id="ssid-form">
            <label>Nome da rede</label
            ><input name="ssid" maxlength="32" required placeholder="Nome do Wi-Fi" ${disabled} /><button
              type="submit"
              ${disabled}
            >
              Salvar nome
            </button>
          </form>
        </section>`;
    } else {
      content = html`<div class="detail-grid">
          <div><label>Endereço IP</label><b class="mono">${esc(d.ip_address || "—")}</b></div>
          <div><label>Roteador</label><b>${esc(router.name)}</b></div>
        </div>
        <label>MAC</label>
        <p class="mono">${esc(d.mac_address)}</p>`;
      if (router.model.toLowerCase() === "ax2")
        content += html`<section class="action-section">
            <h4>Acesso à rede</h4>
            <button class="${d.blocked ? "primary" : "danger"} full" data-action="block" ${disabled}>
              ${this.blockLabel(d)}
            </button>
          </section>
          <section class="action-section">
            <form id="name-form">
              <h4>Identificação</h4>
              <label>Nome do dispositivo</label
              ><input name="name" value="${esc(d.name || "")}" maxlength="64" required ${disabled} /><button
                type="submit"
                ${disabled}
              >
                Salvar nome
              </button>
            </form>
          </section>
          <section class="action-section">
            <form id="bandwidth-form">
              <h4>Limite de velocidade</h4>
              <p>Use 0 para remover o limite.</p>
              <div class="detail-grid">
                <div>
                  <label>Upload · kbit/s</label
                  ><input
                    name="upload"
                    type="number"
                    min="0"
                    max="1000000"
                    value="${Number(d.upload_limit_kbps) || 0}"
                    required
                    ${disabled}
                  />
                </div>
                <div>
                  <label>Download · kbit/s</label
                  ><input
                    name="download"
                    type="number"
                    min="0"
                    max="1000000"
                    value="${Number(d.download_limit_kbps) || 0}"
                    required
                    ${disabled}
                  />
                </div>
              </div>
              <button type="submit" ${disabled}>Aplicar limites</button>
            </form>
          </section>
          <section class="action-section">
            <form id="reservation-form">
              <h4>Reserva de endereço</h4>
              <label>IPv4 reservado</label
              ><input
                name="ip"
                value="${esc(d.reserved_ip_address || d.ip_address || "")}"
                required
                placeholder="192.168.3.50"
                ${disabled}
              /><button type="submit" ${disabled}>Salvar reserva</button>
            </form>
            <button class="plain danger-text" data-action="remove-reservation" ${disabled}>Remover reserva</button>
          </section>`;
      else
        content += html`<div class="info-box">
          Os controles deste cliente dependem das funções expostas pelo firmware do roteador.
        </div>`;
    }
    return html`<div class="scrim" data-action="close"></div>
      <aside class="drawer">
        <header>
          <div class="eyebrow">ADMINISTRAÇÃO</div>
          <button class="icon-button" data-action="close">${icon("close")}</button>
        </header>
        <h2>${esc(d.name || router.name || d.mac_address)}</h2>
        <p class="muted">${esc(d.mac_address ? "Dispositivo da rede" : router.model)}</p>
        ${this.lockNotice(router)}${content}
      </aside>`;
  }
  render() {
    if (!this.hass) return;
    const locked = !this.session || this.expires < Date.now(),
      routers = this.routers(),
      devices = this.devices();
    let markup = "";
    if (!this.hass.user?.is_admin)
      markup = html`<div class="gate">
        <div class="gate-card">
          <h1>Acesso restrito</h1>
          <p>Este painel é exclusivo para administradores.</p>
        </div>
      </div>`;
    else if (locked)
      markup = html`<div class="gate">
        <div class="gate-card">
          <div class="brand-mark">${icon("lan")}</div>
          <span class="eyebrow">BRIDGE</span>
          <h1>Entrar</h1>
          <p>Use a senha da sua conta administradora do Home Assistant.</p>
          <form id="unlock">
            <label>Senha do administrador</label
            ><input name="password" type="password" autocomplete="current-password" required autofocus /><button
              class="primary full"
              type="submit"
              ${this.loading ? "disabled" : ""}
            >
              ${this.loading ? "Validando…" : "Entrar"} ${icon("arrow-right")}
            </button>
          </form>
          ${this.notice ? html`<div class="notice">${esc(this.notice)}</div>` : ""}<small
            >${icon("shield-lock-outline")} Sessão protegida · expira em 10 minutos</small
          >
        </div>
      </div>`;
    else
      markup = html`<div class="app">
        <main>
          <header class="page-header">
            <div>
              <div class="eyebrow">BRIDGE</div>
              <h1>
                ${this.view === "devices" ? "Dispositivos" : this.view === "routers" ? "Roteadores" : "Visão geral"}
              </h1>
              <p>Estado e controles dos roteadores.</p>
            </div>
            <button class="icon-button" data-action="lock" title="Bloquear sessão" aria-label="Bloquear sessão">
              ${icon("lock-outline")}
            </button>
          </header>
          <div class="tabs">
            ${[
              ["overview", "view-dashboard-outline", "Visão geral"],
              ["routers", "router-wireless", "Roteadores"],
              ["devices", "devices", "Dispositivos"],
            ]
              .map(
                ([key, ico, label]) =>
                  html`<button data-action="nav" data-view="${key}" class="${this.view === key ? "active" : ""}">
                    ${icon(ico)}${label}
                  </button>`,
              )
              .join("")}
          </div>
          ${this.notice ? html`<div class="notice">${esc(this.notice)}</div>` : ""}
          ${
            this.view === "overview"
              ? html`<section class="stats">
                  <article>
                    <span>Roteadores online</span
                    ><b>${routers.filter((r) => this.online(r)).length}<small>/ ${routers.length}</small></b>
                    <div class="stat-accent green-line"></div>
                  </article>
                  <article>
                    <span>Clientes na rede</span><b>${devices.length}</b>
                    <div class="stat-accent"></div>
                  </article>
                  <article>
                    <span>Clientes bloqueados</span><b>${devices.filter((d) => d.blocked).length}</b>
                    <div class="stat-accent amber-line"></div>
                  </article>
                  <article>
                    <span>Acesso</span><b class="text-stat">Administrador ${icon("shield-check-outline")}</b>
                    <div class="stat-accent green-line"></div>
                  </article>
                </section>`
              : ""
          }
          ${
            this.view !== "devices"
              ? html`<section class="section-head">
                    <h2>Seus roteadores <span>${routers.length}</span></h2>
                    <p>Selecione um equipamento para administrar.</p>
                  </section>
                  <section class="router-grid">
                    ${routers.map((r) => this.routerCard(r)).join("") || this.emptyRouters()}
                  </section>`
              : ""
          }
          ${
            this.view !== "routers"
              ? html`<section class="inventory">
                  <div class="inventory-head">
                    <div>
                      <h2>Dispositivos da rede <span>${devices.length}</span></h2>
                      <p>Selecione um dispositivo para ver detalhes e ações.</p>
                    </div>
                    <div class="search">
                      ${icon("magnify")}<input
                        id="search"
                        placeholder="Buscar nome, IP ou MAC"
                        value="${esc(this.query)}"
                      />
                    </div>
                  </div>
                  <div class="table-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>DISPOSITIVO</th>
                          <th>ENDEREÇO IP</th>
                          <th>ROTEADORES</th>
                          <th>ESTADO</th>
                          <th></th>
                        </tr>
                      </thead>
                      <tbody>
                        ${this.tableRows()}
                      </tbody>
                    </table>
                  </div>
                </section>`
              : ""
          }
          <footer>BRIDGE <span>·</span> Administração local, funções de acordo com o firmware.</footer>
        </main>
        ${this.drawer()}
      </div>`;
    this.shadowRoot.innerHTML = html`<style>
        ${STYLE}</style
      >${markup}`;
  }
}
const STYLE = css`
  :host {
    color-scheme: dark;
    display: block;
    min-height: 100vh;
    font-family:
      -apple-system,
      BlinkMacSystemFont,
      "Segoe UI",
      sans-serif;
    color: #e5ebf6;
    background: #0b1120;
    font-size: 14px;
    --accent: #4f9dff;
  }
  * {
    box-sizing: border-box;
  }
  ha-icon {
    --mdc-icon-size: 20px;
    display: inline-flex;
    vertical-align: middle;
    flex-shrink: 0;
  }
  button,
  input {
    font: inherit;
  }
  button {
    cursor: pointer;
    border: 1px solid #2b3853;
    background: #141e30;
    color: #dce4f3;
    padding: 10px 15px;
    border-radius: 9px;
    font-weight: 600;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    transition:
      background 0.15s,
      box-shadow 0.15s;
  }
  button:hover {
    background: #1b314c;
    border-color: #75b3ff;
  }
  button:disabled {
    cursor: not-allowed;
    opacity: 0.4;
  }
  input {
    width: 100%;
    padding: 12px;
    border: 1px solid #2b3853;
    border-radius: 9px;
    background: #141e30;
    color: #dce4f3;
    outline: none;
    min-width: 0;
  }
  input:focus {
    border-color: #63a9ff;
    box-shadow: 0 0 0 3px #4f9dff24;
  }
  label {
    display: block;
    font-size: 12px;
    font-weight: 600;
    color: #69768c;
    margin: 0 0 8px;
  }
  h1,
  h2,
  h3,
  h4,
  p {
    margin: 0;
  }
  h1 {
    font-size: 32px;
    letter-spacing: -1px;
    font-weight: 750;
  }
  h2 {
    font-size: 19px;
    letter-spacing: -0.4px;
  }
  h3 {
    font-size: 19px;
  }
  h4 {
    font-size: 15px;
    margin-bottom: 10px;
  }
  .muted {
    color: #8490a4;
  }
  .mono {
    font-family: "SFMono-Regular", Consolas, monospace;
    font-size: 12px;
  }
  .eyebrow {
    font-size: 10px;
    letter-spacing: 0.4px;
    font-weight: 600;
    color: #8a95a7;
    margin-bottom: 10px;
  }
  .primary {
    background: #4f9dff;
    color: #fff;
    border-color: #4f9dff;
  }
  .primary:hover {
    background: #2e7fe0;
    color: white;
  }
  .full {
    width: 100%;
  }
  .plain {
    border-color: transparent;
    background: transparent;
  }
  .icon-button {
    border: 0;
    background: transparent;
    padding: 8px;
  }
  .danger {
    background: #3a222a;
    color: #f29a9a;
    border-color: #61303c;
  }
  .danger-text {
    color: #f29a9a;
  }
  .topbar {
    height: 80px;
    padding: 0 42px;
    background: #141e30;
    border-bottom: 1px solid #243047;
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .brand,
  .top-actions {
    display: flex;
    align-items: center;
    gap: 14px;
  }
  .brand strong {
    font-size: 25px;
    letter-spacing: -1px;
  }
  .brand strong span {
    display: block;
    font-size: 8px;
    letter-spacing: 3px;
    color: #99a2b3;
    margin-top: 1px;
  }
  .brand-mark {
    display: flex;
    width: 50px;
    height: 50px;
    border-radius: 15px;
    background: #4f9dff;
    color: #fff;
    align-items: center;
    justify-content: center;
    box-shadow: 0 7px 16px #4f9dff22;
  }
  .brand-mark.small {
    width: 38px;
    height: 38px;
    border-radius: 10px;
  }
  .secure {
    color: #7d899c;
    font-size: 12px;
    display: flex;
    align-items: center;
    gap: 7px;
  }
  .secure ha-icon {
    color: #3ba581;
  }
  main {
    max-width: 1500px;
    margin: auto;
    padding: 36px 42px 20px;
  }
  .page-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 26px;
  }
  .page-header p {
    margin-top: 9px;
    color: #8a94a6;
  }
  .live {
    display: flex;
    align-items: center;
    gap: 7px;
    font-size: 11px;
    color: #778499;
  }
  .live i,
  .pill i {
    height: 6px;
    width: 6px;
    border-radius: 100%;
    background: #39af84;
  }
  .tabs {
    display: flex;
    gap: 8px;
    margin-bottom: 27px;
    border-bottom: 1px solid #243047;
    padding-bottom: 12px;
  }
  .tabs button {
    border: 0;
    background: transparent;
    color: #8590a2;
    padding: 10px 16px;
    font-size: 13px;
  }
  .tabs button.active {
    color: #4f9dff;
    background: #183455;
  }
  .stats {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 18px;
    margin-bottom: 32px;
  }
  .stats article {
    position: relative;
    background: #141e30;
    border: 1px solid #243047;
    border-radius: 13px;
    padding: 21px 23px;
    overflow: hidden;
  }
  .stats article > span {
    color: #8a95a7;
    font-size: 12px;
  }
  .stats b {
    display: block;
    font-size: 32px;
    letter-spacing: -1px;
    margin: 13px 0 3px;
  }
  .stats small {
    font-size: 17px;
    color: #b3bbca;
    letter-spacing: 0;
    margin-left: 6px;
    font-weight: 450;
  }
  .stats b.text-stat {
    font-size: 20px;
    margin-top: 22px;
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .stat-accent {
    position: absolute;
    left: 0;
    bottom: 0;
    height: 3px;
    width: 45%;
    background: #3e8feb;
  }
  .green-line {
    background: #397c69;
  }
  .amber-line {
    background: #9c7942;
  }
  .section-head {
    margin: 0 0 16px;
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .section-head p,
  .inventory-head p {
    color: #9aa4b4;
    font-size: 12px;
  }
  .section-head h2 span,
  .inventory-head h2 span {
    font-size: 11px;
    background: #1c3553;
    color: #a7ccff;
    border-radius: 5px;
    padding: 3px 7px;
    margin-left: 8px;
    vertical-align: middle;
  }
  .router-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 18px;
    margin-bottom: 32px;
  }
  .router-card {
    background: #141e30;
    border: 1px solid #243047;
    border-radius: 14px;
    padding: 23px;
    box-shadow: 0 3px 7px #14213c03;
  }
  .card-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 18px;
  }
  .router-symbol {
    width: 43px;
    height: 43px;
    border-radius: 12px;
    background: #192f4b;
    color: #93c3ff;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 10px;
    font-weight: 650;
    border-radius: 20px;
    padding: 5px 9px;
    white-space: nowrap;
  }
  .green {
    background: #14332d;
    color: #69d3b0;
  }
  .amber {
    background: #382e1e;
    color: #e3b769;
  }
  .amber i {
    background: #d9a44b;
  }
  .red {
    background: #3c2429;
    color: #ed9694;
  }
  .neutral {
    background: #202b40;
    color: #8d98ac;
  }
  .model {
    font-size: 12px;
    margin-top: 7px;
  }
  .model span {
    padding: 0 5px;
  }
  .router-metrics {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 15px;
    border-top: 1px solid #253047;
    border-bottom: 1px solid #253047;
    padding: 20px 0;
    margin-top: 20px;
  }
  .router-metrics strong {
    font-size: 21px;
    display: block;
    font-weight: 650;
    letter-spacing: -0.5px;
  }
  .router-metrics span {
    font-size: 10px;
    color: #9aa4b5;
    display: block;
    margin-top: 5px;
  }
  .card-bottom {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding-top: 15px;
    gap: 8px;
  }
  .lock-label {
    font-size: 9px;
    color: #a2abba;
    display: flex;
    align-items: center;
    gap: 5px;
  }
  .lock-label ha-icon {
    --mdc-icon-size: 12px;
  }
  .card-bottom button {
    font-size: 11px;
    color: #94c1ff;
    padding: 5px 0;
  }
  .card-bottom button ha-icon {
    --mdc-icon-size: 15px;
  }
  .inventory {
    background: #141e30;
    border: 1px solid #243047;
    border-radius: 14px;
    overflow: hidden;
  }
  .inventory-head {
    padding: 24px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 25px;
  }
  .inventory-head p {
    margin-top: 7px;
  }
  .search {
    display: flex;
    align-items: center;
    background: #10192a;
    border: 1px solid #29344b;
    border-radius: 9px;
    padding: 0 11px;
    gap: 7px;
    width: 265px;
    color: #a1aabd;
  }
  .search input {
    background: transparent;
    border: 0;
    box-shadow: none;
    padding: 11px 0;
    font-size: 11px;
  }
  .table-scroll {
    overflow-x: auto;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    text-align: left;
  }
  th {
    font-size: 9px;
    letter-spacing: 1px;
    color: #9ca7b8;
    font-weight: 650;
    background: #10192a;
    padding: 13px 24px;
    border-top: 1px solid #202b40;
    border-bottom: 1px solid #243047;
  }
  td {
    padding: 16px 24px;
    border-bottom: 1px solid #202b40;
    font-size: 12px;
  }
  tr[data-action] {
    cursor: pointer;
  }
  tr[data-action]:hover {
    background: #1c2540;
  }
  .device-name {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .device-symbol {
    background: #222e43;
    color: #9ba7bc;
    width: 35px;
    height: 35px;
    border-radius: 9px;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .device-name b {
    font-size: 12px;
    font-weight: 600;
    display: block;
  }
  .device-name small {
    display: block;
    font-size: 9px;
    letter-spacing: 0.5px;
    color: #a5aebc;
    margin-top: 5px;
  }
  .tag {
    display: inline-block;
    font-size: 9px;
    border: 1px solid #2a4767;
    border-radius: 5px;
    background: #182d46;
    color: #a6c5ed;
    padding: 4px 7px;
    margin-right: 4px;
  }
  .row-end {
    color: #b5bdcc;
  }
  footer {
    text-align: center;
    color: #b4bdcc;
    font-size: 9px;
    letter-spacing: 0.6px;
    padding: 24px 0;
  }
  footer span {
    padding: 0 8px;
  }
  .empty {
    padding: 40px;
    color: #99a4b6;
    text-align: center;
  }
  .notice {
    padding: 13px 17px;
    background: #18314e;
    color: #a3cbff;
    border: 1px solid #2a4b72;
    border-radius: 9px;
    margin-bottom: 20px;
    font-size: 12px;
  }
  .scrim {
    position: fixed;
    inset: 0;
    background: #03071299;
    z-index: 20;
    backdrop-filter: blur(2px);
  }
  .drawer {
    position: fixed;
    right: 0;
    top: 0;
    height: 100vh;
    width: 450px;
    max-width: 95vw;
    background: #141e30;
    z-index: 21;
    padding: 30px;
    overflow-y: auto;
    box-shadow: -15px 0 60px #00000055;
  }
  .drawer header {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .drawer h2 {
    font-size: 24px;
    margin-top: 15px;
  }
  .drawer > .muted {
    margin: 7px 0 25px;
    font-size: 12px;
  }
  .detail-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 16px;
    margin: 20px 0;
  }
  .detail-grid b {
    font-size: 12px;
  }
  .drawer > p.mono {
    margin-bottom: 20px;
  }
  .action-section {
    border-top: 1px solid #26314a;
    padding-top: 22px;
    margin-top: 25px;
  }
  .action-section p {
    font-size: 11px;
    color: #8c99ad;
    margin-bottom: 13px;
  }
  .action-section input {
    margin-bottom: 12px;
  }
  .button-row {
    display: flex;
    gap: 10px;
  }
  .button-row button {
    flex: 1;
  }
  .info-box {
    background: #172d49;
    border: 1px solid #2a496d;
    color: #a9c9ef;
    padding: 13px;
    font-size: 11px;
    line-height: 1.7;
    border-radius: 9px;
    margin: 17px 0;
    display: flex;
    gap: 8px;
  }
  .gate {
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    background: #0b1120;
    padding: 30px;
  }
  .gate-card {
    width: 425px;
    background: #141e30;
    border: 1px solid #29344b;
    border-radius: 22px;
    padding: 40px;
    box-shadow: 0 25px 80px #20497416;
  }
  .gate-card .brand-mark {
    margin-bottom: 28px;
  }
  .gate-card .eyebrow {
    font-size: 8px;
    display: block;
  }
  .gate-card h1 {
    font-size: 29px;
    margin: 13px 0;
  }
  .gate-card p {
    color: #929caf;
    font-size: 13px;
    line-height: 1.8;
    margin-bottom: 25px;
  }
  .gate-card input {
    margin-bottom: 16px;
  }
  .gate-card small {
    display: flex;
    gap: 7px;
    align-items: center;
    color: #a7afbe;
    font-size: 10px;
    margin-top: 25px;
  }
  .gate-card small ha-icon {
    --mdc-icon-size: 14px;
  }
  .gate-card .notice {
    margin: 15px 0 0;
  }
  @media (max-width: 1100px) {
    .router-grid {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
    .stats {
      grid-template-columns: repeat(2, 1fr);
    }
    .card-bottom {
      flex-wrap: wrap;
    }
  }
  @media (max-width: 700px) {
    .topbar {
      padding: 0 15px;
      height: 65px;
    }
    .secure {
      display: none;
    }
    main {
      padding: 25px 16px;
    }
    .page-header {
      align-items: flex-start;
    }
    .live {
      display: none;
    }
    h1 {
      font-size: 27px;
    }
    .router-grid {
      grid-template-columns: 1fr;
    }
    .stats {
      gap: 10px;
    }
    .stats article {
      padding: 17px;
    }
    .stats b {
      font-size: 26px;
    }
    .stats b.text-stat {
      font-size: 17px;
    }
    .tabs {
      gap: 2px;
    }
    .tabs button {
      padding: 10px;
      font-size: 11px;
    }
    .inventory-head {
      align-items: flex-start;
      flex-direction: column;
      padding: 20px;
    }
    .search {
      width: 100%;
    }
    .section-head {
      align-items: flex-start;
      gap: 8px;
      flex-direction: column;
    }
    td,
    th {
      padding: 13px 15px;
    }
    .drawer {
      padding: 24px;
    }
    .gate-card {
      padding: 28px;
    }
    .brand strong {
      font-size: 23px;
    }
  }

  @media (max-width: 700px) {
    .drawer {
      width: 100vw;
      max-width: 100vw;
    }
    .top-actions button {
      min-height: 44px;
    }
    .tabs button {
      min-height: 44px;
      flex: 1;
    }
    .router-card {
      padding: 20px;
    }
    .inventory table,
    .inventory tbody {
      display: block;
      width: 100%;
    }
    .inventory thead {
      display: none;
    }
    .inventory tr[data-action] {
      display: grid;
      grid-template-columns: 1fr auto;
      gap: 12px;
      padding: 17px 16px;
      position: relative;
      border-bottom: 1px solid #26314a;
    }
    .inventory td {
      padding: 0;
      border: 0;
    }
    .inventory td:first-child {
      grid-column: 1 / -1;
      padding-right: 25px;
    }
    .inventory td:nth-child(2) {
      grid-column: 1;
      color: #9caac1;
    }
    .inventory td:nth-child(2)::before {
      content: "IP · ";
      color: #697a96;
    }
    .inventory td:nth-child(3) {
      grid-column: 1 / -1;
      grid-row: 3;
    }
    .inventory td:nth-child(4) {
      grid-column: 2;
      grid-row: 2;
    }
    .inventory td:last-child {
      position: absolute;
      right: 15px;
      top: 23px;
    }
    .device-name b {
      font-size: 14px;
    }
    .device-name small {
      font-size: 10px;
    }
    .action-section button,
    .drawer input {
      min-height: 46px;
    }
    .gate {
      padding: 18px;
    }
  }
`;
customElements.define("bridge-admin-panel", BridgeAdminPanel);
