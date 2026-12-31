class BridgeClientsCard extends HTMLElement {
  setConfig(config) {
    this.config = config;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
  }

  set hass(hass) {
    if (!this.config) return;

    const routers = hass.states[this.config.catalog]?.attributes.routers || [];
    const clients = [];
    for (const router of routers) {
      const entityId = this.config.client_entities[router.node];
      const sensor = hass.states[entityId];
      if (!sensor || ["unavailable", "unknown"].includes(sensor.state)) continue;
      for (const client of sensor.attributes.clients || []) {
        clients.push({ ...client, router: router.name });
      }
    }

    const card = document.createElement("ha-card");
    card.innerHTML = `
      <style>
        ha-card { padding: 18px 22px; }
        .title { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 16px; }
        h2 { font-size: 1.25rem; font-weight: 500; margin: 0; }
        .count { color: var(--secondary-text-color); font-size: 0.9rem; white-space: nowrap; }
        .head, .row { display: grid; grid-template-columns: minmax(0, 1.8fr) minmax(100px, .8fr)
          minmax(140px, 1fr) minmax(150px, 1fr) minmax(135px, .9fr); gap: 16px; align-items: center; }
        .head { color: var(--secondary-text-color); font-size: 0.8rem; padding: 0 10px 10px; }
        .row { border-top: 1px solid var(--divider-color); padding: 12px 10px; }
        .row:hover { background: var(--secondary-background-color); border-radius: 8px; }
        .cell { min-width: 0; overflow-wrap: anywhere; }
        .name { font-weight: 600; }
        .mac { color: var(--secondary-text-color); font-size: 0.8rem; margin-top: 3px; }
        .badge { display: inline-flex; padding: 5px 9px; border-radius: 999px; background: color-mix(in srgb,
          var(--primary-color) 18%, transparent); color: var(--primary-color); font-size: 0.8rem; white-space: nowrap; }
        .empty { color: var(--secondary-text-color); padding: 14px 10px; }
        @media (max-width: 720px) {
          .head { display: none; }
          .row { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
          .device, .since, .duration { grid-column: 1 / -1; }
          .cell[data-label]::before { content: attr(data-label); display: block; color: var(--secondary-text-color);
            font-size: 0.75rem; margin-bottom: 3px; }
        }
      </style>
      <div class="title"><h2>Dispositivos conectados</h2><span class="count"></span></div>
      <div class="head"><span>Dispositivo</span><span>IP</span><span>Roteador</span><span>Conectado desde</span>
        <span>Tempo conectado</span></div>
      <div class="rows" role="list"></div>
    `;
    card.querySelector(".count").textContent = `${clients.length} online`;
    const list = card.querySelector(".rows");
    if (!clients.length) {
      const empty = document.createElement("div");
      empty.className = "empty";
      empty.textContent = "Nenhum cliente online foi confirmado na última leitura.";
      list.append(empty);
    }

    for (const client of clients) {
      const row = document.createElement("div");
      row.className = "row";
      row.setAttribute("role", "listitem");

      const device = document.createElement("div");
      device.className = "cell device";
      const name = document.createElement("div");
      name.className = "name";
      name.textContent = client.name || client.mac || "Dispositivo";
      const mac = document.createElement("div");
      mac.className = "mac";
      mac.textContent = client.mac || "";
      device.append(name, mac);
      row.append(device);

      const date = new Date(client.connected_since);
      const since = client.connected_since && !Number.isNaN(date.getTime())
        ? new Intl.DateTimeFormat(hass.language || "pt-BR", { dateStyle: "short", timeStyle: "short" }).format(date)
        : "—";
      const elapsedMinutes = since === "—" ? null : Math.max(0, Math.floor((Date.now() - date.getTime()) / 60000));
      const duration = elapsedMinutes === null ? "—"
        : `${Math.floor(elapsedMinutes / 60)} h ${elapsedMinutes % 60} min`;
      for (const [label, value, className] of [
        ["IP", client.ip || "—", "ip"],
        ["Roteador", client.router || "—", "router"],
        ["Conectado desde", since, "since"],
        ["Tempo conectado", duration, "duration"],
      ]) {
        const cell = document.createElement("div");
        cell.className = `cell ${className}`;
        cell.dataset.label = label;
        if (className === "duration") {
          const badge = document.createElement("span");
          badge.className = "badge";
          badge.textContent = value;
          cell.append(badge);
        } else {
          cell.textContent = value;
        }
        row.append(cell);
      }
      list.append(row);
    }
    this.shadowRoot.replaceChildren(card);
  }

  getCardSize() {
    return 4;
  }
}

customElements.define("bridge-clients-card", BridgeClientsCard);

class BridgeStatusRow extends HTMLElement {
  setConfig(config) {
    this.config = config;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; }
        .row { display: flex; align-items: center; min-height: 40px; }
        ha-icon { color: var(--state-icon-color); margin-right: 16px; }
        .label { flex: 1; }
        .badge { border-radius: 999px; font-size: 0.8rem; font-weight: 600; padding: 5px 10px; }
        .online { color: var(--success-color); background: color-mix(in srgb, var(--success-color) 18%, transparent); }
        .offline { color: var(--error-color); background: color-mix(in srgb, var(--error-color) 18%, transparent); }
        .unknown { color: var(--secondary-text-color); background: var(--secondary-background-color); }
      </style>
      <div class="row">
        <ha-icon icon="mdi:eye"></ha-icon><span class="label">Estado</span><span class="badge"></span>
      </div>
    `;
  }

  set hass(hass) {
    if (!this.config) return;
    const state = hass.states[this.config.entity]?.state?.toLowerCase();
    const category = ["online", "offline"].includes(state) ? state : "unknown";
    const badge = this.shadowRoot.querySelector(".badge");
    badge.className = `badge ${category}`;
    badge.textContent = category === "unknown" ? "Indisponível" : category === "online" ? "Online" : "Offline";
  }
}

customElements.define("bridge-status-row", BridgeStatusRow);
