const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const test = require("node:test");
let Panel;
class Element {
  attachShadow() {
    this.shadowRoot = { addEventListener() {}, innerHTML: "", activeElement: null };
  }
}
const context = {
  HTMLElement: Element,
  customElements: {
    define(name, value) {
      Panel = value;
    },
  },
  Date,
  Map,
  String,
  Number,
  FormData: class {},
};
vm.createContext(context);
vm.runInContext(fs.readFileSync("home_assistant/custom_components/bridge_admin/www/bridge-panel.js", "utf8"), context);
const fixture = () => {
  const panel = new Panel();
  panel.loaded = true;
  panel.registry = [{ platform: "mqtt", unique_id: "bridge_catalog", entity_id: "sensor.catalog" }];
  panel.hass = {
    user: { is_admin: true },
    states: {
      "sensor.catalog": { attributes: { routers: [{ node: "74657374", name: "Private router", model: "AX2" }] } },
    },
  };
  return panel;
};
test("password gate hides inventory before unlocking", () => {
  const panel = fixture();
  assert.match(panel.shadowRoot.innerHTML, /id="unlock"/);
  assert.doesNotMatch(panel.shadowRoot.innerHTML, /Private router/);
  assert.doesNotMatch(panel.shadowRoot.innerHTML, /class="router-card"/);
});
test("unlocked admin receives consolidated interface and router actions", () => {
  const panel = fixture();
  panel.session = "synthetic";
  panel.expires = Date.now() + 60000;
  panel.render();
  assert.match(panel.shadowRoot.innerHTML, /Equipamentos/);
  assert.match(panel.shadowRoot.innerHTML, /Private router/);
  assert.match(panel.shadowRoot.innerHTML, /Administrar/);
  assert.match(panel.shadowRoot.innerHTML, /Somente leitura/);
  assert.doesNotMatch(panel.shadowRoot.innerHTML, /id="unlock"/);
});
test("clicking a router card opens the administration popup", () => {
  const panel = fixture();
  panel.session = "synthetic";
  panel.expires = Date.now() + 60000;
  panel.click({ target: { closest: () => ({ dataset: { action: "router", node: "74657374" } }) } });
  assert.equal(panel.selected.name, "Private router");
  assert.match(panel.shadowRoot.innerHTML, /class="admin-dialog"/);
  assert.match(panel.shadowRoot.innerHTML, /data-tab="information"\s+class="active"\s+aria-current="page"/);
});
test("enabled router exposes controls without the read-only lock", () => {
  const panel = fixture();
  panel.session = "synthetic";
  panel.expires = Date.now() + 60000;
  panel.selected = {
    mac_address: "AA:BB:CC:DD:EE:FF",
    name: "Notebook",
    router: { node: "74657374", name: "Router", model: "AX2", controls_enabled: true },
  };
  panel.render();
  assert.match(panel.shadowRoot.innerHTML, /Bloquear dispositivo/);
  assert.match(panel.shadowRoot.innerHTML, /Aplicar limites/);
  assert.match(panel.shadowRoot.innerHTML, /Salvar reserva/);
  assert.doesNotMatch(panel.shadowRoot.innerHTML, /data-action="block" disabled/);
});
test("expired sessions return to password gate", () => {
  const panel = fixture();
  panel.session = "expired";
  panel.expires = Date.now() - 1;
  panel.render();
  assert.match(panel.shadowRoot.innerHTML, /id="unlock"/);
});
test("ordinary users cannot open administration", () => {
  const panel = fixture();
  panel.hass = { user: { is_admin: false }, states: {} };
  assert.match(panel.shadowRoot.innerHTML, /Acesso restrito/);
  assert.doesNotMatch(panel.shadowRoot.innerHTML, /class="router-card"/);
});

test("history renders approvals, events and escaped device names", () => {
  const panel = fixture();
  panel.session = "synthetic";
  panel.expires = Date.now() + 60000;
  panel.view = "history";
  panel._hass.states["sensor.bridge_74657374_history"] = {
    attributes: {
      devices: [
        {
          name: '<img src=x onerror="alert(1)">',
          mac_address: "AA:BB:CC:DD:EE:FF",
          presence: "present",
          approved: false,
          first_seen: "2026-12-30T20:00:00Z",
          last_seen: "2026-12-30T20:01:00Z",
        },
      ],
      events: [{ id: 1, kind: "new_client", at: "2026-12-30T20:00:00Z" }],
    },
  };
  panel.render();
  assert.match(panel.shadowRoot.innerHTML, /Aprovar dispositivo/);
  assert.match(panel.shadowRoot.innerHTML, /Novo dispositivo/);
  assert.match(panel.shadowRoot.innerHTML, /Exportar CSV/);
  assert.match(panel.shadowRoot.innerHTML, /&lt;img/);
  assert.doesNotMatch(panel.shadowRoot.innerHTML, /<img src=x/);
  assert.doesNotMatch(panel.shadowRoot.innerHTML, /class="router-card"/);
});

test("CSV export neutralizes spreadsheet formulas and locked sessions cannot export", () => {
  const panel = fixture();
  let exported = "";
  let downloads = 0;
  context.Blob = class {
    constructor(parts) {
      exported = parts.join("");
    }
  };
  context.URL = {
    createObjectURL() {
      return "blob:synthetic";
    },
    revokeObjectURL() {},
  };
  context.document = {
    createElement() {
      return {
        click() {
          downloads++;
        },
      };
    },
  };
  context.setTimeout = (fn) => fn();
  panel._hass.states["sensor.bridge_74657374_history"] = {
    attributes: {
      devices: [{ name: "=1+1", mac_address: "AA:BB:CC:DD:EE:FF", presence: "observed", approved: false }],
    },
  };
  panel.exportHistory("csv");
  assert.equal(downloads, 0);
  panel.session = "synthetic";
  panel.expires = Date.now() + 60000;
  panel.exportHistory("csv");
  assert.equal(downloads, 1);
  assert.match(exported, /"'=1\+1"/);
});

test("router popup groups controls in tabs and reboot requires a second confirmation", async () => {
  for (const model of ["AX2", "Archer C60", "TL-WR849N"]) {
    const panel = fixture();
    panel.session = "synthetic";
    panel.expires = Date.now() + 60000;
    panel.selected = { node: "74657374", name: "Router", model, controls_enabled: true };
    panel.render();
    assert.match(panel.shadowRoot.innerHTML, /class="admin-dialog"/);
    assert.match(panel.shadowRoot.innerHTML, /data-action="request-reboot"/);
    assert.match(panel.shadowRoot.innerHTML, /data-tab="information"/);
    assert.match(panel.shadowRoot.innerHTML, /data-tab="wifi"/);
    assert.match(panel.shadowRoot.innerHTML, /data-tab="dhcp"/);
    assert.match(panel.shadowRoot.innerHTML, /data-tab="dns"/);
    assert.match(panel.shadowRoot.innerHTML, /data-tab="devices"/);
    assert.match(panel.shadowRoot.innerHTML, /data-tab="diagnostics"/);
    assert.doesNotMatch(panel.shadowRoot.innerHTML, /data-action="diagnostic"/);
    const click = (action, extra = {}) =>
      panel.click({ target: { closest: () => ({ dataset: { action, ...extra } }) } });
    const calls = [];
    panel.action = (...args) => calls.push(args);
    click("request-reboot");
    assert.match(panel.shadowRoot.innerHTML, /role="alertdialog"/);
    assert.match(panel.shadowRoot.innerHTML, /Sim, reiniciar/);
    assert.equal(calls.length, 0);
    click("cancel-reboot");
    assert.doesNotMatch(panel.shadowRoot.innerHTML, /role="alertdialog"/);
    click("request-reboot");
    click("confirm-reboot");
    assert.equal(calls.length, 1);
    assert.equal(calls[0][1], "reboot");
    assert.equal(calls[0][2].confirmation, "REINICIAR");
    click("admin-tab", { tab: "diagnostics" });
    assert.match(panel.shadowRoot.innerHTML, /data-action="diagnostic"/);
    click("admin-tab", { tab: "wifi" });
    assert.match(panel.shadowRoot.innerHTML, /Carregar configurações/);
    assert.doesNotMatch(panel.shadowRoot.innerHTML, /data-action="diagnostic"/);
    if (model === "AX2") {
      panel.settings["74657374"] = { guest: { ssid: "Guests", enabled: false } };
      panel.render();
      assert.match(panel.shadowRoot.innerHTML, /id="guest-settings"/);
      assert.match(panel.shadowRoot.innerHTML, /Salvar rede de convidados/);
    }
    panel.selected = null;
    panel.showRebootAll = true;
    panel.render();
    assert.match(panel.shadowRoot.innerHTML, /id="reboot-all-form"/);
    assert.match(panel.shadowRoot.innerHTML, /pattern="REINICIAR TODOS"/);
  }
});

test("popup keeps its scroll position after refreshing the selected tab", () => {
  const panel = fixture();
  panel.session = "synthetic";
  panel.expires = Date.now() + 60000;
  panel.selected = { node: "74657374", name: "Router", model: "AX2", controls_enabled: true };
  let previous = { scrollTop: 280 };
  let current;
  let calls = 0;
  panel.shadowRoot.querySelector = () => (++calls % 2 ? previous : (current = { scrollTop: 0 }));
  panel.render();
  assert.equal(current.scrollTop, 280);
  previous = current;
  previous.scrollTop = 440;
  panel.render();
  assert.equal(current.scrollTop, 440);
  panel.shadowRoot.querySelector = () => (current = { scrollTop: 123 });
  panel.render(true);
  assert.equal(current.scrollTop, 0);
});
