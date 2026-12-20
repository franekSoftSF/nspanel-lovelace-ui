// Tests of the card editor's browser code without a browser:  node tests_js/editor.test.mjs
// "From entity" in the template editor is stored as an ordinary template; it must be recognised again.
import assert from "node:assert/strict";
import fs from "node:fs";

const src = fs.readFileSync(new URL("../custom_components/nspanel_lovelace_ui/frontend/nspanel-editor.js", import.meta.url), "utf8");
const start = src.indexOf("const entityTemplate = {");
const entityTemplate = new Function(`${src.slice(start, src.indexOf("\n};\n", start) + 3)}; return entityTemplate;`)();

const cases = [
  ["sensor.a", "", "", "text", "ha:{{ states('sensor.a') }}"],
  ["sensor.a", "unit_of_measurement", "", "text", "ha:{{ state_attr('sensor.a', 'unit_of_measurement') }}"],
  ["light.b", "", 'None "here"', "text", `ha:{{ states('light.b') if has_value('light.b') else "None \\"here\\"" }}`],
  ["light.b", "brightness", "0", "text", "ha:{{ state_attr('light.b', 'brightness') if state_attr('light.b', 'brightness') is not none else \"0\" }}"],
  ["light.b", "", "[255, 0, 0]", "color", "ha:{{ states('light.b') if has_value('light.b') else [255, 0, 0] }}"],
  ["sensor.c", "", "mdi:help", "icon", "ha:{{ states('sensor.c') if has_value('sensor.c') else \"mdi:help\" }}"],
];
for (const [entity, attribute, fallback, kind, expected] of cases) {
  const text = entityTemplate.build(entity, attribute, fallback, kind);
  assert.equal(text, expected);
  assert.deepEqual(entityTemplate.parse(text), { entity, attribute, fallback });
}
// Anything else stays a template.
for (const text of ["ha:{{ states('sensor.a') | int }}", "{{ states('sensor.a') }}", "", "Kitchen",
  "ha:{{ states('sensor.a') if is_state('sensor.a', 'on') else 'x' }}"]) {
  assert.equal(entityTemplate.parse(text), null, text);
}
console.log("editor.test.mjs: ok");
