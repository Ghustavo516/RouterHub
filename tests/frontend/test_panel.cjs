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
  customElements: { define(name, value) { Panel = value; } },
  Date, Map, String, Number, FormData: class {},
};
vm.createContext(context);
vm.runInContext(fs.readFileSync("home_assistant/custom_components/bridge_admin/www/bridge-panel.js", "utf8"), context);
const fixture = () => {
  const panel = new Panel();
  panel.loaded = true;
  panel.registry = [{ platform: "mqtt", unique_id: "bridge_catalog", entity_id: "sensor.catalog" }];
  panel.hass = { user: { is_admin: true }, states: {
    "sensor.catalog": { attributes: { routers: [{ node: "74657374", name: "Private router", model: "AX2" }] } },
  } };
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
  assert.match(panel.shadowRoot.innerHTML, /Visão geral/);
  assert.match(panel.shadowRoot.innerHTML, /Private router/);
  assert.match(panel.shadowRoot.innerHTML, /Administrar/);
  assert.match(panel.shadowRoot.innerHTML, /Controles bloqueados/);
  assert.doesNotMatch(panel.shadowRoot.innerHTML, /id="unlock"/);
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
