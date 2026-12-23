// Room editor regressions on an installed integration with a two-valve HA stub.
import assert from "node:assert/strict";
import { test } from "node:test";
import { browser } from "./browser.mjs";

const ids = ["climate.t2", "climate.t3"];
const label = 'Valve <small>Hall</small> & "Window"';
const priority = '[data-group="temperature_mode"] button';

async function openRoom(t, language, { step = 4, conflict = false, names = [label, label], single = false } = {}) {
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  t.after(async () => {
    await page.close();
    assert.deepEqual(errors, []);
  });
  await page.route("**/*", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/aqara-e1-schedule")
      return route.fulfill({ contentType: "text/html", body: "<!doctype html><body></body>" });
    if (path === "/aqara_e1_static/icon.png")
      return route.fulfill({ contentType: "image/png", path: "custom_components/aqara_e1/brand/icon.png" });
    errors.push(path);
    return route.abort();
  });
  await page.goto("https://ha.example.test/aqara-e1-schedule?entry_id=room42&room=1&step=" + step);
  await page.addScriptTag({ type: "module", path: "custom_components/aqara_e1/frontend/editor.js" });
  await page.evaluate(
    ({ ids, names, language, conflict, single, step }) => {
      const thermostats = ids.map((entity_id, i) => ({
        entity_id, name: names[i], unique_id: "uid" + i, manual: 22.5,
        native: false, native_entity_id: "switch.schedule" + i,
      }));
      const members = single ? thermostats.slice(0, 1) : thermostats;
      const sensor = { entity_id: "sensor.room", name: "Room" };
      const policy = {
        child_lock: "remember", window_detection: "auto", valve_detection: "remember",
        sensor: "auto", schedule: "auto", calibration: "prompt",
      };
      const data = {
        entry_id: "room42", version: "r1", members, mqtt_connected: true, can_enable: true,
        candidates: {
          thermostats,
          temperature_sensors: [sensor, { entity_id: "sensor.spare", name: "Spare" }],
          windows: [],
        },
        settings: {
          thermostats: members.map((m) => m.entity_id), temperature_sensors: [sensor.entity_id], windows: [],
          temperature_mode: "average", fallback_delay: 5,
          protection: { enabled: true, members: { uid0: { ...policy }, uid1: { ...policy } } },
        },
        schedule: { enabled: step === 3, week: Array.from({ length: 7 }, () => []) },
      };
      if (step === 3) data.schedule.week[0].push([420, 510, 21]);
      const states = { [sensor.entity_id]: { state: "20", attributes: { unit_of_measurement: "°C" } } };
      for (const m of thermostats) {
        states[m.entity_id] = { state: "heat" };
        states[m.native_entity_id] = { state: "off" };
      }

      window.calls = [];
      window.editor = document.createElement("aqara-e1-schedule");
      window.hass = {
        language, states,
        async callWS(message) {
          calls.push(structuredClone(message));
          if (message.type === "aqara_e1/room/get") return structuredClone(data);
          if (message.type !== "aqara_e1/room/save") throw Error("Unexpected request");
          if (conflict) throw { code: "conflict" };
          // Hold the reply while the editor is re-rendered in a different language.
          await new Promise((resolve) => { window.finish = resolve; });
          return structuredClone({ ...data, settings: message.settings, version: "r2" });
        },
      };
      editor.hass = hass;
      document.body.append(editor);
    },
    { ids, names, language, conflict, single, step },
  );
  await page.locator(".room-pane > h2").waitFor();
  return page;
}

async function report(page, states) {
  await page.evaluate((updates) => {
    for (const [id, state] of Object.entries(updates)) hass.states[id] = { state };
    editor.hass = { ...hass };
  }, states);
}

for (const language of ["en", "ru", "uk"]) {
  test(language + " schedule distinguishes identical names and temperatures in preview buttons", async (t) => {
    const page = await openRoom(t, language, { step: 3 });
    const buttons = page.locator("#e1-members button");
    const temp = language === "en" ? "22.5 °C" : "22,5 °C";
    const labels = ids.map((id) => label + " · " + id + " · " + temp);
    assert.deepEqual(await buttons.allTextContents(), labels);
    assert.equal(await buttons.locator("small").count(), 0);
    for (const i of [1, 0]) {
      const button = buttons.nth(i);
      assert.ok((await button.getAttribute("aria-label")).endsWith(labels[i]));
      await button.click();
      assert.equal(await button.getAttribute("aria-pressed"), "true");
      assert.equal(await buttons.nth(1 - i).getAttribute("aria-pressed"), "false");
    }
    assert.equal(await page.evaluate(() => calls.length), 1);
  });

  test(language + " schedule warnings identify the affected namesake as live reports change", async (t) => {
    const page = await openRoom(t, language, { step: 3 });
    const warning = page.locator("#e1-warning");
    async function check(i) {
      assert.ok(await warning.isVisible());
      const message = await warning.textContent();
      assert.ok(message.includes(label + " · " + ids[i]));
      assert.ok(!message.includes(ids[1 - i]));
      assert.equal(await warning.locator("small").count(), 0);
    }
    await report(page, { [ids[1]]: "unavailable" });
    await check(1);
    await report(page, { [ids[1]]: "heat", [ids[0]]: "unknown" });
    await check(0);
    await report(page, { [ids[0]]: "heat", "switch.schedule1": "unavailable" });
    await check(1);
    assert.match(await warning.textContent(), /switch\.schedule1/);
    await report(page, { "switch.schedule1": "off", "switch.schedule0": "on" });
    await check(0);
    await report(page, { "switch.schedule0": "off" });
    assert.ok(await warning.isHidden());
    assert.equal(await page.evaluate(() => calls.length), 1);
  });

  test(language + " schedule uses selected members when adding a namesake with native Schedule on", async (t) => {
    const page = await openRoom(t, language, { step: 3, single: true });
    assert.ok(!(await page.locator("#e1-members strong").textContent()).includes(ids[0]));
    await report(page, { "switch.schedule1": "on" });
    await page.locator("nav button").first().click();
    await page.locator('[name="thermostats"]').selectOption(ids[1]);
    await page.locator("nav button").nth(3).click();
    const warning = page.locator("#e1-warning");
    assert.ok((await warning.innerText()).includes(ids[1]));
    assert.ok(!(await warning.innerText()).includes(ids[0]));
    assert.ok(await page.locator("#e1-save").isDisabled());
    await report(page, { "switch.schedule1": "off" });
    assert.ok(await warning.isHidden());
    assert.ok(await page.locator("#e1-save").isEnabled());
  });

  test(language + " schedule preserves distinct short names in buttons and warnings", async (t) => {
    const page = await openRoom(t, language, { step: 3, names: ["Kitchen", "Hall"] });
    const buttons = await page.locator("#e1-members button").allTextContents();
    assert.deepEqual(buttons.map((text) => text.split(" · ")[0]), ["Kitchen", "Hall"]);
    assert.doesNotMatch(buttons.join(" "), /climate\./);
    await report(page, { [ids[1]]: "unavailable" });
    const warning = await page.locator("#e1-warning").innerText();
    assert.match(warning, /^Hall · /);
    assert.doesNotMatch(warning, /climate\.|Kitchen/);
  });

  test(language + " room displays ambiguous and markup-shaped device names as text", async (t) => {
    const page = await openRoom(t, language);
    const buttons = page.locator('[data-group="device"] button');
    assert.deepEqual(await buttons.allTextContents(), ids.map((id) => label + " · " + id));
    assert.equal(await buttons.locator("small").count(), 0);
    assert.equal(await page.evaluate(() => calls.length), 1);
  });

  test(language + " no duplicate room save after language switch and late reply", async (t) => {
    const page = await openRoom(t, language, { step: 1 });
    const picker = page.locator("[name=temperature_sensors]");
    assert.ok(await picker.isEnabled());
    await page.locator(priority).last().click();
    await page.locator("#e1-save").click();
    await page.waitForFunction(() => typeof window.finish === "function");
    await page.evaluate((next) => {
      editor.hass = { ...hass, language: next };
    }, language === "ru" ? "uk" : "ru");
    assert.ok(await page.locator("#e1-save").isDisabled());
    assert.ok(await picker.isDisabled());
    await page.evaluate(() => finish());
    await page.waitForFunction(() => !editor.busy);
    assert.ok(await picker.isEnabled());
    const calls = await page.evaluate(() => window.calls);
    assert.deepEqual(calls.map((m) => m.type), ["aqara_e1/room/get", "aqara_e1/room/save"]);
    assert.equal(calls[1].settings.temperature_mode, "priority");
    assert.equal(await page.evaluate(() => editor.room.settings.temperature_mode), "priority");
    assert.ok(!(await page.evaluate(() => editor.dirty)));
  });

  test(language + " old draft prevents saving when someone updated another section", async (t) => {
    const page = await openRoom(t, language, { conflict: true });
    await page.locator("[name=child_lock]").selectOption("on");
    await page.locator("#e1-save").click();
    await page.locator("#e1-error").waitFor();
    assert.ok(await page.locator("#e1-save").isDisabled());
    await page.locator("nav button").nth(1).click();
    await page.locator(priority).last().click();
    assert.ok(await page.locator("#e1-save").isDisabled());
    assert.deepEqual(await page.evaluate(() => calls.map((m) => m.type)), [
      "aqara_e1/room/get", "aqara_e1/room/save",
    ]);
  });
}
