const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
let Panel;
const component = path.join(__dirname, '../custom_components/ip_ban_manager');
vm.runInNewContext(fs.readFileSync(path.join(component, 'panel.js'), 'utf8'), {
  HTMLElement: class {},
  customElements: { get: () => undefined, define: (_, value) => { Panel = value; } },
  Intl,
});
const translations = {};
function flatten(value, prefix = '') {
  for (const [key, item] of Object.entries(value)) {
    const name = prefix ? `${prefix}.${key}` : key;
    if (typeof item === 'object') flatten(item, name);
    else translations[name] = item;
  }
}
flatten(JSON.parse(fs.readFileSync(path.join(component, 'panel_translations/en.json'), 'utf8')));
const panel = new Panel();
const settings = { public_region_enabled: true, public_region_rules: { 'CA-ON': 4 }, login_attempts_threshold: 5 };
panel._data = { translations, settings, geoip: { local_region: { country_code: 'CA', country_name: 'Canada', subdivision_code: 'CA-NL', subdivision_label: 'Newfoundland and Labrador' } } };
const html = panel._allowedRegionControls(settings);
assert(html.indexOf('id="regional-threshold-form"') < html.indexOf('class="region-rows"'));
assert.match(html, /Add a region/);
assert.match(html, /Saved regions/);
assert.doesNotMatch(html, /Add Current Country|data-region-code="CA"/);
assert.match(html, /data-region-code="CA-NL"/);
assert.match(html, /data-action="remove_public_region"/);
const filled = panel._allowedRegionControls({ ...settings, public_region_rules: { 'CA-NL': 5 } });
assert.doesNotMatch(filled, /region-shortcuts/);
console.log('Public Region Lock: add controls first, saved heading, no country shortcut; province and edit controls retained.');
