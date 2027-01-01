// The browser loads the real bundled module. Only HA state and transport are simulated.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, test } from "node:test";
import { browser } from "./browser.mjs";

const cardType = "aqara-e1-thermostat-card";
const entryId = "01K8X00YM57A4XK4CGSA59KA0R";
const editorUrl = "/aqara-e1-schedule?entry_id=" + entryId;
const t2 = "climate.living_room";
const t3 = "climate.t3";
const calendar = "switch.left_radiator_plan";
const otherCalendar = "switch.renamed_right_plan";
const windowContact = "binary_sensor.balcony";
const bindings = {
  phase: "active",
  mean: "sensor.mean_temperature",
  ventilation: "sensor.airing",
  sensor: "select.source",
  local_temperature: "sensor.local_probe",
  battery: "sensor.batteries",
  child_lock: "switch.renamed_lock",
  window_detection: "switch.draft_detection",
  valve_detection: "switch.valve_watch",
  window_open: "binary_sensor.radiator_draft",
  valve_alarm: "binary_sensor.valve_error",
  setup: "binary_sensor.installing",
  calibrated: "binary_sensor.ready",
};

function states() {
  const result = {};
  function add(entity_id, state, attributes = {}) {
    result[entity_id] = { entity_id, state, attributes };
  }
  for (const id of ["climate.unrelated", t2, t3]) {
    add(id, "heat", {
      friendly_name: id === t2 ? "Гостиная · T2" : "T3",
      hvac_modes: ["heat", "off"],
      preset_modes: ["manual", "auto", "away"],
      preset_mode: "manual",
      supported_features: 17, // Target temperature and preset mode.
      min_temp: 5,
      max_temp: 30,
      target_temp_step: 0.5,
      temperature: 23,
      current_temperature: 24,
    });
  }
  // These lookalikes must never become targets, especially the built-in timer.
  add("switch.living_room_schedule", "off");
  add("switch.living_room_child_lock", "on");
  add("switch.t3_schedule", "off");
  const plan = {
    aqara_e1: true,
    entry_id: entryId,
    has_intervals: true,
    can_enable: true,
    sync_temperature: true,
    sync_mode: false,
    // Include stale pre-upgrade bindings to prove the card ignores native window data.
    windows: [windowContact],
    member_count: 2,
  };
  // Both aliases describe the same room, deliberately ordered T3 first.
  add(otherCalendar, "on", { ...plan, climate_entity: t3, members: { [t3]: { phase: "manual" } } });
  add(calendar, "on", { ...plan, climate_entity: t2, members: { [t2]: bindings } });
  add(bindings.mean, "20.5", { unit_of_measurement: "°C" });
  add(bindings.local_temperature, "26", { unit_of_measurement: "°C" });
  add(bindings.battery, "87", { device_class: "battery", unit_of_measurement: "%" });
  add(bindings.sensor, "external");
  add(bindings.ventilation, "idle", { window_open: false });
  add(bindings.window_detection, "on");
  add(bindings.valve_detection, "on");
  add(bindings.calibrated, "on");
  add("button.renamed_calibrate", "unknown");
  for (const id of [
    windowContact,
    bindings.window_open,
    bindings.valve_alarm,
    bindings.setup,
    bindings.child_lock,
  ]) {
    add(id, "off");
  }
  return result;
}

async function openCard(
  t,
  { language = "ru", width = 460, touch = false, admin = true, entity = t2 } = {},
) {
  const page = await browser.newPage({
    viewport: { width, height: 980 },
    deviceScaleFactor:
      process.env.CARD_SCREENSHOT || process.env.CARD_PRESET_SCREENSHOT || process.env.CARD_AUTO_SCREENSHOT ? 2 : 1,
    hasTouch: touch,
    colorScheme: "dark",
  });
  const errors = [];
  t.after(async () => {
    await page.close();
    assert.deepEqual(errors, []);
  });
  page.setDefaultTimeout(4000);
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/*", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/dashboard") {
      return route.fulfill({
        contentType: "text/html",
        body: `
        <!doctype html><meta charset="utf-8">
        <style>
          body {margin:0; background:#141414; color:#f3f3f3; font:16px Arial; --primary-text-color:#f3f3f3;
            --secondary-text-color:#b7b7b7; --card-background-color:#202020; --primary-color:#03a9f4}
          ha-card {display:block}
        </style>
        <script>
          window.legacy = class extends HTMLElement {};
          customElements.define("aqara-e1-card", legacy);
          window.customCards = [{type:"aqara-e1-card",name:"Legacy"}];
        </script>
        <script type="module" src="/aqara_e1_static/card.js"></script>`,
      });
    }
    if (path === "/aqara_e1_static/card.js") {
      return route.fulfill({
        path: "custom_components/aqara_e1/frontend/card.js",
        contentType: "text/javascript",
      });
    }
    errors.push(path);
    return route.abort();
  });
  await page.goto("https://ha.example.test/dashboard");
  await page.evaluate(
    ({ cardType, entity, language, admin, states }) => {
      window.calls = [];
      window.details = [];
      document.addEventListener("hass-more-info", (event) => details.push(event.detail.entityId));
      window.hass = {
        language,
        locale: { language },
        user: { is_admin: admin },
        themes: { darkMode: true },
        config: { unit_system: { temperature: "°C" } },
        states,
        entities: {},
        devices: {},
        async callService(...args) {
          calls.push(structuredClone(args));
          if (window.rejectService) throw Error("Rejected by test API");
        },
      };
      window.card = document.createElement(cardType);
      card.setConfig({ type: "custom:" + cardType, climate_entity: entity });
      card.hass = hass;
      document.body.append(card);
    },
    { cardType, entity, language, admin, states: states() },
  );
  await page.locator(".e1-face").waitFor();
  return page;
}

const icon = (page, field) => page.locator('.e1-face button[data-icon="' + field + '"]');
const lit = (page, field) => icon(page, field).evaluate((el) => el.hasAttribute("data-active"));
const calls = (page) => page.evaluate(() => calls);
const switchCall = (entity_id, on) => ["switch", on ? "turn_on" : "turn_off", {}, { entity_id }];
const presetCall = (entity_id, preset_mode) => [
  "climate", "set_preset_mode", { preset_mode }, { entity_id },
];
const presetMenu = (page) => page.locator(".e1-preset-menu");
const option = (page, mode) => presetMenu(page).locator('button[data-option="' + mode + '"]');
const presetWarning = (page) => presetMenu(page).locator(".e1-preset-confirm");
const cancelPreset = (page) => presetMenu(page).locator("button[data-cancel-preset]");
const confirmPreset = (page) => presetMenu(page).locator("button[data-confirm-preset]");

async function stallServices(page) {
  await page.evaluate(() => {
    window.requests = [];
    hass.callService = (...args) => {
      calls.push(structuredClone(args));
      return new Promise((resolve, reject) => requests.push({ resolve, reject }));
    };
  });
}

async function requestPreset(page, mode) {
  await icon(page, "preset").click();
  await option(page, mode).click();
}

// Assert the computed color as well as the reported state, without coupling to a palette.
async function hue(button) {
  const css = await button.evaluate((el) => getComputedStyle(el).color);
  const [red, green, blue] = css.match(/\d+/g).map(Number);
  if (Math.max(red, green, blue) - Math.min(red, green, blue) < 40) return "neutral";
  if (green > red && green > blue) return "green";
  if (red > green && green > red * 0.65 && green > blue) return "yellow";
  if (red > green && red > blue) return "red";
  return css;
}

// HA supplies immutable state updates later than the service call's resolution.
async function report(page, id, state, attributes = {}) {
  await page.evaluate(
    ({ id, state, attributes }) => {
      const prev = hass.states[id];
      const next = { ...prev, state, attributes: { ...prev.attributes, ...attributes } };
      window.hass = { ...hass, states: { ...hass.states, [id]: next } };
      for (const view of document.querySelectorAll(card.localName)) view.hass = hass;
    },
    { id, state, attributes },
  );
}

describe("Aqara E1 thermostat card", () => {
  for (const [language, width] of [
    ["ru", 460],
    ["uk", 320],
    ["en", 390],
  ]) {
    test(language + " – room controls, tooltip and details at " + width + "px", async (t) => {
      const page = await openCard(t, { language, width });
      assert.equal(await lit(page, "schedule"), true);
      assert.equal(await lit(page, "child_lock"), false);
      assert.match(await page.locator(".e1-current").textContent(), /20[.,]5/);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      if (language === "ru" && process.env.CARD_SCREENSHOT) {
        await page.locator(cardType).screenshot({ path: process.env.CARD_SCREENSHOT });
      }
      await icon(page, "child_lock").hover();
      const tooltip = page.locator(".e1-tooltip");
      await tooltip.waitFor();
      assert.match(await tooltip.innerText(), { ru: /блокир/i, uk: /захист/i, en: /lock/i }[language]);
      await page.locator(".e1-glass").click();
      await page.locator(".e1-details").waitFor();
      if (language === "ru" && process.env.CARD_DETAILS_SCREENSHOT) {
        await page.locator(cardType).screenshot({ path: process.env.CARD_DETAILS_SCREENSHOT });
      }
      for (const id of [
        "battery",
        "schedule",
        "mean",
        "ventilation",
        "sensor",
        "sync_temperature",
        "sync_mode",
      ]) {
        assert.ok(await page.locator('[data-detail="' + id + '"]').isVisible(), id);
      }
      const charge = await page.locator('[data-detail="battery"]').innerText();
      assert.match(charge, { ru: /Высокий/, uk: /Високий/, en: /Good/ }[language]);
      assert.doesNotMatch(charge, /[0-9%]/);
      for (const old of ["window_detection", "installation", "low_battery", "current_temperature"]) {
        assert.equal(
          await page.locator('[data-detail="' + old + '"],[data-icon="' + old + '"]').count(),
          0,
        );
      }
      assert.equal(await page.locator('[data-detail="mean"]').count(), 1);
      assert.deepEqual(await calls(page), []);
    });
  }

  test("Registration coexists with aqara-e1-card and the editor only offers managed valves", async (t) => {
    const page = await openCard(t);
    const meta = await page.evaluate(async (cardType) => {
      await import("/aqara_e1_static/card.js?v=again");
      const cls = customElements.get(cardType);
      const editor = await cls.getConfigElement();
      editor.setConfig({ type: "custom:" + cardType });
      editor.hass = hass;
      document.body.append(editor);
      const form = editor.querySelector("ha-form");
      const field = form.schema.find((x) => x.name === "climate_entity");
      let config;
      editor.addEventListener("config-changed", (event) => {
        config = event.detail.config;
      });
      form.dispatchEvent(
        new CustomEvent("value-changed", { detail: { value: { climate_entity: "climate.t3" } } }),
      );
      return {
        legacy: customElements.get("aqara-e1-card") === window.legacy,
        types: customCards.map((card) => card.type),
        managed: field.selector.entity.include_entities,
        stub: (await cls.getStubConfig(hass)).climate_entity,
        selection: config.climate_entity,
      };
    }, cardType);
    assert.ok(meta.legacy);
    assert.deepEqual(meta.types, ["aqara-e1-card", cardType]);
    assert.deepEqual(meta.managed.sort(), [t2, t3]);
    assert.ok(meta.managed.includes(meta.stub));
    assert.equal(meta.selection, t3);
  });

  test("The card editor round-trips hide_auto independently of the selected thermostat", async (t) => {
    const page = await openCard(t);
    const result = await page.evaluate(async ({ cardType, t2 }) => {
      const editor = await customElements.get(cardType).getConfigElement();
      editor.setConfig({ type: "custom:" + cardType, climate_entity: t2, transparent: false });
      editor.hass = hass;
      document.body.append(editor);
      const form = editor.querySelector("ha-form");
      const field = form.schema.find((f) => f.name === "hide_auto");
      const initial = form.data.hide_auto;
      const labels = {};
      for (const language of ["ru", "uk", "en"]) {
        editor.hass = { ...hass, language, locale: { language } };
        labels[language] = form.computeLabel(field);
      }
      const saved = [];
      editor.addEventListener("config-changed", ({ detail }) => {
        const config = structuredClone(detail.config);
        editor.setConfig(config);
        saved.push([config.hide_auto, form.data.hide_auto, config.climate_entity, config.transparent]);
      });
      for (const hide_auto of [true, false]) {
        form.dispatchEvent(new CustomEvent("value-changed", { detail: { value: { hide_auto } } }));
      }
      return { initial, labels, saved, selector: field.selector };
    }, { cardType, t2 });
    assert.deepEqual(result.selector, { boolean: {} });
    assert.equal(result.initial, false);
    assert.match(result.labels.ru, /скрыть/i);
    assert.match(result.labels.uk, /приховати/i);
    assert.match(result.labels.en, /hide/i);
    assert.deepEqual(result.saved, [[true, true, t2, false], [false, false, t2, false]]);
    assert.deepEqual(await calls(page), []);
  });

  test("Sync details also work with the old room map and hide for a single E1", async (t) => {
    const page = await openCard(t);
    await report(page, calendar, "on", {
      member_count: null,
      members: { [t2]: bindings, [t3]: { phase: "manual" } },
    });
    await page.locator(".e1-glass").click();
    const sync = page.locator('[data-detail="sync_temperature"]');
    await sync.waitFor();
    await report(page, calendar, "on", { member_count: 1, members: { [t2]: bindings } });
    assert.equal(await sync.isVisible(), false);
    assert.deepEqual(await calls(page), []);
  });

  test("T2 and T3 mirror the room plan through their own switches, never the device schedule", async (t) => {
    const page = await openCard(t, { touch: true, width: 320 });
    await page.evaluate((id) => {
      const peer = document.createElement(card.localName);
      peer.setConfig({ type: "custom:" + card.localName, climate_entity: id });
      peer.hass = hass;
      document.body.append(peer);
    }, t3);
    const views = page.locator(cardType);
    const first = icon(views.first(), "schedule");
    const second = icon(views.last(), "schedule");
    assert.equal(await first.getAttribute("data-phase"), "active");
    assert.equal(await second.getAttribute("data-phase"), "manual");
    await first.tap();
    assert.equal(await first.getAttribute("aria-busy"), "true");
    assert.deepEqual(await calls(page), [switchCall(calendar, false)]);
    for (const alias of [calendar, otherCalendar]) await report(page, alias, "off");
    for (const view of await views.all()) assert.equal(await lit(view, "schedule"), false);
    await second.tap();
    assert.deepEqual(await calls(page), [switchCall(calendar, false), switchCall(otherCalendar, true)]);
    for (const alias of [otherCalendar, calendar]) await report(page, alias, "on");
    for (const view of await views.all()) assert.equal(await lit(view, "schedule"), true);
    await second.press("Shift+Enter");
    assert.ok(page.url().endsWith(editorUrl));
  });

  test("A long press or Shift+Enter opens the correct room without toggling it", async (t) => {
    for (const keyboard of [false, true]) {
      const page = await openCard(t);
      const button = icon(page, "schedule");
      if (keyboard) await button.press("Shift+Enter");
      else {
        await button.hover();
        await page.mouse.down();
        await page.waitForURL("**" + editorUrl);
        await page.mouse.up();
      }
      assert.equal(new URL(page.url()).pathname + new URL(page.url()).search, editorUrl);
      assert.deepEqual(await calls(page), []);
    }
  });

  test("Empty plans lead admins to the editor without enabling a blank week", async (t) => {
    const page = await openCard(t);
    await report(page, calendar, "off", { has_intervals: false });
    await icon(page, "schedule").click();
    assert.ok(page.url().endsWith(editorUrl));
    assert.deepEqual(await calls(page), []);
  });

  test("Non-admins cannot enter the schedule editor or enable an empty plan", async (t) => {
    const page = await openCard(t, { admin: false });
    await report(page, calendar, "off", { has_intervals: false });
    await icon(page, "schedule").press("Shift+Enter");
    assert.ok(page.url().endsWith("/dashboard"));
    assert.deepEqual(await calls(page), []);
  });

  test("A paused plan remains switchable off even if enabling is unavailable", async (t) => {
    const page = await openCard(t);
    await report(page, bindings.ventilation, "paused");
    await report(page, calendar, "on", {
      can_enable: false,
      members: { [t2]: { ...bindings, phase: "paused" } },
    });
    assert.equal(await icon(page, "schedule").getAttribute("data-phase"), "paused");
    await icon(page, "schedule").click();
    assert.deepEqual(await calls(page), [switchCall(calendar, false)]);
  });

  test("The lock and valve monitor use the renamed switches with confirmed feedback", async (t) => {
    const page = await openCard(t);
    const expected = [];
    for (const key of ["child_lock", "valve_detection"]) {
      const button = icon(page, key),
        target = key === "child_lock";
      await button.click();
      expected.push(switchCall(bindings[key], target));
      assert.equal(await button.getAttribute("aria-busy"), "true");
      assert.deepEqual(await calls(page), expected);
      await report(page, bindings[key], target ? "on" : "off");
      assert.equal(await button.getAttribute("aria-pressed"), String(target));
      assert.notEqual(await button.getAttribute("aria-busy"), "true");
    }
  });

  for (const key of ["child_lock", "valve_detection"]) {
    test("an assumed " + key + " value does not acknowledge the command", async (t) => {
      const page = await openCard(t, { language: "en" });
      const button = icon(page, key);
      const next = key === "child_lock" ? "on" : "off";
      await button.click();
      assert.equal(await button.getAttribute("aria-busy"), "true");
      await report(page, bindings[key], next, { assumed_state: true });
      assert.equal(await button.getAttribute("aria-busy"), "true");
      assert.equal(await button.getAttribute("aria-disabled"), "true");
      assert.equal(await button.getAttribute("aria-pressed"), null);
      assert.match(await button.getAttribute("aria-label"), /confirmation/);
      await report(page, bindings[key], next, { assumed_state: false });
      assert.equal(await button.getAttribute("aria-busy"), "false");
      assert.equal(await button.getAttribute("aria-pressed"), String(next === "on"));
      assert.deepEqual(await calls(page), [switchCall(bindings[key], next === "on")]);
    });
  }

  test("Only the integration's confirmed window attribute drives the window indicator", async (t) => {
    const page = await openCard(t);
    const button = icon(page, "window_open");
    await report(page, bindings.window_open, "on");
    await report(page, windowContact, "on");
    assert.equal(await lit(page, "window_open"), false);
    assert.ok(await button.locator(".e1-window-closed").isVisible());
    await report(page, windowContact, "off");
    await report(page, bindings.window_open, "off");
    await report(page, bindings.ventilation, "waiting_open", { window_open: true });
    assert.equal(await lit(page, "window_open"), true);
    assert.ok(await button.locator(".e1-window-open").isVisible());
    await report(page, bindings.ventilation, "unknown_contacts", { window_open: null });
    assert.notEqual(await button.getAttribute("data-unknown"), null);
    assert.equal(await lit(page, "window_open"), false);
    await report(page, bindings.ventilation, "unavailable", { window_open: true });
    assert.notEqual(await button.getAttribute("data-unknown"), null);
    assert.deepEqual(await calls(page), []);
  });

  test("Room temperature uses the integration mean and its units, with no device fallback", async (t) => {
    const page = await openCard(t);
    const display = page.locator(".e1-current");
    await report(page, bindings.mean, "68.5", { unit_of_measurement: "°F" });
    assert.match(await display.textContent(), /68[.,]5\s*°F/);
    await page.locator(".e1-glass").click();
    const row = page.locator('[data-detail="mean"]');
    assert.match(await row.innerText(), /68[.,]5\s*°F/);
    await report(page, bindings.mean, "unavailable");
    assert.equal(await display.textContent(), "—");
    assert.match(await row.innerText(), /—/);
    await report(page, t2, "heat", { current_temperature: null });
    assert.equal(await display.textContent(), "—");
    await report(page, bindings.mean, "19.5", { unit_of_measurement: "°C" });
    assert.match(await display.textContent(), /19[.,]5\s*°C/);
    await page.evaluate((id) => card.setConfig({ climate_entity: id }), t3);
    assert.equal(await display.textContent(), "—");
  });

  test("Battery fill without numbers, warning thresholds, unknown readings and reduced motion", async (t) => {
    const page = await openCard(t);
    const battery = icon(page, "battery");
    assert.equal(await battery.locator(".e1-battery-percent").count(), 0);
    const fill = battery.locator(".e1-battery-fill");
    const animation = () => battery.evaluate((el) => getComputedStyle(el).animationName);
    for (const [value, level, color] of [
      [100, "good", "green"],
      [51, "good", "green"],
      [50, "warning", "yellow"],
      [21, "warning", "yellow"],
      [20, "low", "red"],
      [0, "low", "red"],
    ]) {
      await report(page, bindings.battery, String(value));
      assert.equal(await battery.getAttribute("data-level"), level);
      assert.equal(await hue(battery), color);
      assert.doesNotMatch(await battery.textContent(), /[0-9%]/);
      assert.doesNotMatch(await battery.getAttribute("aria-label"), /[0-9%]/);
      assert.match(await battery.getAttribute("aria-label"), {
        good: /Высокий/, warning: /Нормальный/, low: /Низкий/,
      }[level]);
      assert.ok(Math.abs(Number(await fill.getAttribute("width")) - value * 0.3) < 0.05);
      assert.equal((await animation()) !== "none", level === "low");
    }
    await page.emulateMedia({ reducedMotion: "reduce" });
    assert.equal(await animation(), "none");
    assert.equal(await hue(battery), "red");
    await page.emulateMedia({ reducedMotion: "no-preference" });
    for (const invalid of ["unknown", "unavailable", "101", "-1"]) {
      await report(page, bindings.battery, invalid);
      assert.equal(await battery.getAttribute("data-level"), "unknown");
      assert.equal(await hue(battery), "neutral");
      assert.equal(await animation(), "none");
      assert.match(await battery.getAttribute("aria-label"), /Недоступно/);
    }
    assert.deepEqual(await calls(page), []);
  });

  test("Two rows of four keep the wrench tappable to the right of the preset", async (t) => {
    const page = await openCard(t, { touch: true });
    for (const width of [320, 390, 460]) {
      await page.setViewportSize({ width, height: 980 });
      const { top, bottom } = await page.locator(".e1-face").evaluate((face) => {
        const mid = face.getBoundingClientRect().top + face.clientHeight / 2;
        const icons = Array.from(face.querySelectorAll("button[data-icon]"), (el) => {
          const { left, right, y } = el.getBoundingClientRect();
          return { name: el.dataset.icon, left, right, y };
        }).sort((a, b) => a.left - b.left);
        return { top: icons.filter(i => i.y < mid), bottom: icons.filter(i => i.y >= mid) };
      });
      assert.equal(top.length, 4);
      assert.deepEqual(bottom.map(i => i.name), ["window_open", "schedule", "preset", "fault"]);
      assert.ok(bottom[2].right <= bottom[3].left, "Preset must not overlap the wrench at " + width);
      await icon(page, "fault").tap();
      assert.equal(await page.evaluate(() => window.details.pop()), bindings.valve_alarm);
    }
    assert.deepEqual(await calls(page), []);
  });

  test("The alarm wrench is independent of the valve detection switch", async (t) => {
    const page = await openCard(t);
    const alarm = icon(page, "fault");
    const valve = icon(page, "valve_detection");
    for (const [state, color, label] of [
      ["off", "green", "Без ошибок"],
      ["on", "red", "Ошибка"],
      ["unavailable", "neutral", "Недоступно"],
    ]) {
      await report(page, bindings.valve_alarm, state);
      assert.ok(await alarm.locator(".e1-wrench").isVisible());
      assert.ok((await alarm.getAttribute("aria-label")).includes(label));
      assert.equal(await lit(page, "fault"), state === "on");
      assert.equal((await alarm.getAttribute("data-unknown")) !== null, state === "unavailable");
      assert.equal(await hue(alarm), color);
      assert.equal(await hue(valve), "rgb(104, 200, 239)");
      await report(page, bindings.valve_detection, "off");
      assert.equal(await hue(valve), "neutral");
      assert.equal(await valve.locator(".e1-check-disabled").count(), 0);
      assert.equal(await hue(alarm), color);
      await report(page, bindings.valve_detection, "on");
    }
    assert.deepEqual(await calls(page), []);
  });

  test("The preset glyph, tooltip and details follow the E1 independently of the HA calendar", async (t) => {
    const page = await openCard(t);
    const preset = icon(page, "preset");
    const detail = page.locator('[data-detail="preset"]');
    const glyphs = {
      manual: ".e1-preset-manual",
      away: ".e1-preset-away",
      auto: ".e1-preset-auto",
      waiting: ".e1-preset-waiting",
      unknown: ".e1-unknown",
    };
    await page.locator(".e1-glass").click();
    await preset.hover();
    await page.locator(".e1-tooltip").waitFor();
    for (const [mode, preset_mode, expected, label] of [
      ["heat", "manual", "manual", "Вручную"],
      ["heat", "away", "away", "Не дома"],
      ["heat", "auto", "auto", "Авто"],
      ["heat", "none", "waiting", "Ожидание режима"],
      ["heat", null, "unknown", "Недоступно"],
      ["heat", "unknown", "unknown", "Недоступно"],
      ["unavailable", "auto", "unknown", "Недоступно"],
    ]) {
      await report(page, t2, mode, { preset_mode });
      assert.equal(await preset.getAttribute("data-preset"), expected === "waiting" ? "unknown" : expected);
      for (const [name, selector] of Object.entries(glyphs)) {
        assert.equal(await preset.locator(selector).isVisible(), name === expected, selector);
      }
      const title = await preset.getAttribute("aria-label");
      assert.ok(title.startsWith("Предустановка · " + label), title);
      assert.equal(await page.locator(".e1-tooltip").innerText(), title);
      assert.equal(await detail.locator("dd").innerText(), label);
      assert.equal(await icon(page, "schedule").getAttribute("data-phase"), "active");
      assert.ok(await lit(page, "schedule"));
    }
    assert.deepEqual(await calls(page), []);
  });

  for (const [language, labels] of [
    ["ru", ["Вручную", "Не дома", "Авто"]],
    ["uk", ["Вручну", "Немає вдома", "Авто"]],
    ["en", ["Manual", "Away", "Auto"]],
  ]) {
    test(language + " – inline preset menu, current option and outside dismissal", async (t) => {
      const page = await openCard(t, { language, width: language === "ru" ? 460 : 320 });
      const preset = icon(page, "preset");
      await preset.click();
      const menu = presetMenu(page);
      await menu.waitFor();
      if (language === "ru" && process.env.CARD_PRESET_SCREENSHOT) {
        await page.locator(cardType).screenshot({ path: process.env.CARD_PRESET_SCREENSHOT });
      }
      const bounds = await menu.boundingBox();
      assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= page.viewportSize().width);
      for (const [i, mode] of ["manual", "away", "auto"].entries()) {
        const choice = option(page, mode);
        assert.ok(await choice.isVisible());
        assert.ok((await choice.innerText()).includes(labels[i]));
        assert.equal(await choice.getAttribute("aria-pressed"), String(mode === "manual"));
      }
      await option(page, "manual").click();
      assert.ok(await menu.isHidden());
      await preset.click();
      await page.mouse.click(4, 4);
      assert.ok(await menu.isHidden());
      for (const [mode, label] of [["away", labels[1]], ["auto", labels[2]]]) {
        await requestPreset(page, mode);
        const warning = presetWarning(page);
        assert.ok(await warning.isVisible());
        const message = await warning.locator("p").innerText();
        assert.match(message, { ru: /график/i, uk: /графік/i, en: /schedule/i }[language]);
        assert.ok(message.includes(label), message);
        assert.match(
          await cancelPreset(page).innerText(),
          { ru: /отмена/i, uk: /скасувати/i, en: /cancel/i }[language],
        );
        assert.ok(await cancelPreset(page).evaluate((b) => b.matches(":focus")));
        assert.ok(await confirmPreset(page).isVisible());
        assert.ok((await confirmPreset(page).innerText()).includes(label));
        const box = await warning.boundingBox();
        assert.ok(box.x >= 0 && box.x + box.width <= page.viewportSize().width);
        if (mode === "auto" && language === "ru" && process.env.CARD_AUTO_SCREENSHOT) {
          await page.locator(cardType).screenshot({ path: process.env.CARD_AUTO_SCREENSHOT });
        }
        await cancelPreset(page).click();
        assert.ok(await menu.isHidden());
      }
      assert.deepEqual(await page.evaluate(() => window.details), []);
      assert.deepEqual(await calls(page), []);
    });
  }

  test("Hiding Auto applies to both menus but an external Auto preset remains visible and reversible", async (t) => {
    const page = await openCard(t);
    const preset = icon(page, "preset");
    const detail = page.locator('[data-detail="preset"]');
    await page.evaluate((id) => card.setConfig({ climate_entity: id, hide_auto: true }), t2);
    await report(page, t2, "heat", { preset_mode: "auto" });
    assert.equal(await preset.getAttribute("data-preset"), "auto");
    assert.ok(await preset.locator(".e1-preset-auto").isVisible());
    await preset.click();
    assert.ok(await option(page, "auto").isHidden());
    assert.equal(await presetMenu(page).locator("button[data-option]:visible").count(), 2);
    await page.keyboard.press("Escape");
    await page.locator(".e1-glass").click();
    assert.equal(await detail.locator("dd").innerText(), "Авто");
    await detail.locator("button").click();
    assert.ok(await option(page, "auto").isHidden());
    assert.ok(await option(page, "away").isVisible());
    await option(page, "manual").click();
    await report(page, t2, "heat", { preset_mode: "manual" });
    assert.equal(await preset.getAttribute("data-preset"), "manual");
    await page.evaluate((id) => card.setConfig({ climate_entity: id, hide_auto: false }), t2);
    await preset.click();
    assert.ok(await option(page, "auto").isVisible());
    assert.deepEqual(await calls(page), [presetCall(t2, "manual")]);
  });

  for (const mode of ["away", "auto"]) {
    test(mode + " is immediate only if the room schedule is confirmed off", async (t) => {
      const page = await openCard(t);
      for (const state of ["unknown", "unavailable"]) {
        await report(page, calendar, state);
        await requestPreset(page, mode);
        assert.ok(await presetWarning(page).isVisible());
        assert.match(await presetWarning(page).innerText(), /график отопления не действует/i);
        if (state === "unknown") await page.keyboard.press("Escape");
        else await page.mouse.click(4, 4);
        assert.ok(await presetMenu(page).isHidden());
        assert.deepEqual(await calls(page), []);
      }
      await report(page, calendar, "off");
      await requestPreset(page, mode);
      assert.ok(await presetWarning(page).isHidden());
      assert.deepEqual(await calls(page), [presetCall(t2, mode)]);
    });

    test(mode + " confirmation cannot affect another valve or use a removed preset", async (t) => {
      const page = await openCard(t);
      await requestPreset(page, mode);
      const oldConfirm = await confirmPreset(page).elementHandle();
      await page.evaluate((id) => card.setConfig({ climate_entity: id }), t3);
      assert.ok(await presetWarning(page).isHidden());
      await oldConfirm.evaluate((b) => b.click());
      await requestPreset(page, mode);
      assert.ok(await presetWarning(page).isVisible());
      await report(page, t3, "heat", { preset_modes: ["manual", mode === "auto" ? "away" : "auto"] });
      assert.ok(await presetWarning(page).isHidden());
      await confirmPreset(page).evaluate((b) => b.click());
      assert.deepEqual(await calls(page), []);
    });

    test(mode + " repeated confirmation sends only one preset command to the selected E1", async (t) => {
      const page = await openCard(t);
      await report(page, calendar, "on", { sync_mode: true });
      await requestPreset(page, mode);
      assert.match(await presetWarning(page).innerText(), /на всех связанных E1 в комнате/i);
      assert.deepEqual(await calls(page), []);
      await confirmPreset(page).evaluate((b) => { b.click(); b.click(); });
      assert.ok(await presetMenu(page).isHidden());
      assert.equal(await icon(page, "preset").getAttribute("data-preset"), "manual");
      await report(page, t2, "heat", { preset_mode: mode });
      assert.ok(await lit(page, "schedule"));
      await requestPreset(page, mode);
      assert.ok(await presetMenu(page).isHidden());
      assert.deepEqual(await calls(page), [presetCall(t2, mode)]);
    });
  }

  for (const mode of ["on", "off", "unavailable"]) {
    for (const allow of [false, true]) {
      test(`manual preset, schedule ${mode} confirm ${allow}`, async (t) => {
        const page = await openCard(t);
        await report(page, calendar, mode);
        await requestPreset(page, "away");
        if (mode !== "off") {
          assert.deepEqual(await calls(page), []);
          await (allow ? confirmPreset(page) : cancelPreset(page)).click();
        }
        assert.deepEqual(await calls(page), mode === "off" || allow ? [presetCall(t2, "away")] : []);
      });
    }
  }

  test("A small dial has room for the warning and a changed sync setting invalidates it", async (t) => {
    const page = await openCard(t, { width: 320 });
    await page.evaluate((id) => card.setConfig({ climate_entity: id, illustration_size: 30 }), t2);
    await report(page, calendar, "on", { sync_mode: true });
    await requestPreset(page, "auto");
    const box = await presetWarning(page).boundingBox();
    const cardBox = await page.locator(cardType).boundingBox();
    assert.ok(box.y >= cardBox.y && box.y + box.height <= cardBox.y + cardBox.height);
    assert.ok(box.width > (await page.locator(".e1-face").boundingBox()).width);
    await report(page, bindings.battery, "65");
    assert.ok(await presetWarning(page).isVisible());
    await report(page, calendar, "on", { sync_mode: false });
    assert.ok(await presetMenu(page).isHidden());
    await confirmPreset(page).evaluate((b) => b.click());
    assert.deepEqual(await calls(page), []);
  });

  test("Ventilation reports need no dialog and invalidate an outstanding manual choice", async (t) => {
    const page = await openCard(t);
    const preset = icon(page, "preset");
    for (const pending of [false, true]) {
      if (pending) {
        await requestPreset(page, "auto");
        assert.ok(await presetWarning(page).isVisible());
      }
      await report(page, bindings.ventilation, "paused", { window_open: true });
      await report(page, t2, "heat", { preset_mode: "away", temperature: 5 });
      assert.ok(await presetMenu(page).isHidden());
      assert.equal(await preset.getAttribute("data-preset"), "away");
      await confirmPreset(page).evaluate((b) => b.click());
      await report(page, bindings.ventilation, "idle", { window_open: false });
      await report(page, t2, "heat", { preset_mode: "manual", temperature: 23 });
      assert.equal(await preset.getAttribute("data-preset"), "manual");
      assert.ok(await presetMenu(page).isHidden());
      assert.deepEqual(await calls(page), []);
    }
  });

  test("Preset selection and its opener remain in view on a short screen", async (t) => {
    const page = await openCard(t, { width: 360 });
    await page.setViewportSize({ width: 360, height: 340 });
    await page.locator(".e1-glass").click();
    const trigger = page.locator('[data-detail="preset"] button');
    await trigger.evaluate((el) => el.scrollIntoView({ block: "center" }));
    await trigger.press("Enter");
    const inView = (el) => el.evaluate((node) => {
      const box = node.getBoundingClientRect();
      return box.top >= 0 && box.bottom <= innerHeight;
    });
    assert.ok(await inView(presetMenu(page)));
    await page.keyboard.press("Escape");
    assert.ok(await inView(trigger));
    assert.deepEqual(await calls(page), []);
  });

  test("Away remains guarded via the details and keyboard when Auto is hidden", async (t) => {
    const page = await openCard(t);
    await page.evaluate((id) => card.setConfig({ climate_entity: id, hide_auto: true }), t2);
    await page.locator(".e1-glass").click();
    const trigger = page.locator('[data-detail="preset"] button');
    for (const accept of [false, true]) {
      await trigger.press("Enter");
      await page.keyboard.press("End");
      assert.ok(await option(page, "away").evaluate((b) => b.matches(":focus")));
      await page.keyboard.press("Enter");
      assert.ok(await presetWarning(page).isVisible());
      assert.deepEqual(await calls(page), []);
      if (accept) await page.keyboard.press("ArrowRight");
      await page.keyboard.press("Enter");
      assert.ok(await presetMenu(page).isHidden());
      assert.deepEqual(await calls(page), accept ? [presetCall(t2, "away")] : []);
    }
  });

  test("Touch selection waits for a matching device report without affecting the calendar", async (t) => {
    const page = await openCard(t, { touch: true, width: 320 });
    const preset = icon(page, "preset");
    await page.clock.install();
    await preset.tap();
    await option(page, "away").tap();
    assert.ok(await presetWarning(page).isVisible());
    assert.deepEqual(await calls(page), []);
    await confirmPreset(page).tap();
    assert.ok(await presetMenu(page).isHidden());
    await page.clock.fastForward(20000);
    assert.ok(await page.locator(".e1-error").isHidden());
    await report(page, bindings.battery, "42");
    await report(page, t3, "heat", { preset_mode: "away" });
    assert.equal(await preset.getAttribute("aria-busy"), "true");
    assert.equal(await preset.getAttribute("data-preset"), "manual");
    await preset.press("Enter");
    assert.ok(await presetMenu(page).isHidden());
    await report(page, t2, "heat", { preset_mode: "away" });
    assert.notEqual(await preset.getAttribute("aria-busy"), "true");
    assert.equal(await preset.getAttribute("data-preset"), "away");
    await page.locator(".e1-glass").tap();
    await page.locator('[data-detail="preset"] button').tap();
    assert.equal(await option(page, "away").getAttribute("aria-pressed"), "true");
    await option(page, "auto").tap();
    assert.ok(await presetWarning(page).isVisible());
    assert.deepEqual(await calls(page), [presetCall(t2, "away")]);
    await confirmPreset(page).tap();
    await report(page, t2, "heat", { preset_mode: "auto" });
    assert.ok(await preset.locator(".e1-preset-auto").isVisible());
    assert.equal(await page.locator('[data-detail="preset"] dd').innerText(), "Авто");
    assert.equal(await icon(page, "schedule").getAttribute("data-phase"), "active");
    assert.deepEqual(await page.evaluate(() => window.details), []);
    assert.deepEqual(await calls(page), [presetCall(t2, "away"), presetCall(t2, "auto")]);
  });

  test("Preset keyboard navigation skips unsupported modes, cancels and confirms", async (t) => {
    const page = await openCard(t);
    const preset = icon(page, "preset");
    const focused = () => page.evaluate(() => card.shadowRoot.activeElement?.dataset.option);
    await report(page, t2, "heat", { preset_modes: ["none", "eco", "manual", "auto"] });
    await preset.press("Enter");
    assert.equal(await focused(), "manual");
    assert.equal(await presetMenu(page).locator("button[data-option]:visible").count(), 2);
    for (const mode of ["none", "eco", "away"]) assert.ok(await option(page, mode).isHidden());
    await page.keyboard.press("ArrowDown");
    assert.equal(await focused(), "auto");
    await page.keyboard.press("ArrowUp");
    assert.equal(await focused(), "manual");
    await page.keyboard.press("Escape");
    assert.ok(await presetMenu(page).isHidden());
    assert.deepEqual(await calls(page), []);
    await preset.press("Space");
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Enter");
    assert.ok(await cancelPreset(page).evaluate((b) => b.matches(":focus")));
    assert.deepEqual(await calls(page), []);
    await page.keyboard.press("ArrowRight");
    assert.ok(await confirmPreset(page).evaluate((b) => b.matches(":focus")));
    await page.keyboard.press("Enter");
    assert.deepEqual(await calls(page), [presetCall(t2, "auto")]);
    await report(page, t2, "heat", { preset_mode: "auto" });
    await preset.press("Enter");
    assert.equal(await focused(), "auto");
    await page.keyboard.press("ArrowUp");
    await page.keyboard.press("Space");
    assert.deepEqual(await calls(page), [presetCall(t2, "auto"), presetCall(t2, "manual")]);
  });

  test("No unsupported preset is sent when the mode list or availability changes", async (t) => {
    const page = await openCard(t);
    const preset = icon(page, "preset");
    await report(page, t2, "heat", { preset_mode: "none", preset_modes: ["none", "manual", "auto"] });
    await preset.click();
    assert.ok(await option(page, "none").isHidden());
    assert.equal(await page.evaluate(() => card.shadowRoot.activeElement?.dataset.option), "manual");
    for (const [state, preset_modes] of [
      ["unavailable", ["manual", "auto"]],
      ["heat", ["none", "eco"]],
      ["heat", []],
      ["heat", null],
    ]) {
      await report(page, t2, state, { preset_modes });
      assert.equal(await preset.getAttribute("aria-disabled"), "true");
      await preset.press("Enter");
      assert.ok(await presetMenu(page).isHidden());
    }
    assert.deepEqual(await calls(page), []);
  });

  test("Changing the configured valve closes the menu and cancels pending confirmation", async (t) => {
    const page = await openCard(t);
    await page.clock.install();
    const preset = icon(page, "preset");
    const select = (id) => page.evaluate((id) => card.setConfig({ climate_entity: id }), id);
    await preset.click();
    await select(t3);
    assert.ok(await presetMenu(page).isHidden());
    await requestPreset(page, "away");
    await confirmPreset(page).click();
    assert.equal(await preset.getAttribute("aria-busy"), "true");
    await select(t2);
    await report(page, t3, "heat", { preset_mode: "away" });
    await page.clock.fastForward(31000);
    assert.ok(await page.locator(".e1-error").isHidden());
    assert.notEqual(await preset.getAttribute("aria-busy"), "true");
    assert.equal(await preset.getAttribute("data-preset"), "manual");
    assert.deepEqual(await calls(page), [presetCall(t3, "away")]);
  });

  for (const failure of ["rejection", "timeout"]) {
    test("Preset " + failure + " preserves the confirmed state and releases the control", async (t) => {
      const page = await openCard(t);
      if (failure === "rejection") await page.evaluate(() => { window.rejectService = true; });
      else await page.clock.install();
      const preset = icon(page, "preset");
      await requestPreset(page, "auto");
      await confirmPreset(page).click();
      if (failure === "timeout") {
        await page.clock.fastForward(29000);
        assert.equal(await preset.getAttribute("aria-busy"), "true");
        await page.clock.fastForward(2000);
      }
      const error = page.locator(".e1-error");
      await error.waitFor();
      assert.match(await error.innerText(), /[а-я]/i);
      assert.notEqual(await preset.getAttribute("aria-busy"), "true");
      assert.equal(await preset.getAttribute("data-preset"), "manual");
      await preset.click();
      assert.equal(await option(page, "manual").getAttribute("aria-pressed"), "true");
      assert.deepEqual(await calls(page), [presetCall(t2, "auto")]);
    });
  }

  test("Read-only indicators open the right HA entity and never send commands", async (t) => {
    const page = await openCard(t);
    for (const field of ["battery", "fault", "connected", "window_open"]) {
      await icon(page, field).click();
    }
    assert.deepEqual(await page.evaluate(() => window.details), [
      bindings.battery,
      bindings.valve_alarm,
      t2,
      bindings.ventilation,
    ]);
    assert.deepEqual(await calls(page), []);
    assert.ok(await page.locator(".e1-details").isHidden());
  });

  test("A built-in schedule conflict blocks activation and leaves all switches untouched", async (t) => {
    const page = await openCard(t);
    await report(page, calendar, "off", { can_enable: false });
    await icon(page, "schedule").click();
    const error = page.locator(".e1-error");
    assert.ok(await error.isVisible());
    assert.match(await error.innerText(), /Schedule.*выключен/);
    await report(page, bindings.child_lock, "unavailable");
    assert.equal(await icon(page, "child_lock").getAttribute("aria-disabled"), "true");
    await icon(page, "child_lock").press("Enter");
    assert.deepEqual(await calls(page), []);
  });

  test("Repeated input cannot double-switch a lock before its confirmation", async (t) => {
    const page = await openCard(t);
    const lock = icon(page, "child_lock");
    await lock.press("Enter");
    await lock.press("Enter");
    assert.deepEqual(await calls(page), [switchCall(bindings.child_lock, true)]);
    await report(page, bindings.child_lock, "on");
    await lock.press("Enter");
    assert.deepEqual(await calls(page), [
      switchCall(bindings.child_lock, true),
      switchCall(bindings.child_lock, false),
    ]);
  });

  test("Power follows HA feedback and disables the dial when heating is off", async (t) => {
    const page = await openCard(t);
    const power = page.locator(".e1-power");
    await page.clock.install();
    await power.click();
    await page.clock.fastForward(20000);
    assert.equal(await power.getAttribute("aria-busy"), "true");
    assert.ok(await page.locator(".e1-error").isHidden());
    await report(page, t2, "off");
    assert.equal(await power.getAttribute("aria-busy"), "false");
    const ring = page.locator(".e1-ring");
    assert.equal(await ring.getAttribute("aria-disabled"), "true");
    await power.click();
    await page.clock.fastForward(29000);
    assert.equal(await power.getAttribute("aria-busy"), "true");
    await page.clock.fastForward(2000);
    assert.equal(await power.getAttribute("aria-busy"), "false");
    assert.ok(await page.locator(".e1-error").isVisible());
    assert.deepEqual(
      await calls(page),
      ["off", "heat"].map((hvac_mode) => ["climate", "set_hvac_mode", { hvac_mode }, { entity_id: t2 }]),
    );
  });

  test("Keyboard steps and a clockwise bezel turn issue a single command per gesture", async (t) => {
    const page = await openCard(t);
    const ring = page.locator(".e1-ring");
    await ring.press("ArrowUp");
    assert.deepEqual(await calls(page), [
      ["climate", "set_temperature", { temperature: 23.5 }, { entity_id: t2 }],
    ]);
    await report(page, t2, "heat", { temperature: 23.5 });
    const { x, y, width, height } = await ring.boundingBox();
    await page.mouse.move(x + width / 2, y + height * 0.025);
    await page.mouse.down();
    await page.mouse.move(x + width * 0.85, y + height * 0.15, { steps: 10 });
    assert.equal((await calls(page)).length, 1);
    await page.mouse.up();
    const log = await calls(page);
    assert.equal(log.length, 2);
    const result = log[1][2].temperature;
    assert.deepEqual(log[1], ["climate", "set_temperature", { temperature: result }, { entity_id: t2 }]);
    assert.ok(result > 23.5 && result <= 30 && Number.isInteger(result * 2));
  });

  test("A rejected service call shows a localized error and keeps the reported lock state", async (t) => {
    const page = await openCard(t);
    await page.evaluate(() => {
      window.rejectService = true;
    });
    await icon(page, "child_lock").click();
    const error = page.locator(".e1-error");
    await error.waitFor();
    assert.match(await error.innerText(), /[а-я]/i);
    assert.equal(await lit(page, "child_lock"), false);
    assert.notEqual(await icon(page, "child_lock").getAttribute("aria-busy"), "true");
    assert.deepEqual(await calls(page), [switchCall(bindings.child_lock, true)]);
  });

  test("A missing device acknowledgment clears pending UI without retrying", async (t) => {
    const page = await openCard(t);
    await page.clock.install();
    const button = icon(page, "valve_detection");
    await button.click();
    await report(page, bindings.battery, "86");
    assert.equal(await button.getAttribute("aria-busy"), "true");
    await page.clock.fastForward(7000);
    await page.locator(".e1-error").waitFor();
    assert.notEqual(await button.getAttribute("aria-busy"), "true");
    assert.equal(await lit(page, "valve_detection"), true);
    assert.deepEqual(await calls(page), [switchCall(bindings.valve_detection, false)]);
  });

  for (const event of ["timeout", "report", "new valve", "remount"]) {
    test("A stalled temperature service releases the card on " + event, async (t) => {
      const page = await openCard(t);
      await page.clock.install();
      await stallServices(page);
      const ring = page.locator(".e1-ring");
      const power = page.locator(".e1-power");
      await ring.press("ArrowUp");
      await ring.press("ArrowDown");
      assert.equal((await calls(page)).length, 1);
      assert.equal(await power.getAttribute("aria-disabled"), "true");

      if (event === "timeout") {
        await page.clock.fastForward(7000);
        assert.ok(await page.locator(".e1-error").isVisible());
      } else if (event === "report") {
        await report(page, t2, "heat", { temperature: 23.5 });
      } else if (event === "new valve") {
        await page.evaluate((id) => card.setConfig({ climate_entity: id }), t3);
      } else {
        await page.evaluate(() => {
          card.remove();
          document.body.append(card);
        });
      }
      assert.equal(await power.getAttribute("aria-disabled"), "false");
      assert.equal(await icon(page, "preset").getAttribute("aria-disabled"), "false");
      assert.equal((await calls(page)).length, 1);

      await ring.press("ArrowDown");
      const entity_id = event === "new valve" ? t3 : t2;
      const temperature = event === "report" ? 23 : 22.5;
      assert.deepEqual((await calls(page))[1], [
        "climate", "set_temperature", { temperature }, { entity_id },
      ]);
      // A late completion of request 1 cannot release or overwrite request 2.
      await page.evaluate((ok) => ok ? requests[0].resolve() : requests[0].reject(), event === "timeout");
      await ring.press("ArrowUp");
      assert.equal((await calls(page)).length, 2);
      assert.equal(await power.getAttribute("aria-disabled"), "true");
      assert.ok(await page.locator(".e1-error").isHidden());
      await report(page, entity_id, "heat", { temperature });
      assert.equal(await power.getAttribute("aria-disabled"), "false");
    });
  }

  test("A late preset failure cannot clear the new power command after timeout", async (t) => {
    const page = await openCard(t);
    await page.clock.install();
    await stallServices(page);
    await requestPreset(page, "away");
    await confirmPreset(page).click();
    const power = page.locator(".e1-power");
    await page.clock.fastForward(29000);
    assert.equal(await power.getAttribute("aria-disabled"), "true");
    await page.clock.fastForward(2000);
    assert.equal(await power.getAttribute("aria-disabled"), "false");
    await power.click();
    await page.evaluate(() => requests[0].reject());
    assert.equal(await power.getAttribute("aria-busy"), "true");
    assert.ok(await page.locator(".e1-error").isHidden());
    await report(page, t2, "off");
    assert.equal(await power.getAttribute("aria-busy"), "false");
    assert.deepEqual(await calls(page), [
      presetCall(t2, "away"),
      ["climate", "set_hvac_mode", { hvac_mode: "off" }, { entity_id: t2 }],
    ]);
  });
});

describe("Per-valve diagnostics and calibration", () => {
  const menu = (page) => page.locator(".e1-health-menu");
  const action = (page, name) => menu(page).locator('[data-health-action="' + name + '"]');

  async function condition(page, health, reason, revision) {
    await page.evaluate(({ calendar, t2, health, reason, revision }) => {
      Object.assign(hass.states[calendar].attributes.members[t2], {
        health, health_reason: reason, calibration_revision: revision,
      });
      hass.callWS = async (command) => calls.push(structuredClone(command));
      card.hass = hass;
    }, { calendar, t2, health, reason, revision });
  }

  const calibrationButton = "button.renamed_calibrate";
  async function diagnostic(page, status, reason, revision, health = reason === "ok" ? "ok" : "attention") {
    await page.evaluate(({ calendar, t2, status, calibrationButton }) => {
      const member = hass.states[calendar].attributes.members[t2];
      member.calibration_state = status;
      member.calibration_button = calibrationButton;
    }, { calendar, t2, status, calibrationButton });
    await condition(page, health, reason, revision);
  }

  for (const [language, done, needed, waiting] of [
    ["en", "Complete", "Required", "Waiting for mode"],
    ["ru", "Выполнена", "Требуется", "Ожидание режима"],
    ["uk", "Виконано", "Потрібне", "Очікування режиму"],
  ]) {
    test(language + " – calibration status updates in the compact menu without a button press", async (t) => {
      const page = await openCard(t, { language, width: 240, touch: true });
      await diagnostic(page, "on", "ok");
      await icon(page, "fault").tap();
      const item = action(page, "calibrate");
      assert.equal(await item.locator("small").innerText(), done);
      assert.ok((await item.getAttribute("aria-label")).includes(done));
      assert.ok(await menu(page).evaluate((panel) => [...panel.querySelectorAll("button:not([hidden])")]
        .every(button => button.offsetHeight >= 44 && button.scrollWidth <= button.clientWidth + 1)));
      await diagnostic(page, "off", "uncalibrated");
      assert.equal(await item.locator("small").innerText(), needed);
      assert.equal(await hue(icon(page, "fault")), "red");
      await item.tap();
      assert.ok(await page.locator("dialog.e1-health").isVisible());
      assert.equal(await page.locator(".e1-health [data-run]").count(), 0);
      await page.keyboard.press("Escape");
      assert.deepEqual(await calls(page), []);
    });

    test(language + " – MQTT none waits for a preset without selecting one", async (t) => {
      const page = await openCard(t, { language });
      await report(page, t2, "heat", { preset_mode: "none", preset_modes: ["none", "manual", "auto", "away"] });
      const preset = icon(page, "preset");
      assert.ok(await preset.locator(".e1-preset-waiting").isVisible());
      assert.ok((await preset.getAttribute("aria-label")).includes(waiting));
      await preset.click();
      assert.equal(await presetMenu(page).locator("[aria-pressed=true], [data-option=none]").count(), 0);
      await report(page, t2, "heat", { preset_mode: "manual" });
      assert.ok(await preset.locator(".e1-preset-waiting").isHidden());
      assert.equal(await option(page, "manual").getAttribute("aria-pressed"), "true");
      assert.deepEqual(await calls(page), []);
    });
  }

  for (const [status, health, reason, buttonState] of [
    ["on", "ok", "ok", "unknown"],
    ["off", "attention", "uncalibrated", "2026-01-01T10:00:00+00:00"],
    ["off", "recovering", "uncalibrated", "unknown"],
  ]) {
    test(`Explicit calibration, reported ${status}, health ${health}, only uses the revision`, async (t) => {
      const page = await openCard(t, { width: 320 });
      await report(page, calibrationButton, buttonState);
      await diagnostic(page, status, reason, "one", health);
      assert.equal(await lit(page, "fault"), health === "attention");
      await icon(page, "fault").click();
      await action(page, "calibrate").click();
      const dialog = page.locator("dialog.e1-health");
      const message = await dialog.innerText();
      assert.ok(message.includes(calibrationButton));
      assert.ok(message.includes(status === "on" ? "Калибровка выполнена" : "Требуется калибровка"));
      assert.ok(!message.includes(buttonState));
      const run = dialog.locator("[data-run]");
      assert.ok(await run.isDisabled());
      await dialog.locator("input").check();
      assert.deepEqual(await calls(page), []);
      await run.click();
      assert.ok(await run.isDisabled());
      assert.match(await dialog.innerText(), /Дождитесь ответа/);
      assert.deepEqual(await calls(page), [{
        type: "aqara_e1/calibrate", entry_id: entryId, climate: t2, revision: "one", mounted: true,
      }]);
    });
  }

  for (const [status, label] of [["unknown", "Нет данных"], ["unavailable", "Недоступно"], ["missing", "Нет датчика"]]) {
    test("Calibration stays blocked with a stale revision and sensor " + status, async (t) => {
      const page = await openCard(t);
      await report(page, calibrationButton, "unknown");
      await diagnostic(page, status, "calibration_unknown", "stale");
      await icon(page, "fault").click();
      assert.match(await menu(page).innerText(), /Статус калибровки неизвестен/);
      assert.equal(await action(page, "calibrate").locator("small").innerText(), label);
      await action(page, "calibrate").click();
      assert.equal(await page.locator(".e1-health input, .e1-health [data-run]").count(), 0);
      assert.deepEqual(await calls(page), []);
    });
  }

  test("Non-admins see calibration status without an actuator or confirmation", async (t) => {
    const page = await openCard(t, { admin: false });
    await report(page, calibrationButton, "unknown");
    await diagnostic(page, "off", "uncalibrated", "one");
    await icon(page, "fault").click();
    await action(page, "calibrate").click();
    const dialog = page.locator("dialog.e1-health");
    assert.match(await dialog.innerText(), /Требуется калибровка/);
    assert.ok(!(await dialog.innerText()).includes(calibrationButton));
    assert.equal(await dialog.locator("input, [data-run]").count(), 0);
    assert.deepEqual(await calls(page), []);
  });

  test("Unavailable actuator or a new diagnostic invalidates an open confirmation", async (t) => {
    const page = await openCard(t);
    await report(page, calibrationButton, "unknown");
    await diagnostic(page, "on", "ok", "one");
    const dialog = page.locator("dialog.e1-health");
    const confirm = async () => {
      await icon(page, "fault").click();
      await action(page, "calibrate").click();
      await dialog.locator("input").check();
    };
    await confirm();
    await report(page, calibrationButton, "unavailable");
    assert.ok(await dialog.isHidden());
    await report(page, calibrationButton, "unknown");
    await confirm();
    await diagnostic(page, "off", "uncalibrated", "two");
    assert.ok(await dialog.isHidden());
    await confirm();
    await report(page, bindings.valve_alarm, "on");
    assert.ok(await dialog.isHidden());
    assert.deepEqual(await calls(page), []);
  });

  for (const [language, ready, required] of [
    ["en", "Ready", "Calibration required"],
    ["ru", "Всё в порядке", "Требуется калибровка"],
    ["uk", "Усе гаразд", "Потрібне калібрування"],
  ]) {
    test(language + " – compact wrench menu shows status and opens the bound alarm", async (t) => {
      const page = await openCard(t, { language, width: 240, touch: true });
      await condition(page, "ok", "ok");
      const wrench = icon(page, "fault");
      assert.equal(await wrench.getAttribute("aria-expanded"), "false");
      await wrench.tap();
      const panel = menu(page);
      assert.ok(await panel.isVisible());
      assert.equal(await wrench.getAttribute("aria-expanded"), "true");
      assert.ok(await page.locator("dialog.e1-health").isHidden());
      assert.ok((await panel.locator(".e1-health-status").textContent()).includes(ready));
      assert.ok(await action(page, "calibrate").isHidden());
      assert.ok(await action(page, "settings").isVisible());
      assert.ok(await page.locator(".e1-value").isHidden());
      const bounds = await panel.boundingBox();
      const face = await page.locator(".e1-face").boundingBox();
      assert.ok(bounds.x >= -1 && bounds.x + bounds.width <= page.viewportSize().width + 1);
      assert.ok(Math.abs(bounds.y + bounds.height / 2 - face.y - face.height / 2) <= 1);
      assert.ok(await panel.evaluate((el) => el.scrollWidth <= el.clientWidth + 1));
      await action(page, "details").tap();
      assert.ok(await panel.isHidden());
      assert.ok(await page.locator(".e1-value").isVisible());
      assert.deepEqual(await page.evaluate(() => window.details), [bindings.valve_alarm]);
      assert.deepEqual(await calls(page), []);
    });

    test("The wrench requires a mounted confirmation in " + language, async (t) => {
      const page = await openCard(t, { language, width: 320 });
      await condition(page, "attention", "uncalibrated", "test-revision");
      assert.ok(await lit(page, "fault"));
      await icon(page, "fault").click();
      const dialog = page.locator("dialog.e1-health");
      assert.ok(await dialog.isHidden());
      assert.ok((await menu(page).locator(".e1-health-status").textContent()).includes(required));
      await action(page, "calibrate").click();
      assert.ok(await menu(page).isHidden());
      assert.ok(await dialog.isVisible());
      assert.match(await dialog.innerText(), /climate.living_room/);
      const start = dialog.locator("[data-run]");
      assert.ok(await start.isDisabled());
      assert.deepEqual(await calls(page), []);
      await dialog.locator("input").check();
      await start.click();
      assert.ok(await start.isDisabled());
      assert.deepEqual(await calls(page), [{
        type: "aqara_e1/calibrate", entry_id: entryId, climate: t2,
        revision: "test-revision", mounted: true,
      }]);
      await condition(page, "recovering", "recovering");
      assert.ok(await dialog.isHidden());
      assert.equal(await icon(page, "fault").evaluate(el => getComputedStyle(el).color), "rgb(255, 172, 71)");
      await condition(page, "ok", "ok");
      assert.equal(await icon(page, "fault").evaluate(el => getComputedStyle(el).color), "rgb(67, 214, 142)");
      await condition(page, "unavailable", "offline");
      assert.ok(await icon(page, "fault").evaluate(el => el.hasAttribute("data-unknown")));
    });
  }

  test("Wrench and preset menus dismiss each other and share keyboard and outside dismissal", async (t) => {
    const page = await openCard(t, { width: 320 });
    await condition(page, "ok", "ok");
    const wrench = icon(page, "fault");
    const preset = icon(page, "preset");
    const panel = menu(page);
    await wrench.press("Enter");
    assert.ok(await panel.isVisible());
    const focused = () => panel.locator("button:focus").getAttribute("data-health-action");
    const first = await focused();
    await page.keyboard.press("ArrowRight");
    assert.notEqual(await focused(), first);
    await page.keyboard.press("Escape");
    assert.ok(await panel.isHidden());
    assert.ok(await wrench.evaluate((el) => el.matches(":focus")));
    assert.equal(await wrench.getAttribute("aria-expanded"), "false");
    await wrench.click();
    await wrench.click();
    assert.ok(await panel.isHidden());
    await wrench.click();
    await page.mouse.click(4, 4);
    assert.ok(await panel.isHidden());
    await wrench.click();
    await preset.click();
    assert.ok(await panel.isHidden());
    assert.ok(await presetMenu(page).isVisible());
    await wrench.click();
    assert.ok(await panel.isVisible());
    assert.ok(await presetMenu(page).isHidden());
    assert.ok(await page.locator(".e1-tooltip").isHidden());
    await page.evaluate((id) => card.setConfig({ climate_entity: id }), t3);
    assert.ok(await panel.isHidden());
    assert.deepEqual(await calls(page), []);
    assert.deepEqual(await page.evaluate(() => window.details), []);
  });

  test("The wrench stays tappable at minimum scale and the menu returns to the dial when enlarged", async (t) => {
    const page = await openCard(t, { width: 320, touch: true });
    await condition(page, "attention", "valve_alarm");
    const wrench = icon(page, "fault");
    for (const size of [30, 100]) {
      await page.evaluate(({ t2, size }) => card.setConfig({ climate_entity: t2, illustration_size: size }), { t2, size });
      await wrench.tap();
      const box = await menu(page).boundingBox();
      const dial = await page.locator(".e1-face").boundingBox();
      if (size === 30) assert.ok(box.y >= dial.y + dial.height);
      else assert.ok(box.y >= dial.y && box.y + box.height <= dial.y + dial.height);
      await wrench.tap();
      assert.ok(await menu(page).isHidden());
    }
    assert.deepEqual(await calls(page), []);
  });

  test("A lost valve diagnostic removes calibration and preserves keyboard dismissal", async (t) => {
    const page = await openCard(t, { width: 320 });
    await condition(page, "attention", "uncalibrated", "revision");
    await icon(page, "fault").press("Enter");
    await page.keyboard.press("End");
    const calibrate = action(page, "calibrate");
    assert.ok(await calibrate.evaluate((el) => el.matches(":focus")));
    await report(page, bindings.valve_alarm, "unavailable");
    assert.ok(await calibrate.isHidden());
    assert.ok(await action(page, "details").evaluate((el) => el.matches(":focus")));
    await page.keyboard.press("Escape");
    assert.ok(await menu(page).isHidden());
    await report(page, bindings.valve_alarm, "off", { restored: true });
    await icon(page, "fault").click();
    assert.ok(await calibrate.isHidden());
    await report(page, bindings.valve_alarm, "off", { restored: false, assumed_state: true });
    assert.ok(await calibrate.isHidden());
    await report(page, bindings.valve_alarm, "off", { restored: false, assumed_state: false });
    assert.ok(await calibrate.isVisible());
    await calibrate.click();
    await page.locator(".e1-health input").check();
    await report(page, bindings.valve_alarm, "on");
    assert.ok(await page.locator("dialog.e1-health").isHidden());
    assert.deepEqual(await calls(page), []);
  });

  test("An open menu follows recovery and loss of connection without sending commands", async (t) => {
    const page = await openCard(t, { width: 240, touch: true });
    await condition(page, "ok", "ok");
    await icon(page, "fault").tap();
    const status = menu(page).locator(".e1-health-status");
    await condition(page, "recovering", "recovering");
    assert.equal(await status.innerText(), "Восстановление настроек");
    await report(page, t2, "unavailable");
    assert.equal(await status.innerText(), "Нет связи");
    await condition(page, "ok", "ok");
    await report(page, t2, "heat");
    assert.equal(await status.innerText(), "Всё в порядке");
    assert.ok(await menu(page).isVisible());
    assert.deepEqual(await calls(page), []);
  });

  test("A missing calibration revision keeps the motor action hidden", async (t) => {
    const page = await openCard(t);
    await condition(page, "attention", "uncalibrated");
    await icon(page, "fault").click();
    assert.ok(await menu(page).isVisible());
    assert.ok(await action(page, "calibrate").isHidden());
    assert.ok(await action(page, "details").isVisible());
    assert.ok(await action(page, "settings").isVisible());
    assert.deepEqual(await calls(page), []);
  });

  test("A new incident cancels the old confirmation and an alarm never offers motor movement", async (t) => {
    const page = await openCard(t);
    await condition(page, "attention", "setup", "before");
    await icon(page, "fault").click();
    await action(page, "calibrate").click();
    await page.locator(".e1-health input").check();
    await condition(page, "attention", "setup", "after");
    assert.ok(await page.locator(".e1-health").isHidden());
    await condition(page, "attention", "valve_alarm", "stale");
    await icon(page, "fault").click();
    assert.equal(await page.locator(".e1-health input").count(), 0);
    assert.ok(await action(page, "calibrate").isHidden());
    await action(page, "settings").click();
    assert.ok(await menu(page).isHidden());
    assert.equal(new URL(page.url()).search, "?entry_id=" + entryId + "&room=1&step=4");
    assert.deepEqual(await calls(page), []);
  });

  test("Non-admins have no motor action, fixed policies cannot be toggled", async (t) => {
    const page = await openCard(t, { admin:false });
    await page.evaluate(({calendar,t2}) => {
      hass.states[calendar].attributes.members[t2].child_lock_policy = "on";
    }, {calendar,t2});
    await condition(page, "attention", "uncalibrated", "revision");
    assert.equal(await icon(page, "child_lock").getAttribute("aria-disabled"), "true");
    await icon(page, "child_lock").evaluate(el => el.click());
    await icon(page, "fault").click();
    assert.ok(await menu(page).isVisible());
    assert.ok(await action(page, "calibrate").isHidden());
    assert.ok(await action(page, "settings").isHidden());
    assert.ok(await action(page, "details").isVisible());
    assert.equal(await page.locator(".e1-health input").count(), 0);
    assert.deepEqual(await calls(page), []);
  });
});

describe("Commands awaiting device reports", () => {
  async function reloadMap(page) {
    await page.evaluate((calendar) => {
      const states = { ...hass.states };
      delete states[calendar];
      card.hass = { ...hass, states };
      card.hass = hass;
    }, calendar);
  }

  for (const key of ["ArrowUp", "ArrowDown"]) {
    for (const sending of [false, true]) {
      for (const gap of [false, true]) {
        const title = "temperature " + (sending ? "sending" : "no ACK") + " gap " + gap + " second " + key;
        test(title, async (t) => {
          const page = await openCard(t);
          const member = { ...bindings, valve_ref: "e1" };
          await report(page, calendar, "on", { members: { [t2]: member } });
          if (sending) await stallServices(page);
          const ring = page.locator(".e1-ring");
          await ring.press("ArrowUp");
          if (gap) await reloadMap(page);
          assert.equal(await ring.getAttribute("aria-valuenow"), "23.5");
          assert.equal(await page.locator(".e1-power").getAttribute("aria-disabled"), "true");
          await ring.press(key);
          const expected = sending ? [23.5] : [23.5, key === "ArrowUp" ? 24 : 23];
          assert.deepEqual((await calls(page)).map((c) => c[2].temperature), expected);

          // A replacement under the same entity name starts from its own target.
          await report(page, calendar, "on", {
            members: { [t2]: { ...member, valve_ref: "replacement" } },
          });
          assert.equal(await ring.getAttribute("aria-valuenow"), "23");
          assert.equal(await page.locator(".e1-power").getAttribute("aria-disabled"), "false");
          assert.equal((await calls(page)).length, expected.length);
        });
      }
    }
  }

  async function linkedRing(t) {
    const page = await openCard(t);
    await report(page, calendar, "on", { members: { [t2]: { ...bindings, valve_ref: "e1" } } });
    return { page, ring: page.locator(".e1-ring") };
  }

  for (const reverted of [false, true]) {
    for (const update of ["none", "sensor", "room", "lost-room", "t2-attribute"]) {
      test("unconfirmed target revert=" + reverted + " update=" + update, async (t) => {
        const { page, ring } = await linkedRing(t);
        await page.clock.install();
        await ring.press("ArrowUp");
        await stallServices(page);
        await ring.press(reverted ? "ArrowDown" : "ArrowUp");
        assert.equal(await page.evaluate(() => requests.length), 1);
        if (update === "sensor") await report(page, bindings.mean, "21.0");
        if (update === "room") await report(page, calendar, "on", { sync_mode: true });
        if (update === "lost-room") await reloadMap(page);
        if (update === "t2-attribute") await report(page, t2, "heat", { current_temperature: 21 });
        await ring.press("ArrowUp");
        const target = reverted ? 23 : 24;
        assert.deepEqual((await calls(page)).map((c) => c[2].temperature), [23.5, target]);
        await page.evaluate(() => requests[0].resolve());
        if (!reverted) await report(page, t2, "heat", { temperature: target });
        // A reversal with no intermediate report can legitimately end where it began.
        await page.clock.fastForward(7000);
        assert.equal(await page.locator(".e1-power").getAttribute("aria-disabled"), "false");
        assert.ok(await page.locator(".e1-error").isHidden());
        assert.equal((await calls(page)).length, 2);
      });
    }
  }

  for (const unrelated of [false, true]) {
    for (const step of ["ArrowUp", "ArrowDown"]) {
      test("late first report after immediate correction, unrelated=" + unrelated + " " + step, async (t) => {
        const { page, ring } = await linkedRing(t);
        await ring.press("ArrowUp");
        await ring.press("ArrowDown");
        if (unrelated) await report(page, bindings.mean, "21.0");
        await report(page, t2, "heat", { temperature: 23.5 });
        assert.equal(await ring.getAttribute("aria-valuenow"), "23");
        await ring.press(step);
        const target = step === "ArrowUp" ? 23.5 : 22.5;
        assert.deepEqual((await calls(page)).map((c) => c[2].temperature), [23.5, 23, target]);
        await report(page, t2, "heat", { temperature: 23 });
        await report(page, t2, "heat", { temperature: target });
        assert.equal(await page.locator(".e1-power").getAttribute("aria-disabled"), "false");
      });
    }
  }

  function temperatureCalls(targets) {
    return targets.map((temperature) => ["climate", "set_temperature", { temperature }, { entity_id: t2 }]);
  }

  async function startStep(page, ring, step) {
    const { x, y, width, height } = await ring.boundingBox();
    const angle = 0.4 * step;
    await page.mouse.move(x + width / 2, y + height * 0.025);
    await page.mouse.down();
    await page.mouse.move(
      x + width * (0.5 + 0.475 * Math.sin(angle)),
      y + height * (0.5 - 0.475 * Math.cos(angle)),
      { steps: 4 },
    );
  }

  async function reportUnits(page, fahrenheit, temperature = fahrenheit ? 73 : 23) {
    const unit = fahrenheit ? "°F" : "°C";
    await page.evaluate((value) => { hass.config.unit_system.temperature = value; }, unit);
    await report(page, t2, "heat", {
      temperature_unit: unit,
      temperature,
      min_temp: fahrenheit ? 41 : 5,
      max_temp: fahrenheit ? 86 : 30,
      target_temp_step: 0.5,
    });
  }

  // Use the same HA readings and expected service arguments as the MQTT tests.
  const steps = JSON.parse(readFileSync(new URL("../tests/dial-steps.json", import.meta.url), "utf8"));
  assert.equal(steps.length, 6);
  for (const { unit, native, target, next, previous } of steps) {
    test(`E1 dial step from ${native} °C displayed as ${target} ${unit}`, async (t) => {
      const { page, ring } = await linkedRing(t);
      const fahrenheit = unit === "°F";
      const exact = fahrenheit ? (native * 18 + 320) / 10 : native;
      const power = page.locator(".e1-power");
      await reportUnits(page, fahrenheit, target);
      await ring.press("ArrowUp");
      assert.deepEqual(await calls(page), temperatureCalls([next]));
      // Move back through the original exact step before any reply arrives.
      await ring.press("ArrowDown");
      await ring.press("ArrowDown");
      assert.deepEqual(await calls(page), temperatureCalls([next, exact, previous]));
      // HA can skip intermediate replies and round the last one to whole °F.
      const rounded = fahrenheit ? ({ 21: 69, 22: 71, 23: 72 })[native] : previous;
      await report(page, t2, "heat", { temperature: rounded });
      assert.equal(await power.getAttribute("aria-disabled"), "false");

      // 72 °F after requesting 72.5 °F must return to 73.4 °F in one turn.
      await startStep(page, ring, 1);
      await page.mouse.up();
      assert.deepEqual(await calls(page), temperatureCalls([next, exact, previous, exact]));
      await report(page, t2, "heat", { temperature: target });
      assert.equal(await power.getAttribute("aria-disabled"), "false");

      // Some MQTT discovery payloads omit temp_step. A half-degree reply
      // is also valid when HA has been configured to display that precision.
      await report(page, t2, "heat", { target_temp_step: undefined });
      await startStep(page, ring, -1);
      await page.mouse.up();
      assert.deepEqual(await calls(page), temperatureCalls([next, exact, previous, exact, previous]));
      await report(page, t2, "heat", { temperature: Math.round(previous * 2) / 2 });
      assert.equal(await power.getAttribute("aria-disabled"), "false");

      if (fahrenheit && native === 22) {
        await page.clock.install();
        await report(page, t2, "heat", { temperature: 72 });
        await ring.press("ArrowUp");
        await report(page, t2, "heat", { current_temperature: 68 });
        assert.equal(await power.getAttribute("aria-disabled"), "true");
        await page.clock.fastForward(6100);
        assert.equal(await power.getAttribute("aria-disabled"), "false");
        assert.equal(await page.locator(".e1-error").isVisible(), false);
        assert.deepEqual(await calls(page), temperatureCalls([next, exact, previous, exact, previous, next]));
      }
    });
  }

  for (const [target, key, language, warning] of [
    [4, "ArrowDown", "en", "Target outside the allowed range. Wait for a new reading."],
    [31, "ArrowUp", "ru", "Заданная температура вне диапазона. Дождитесь нового показания."],
    [41, "ArrowUp", "uk", "Задана температура поза діапазоном. Зачекайте на нове показання."],
    [55, "ArrowUp", "en", "Target outside the allowed range. Wait for a new reading."],
  ]) {
    test("Invalid target on dial " + target + " °C " + key, async (t) => {
      const page = await openCard(t, { language });
      const ring = page.locator(".e1-ring");
      const glass = page.locator(".e1-glass");
      await startStep(page, ring, 1);
      assert.equal(await ring.getAttribute("data-turning"), "");
      await report(page, t2, "heat", { temperature_unit: "°C", temperature: target, min_temp: 5, max_temp: 30 });
      await page.mouse.up();
      assert.equal(await ring.getAttribute("data-turning"), null);
      assert.equal(await ring.getAttribute("aria-disabled"), "true");
      assert.equal(await ring.getAttribute("aria-valuenow"), null);
      assert.equal(await page.locator(".e1-power").getAttribute("aria-disabled"), "false");
      await ring.press(key);
      await startStep(page, ring, -1);
      await page.mouse.up();
      await glass.click();
      assert.equal(await page.locator("#setpoint-value").innerText(), warning);
      await glass.click();
      assert.deepEqual(await calls(page), []);

      // The boundary itself remains valid, and recovery never replays input.
      const limit = key === "ArrowDown" ? 5 : 30;
      await report(page, t2, "heat", { temperature: limit });
      assert.equal(await ring.getAttribute("aria-disabled"), "false");
      assert.equal(await ring.getAttribute("aria-valuenow"), String(limit));
      await ring.press(key);
      await report(page, t2, "heat", { temperature: 21 });
      assert.deepEqual(await calls(page), []);
      await ring.press("ArrowUp");
      assert.deepEqual(await calls(page), temperatureCalls([21.5]));
    });
  }

  for (const from of ["°C", "°F"]) {
    for (const explicit of [true, false]) {
      for (const pending of [true, false]) {
        test(`Stale scale from ${from} declared=${explicit} pending=${pending}`, async (t) => {
          const { page, ring } = await linkedRing(t);
          const to = from === "°C" ? "°F" : "°C";
          const initial = steps.find((s) => s.unit === from && s.native === 21);
          const fresh = steps.find((s) => s.unit === to && s.native === (pending ? 23 : 21));
          const attrs = ({ unit, target }) => ({
            temperature: target,
            temperature_unit: explicit ? unit : undefined,
            min_temp: unit === "°F" ? 41 : 5,
            max_temp: unit === "°F" ? 86 : 30,
            target_temp_step: 0.5,
          });
          const system = (unit) => page.evaluate((temperature) => {
            window.hass = { ...hass, config: { ...hass.config, unit_system: { temperature } } };
            card.hass = hass;
          }, unit);
          await system(from);
          await report(page, t2, "heat", attrs(initial));
          if (pending) {
            await stallServices(page);
            await ring.press("ArrowUp");
          } else {
            await startStep(page, ring, 1);
            assert.equal(await ring.getAttribute("data-turning"), "");
          }
          const sent = pending ? [initial.next] : [];
          await system(to);
          assert.equal(await ring.getAttribute("data-turning"), null);
          if (pending) await page.evaluate(() => requests[0].reject(new Error("Previous scale")));
          else await page.mouse.up();
          assert.equal(await ring.getAttribute("aria-disabled"), "true");
          assert.equal(await ring.getAttribute("aria-valuenow"), null);
          assert.match(await page.locator(".e1-glass").getAttribute("aria-label"), /Ожидание обновления единиц/);
          assert.equal(await page.locator(".e1-power").getAttribute("aria-disabled"), "false");
          await ring.press("ArrowUp");
          await startStep(page, ring, 1);
          await page.mouse.up();

          // A new unit alone, or even new limits with the old target, is insufficient.
          await report(page, t2, "heat", { temperature_unit: explicit ? to : undefined });
          assert.equal(await ring.getAttribute("aria-disabled"), "true");
          await report(page, t2, "heat", { ...attrs(fresh), temperature: initial.target });
          assert.equal(await ring.getAttribute("aria-disabled"), "true");

          await report(page, t2, "heat", attrs(fresh));
          assert.equal(await ring.getAttribute("aria-disabled"), "false");
          assert.equal(await ring.getAttribute("aria-valuenow"), String(fresh.target));
          assert.equal(await page.locator(".e1-error").isVisible(), false);
          assert.deepEqual(await calls(page), temperatureCalls(sent));
          await ring.press("ArrowUp");
          assert.deepEqual(await calls(page), temperatureCalls([...sent, fresh.next]));
          if (pending) await page.evaluate(() => requests[1].resolve());
        });
      }
    }
  }

  for (const startF of [false, true]) {
    for (const change of [false, true]) {
      const endF = change ? !startF : startF;
      const first = startF ? 74.3 : 23.5;
      test(`Unit update with pending target F=${startF} change=${change}`, async (t) => {
        const page = await openCard(t);
        const ring = page.locator(".e1-ring");
        await reportUnits(page, startF);
        await ring.press("ArrowUp");
        await reportUnits(page, endF);
        await ring.press("ArrowUp");
        const last = (await calls(page)).at(-1)[2].temperature;
        assert.ok(endF ? last >= 73 && last <= 76 : last >= 23 && last <= 25, "unexpected setpoint " + last);
        const base = endF ? 73 : 23;
        const second = endF ? (change ? 74.3 : 75.2) : (change ? 23.5 : 24);
        assert.deepEqual(await calls(page), temperatureCalls([first, second]));

        // A limit or step change alone also invalidates the outstanding target.
        for (const scale of [{ min_temp: base - 10 }, { max_temp: base + 10 }, { target_temp_step: 1 }]) {
          await report(page, t2, "heat", scale);
          assert.equal(await ring.getAttribute("aria-valuenow"), String(base));
          assert.equal(await page.locator(".e1-power").getAttribute("aria-disabled"), "false");
          await ring.press("ArrowUp");
          assert.equal(await ring.getAttribute("aria-valuenow"), String(base + (scale.target_temp_step ?? 0.5)));
        }
      });

      test(`Unit update during drag F=${startF} change=${change}`, async (t) => {
        const page = await openCard(t);
        const ring = page.locator(".e1-ring");
        await reportUnits(page, startF);
        await startStep(page, ring, 1);
        await reportUnits(page, endF);
        assert.equal(await ring.getAttribute("data-turning"), change ? null : "");
        await page.mouse.up();
        assert.deepEqual(await calls(page), temperatureCalls(change ? [] : [first]));
      });
    }
  }

  for (const direction of [1, -1]) {
    for (const failure of [false, true]) {
      test(`Earlier step retained on next input, rejected second step ${failure} direction ${direction}`, async (t) => {
        const page = await openCard(t);
        const ring = page.locator(".e1-ring");
        const key = direction === 1 ? "ArrowUp" : "ArrowDown";
        await ring.press(key);
        await page.evaluate((reject) => { window.rejectService = reject; }, failure);
        await ring.press(key);
        assert.equal(await page.locator(".e1-error").isVisible(), failure);
        await page.evaluate(() => { window.rejectService = false; });
        await ring.press(key);
        assert.deepEqual(await calls(page), temperatureCalls([
          23 + direction * 0.5, 23 + direction, 23 + direction * (failure ? 1 : 1.5),
        ]));
      });
    }

    for (const width of [1, 2]) {
      for (const next of [1, -1]) {
        test(`reversal ${direction} width ${width} next ${next}`, async (t) => {
          const page = await openCard(t);
          const ring = page.locator(".e1-ring");
          const press = (step) => ring.press(step === 1 ? "ArrowUp" : "ArrowDown");
          const earlier = Array.from({ length: width }, (_, index) => 23 + (index + 1) * direction * 0.5);
          const corrected = 23 + (width - 1) * direction * 0.5;
          for (let i = 0; i < width; i++) await press(direction);
          await press(-direction);
          for (const temperature of earlier) await report(page, t2, "heat", { temperature });
          assert.equal(await ring.getAttribute("aria-valuenow"), String(corrected));
          await press(next);
          assert.deepEqual(await calls(page), temperatureCalls([...earlier, corrected, corrected + next * 0.5]));
        });
      }
    }

    for (const complete of [true, false]) {
      for (const next of [1, -1]) {
        test(`ring reversal ${direction} complete ${complete} next ${next}`, async (t) => {
          const page = await openCard(t);
          const ring = page.locator(".e1-ring");
          async function turn(step) {
            await startStep(page, ring, step);
            await page.mouse.up();
          }
          for (const step of [direction, direction, -direction]) await turn(step);
          const corrected = 23 + 0.5 * direction;
          const targets = [corrected, 23 + direction, corrected];
          assert.deepEqual(await calls(page), temperatureCalls(targets));
          for (const temperature of targets.slice(0, complete ? 3 : 2)) {
            await report(page, t2, "heat", { temperature });
          }
          assert.equal(await ring.getAttribute("aria-valuenow"), String(corrected));
          assert.equal(await page.locator(".e1-power").getAttribute("aria-disabled"), String(!complete));
          await turn(next);
          assert.deepEqual(await calls(page), temperatureCalls([...targets, corrected + next * 0.5]));
        });
      }
    }
  }

  for (const renamed of [false, true]) {
    for (const field of ["child_lock", "valve_detection"]) {
      test((renamed ? "Renamed" : "Unchanged") + " pending " + field + " command", async (t) => {
        const page = await openCard(t);
        const button = icon(page, field);
        const source = bindings[field];
        const target = renamed ? source + "_new" : source;
        const ref = field + "_ref";
        const member = { ...bindings, valve_ref: "e1", [ref]: "original" };
        await report(page, calendar, "on", { members: { [t2]: member } });
        await button.press("Enter");
        assert.equal(await button.getAttribute("aria-busy"), "true");
        if (renamed) {
          await page.evaluate(({ calendar, t2, field, source, target }) => {
            const states = structuredClone(hass.states);
            states[target] = { ...states[source], entity_id: target };
            delete states[source];
            states[calendar].attributes.members[t2][field] = target;
            window.hass = { ...hass, states };
            card.hass = hass;
          }, { calendar, t2, field, source, target });
        }
        await button.press("Enter");
        const on = field === "child_lock";
        assert.deepEqual(await calls(page), [switchCall(source, on)]);
        await report(page, target, on ? "on" : "off");
        assert.equal(await button.getAttribute("aria-busy"), "false");
        await button.press("Enter");
        assert.deepEqual(await calls(page), [switchCall(source, on), switchCall(target, !on)]);
        // A new registry entry with the very same name cannot inherit the wait.
        assert.equal(await button.getAttribute("aria-busy"), "true");
        await report(page, calendar, "on", {
          members: { [t2]: { ...member, [field]: target, [ref]: "replacement" } },
        });
        assert.equal(await button.getAttribute("aria-busy"), "false");
      });
    }
  }

  for (const gap of [false, true]) {
    for (const action of ["power", "preset", "child_lock", "valve_detection"]) {
      test((gap ? "Transient map loss" : "Map intact") + " pending " + action + " command", async (t) => {
        const page = await openCard(t);
        const button = action === "power" ? page.locator(".e1-power") : icon(page, action);
        const member = { ...bindings, valve_ref: "e1" };
        await report(page, calendar, "on", { members: { [t2]: member } });
        if (action === "preset") {
          await requestPreset(page, "away");
          await confirmPreset(page).click();
        } else {
          await button.press("Enter");
        }
        assert.equal(await button.getAttribute("aria-busy"), "true");
        if (gap) await reloadMap(page);
        assert.equal(await button.getAttribute("aria-busy"), "true");
        await button.press("Enter");
        assert.ok(await presetMenu(page).isHidden());
        assert.equal((await calls(page)).length, 1);
        await report(page, calendar, "on", gap
          ? { members: { [t2]: { ...member, valve_ref: "replacement" } } }
          : { entry_id: "another-room" });
        assert.equal(await button.getAttribute("aria-busy"), "false");
        assert.equal((await calls(page)).length, 1);
      });
    }
  }
});

for (const language of ["en", "ru", "uk"]) {
  test("Out-of-range explanation while off " + language, async (t) => {
    const page = await openCard(t, { language });
    const details = page.locator("#setpoint-value");
    const ring = page.locator(".e1-ring");
    const face = () => page.locator(".e1-value").innerHTML();
    await page.locator(".e1-glass").click();
    await report(page, t2, "off", { temperature: 21, min_temp: 5, max_temp: 30, temperature_unit: "°C" });
    const validOff = await details.innerText();
    const offFace = await face();
    await report(page, t2, "off", { temperature: 31 });
    const invalidOff = await details.innerText();
    assert.equal(await face(), offFace);
    assert.equal(await ring.getAttribute("aria-disabled"), "true");
    await ring.press("ArrowUp");
    await report(page, t2, "heat");
    const invalidHeat = await details.innerText();
    assert.equal(await ring.getAttribute("aria-disabled"), "true");
    await ring.press("ArrowDown");
    assert.notEqual(invalidHeat, validOff);
    assert.equal(invalidOff, validOff + " · " + invalidHeat);
    await report(page, t2, "off", { temperature: 21 });
    assert.equal(await details.innerText(), validOff);
    assert.equal(await face(), offFace);
    assert.deepEqual(await calls(page), []);
  });
}

for (const mode of ["manual", "auto"]) {
  test("Preset keyboard after removing " + mode + " while Auto is focused", async (t) => {
    const page = await openCard(t);
    const trigger = icon(page, "preset");
    await report(page, t2, "heat", { preset_mode: "away" });
    await trigger.press("Enter");
    await page.keyboard.press("End");
    assert.ok(await option(page, "auto").evaluate((b) => b.matches(":focus")));
    await report(page, t2, "heat", { preset_modes: ["manual", "auto", "away"].filter((m) => m !== mode) });
    const expected = mode === "auto" ? "away" : "auto";
    assert.ok(await option(page, expected).evaluate((b) => b.matches(":focus")));
    await page.keyboard.press("Escape");
    assert.ok(await presetMenu(page).isHidden());
    assert.ok(await trigger.evaluate((b) => b.matches(":focus")));

    // Losing every choice closes the menu and restores focus without a selection.
    await page.keyboard.press("Enter");
    assert.ok(await presetMenu(page).isVisible());
    await report(page, t2, "heat", { preset_modes: [] });
    assert.ok(await presetMenu(page).isHidden());
    assert.ok(await trigger.evaluate((b) => b.matches(":focus")));
    assert.deepEqual(await calls(page), []);
  });
}
