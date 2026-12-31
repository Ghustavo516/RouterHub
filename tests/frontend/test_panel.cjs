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
