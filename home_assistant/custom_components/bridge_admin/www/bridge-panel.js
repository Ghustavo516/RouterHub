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
    this.view = "routers";
    this.query = "";
    this.registry = [];
    this.session = null;
    this.expires = 0;
    this.selected = null;
    this.adminTab = "information";
    this.rebootConfirm = false;
    this.notice = "";
    this.loading = false;
    this.settings = {};
    this.settingsLoading = {};
    this.settingsError = {};
    this.diagnostics = {};
    this.loaded = false;
    this.formDirty = false;
    this.showRebootAll = false;
    this.shadowRoot.addEventListener("click", (event) => this.click(event));
    this.shadowRoot.addEventListener("keydown", (event) => {
      if (event.target.matches?.(".router-card") && ["Enter", " "].includes(event.key)) {
        event.preventDefault();
        this.click(event);
      }
    });
    this.shadowRoot.addEventListener("submit", (event) => {
      event.preventDefault();
      this.submit(event);
    });
    this.shadowRoot.addEventListener("input", (event) => {
      if (event.target.id === "search") {
        this.query = event.target.value;
        this.renderList();
      } else if (event.target.closest("form")?.id !== "unlock") {
        this.formDirty = true;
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
    if (!this.formDirty && !this.shadowRoot.activeElement?.matches("input, select")) this.render();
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
    const state = this.state(this.entity(`bridge_${node}_${key}`) || `sensor.bridge_${node}_${key}`);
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
  routerDevices(router) {
    const id =
      this.entity(`bridge_${router.node}_connected_devices_count`) ||
      this.entity(`bridge_${router.node}_dhcp_leases_count`);
    return (this.state(id)?.attributes.devices || []).map((device) => ({ ...device, router }));
  }
  history(router) {
    const id = this.entity(`bridge_${router.node}_history`) || `sensor.bridge_${router.node}_history`;
    return this.state(id)?.attributes || {};
  }
  knownDevices() {
    return this.routers().flatMap((router) =>
      (this.history(router).devices || []).map((device) => ({ ...device, router })),
    );
  }
  date(value) {
    return value ? esc(new Date(value).toLocaleString("pt-BR")) : "—";
  }
  eventLabel(event) {
    const labels = {
      ip_conflict: "Possível conflito de IP",
      ip_conflict_resolved: "Conflito de IP resolvido",
      baseline_client: "Inventário inicial",
      new_client: "Novo dispositivo",
      client_returned: "Cliente retornou",
      client_left: "Cliente saiu",
      changed_ip_address: "IP alterado",
      changed_name: "Nome alterado",
      changed_blocked: "Bloqueio alterado",
      changed_reserved_ip_address: "Reserva alterada",
      router_online: "Roteador retornou",
      router_offline: "Roteador sem resposta",
      uptime_reset: "Uptime reiniciado",
      client_approved: "Dispositivo aprovado",
      approval_removed: "Aprovação removida",
      command: "Comando administrativo",
    };
    return labels[event.kind] || event.kind;
  }
  exportHistory(format) {
    if (!this.session || this.expires < Date.now() || !this.hass.user?.is_admin) return;
    const rows = this.knownDevices();
    const safe = (value) => {
      const text = String(value ?? "");
      const protectedText = /^[=+@\-\t\r]/.test(text) ? "'" + text : text;
      return '"' + protectedText.replace(/"/g, '""') + '"';
    };
    const data =
      format === "csv"
        ? [
            "Roteador,Nome,MAC,IP,Primeira observação,Última observação,Aprovado,Último estado",
            ...rows.map((d) =>
              [d.router.name, d.name, d.mac_address, d.ip_address, d.first_seen, d.last_seen, d.approved, d.presence]
                .map(safe)
                .join(","),
            ),
          ].join("\r\n")
        : JSON.stringify(
            {
              exported_at: new Date().toISOString(),
              routers: this.routers().map((r) => ({
                name: r.name,
                model: r.model,
                ...this.history(r),
              })),
            },
            null,
            2,
          );
    const url = URL.createObjectURL(
      new Blob([format === "csv" ? "\ufeff" : "", data], {
        type: format === "csv" ? "text/csv;charset=utf-8" : "application/json",
      }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = `bridge-inventario.${format}`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  historyView() {
    const rows = this.knownDevices();
    const events = this.routers()
      .flatMap((router) => (this.history(router).events || []).map((event) => ({ ...event, router })))
      .sort((a, b) => b.at.localeCompare(a.at) || b.id - a.id)
      .slice(0, 200);
    return html`<section class="inventory history-inventory">
        <div class="inventory-head">
          <div>
            <h2>Inventário persistente</h2>
            <p>Aprovação é um registro no Bridge. Não libera nem bloqueia o acesso à rede.</p>
          </div>
          <div class="button-row">
            <button data-action="export" data-format="csv">Exportar CSV</button>
            <button data-action="export" data-format="json">Exportar JSON</button>
          </div>
        </div>
        ${this.routers().some((r) => this.history(r).stale)
          ? '<div class="info-box">Há roteadores com leitura pendente. O último estado é histórico.</div>'
          : ""}
        ${this.routers().some((r) => this.history(r).inventory_truncated)
          ? '<div class="info-box">Exibindo os 300 clientes mais recentes por roteador.</div>'
          : ""}
        <div class="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Dispositivo</th>
                <th>Roteador</th>
                <th>Última observação</th>
                <th>Último estado</th>
                <th>Aprovação</th>
              </tr>
            </thead>
            <tbody>
              ${rows
                .map(
                  (d) =>
                    html`<tr>
                      <td>
                        <b>${esc(d.name || d.mac_address)}</b><br /><small>${esc(d.mac_address)}</small> <br /><small
                          >${esc(d.ip_address || "—")}</small
                        >
                      </td>
                      <td>${esc(d.router.name)}</td>
                      <td>${this.date(d.last_seen)}<br /><small>Primeira: ${this.date(d.first_seen)}</small></td>
                      <td>
                        ${esc(
                          { present: "Presente", absent: "Ausente", observed: "Concessão / observado" }[d.presence],
                        )}
                      </td>
                      <td>
                        <button
                          data-action="approve"
                          data-node="${d.router.node}"
                          data-mac="${esc(d.mac_address)}"
                          data-approved="${d.approved ? "false" : "true"}"
                          ${this.loading ? "disabled" : ""}
                        >
                          ${d.approved ? "Remover aprovação" : "Aprovar dispositivo"}
                        </button>
                      </td>
                    </tr>`,
                )
                .join("") || '<tr><td colspan="5">Aguardando a primeira coleta autenticada.</td></tr>'}
            </tbody>
          </table>
        </div>
      </section>
      <section class="inventory activity history-inventory">
        <div class="inventory-head">
          <div>
            <h2>Atividade da rede</h2>
            <p>Eventos observados pelo Bridge desde o início do histórico.</p>
          </div>
        </div>
        <div class="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Quando</th>
                <th>Roteador</th>
                <th>Evento</th>
                <th>Detalhes</th>
              </tr>
            </thead>
            <tbody>
              ${events
                .map(
                  (e) =>
                    html`<tr>
                      <td>${this.date(e.at)}</td>
                      <td>${esc(e.router.name)}</td>
                      <td>${esc(this.eventLabel(e))}</td>
                      <td>
                        ${esc(e.name || e.mac || e.ip || e.action || "")}
                        ${e.before !== undefined ? html`<br />${esc(e.before)} → ${esc(e.after)}` : ""}
                        ${e.kind === "command" ? (e.success ? " · Confirmado" : " · Não confirmado") : ""}
                      </td>
                    </tr>`,
                )
                .join("") || '<tr><td colspan="4">Nenhum evento registrado.</td></tr>'}
            </tbody>
          </table>
        </div>
      </section>`;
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
  infoGroup(title, items) {
    return html`<section class="info-group"><h3>${esc(title)}</h3><dl>
      ${items
        .map(
          ([label, value]) =>
            html`<div><dt>${esc(label)}</dt><dd>${esc(value === null || value === undefined || value === "" ? "—" : value)}</dd></div>`,
        )
        .join("")}
    </dl></section>`;
  }
  routerInformation(router) {
    const node = router.node;
    const history = this.history(router);
    const settings = this.settings[node] || {};
    const wifiState = this.state(this.entity(`bridge_${node}_wifi_networks_count`) || `sensor.bridge_${node}_wifi_networks_count`);
    const names = wifiState?.attributes.wifi_networks || [settings.wifi_2g?.ssid, settings.wifi_5g?.ssid].filter(Boolean);
    const lastRead = history.collected_at ? new Date(history.collected_at).toLocaleString("pt-BR") : null;
    const status = this.value(node, "collection_status");
    return html`<div class="information-grid">
      ${this.infoGroup("Roteador", [
        ["Estado", this.online(router) ? "Online" : "Indisponível"],
        ["Leitura autenticada", status === "ok" ? "Atualizada" : "Pendente"],
        ["Fabricante", router.brand],
        ["Modelo", router.model],
        ["Firmware", this.value(node, "firmware_version")],
        ["Hardware", this.value(node, "hardware_version")],
        ["Administração", router.controls_enabled ? "Habilitada" : "Somente leitura"],
      ])}
      ${this.infoGroup("Rede", [
        ["Endereço do roteador", router.host ? `${router.host}:${router.port || 80}` : null],
        ["IP WAN", this.value(node, "wan_ip_address")],
        ["Redes Wi-Fi", names.length ? names.join(" · ") : null],
        ["Convidados", settings.guest ? (settings.guest.enabled ? "Ativa" : "Desativada") : null],
        ["Clientes conectados", this.value(node, "connected_devices_count")],
        ["Concessões DHCP", this.value(node, "dhcp_leases_count")],
      ])}
      ${this.infoGroup("Atividade", [
        ["Tempo ligado", this.uptime(node)],
        ["Última leitura", lastRead],
        ["Dispositivos conhecidos", history.known_count],
        ["Aguardando aprovação", history.unapproved_count],
        ["Operações pendentes", this.operations(router).filter((operation) => operation.status === "pending").length],
        ["CPU", this.value(node, "cpu_usage_percent") === null ? null : `${this.value(node, "cpu_usage_percent")}%`],
        ["Memória", this.value(node, "memory_usage_percent") === null ? null : `${this.value(node, "memory_usage_percent")}%`],
      ])}
    </div>`;
  }
  async loadSettings(router) {
    if (!this.hass?.fetchWithAuth || this.settingsLoading[router.node]) return;
    this.settingsLoading[router.node] = true;
    this.settingsError[router.node] = "";
    this.render();
    try {
      const result = await this.api("action", { node: router.node, action: "read_settings", parameters: {} });
      if (!result.success || !result.data) throw new Error("O roteador não retornou as configurações.");
      this.settings[router.node] = result.data;
    } catch (error) {
      this.settingsError[router.node] = error.message;
    } finally {
      delete this.settingsLoading[router.node];
      if (!this.formDirty) this.render();
    }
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
    if (form.id === "reboot-all-form") {
      const router = this.routers()[0];
      if (router) await this.action(router, "reboot_all", { confirmation: data.get("confirmation") });
      this.showRebootAll = false;
      this.render();
      return;
    }
    const d = this.selected;
    if (!d) return;
    const router = d.router || d;
    if (form.id === "dns-form") await this.action(router, "diagnostics", { kind: "dns", name: data.get("name") });
    if (form.id === "wifi-settings") {
      const settings = {};
      for (const [key, value] of data.entries()) {
        settings[key] = ["enabled", "hidden"].includes(key)
          ? value === "on"
          : key === "channel" && value !== "auto"
            ? Number(value)
            : value;
      }
      await this.action(router, "configure_wifi", { band: form.dataset.band, settings });
    }
    if (form.id === "dhcp-settings") {
      const settings = {};
      for (const [key, value] of data.entries())
        settings[key] = key === "enabled" ? value === "on" : key === "lease_minutes" ? Number(value) : value;
      await this.action(router, "configure_dhcp", { settings });
    }
    if (form.id === "guest-settings") {
      const parameters = { ssid: data.get("ssid"), enabled: data.get("enabled") === "on" };
      if (data.get("password")) parameters.password = data.get("password");
      await this.action(router, "configure_guest_network", parameters);
    }
    if (form.id === "schedule-form") {
      const operations = {
        guest_on: ["set_guest_network", { enabled: true }],
        guest_off: ["set_guest_network", { enabled: false }],
        wifi_on: ["set_wifi_enabled", { enabled: true }],
        wifi_off: ["set_wifi_enabled", { enabled: false }],
        block: ["block_device", { mac: d.mac_address }],
        unblock: ["unblock_device", { mac: d.mac_address }],
      };
      const operation = operations[data.get("operation")];
      const when = new Date(data.get("when"));
      if (!operation || Number.isNaN(when.getTime())) {
        this.notice = "Informe a operação e uma data válida.";
        this.render();
        return;
      }
      await this.action(router, "create_schedule", {
        action: operation[0],
        parameters: operation[1],
        execute_at: when.toISOString(),
      });
    }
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
    if (
      !["refresh", "approve_device", "read_settings", "diagnostics", "cancel_schedule"].includes(action) &&
      !router.controls_enabled
    ) {
      this.notice = "Os controles deste roteador estão bloqueados na configuração do Bridge.";
      this.render();
      return;
    }
    this.loading = true;
    this.notice = "Enviando solicitação…";
    this.render();
    try {
      const result = await this.api("action", { node: router.node, action, parameters });
      if (action === "read_settings") this.settings[router.node] = result.data;
      if (action === "set_guest_network" && result.success && this.settings[router.node]?.guest)
        this.settings[router.node].guest.enabled = parameters.enabled;
      if (action === "configure_guest_network" && result.success && this.settings[router.node]?.guest) {
        this.settings[router.node].guest.enabled = parameters.enabled;
        this.settings[router.node].guest.ssid = parameters.ssid;
      }
      if (["configure_wifi", "configure_dhcp"].includes(action) && result.success && this.settings[router.node]) {
        const section = action === "configure_wifi" ? `wifi_${parameters.band}` : "dhcp";
        this.settings[router.node][section] = {
          ...this.settings[router.node][section],
          ...Object.fromEntries(
            Object.entries(parameters.settings).map(([key, value]) => [
              key,
              typeof value === "boolean" ? (value ? "on" : "off") : String(value),
            ]),
          ),
        };
      }
      this.formDirty = false;
      if (
        action === "rename_wifi_network" &&
        /^ax2$/i.test(router.model) &&
        result.success &&
        this.settings[router.node]
      )
        for (const band of ["wifi_2g", "wifi_5g"])
          if (this.settings[router.node][band]) this.settings[router.node][band].ssid = parameters.ssid;
      if (action === "diagnostics") this.diagnostics[router.node] = result.data;
      this.notice =
        (action === "configure_guest_network" && result.success
          ? "O AX2 aceitou a configuração; nome e estado foram relidos. A senha não pode ser relida pelo Bridge."
          : result.data?.message) ||
        (action === "create_schedule"
          ? "Agendamento salvo."
          : result.success
            ? "Operação confirmada pelo Bridge."
            : "A operação não foi confirmada.");
    } catch (error) {
      this.notice = error.message;
    }
    this.loading = false;
    if (action === "reboot") this.rebootConfirm = false;
    this.render();
  }
  click(event) {
    const el = event.target.closest("[data-action]");
    if (!el) return;
    const action = el.dataset.action;
    if (action === "show-reboot-all") {
      this.showRebootAll = !this.showRebootAll;
      this.render();
      return;
    }
    if (action === "admin-tab") {
      this.adminTab = el.dataset.tab;
      this.formDirty = false;
      this.render(true);
      return;
    }
    if (action === "request-reboot") {
      this.rebootConfirm = true;
      this.render();
      return;
    }
    if (action === "cancel-reboot") {
      this.rebootConfirm = false;
      this.render();
      return;
    }
    if (action === "confirm-reboot") {
      const router = this.selected?.router || this.selected;
      if (router && !this.selected?.mac_address) this.action(router, "reboot", { confirmation: "REINICIAR" });
      return;
    }
    if (action === "export") {
      this.exportHistory(el.dataset.format);
      return;
    }
    if (action === "approve") {
      const router = this.routers().find((r) => r.node === el.dataset.node);
      if (router)
        this.action(router, "approve_device", {
          mac: el.dataset.mac,
          approved: el.dataset.approved === "true",
        });
      return;
    }
    if (action === "menu") {
      this.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true }));
      return;
    }
    if (["nav", "close", "router", "device", "lock"].includes(action)) this.formDirty = false;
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
      this.rebootConfirm = false;
      this.render();
      return;
    }
    if (action === "device") {
      const source = this.routers().find((r) => r.node === el.dataset.node);
      this.selected = (source ? this.routerDevices(source) : this.devices()).find((d) => d.mac_address === el.dataset.mac);
      this.render();
      return;
    }
    const router = this.routers().find((r) => r.node === el.dataset.node) || this.selected?.router;
    if (!router) return;
    if (action === "refresh") this.action(router, "refresh");
    if (action === "read-settings") this.action(router, "read_settings");
    if (action === "diagnostic") this.action(router, "diagnostics", { kind: el.dataset.kind });
    if (action === "cancel-schedule") this.action(router, "cancel_schedule", { id: el.dataset.id });
    if (action === "router") {
      this.selected = router;
      this.adminTab = "information";
      this.render();
      void this.loadSettings(router);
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
    return html`<article class="router-card" data-action="router" data-node="${esc(node)}" role="button" tabindex="0">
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
      ${this.operations(router).some((operation) => operation.action === "reboot")
        ? html`<p class="muted">
            Reinicialização:
            ${esc(
              this.operationStatus(this.operations(router).find((operation) => operation.action === "reboot").status),
            )}
          </p>`
        : ""}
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
    const label = router.controls_enabled ? "Administração habilitada" : "Somente leitura";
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
    return html`<div class="info-box">
      ${icon("lock-outline")} Este roteador está em modo somente leitura no cadastro do Bridge.
    </div>`;
  }
  emptyRouters() {
    return html`<div class="empty">Aguardando os roteadores via MQTT.</div>`;
  }
  renderList() {
    const body = this.shadowRoot.querySelector("tbody");
    if (body) body.innerHTML = this.tableRows();
  }
  options(values, selected) {
    return values
      .map(
        ([value, label]) =>
          html`<option value="${esc(value)}" ${String(value) === String(selected) ? "selected" : ""}>
            ${esc(label)}
          </option>`,
      )
      .join("");
  }
  settingsForms(router, disabled, section = "wifi") {
    const sections = this.settings[router.node];
    if (!sections) return "";
    let markup = "";
    for (const band of section === "wifi" ? ["2g", "5g"] : []) {
      const wifi = sections[`wifi_${band}`];
      if (!wifi) continue;
      markup += html`<form id="wifi-settings" data-band="${band}" class="action-section">
        <h4>Wi-Fi ${band === "2g" ? "2,4 GHz" : "5 GHz"}</h4>
        ${"ssid" in wifi
          ? html`<label>Nome da rede</label><input name="ssid" value="${esc(wifi.ssid)}" required ${disabled} />`
          : ""}
        ${[
          ["enabled", "Rede habilitada"],
          ["hidden", "Ocultar SSID"],
        ]
          .map(([key, label]) =>
            key in wifi
              ? html`<label>${label}</label
                  ><select name="${key}" ${disabled}>
                    ${this.options(
                      [
                        ["on", "Sim"],
                        ["off", "Não"],
                      ],
                      wifi[key],
                    )}
                  </select>`
              : "",
          )
          .join("")}
        ${"channel" in wifi
          ? html`<label>Canal (auto ou número)</label
              ><input name="channel" value="${esc(wifi.channel)}" required ${disabled} />`
          : ""}
        ${"width" in wifi
          ? html`<label>Largura do canal</label
              ><select name="width" ${disabled}>
                ${this.options(
                  [
                    ["auto", "Automática"],
                    ["20", "20 MHz"],
                    ["40", "40 MHz"],
                    ...(band === "5g" ? [["80", "80 MHz"]] : []),
                  ],
                  wifi.width,
                )}
              </select>`
          : ""}
        ${"power" in wifi
          ? html`<label>Potência</label
              ><select name="power" ${disabled}>
                ${this.options(
                  [
                    ["low", "Baixa"],
                    ["middle", "Média"],
                    ["high", "Alta"],
                  ],
                  wifi.power,
                )}
              </select>`
          : ""}
        <p>Alterações podem desconectar os clientes desta banda. A senha atual será preservada.</p>
        <button type="submit" ${disabled}>Aplicar nesta banda</button>
      </form>`;
    }
    if (section === "wifi" && /^ax2$/i.test(router.model))
      markup += html`<form id="ssid-form" class="action-section">
        <h4>Nome compartilhado das bandas</h4>
        <p>Aplica o mesmo nome em 2,4 e 5 GHz, preservando as senhas existentes.</p>
        <label>Nome da rede nas duas bandas</label
        ><input name="ssid" required maxlength="32" value="${esc(sections.wifi_2g?.ssid || "")}" ${disabled} />
        <button type="submit" ${disabled}>Renomear as duas bandas</button>
      </form>`;
    const dhcp = sections.dhcp;
    if (dhcp && ["dhcp", "dns"].includes(section))
      markup += html`<form id="dhcp-settings" class="action-section">
        <h4>${section === "dns" ? "DNS do servidor DHCP" : "Servidor DHCP"}</h4>
        ${section === "dhcp" && "enabled" in dhcp
          ? html`<label>Servidor habilitado</label
              ><select name="enabled" ${disabled}>
                ${this.options(
                  [
                    ["on", "Sim"],
                    ["off", "Não"],
                  ],
                  dhcp.enabled,
                )}
              </select>`
          : ""}
        ${[
          ...(section === "dhcp"
            ? [
                ["start", "Início da faixa"],
                ["end", "Fim da faixa"],
                ["lease_minutes", "Concessão em minutos"],
                ["gateway", "Gateway"],
              ]
            : [
                ["dns_primary", "DNS primário"],
                ["dns_secondary", "DNS secundário"],
              ]),
        ]
          .map(([key, label]) =>
            key in dhcp
              ? html`<label>${label}</label
                  ><input
                    name="${key}"
                    type="${key === "lease_minutes" ? "number" : "text"}"
                    value="${esc(dhcp[key])}"
                    ${disabled}
                  />`
              : "",
          )
          .join("")}
        <p>Uma configuração incorreta pode interromper a distribuição de endereços na rede.</p>
        <button type="submit" ${disabled}>Aplicar DHCP e DNS</button>
      </form>`;
    return markup || '<div class="info-box">Estas seções não estão disponíveis no modo atual do roteador.</div>';
  }
  operationStatus(status) {
    return (
      {
        pending: "Pendente",
        running: "Em execução",
        cancelled: "Cancelada",
        expired: "Expirada",
        accepted: "Solicitada; aguardando retorno",
        unconfirmed: "Retorno não confirmado",
        succeeded: "Confirmada",
        failed: "Falhou",
        interrupted: "Interrompida",
      }[status] || status
    );
  }
  rebootGroup() {
    if (!this.showRebootAll) return "";
    const disabled = this.loading || this.routers().some((r) => !r.controls_enabled) ? "disabled" : "";
    return html`<form id="reboot-all-form" class="info-box reboot-group">
      <div>
        <h2>Reiniciar todos os roteadores</h2>
        <p>
          Interrompe as conexões dos equipamentos cadastrados. As solicitações são enviadas em sequência.
          O cadastro principal fica por último.
        </p>
        <label>Digite REINICIAR TODOS para confirmar</label>
        <input name="confirmation" pattern="REINICIAR TODOS" required ${disabled} />
        <button class="danger" type="submit" ${disabled}>Confirmar reinicialização de todos</button>
      </div>
    </form>`;
  }
  operations(router) {
    const id = this.entity(`bridge_${router.node}_operations`) || `sensor.bridge_${router.node}_operations`;
    return this.state(id)?.attributes.operations || [];
  }
  administration(d, section = "information") {
    const router = d.router || d;
    const disabled = router.controls_enabled && !this.loading ? "" : "disabled";
    const c60 = /c60/i.test(router.model),
      wr = /wr849n/i.test(router.model);
    const choices =
      d.mac_address && /^ax2$/i.test(router.model)
        ? [
            ["block", "Bloquear dispositivo"],
            ["unblock", "Liberar dispositivo"],
          ]
        : !d.mac_address && (c60 || /^ax2$/i.test(router.model))
          ? [
              ["guest_on", "Ativar convidados"],
              ["guest_off", "Desativar convidados"],
            ]
          : !d.mac_address && wr
            ? [
                ["wifi_on", "Ligar Wi-Fi"],
                ["wifi_off", "Desligar Wi-Fi"],
              ]
            : [];
    let markup = "";
    if (!d.mac_address && section === "diagnostics") {
      markup += html`<section class="action-section">
        <h4>Diagnóstico do roteador</h4>
        <div class="button-row">
          ${[
            ["tcp", "Latência TCP"],
            ["ping", "Ping"],
            ["traceroute", "Traceroute"],
            ["dns", "DNS"],
          ]
            .map(
              ([key, label]) =>
                html`<button
                  data-action="diagnostic"
                  data-node="${router.node}"
                  data-kind="${key}"
                  ${this.loading ? "disabled" : ""}
                >
                  ${label}
                </button>`,
            )
            .join("")}
        </div>
      </section>`;
      markup += html`<form id="dns-form">
        <label>Resolver domínio no servidor Bridge</label>
        <input name="name" placeholder="example.com" required maxlength="253" />
        <button type="submit" ${this.loading ? "disabled" : ""}>Consultar DNS</button>
      </form>`;
      const result = this.diagnostics[router.node];
      if (result)
        markup += html`<pre class="diagnostic-output">
${esc(
            result.output ||
              `Média: ${result.average_ms ?? "—"} ms\nVariação: ${result.variation_ms ?? "—"} ms\n` +
                `Conexões que falharam: ${result.failed_percent}%\n${result.scope}`,
          )}</pre
        >`;
    }
    if (!d.mac_address && ["wifi", "dhcp", "dns"].includes(section))
      markup += this.settingsLoading[router.node]
        ? html`<p class="muted">Lendo configurações do roteador…</p>`
        : this.settingsError[router.node]
          ? html`<div class="info-box">${esc(this.settingsError[router.node])}</div>`
          : this.settingsForms(router, disabled, section);
    if (choices.length && (section === "automation" || d.mac_address))
      markup += html`<form id="schedule-form" class="action-section">
        <h4>Agendar operação</h4>
        <label>Operação</label
        ><select name="operation" ${disabled}>
          ${this.options(choices, choices[0][0])}
        </select>
        <label>Data e hora neste dispositivo</label><input name="when" type="datetime-local" required ${disabled} />
        <p>Execução única, entre um minuto e 30 dias no futuro. Não haverá repetição automática.</p>
        <button type="submit" ${disabled}>Agendar</button>
      </form>`;
    const operations = this.operations(router);
    if (operations.length && section === "automation")
      markup += html`<section class="action-section">
        <h4>Operações deste roteador</h4>
        ${operations
          .map(
            (op) =>
              html`<div class="scheduled-operation">
                <b
                  >${esc(
                    {
                      set_wifi_enabled: "Rádio Wi-Fi",
                      set_guest_network: "Rede de convidados",
                      block_device: "Bloquear cliente",
                      unblock_device: "Liberar cliente",
                      limit_bandwidth: "Limitar banda",
                      reboot: "Reinicialização",
                    }[op.action] || op.action,
                  )}</b
                ><small
                  >${typeof op.parameters?.enabled === "boolean"
                    ? op.parameters.enabled
                      ? "Ativar · "
                      : "Desativar · "
                    : ""}
                  ${esc(op.parameters?.mac || "")} ${this.date(op.execute_at)} ·
                  ${esc(this.operationStatus(op.status))}</small
                >
                ${op.status === "pending"
                  ? html`<button
                      data-action="cancel-schedule"
                      data-node="${router.node}"
                      data-id="${esc(op.id)}"
                      ${this.loading ? "disabled" : ""}
                    >
                      Cancelar
                    </button>`
                  : ""}
                <p>${esc(op.detail || "")}</p>
              </div>`,
          )
          .join("")}
      </section>`;
    return markup;
  }
  drawer() {
    const d = this.selected;
    if (!d) return "";
    const router = d.router || d,
      enabled = router.controls_enabled && !this.loading,
      disabled = enabled ? "" : "disabled";
    let content = "";
    if (!d.mac_address && this.adminTab === "information") {
      content = html`${this.routerInformation(router)}
        ${this.value(router.node, "collection_status") === "pending"
          ? html`<div class="info-box">
              O roteador responde na rede, mas a leitura autenticada está pendente. Os controles dependem desse acesso.
            </div>`
          : ""}
        <button class="plain" data-action="refresh" data-node="${router.node}" ${this.loading ? "disabled" : ""}>
          ${icon("refresh")} Atualizar
        </button>`;
    }
    if (!d.mac_address && this.adminTab === "wifi") {
      if (/c60/i.test(router.model) || /^ax2$/i.test(router.model))
        content += html`<section class="action-section">
          <h4>Rede de convidados</h4>
          <p>
            Ative ou desative a rede de visitantes.
            ${this.settings[router.node]?.guest
              ? `Estado atual: ${this.settings[router.node].guest.enabled ? "ativa" : "desativada"}.`
              : ""}
          </p>
          <div class="button-row">
            <button ${disabled} data-action="guest" data-node="${router.node}" data-enabled="true">Ativar</button
            ><button ${disabled} data-action="guest" data-node="${router.node}" data-enabled="false">Desativar</button>
          </div>
        </section>`;
      if (/^ax2$/i.test(router.model) && this.settings[router.node]?.guest?.ssid)
        content += html`<form id="guest-settings" class="action-section">
          <h4>Configurar rede de convidados</h4>
          <label>Nome da rede</label>
          <input
            name="ssid"
            value="${esc(this.settings[router.node].guest.ssid)}"
            maxlength="32"
            required
            ${disabled}
          />
          <label>Senha nova</label>
          <input
            name="password"
            type="password"
            minlength="8"
            maxlength="63"
            autocomplete="new-password"
            placeholder="Deixe vazio para preservar a senha atual"
            ${disabled}
          />
          <label>Estado após salvar</label>
          <select name="enabled" ${disabled}>
            ${this.options(
              [
                ["on", "Ativa"],
                ["off", "Desativada"],
              ],
              this.settings[router.node].guest.enabled ? "on" : "off",
            )}
          </select>
          <p>O mesmo nome e a mesma senha serão usados em 2,4 e 5 GHz.</p>
          <button type="submit" ${disabled}>Salvar rede de convidados</button>
        </form>`;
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
    }
    if (!d.mac_address && this.adminTab === "devices") {
      const clients = this.routerDevices(router);
      content += html`<section class="device-section">
        <h3>Clientes deste roteador <span class="muted">${clients.length}</span></h3>
        <p class="muted">${this.value(router.node, "connected_devices_count") === null
          ? "Concessões DHCP observadas; a presença online não é confirmada por este aparelho."
          : "Clientes informados pelo roteador na última leitura."}</p>
        <div class="client-list">
          ${clients
            .map(
              (client) =>
                html`<button class="client-row" data-action="device" data-node="${esc(router.node)}"
                  data-mac="${esc(client.mac_address)}">
                  <span
                    ><b>${esc(client.name || client.mac_address)}</b>
                    <small>${esc(client.ip_address || "Sem endereço IP")} · ${esc(client.mac_address)}</small></span
                  >${icon("chevron-right")}
                </button>`,
            )
            .join("") || '<p class="muted">Inventário ainda não disponível.</p>'}
        </div>
      </section>`;
    }
    if (d.mac_address) {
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
    const tabs = [
      ["information", "Informação"],
      ["wifi", "Wi-Fi"],
      ["dhcp", "DHCP"],
      ["dns", "DNS"],
      ["devices", "Dispositivos"],
      ["diagnostics", "Diagnóstico do roteador"],
      ["automation", "Automações"],
    ];
    return html`<div class="scrim" data-action="close"></div>
      <section class="admin-dialog" role="dialog" aria-modal="true" aria-label="Administrar ${esc(router.name)}">
        <header class="admin-header">
          <button class="icon-button" data-action="close" aria-label="Fechar">${icon("close")}</button>
          <div>
            <h2>${esc(d.name || router.name || d.mac_address)}</h2>
            <p class="muted">${esc(d.mac_address ? "Dispositivo da rede" : router.model)}</p>
          </div>
          ${!d.mac_address
            ? html`<button class="danger admin-reboot" data-action="request-reboot" ${disabled}>
                Solicitar reiniciar
              </button>`
            : ""}
        </header>
        ${!d.mac_address
          ? html`<nav class="admin-tabs" aria-label="Áreas do roteador">
              ${tabs
                .map(
                  ([key, label]) =>
                    html`<button
                      data-action="admin-tab"
                      data-tab="${key}"
                      class="${this.adminTab === key ? "active" : ""}"
                      aria-current="${this.adminTab === key ? "page" : "false"}"
                    >
                      ${label}
                    </button>`,
                )
                .join("")}
            </nav>`
          : ""}
        <div class="admin-body" data-scroll-area>
          ${d.mac_address
            ? html`<button class="plain" data-action="router" data-node="${esc(router.node)}">
                ${icon("arrow-left")} ${esc(router.name)}
              </button>`
            : ""}
          ${this.lockNotice(router)}${content}${this.administration(d, this.adminTab)}
        </div>
      </section>
      ${this.rebootConfirm
        ? html`<div class="confirm-scrim"></div>
            <section class="confirm-dialog" role="alertdialog" aria-modal="true"
              aria-label="Confirmar reinicialização">
              <h2>Reiniciar ${esc(router.name)}?</h2>
              <p>Os dispositivos vão perder a conexão durante o reinício. As configurações serão preservadas.</p>
              <div class="button-row">
                <button data-action="cancel-reboot" ${this.loading ? "disabled" : ""}>Não</button>
                <button class="danger" data-action="confirm-reboot" ${this.loading ? "disabled" : ""}>
                  Sim, reiniciar
                </button>
              </div>
            </section>`
        : ""}`;
  }
  render(resetDialogScroll = false) {
    if (!this.hass) return;
    const previousScroll = resetDialogScroll
      ? 0
      : this.shadowRoot.querySelector?.("[data-scroll-area]")?.scrollTop || 0;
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
              <h1>
                ${this.view === "history" ? "Histórico" : this.view === "devices" ? "Dispositivos" : "Roteadores"}
              </h1>
              <p>${routers.filter((r) => this.online(r)).length} de ${routers.length} roteadores online</p>
            </div>
            <button class="icon-button" data-action="lock" title="Bloquear sessão" aria-label="Bloquear sessão">
              ${icon("lock-outline")}
            </button>
          </header>
          <div class="tabs">
            ${[
              ["routers", "router-wireless", "Roteadores"],
              ["devices", "devices", "Dispositivos"],
              ["history", "history", "Histórico e aprovações"],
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
          ${this.view === "routers"
            ? html`<section class="section-head">
                  <h2>Equipamentos <span>${routers.length}</span></h2>
                  <button
                    class="danger"
                    data-action="show-reboot-all"
                    ${!routers.length || this.loading ? "disabled" : ""}
                  >
                    Reiniciar todos
                  </button>
                  <p>Abra um roteador para acessar os controles e os clientes.</p>
                </section>
                ${this.rebootGroup()}
                <section class="router-grid">
                  ${routers.map((r) => this.routerCard(r)).join("") || this.emptyRouters()}
                </section>`
            : ""}
          ${this.view === "devices"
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
            : ""}
          ${this.view === "history" ? this.historyView() : ""}
        </main>
        ${this.drawer()}
      </div>`;
    this.shadowRoot.innerHTML = html`<style>
        ${STYLE}</style
      >${markup}`;
    const body = this.shadowRoot.querySelector?.("[data-scroll-area]");
    if (body) body.scrollTop = previousScroll;
  }
}
const STYLE = css`
  .reboot-group {
    margin-bottom: 20px;
  }
  .reboot-group label {
    margin-top: 16px;
  }
  .reboot-group button {
    margin-top: 12px;
  }

  select {
    width: 100%;
    padding: 12px;
    border: 1px solid #2b3853;
    border-radius: 6px;
    background: #141e30;
    color: #dce4f3;
    font: inherit;
    margin-bottom: 12px;
  }
  .diagnostic-output {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    font-size: 12px;
    margin-top: 16px;
  }
  .scheduled-operation {
    border-bottom: 1px solid #26314a;
    padding: 12px 0;
  }
  .scheduled-operation small {
    display: block;
    color: #99a8bf;
    margin: 6px 0;
  }

  .activity {
    margin-top: 24px;
  }
  .tabs {
    overflow-x: auto;
  }
  .tabs button {
    white-space: nowrap;
  }

  .client-list {
    display: grid;
    gap: 6px;
  }
  .client-row {
    width: 100%;
    justify-content: space-between;
    text-align: left;
  }
  .client-row span {
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .client-row small {
    display: block;
    color: #99a8bf;
    margin-top: 4px;
  }

  :host {
    color-scheme: dark;
    display: block;
    min-height: 100vh;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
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
    font-size: 26px;
    letter-spacing: -1px;
    font-weight: 600;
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
    border-radius: 6px;
    padding: 21px 23px;
    overflow: hidden;
  }
  .stats article > span {
    color: #8a95a7;
    font-size: 12px;
  }
  .stats b {
    display: block;
    font-size: 26px;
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
    border-radius: 6px;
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
    border-radius: 6px;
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
  .admin-dialog {
    position: fixed;
    inset: 4vh auto auto 50%;
    transform: translateX(-50%);
    width: min(1100px, calc(100vw - 40px));
    height: min(860px, 92vh);
    background: #141e30;
    z-index: 21;
    display: flex;
    flex-direction: column;
    border: 1px solid #344361;
    border-radius: 18px;
    box-shadow: 0 24px 80px #00000099;
    overflow: hidden;
  }
  .admin-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 20px;
    padding: 22px 28px 16px;
  }
  .admin-header h2 {
    font-size: 24px;
    margin: 5px 0;
  }
  .admin-header .muted {
    margin: 0;
    font-size: 12px;
  }
  .admin-header-actions {
    display: flex;
    gap: 10px;
    flex-shrink: 0;
  }
  .admin-tabs {
    display: flex;
    gap: 3px;
    padding: 0 22px;
    overflow-x: auto;
    border-bottom: 1px solid #344361;
    flex-shrink: 0;
  }
  .admin-tabs button {
    border: 0;
    border-radius: 7px 7px 0 0;
    background: transparent;
    color: #a6b4c9;
    white-space: nowrap;
    padding: 13px 12px;
  }
  .admin-tabs button.active {
    color: #dcecff;
    background: #21446a;
    box-shadow: inset 0 -2px #4f9dff;
  }
  .admin-body {
    flex: 1;
    overflow-y: auto;
    overscroll-behavior: contain;
    padding: 24px 30px 40px;
  }
  .admin-body > .action-section,
  .admin-body > form.action-section {
    max-width: 820px;
  }
  .confirm-scrim {
    position: fixed;
    inset: 0;
    background: #030712bb;
    z-index: 22;
  }
  .confirm-dialog {
    position: fixed;
    left: 50%;
    top: 50%;
    transform: translate(-50%, -50%);
    z-index: 23;
    width: min(420px, calc(100vw - 32px));
    background: #1a263b;
    border: 1px solid #40516d;
    border-radius: 15px;
    padding: 28px;
    box-shadow: 0 20px 70px #000a;
  }
  .confirm-dialog h2 {
    margin-top: 0;
  }
  .confirm-dialog p {
    color: #b9c5d7;
    line-height: 1.5;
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
  .admin-body > p.mono {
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
    .admin-dialog {
      inset: 0;
      transform: none;
      width: 100vw;
      height: 100dvh;
      border-radius: 0;
    }
    .admin-header {
      align-items: flex-start;
      padding: 16px;
    }
    .admin-header h2 {
      font-size: 19px;
    }
    .admin-header-actions {
      gap: 4px;
    }
    .admin-header-actions .danger {
      font-size: 11px;
      padding: 8px;
    }
    .admin-tabs {
      padding: 0 10px;
    }
    .admin-body {
      padding: 18px 16px 28px;
    }
    .admin-body .button-row {
      flex-wrap: wrap;
    }
    .admin-body .button-row button {
      flex: 1 1 130px;
    }
    .gate-card {
      padding: 28px;
    }
    .brand strong {
      font-size: 23px;
    }
  }

  @media (max-width: 700px) {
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
    .admin-body input {
      min-height: 46px;
    }
    .gate {
      padding: 18px;
    }
  }

  @media (max-width: 700px) {
    .history-inventory tr {
      display: block;
      padding: 16px;
      border-bottom: 1px solid #26314a;
    }
    .history-inventory td {
      display: block;
      padding: 5px 0;
    }
    .history-inventory td:last-child {
      position: static;
    }
    .history-inventory td:nth-child(2)::before {
      content: "";
    }
    .history-inventory button {
      min-height: 44px;
    }
  }
`;
customElements.define("bridge-admin-panel", BridgeAdminPanel);
