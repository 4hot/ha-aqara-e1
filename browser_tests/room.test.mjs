// Exercise the real panel in Chromium with an isolated, revisioned HA transport.
import assert from "node:assert/strict";
import { test } from "node:test";
import { browser } from "./browser.mjs";

const ids = ["climate.t2", "climate.t3"];
const sensors = ["sensor.first", "sensor.second"];
const policy = {
  child_lock: "remember",
  window_detection: "auto",
  valve_detection: "remember",
  sensor: "auto",
  schedule: "auto",
  calibration: "prompt",
};
const entries = (names) => names.map((entity_id) => ({ entity_id, name: entity_id.split(".")[1] }));
function snapshot(entry_id) {
  const fresh = entry_id === "new";
  const thermostats = entries([...ids, "climate.t4"]).map((m, i) => ({
    ...m,
    unique_id: "uid" + i,
    native: false,
    native_entity_id: "switch." + m.name,
  }));
  return {
    entry_id,
    version: "r1",
    title: fresh ? "" : "t2 + t3",
    mqtt_connected: true,
    can_enable: true,
    candidates: {
      thermostats,
      temperature_sensors: entries([...sensors, "sensor.third"]),
      windows: entries(Array.from({ length: 6 }, (_, i) => "binary_sensor.w" + i)),
    },
    hidden: [],
    lost: [],
    members: fresh ? [] : thermostats.slice(0, 2).map((m) => ({ ...m, manual: 22.5 })),
    settings: {
      thermostats: fresh ? [] : ids,
      sync_temperature: false,
      sync_mode: false,
      temperature_sensors: fresh ? [] : sensors,
      temperature_mode: "average",
      fallback_delay: 5,
      windows: [],
      action: "away",
      open_delay: 3,
      close_delay: 20,
      protection: {
        enabled: true,
        calibration_alerts: true,
        delay: 30,
        retries: 3,
        retry_delay: 10,
        notify_error: true,
        notify_success: false,
        members: fresh ? {} : { uid0: { ...policy }, uid1: { ...policy } },
      },
    },
    schedule: { enabled: false, week: [[], [], [], [], [], [], []] },
  };
}
async function open(
  t,
  { width = 980, language = "en", step = 0, entry = "room42", error, override = {}, schedule = false } = {},
) {
  const page = await browser.newPage({ viewport: { width, height: 820 }, hasTouch: width < 500 });
  page.setDefaultTimeout(3500);
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  t.after(async () => {
    await page.close();
    assert.deepEqual(errors, []);
  });
  await page.route("**/*", (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname === "/aqara-e1-schedule")
      return route.fulfill({
        contentType: "text/html",
        body: '<!doctype html><meta charset="utf-8"><style>body{margin:0}</style><script type="module" src="/editor.js"></script>',
      });
    if (pathname === "/editor.js")
      return route.fulfill({
        contentType: "text/javascript",
        path: "custom_components/aqara_e1/frontend/editor.js",
      });
    if (pathname === "/aqara_e1_static/icon.png")
      return route.fulfill({ contentType: "image/png", path: "custom_components/aqara_e1/brand/icon.png" });
    errors.push(pathname);
    return route.abort();
  });
  const suffix = schedule ? "" : "&room=1&step=" + step;
  await page.goto("https://ha.example.test/aqara-e1-schedule?entry_id=" + entry + suffix);
  await page.evaluate(
    ({ data, language, error }) => {
      window.calls = [];
      window.editor = document.createElement("aqara-e1-schedule");
      window.hass = {
        language,
        themes: { darkMode: language === "ru" },
        config: { time_zone: "Europe/Kyiv" },
        states: {
          "sensor.first": { state: "20", attributes: { unit_of_measurement: "°C" } },
          "sensor.second": { state: "75.2", attributes: { unit_of_measurement: "°F" } },
          "sensor.third": { state: "unknown", attributes: { unit_of_measurement: "°C" } },
          ...Object.fromEntries(data.candidates.thermostats.map((m) => [m.entity_id, { state: "heat" }])),
          ...Object.fromEntries(
            data.candidates.thermostats.map((m) => [m.native_entity_id, { state: m.native ? "on" : "off" }]),
          ),
        },
        async callWS(message) {
          calls.push(structuredClone(message));
          if (message.type === "aqara_e1/room/get" || message.type === "aqara_e1/schedule/get")
            return structuredClone(data);
          if (message.type !== "aqara_e1/room/save") throw Error("unexpected WS operation");
          if (error) {
            const issue = error;
            error = null;
            throw issue;
          }
          data = {
            ...data,
            settings: message.settings,
            schedule: message.schedule,
            version: "r2",
            entry_id: "room42",
            members: message.settings.thermostats.map((id) => ({
              ...data.candidates.thermostats.find((m) => m.entity_id === id),
              manual: 22.5,
            })),
          };
          return structuredClone(data);
        },
      };
      editor.hass = hass;
      document.body.append(editor);
    },
    { data: { ...snapshot(entry), ...override }, language, error },
  );
  await page.locator(schedule ? "#e1-navigation button" : ".room-pane > h2").waitFor();
  return page;
}

for (const [language, width, heading] of [
  ["ru", 980, "Термостаты"],
  ["en", 390, "Thermostats"],
  ["uk", 320, "Термостати"],
]) {
  test(language + " room settings at " + width + "px", async (t) => {
    const page = await open(t, { language, width });
    assert.ok((await page.locator(".room-pane > h2").textContent()).includes(heading));
    assert.equal(await page.locator(".jump").isVisible(), width < 500);
    for (let i = 0; i < 5; i++) {
      if (width < 500) await page.locator(".jump").click();
      await page.locator("nav button").nth(i).click();
      assert.equal(
        await page.locator(".room-pane").evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
        true,
        "pane " + i,
      );
      assert.equal(
        await page.locator("article").evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
        true,
      );
    }
    assert.equal(await page.locator("#e1-save").isDisabled(), true);
    assert.deepEqual(await page.evaluate(() => calls), [{ type: "aqara_e1/room/get", entry_id: "room42" }]);
  });
}

test("edit all five sections and save one revision without leaving", async (t) => {
  const page = await open(t);
  const go = (i) => page.locator("nav button").nth(i).click();
  const field = (key) => page.locator('[name="' + key + '"]');
  await field("sync_mode").check();
  await field("sync_temperature").check();
  await go(1);
  assert.equal(await page.locator(".room-form .apart output").first().innerText(), "22 °C");
  await page.locator('[data-group="temperature_mode"] button').last().click();
  const handle = page.locator(".drag").first(),
    destination = page.locator(".room-item").last();
  await handle.dragTo(destination);
  assert.equal(await page.locator(".room-form .apart output").first().innerText(), "24 °C");
  await field("temperature_sensors").selectOption("sensor.third");
  await field("fallback_delay").press("ArrowRight");
  await go(2);
  for (let i = 0; i < 5; i++) await field("windows").selectOption("binary_sensor.w" + i);
  assert.ok(await field("windows").isDisabled());
  await page.locator('[data-group="action"] button').first().click();
  await field("open_delay").press("End");
  await go(3);
  await page.locator("#e1-enabled").check();
  assert.ok(await page.locator("#e1-save").isDisabled());
  await page.locator("#e1-add").click();
  assert.ok((await page.locator("#e1-plot path, #e1-plot line").count()) > 0);
  await go(4);
  await field("child_lock").selectOption("on");
  await page.getByRole("button", { name: "Apply these rules to all thermostats" }).click();
  await page.locator('[data-group="device"] button').last().click();
  assert.equal(await field("child_lock").inputValue(), "on");
  await field("calibration").selectOption("indicator");
  await page.getByRole("button", { name: "Retries and notifications" }).click();
  await field("delay").press("End");
  await field("notify_success").check();
  assert.equal(await page.locator('nav [data-dirty="true"]').count(), 5);
  assert.equal(await page.evaluate(() => calls.length), 1);
  await page.locator("#e1-save").click();
  assert.equal(await page.locator("#e1-status").innerText(), "Changes saved");
  assert.ok(await page.locator("#e1-save").isDisabled());
  const message = await page.evaluate(() => calls[1]);
  assert.equal(message.type, "aqara_e1/room/save");
  assert.equal(message.version, "r1");
  const s = message.settings;
  assert.ok(s.sync_mode && s.sync_temperature);
  assert.deepEqual(s.temperature_sensors, [sensors[1], sensors[0], "sensor.third"]);
  assert.equal(s.fallback_delay, 6);
  assert.equal(s.windows.length, 5);
  assert.equal(s.action, "off");
  assert.equal(s.open_delay, 5);
  assert.deepEqual(message.schedule.week[0], [[480, 600, 21]]);
  assert.ok(message.schedule.enabled);
  assert.equal(s.protection.members.uid1.calibration, "indicator");
  assert.equal(s.protection.members.uid0.calibration, "prompt");
  assert.ok(s.protection.notify_success);
  assert.equal(s.protection.delay, 120);
  await go(3);
  assert.equal(await page.locator("#e1-rows>div").count(), 1);
});

for (const [language, label] of [
  ["en", "Flag calibration problems"],
  ["ru", "Считать отсутствие калибровки проблемой"],
  ["uk", "Вважати відсутність калібрування проблемою"],
]) {
  test(language + " calibration alerts are independent of recovery and per-valve actions", async (t) => {
    const page = await open(t, { language, width: 360, step: 4 });
    const alerts = page.getByRole("switch", { name: new RegExp(label) });
    assert.ok(await alerts.isChecked());
    await alerts.uncheck();
    await page.locator('.room-form [name="enabled"]').uncheck();
    assert.ok(await alerts.isVisible());
    assert.equal(await alerts.isChecked(), false);
    assert.equal(await page.evaluate(() => calls.length), 1);
    await page.locator("#e1-save").click();
    const saved = await page.evaluate(() => calls[1].settings.protection);
    assert.equal(saved.enabled, false);
    assert.equal(saved.calibration_alerts, false);
    assert.ok(saved.notify_error);
    assert.equal(saved.members.uid0.calibration, "prompt");
    assert.equal(saved.members.uid1.calibration, "prompt");
  });
}

test("first setup requires devices, creates once, then edits the saved room", async (t) => {
  const page = await open(t, { entry: "new", width: 390 });
  const next = page.locator(".forward");
  assert.ok(await next.isDisabled());
  await page.locator('[name="thermostats"]').selectOption(ids[0]);
  await next.click();
  assert.ok(await next.isDisabled());
  await page.locator('[name="temperature_sensors"]').selectOption(sensors[0]);
  for (let i = 0; i < 3; i++) await next.click();
  await page.getByRole("button", { name: "Create room" }).click();
  assert.match(page.url(), /entry_id=room42/);
  assert.ok(await page.locator(".jump").isVisible());
  assert.deepEqual(await page.evaluate(() => calls[1].settings.protection.members), { uid0: policy });
  await page.locator('[name="thermostats"]').selectOption(ids[1]);
  await page.locator("#e1-save").click();
  assert.equal(await page.evaluate(() => calls[2].entry_id), "room42");
  assert.equal(await page.evaluate(() => calls[2].version), "r2");
});

test("direct link, dirty dialog, language switch and conflict keep the draft", async (t) => {
  const page = await open(t, { step: 4, error: { code: "conflict" } });
  await page.locator('[name="sensor"]').selectOption("internal");
  await page.getByRole("button", { name: "Close settings" }).click();
  await page.getByRole("button", { name: "Keep editing" }).click();
  await page.evaluate(() => (editor.hass = { ...hass, language: "ru" }));
  assert.equal(await page.locator('[name="sensor"]').inputValue(), "internal");
  await page.locator("#e1-save").click();
  assert.match(await page.locator("#e1-error").innerText(), /изменились/);
  assert.ok(await page.locator("#e1-save").isDisabled());
  await page.locator("#e1-back").click();
  await page.getByRole("button", { name: "Выйти без сохранения" }).click();
  assert.match(page.url(), /config\/integrations/);
  assert.equal(await page.evaluate(() => calls.length), 2);
});

test("removal requires confirmation and drops only the removed device rules", async (t) => {
  const page = await open(t, {
    error: { code: "confirm_removal", entities: [ids[1]] },
    override: { lost: [ids[1]] },
  });
  await page.getByRole("button", { name: "Remove · t3" }).click();
  let asked = false;
  page.once("dialog", async (d) => {
    asked = d.message().includes(ids[1]);
    await d.accept();
  });
  await page.locator("#e1-save").click();
  assert.ok(asked);
  assert.deepEqual(await page.evaluate(() => calls[2].confirm), [ids[1]]);
  assert.deepEqual(await page.evaluate(() => calls[2].settings.protection.members), { uid0: policy });
});

test("new E1 requires native Schedule off and observes switch changes without losing edits", async (t) => {
  const data = snapshot("room42");
  data.candidates.thermostats[2].native = true;
  const page = await open(t, { override: data });
  await page.locator('[name="thermostats"]').selectOption("climate.t4");
  await page.locator("nav button").nth(3).click();
  await page.locator("#e1-add").click();
  await page.locator("#e1-enabled").check();
  assert.ok(await page.locator("#e1-save").isDisabled());
  assert.match(await page.locator("#e1-warning").innerText(), /Turn off Schedule/);
  await page.evaluate(() => {
    hass.states["switch.t4"] = { state: "off" };
    editor.hass = hass;
  });
  await page.locator("#e1-save").click();
  assert.ok(await page.evaluate(() => calls[1].schedule.enabled));
  assert.deepEqual(await page.evaluate(() => calls[1].settings.protection.members.uid2), policy);
});

test("reordering by keyboard and live sensor fallback preserve draft readings", async (t) => {
  const page = await open(t, { step: 1 });
  await page.locator('[data-group="temperature_mode"] button').last().click();
  await page.getByRole("button", { name: "Move up · second" }).press("Enter");
  const result = page.locator(".room-form .apart output").first();
  assert.equal(await result.innerText(), "24 °C");
  await page.evaluate(() => {
    hass.states["sensor.second"].attributes.restored = true;
    editor.hass = hass;
  });
  assert.equal(await result.innerText(), "20 °C");
  await page.evaluate(() => {
    hass.states["sensor.first"].state = "unavailable";
    editor.hass = hass;
  });
  assert.equal(await result.innerText(), "Unknown");
  await page.locator("#e1-save").click();
  assert.deepEqual(await page.evaluate(() => calls[1].settings.temperature_sensors), [
    sensors[1],
    sensors[0],
  ]);
});

test("an ordinary dirty room offers Reload as stated in the guide", async (t) => {
  const page = await open(t, { language: "ru", width: 320 });
  const sync = page.locator('[name="sync_mode"]');
  const reload = page.locator("#e1-reload");
  await sync.check();
  assert.ok(await page.locator("#e1-save").isEnabled());
  assert.ok(await reload.isVisible());
  assert.ok(await page.locator("footer").evaluate((el) => el.scrollWidth <= el.clientWidth + 1));
  page.once("dialog", (dialog) => dialog.dismiss());
  await reload.click();
  assert.ok(await sync.isChecked());
  assert.equal(await page.evaluate(() => calls.length), 1);
  page.once("dialog", (dialog) => dialog.accept());
  await reload.click();
  await reload.waitFor({ state: "hidden" });
  assert.ok(!(await sync.isChecked()));
  assert.deepEqual(await page.evaluate(() => calls.map((m) => m.type)), [
    "aqara_e1/room/get", "aqara_e1/room/get",
  ]);
});

for (const [state, restored, language, warning] of [
  ["unavailable", false, "en", /live thermostat report/],
  ["unknown", false, "ru", /свежих данных от термостата/],
  ["heat", true, "uk", /свіжих даних від термостата/],
]) {
  test("a live schedule switch cannot vouch for a climate reporting " + (restored ? "restored" : state), async (t) => {
    const page = await open(t, { step: 3, language });
    const enabled = page.locator("#e1-enabled");
    const save = page.locator("#e1-save");
    const message = page.locator("#e1-warning");
    await page.locator("#e1-add").click();
    await enabled.check();
    assert.ok(await save.isEnabled());
    await page.evaluate(({ state, restored }) => {
      hass.states["climate.t3"] = { state, attributes: { restored } };
      editor.hass = hass;
    }, { state, restored });
    assert.ok(await save.isDisabled());
    assert.match(await message.innerText(), /t3/);
    assert.match(await message.innerText(), warning);
    await enabled.uncheck();
    assert.ok(await save.isEnabled(), "the room plan can still be disabled");
    await enabled.check();
    assert.ok(await save.isDisabled());
    await page.evaluate(() => {
      hass.states["climate.t3"] = { state: "heat" };
      editor.hass = hass;
    });
    assert.ok(await save.isEnabled());
    assert.ok(await message.isHidden());
    assert.equal(await page.locator("#e1-rows>div").count(), 1);
    assert.equal(await page.evaluate(() => calls.length), 1);
  });
}

test("room preview waits for a live contact even when the restored value is unchanged", async (t) => {
  const page = await open(t, { step: 2 });
  await page.locator('[name="windows"]').selectOption("binary_sensor.w0");
  const output = page.locator('[data-reading="binary_sensor.w0"]');
  for (const [state, expected] of [["off", "Closed"], ["on", "Open"]]) {
    for (const attributes of [{ restored: true }, {}, { assumed_state: true }, {}]) {
      await page.evaluate(({ state, attributes }) => {
        hass.states["binary_sensor.w0"] = { state, attributes };
        editor.hass = hass;
      }, { state, attributes });
      assert.equal(await output.innerText(), attributes.restored || attributes.assumed_state ? "—" : expected);
    }
  }
});

function watchDiscard(page, discard) {
  const dialogs = [];
  page.on("dialog", async (dialog) => {
    dialogs.push(dialog.message());
    if (discard) await dialog.accept();
    else await dialog.dismiss();
  });
  return dialogs;
}

for (const inFlight of [false, true]) {
  for (const leaving of [true, false]) {
    test(`Back during save pending=${inFlight} confirm=${leaving}`, async (t) => {
      const page = await open(t, { schedule: true });
      const scheduleURL = page.url();
      await page.locator("#e1-navigation button").click();
      await page.locator("[name=sync_mode]").check();
      const roomURL = page.url();
      await page.evaluate(() => {
        const send = hass.callWS;
        const pending = new Promise((resolve) => { window.finish = resolve; });
        hass.callWS = async (message) => {
          if (message.type !== "aqara_e1/room/save") return send(message);
          window.dispatched = true;
          await pending;
          const result = await send(message);
          window.committed = result.settings.sync_mode;
          return result;
        };
      });
      const dialogs = watchDiscard(page, leaving);
      if (inFlight) {
        await page.locator("#e1-save").click();
        await page.waitForFunction(() => window.dispatched === true);
      }
      await page.goBack();
      await page.waitForURL(!inFlight && leaving ? scheduleURL : roomURL);
      if (inFlight) assert.equal(await page.evaluate(() => editor.busy), "saving");
      await page.evaluate(() => finish());
      if (inFlight) {
        await page.waitForFunction(() => window.committed === true && !editor.busy);
        assert.deepEqual(dialogs, [], "A dispatched save cannot be discarded");
        assert.equal(page.url(), roomURL);
        assert.ok(await page.locator("[name=sync_mode]").isChecked());
      } else {
        assert.deepEqual(dialogs, ["Discard unsaved changes?"]);
      }
      assert.equal(await page.evaluate(() => calls.filter((m) => m.type.endsWith("/save")).length), inFlight ? 1 : 0);
      assert.equal(await page.evaluate(() => Boolean(editor.dirty)), !inFlight && !leaving);
    });
  }
}

for (const forward of [false, true]) {
  for (const discard of [true, false]) {
    test(`dirty navigation forward=${forward} discard=${discard}`, async (t) => {
      const page = await open(t, { schedule: true });
      const schedule = page.url();
      const goToRoom = page.locator("#e1-navigation button");
      const syncMode = page.locator("[name=sync_mode]");
      await goToRoom.click();
      await syncMode.waitFor();
      const room = page.url();
      if (forward) {
        await page.goBack();
        await goToRoom.waitFor();
        await page.locator("#e1-add").click();
      } else {
        await syncMode.check();
      }
      const events = watchDiscard(page, discard);
      if (forward) await page.goForward();
      else await page.goBack();
      const inRoom = forward === discard;
      await page.waitForURL(inRoom ? room : schedule);
      await (inRoom ? syncMode : goToRoom).waitFor();
      assert.deepEqual(events, ["Discard unsaved changes?"]);
      assert.equal(await page.evaluate(() => Boolean(editor.dirty)), !discard);
      assert.equal(await page.evaluate(() => calls.filter((m) => m.type.endsWith("/save")).length), 0);
    });
  }
}

for (const navigation of ["browser-back", "section-prev", "close-stay"]) {
  test("dirty edits and " + navigation, async (t) => {
    const page = await open(t, { schedule: true });
    const scheduleURL = page.url();
    await page.locator("#e1-navigation button").click();
    const roomURL = page.url();
    await page.locator("[name=sync_mode]").check();
    await page.locator("nav button").nth(1).click();
    await page.locator("[name=fallback_delay]").press("ArrowRight");
    if (navigation === "browser-back") {
      const question = page.waitForEvent("dialog");
      const back = page.goBack();
      const dialog = await question;
      assert.equal(dialog.message(), "Discard unsaved changes?");
      await dialog.dismiss();
      await back;
      await page.waitForURL(roomURL);
    } else if (navigation === "section-prev") {
      await page.locator("footer button").first().click();
    } else {
      await page.locator("#e1-back").click();
      await page.locator("dialog button").nth(1).click();
    }
    assert.equal(page.url(), roomURL);
    const check = await page.evaluate(() => ({
      mode: editor.room?.settings?.sync_mode,
      delay: editor.room?.settings?.fallback_delay,
      dirty: editor.dirty,
      calls: calls.map((msg) => msg.type),
    }));
    assert.deepEqual(check, {
      mode: true, delay: 6, dirty: true, calls: ["aqara_e1/schedule/get", "aqara_e1/room/get"],
    });
    if (navigation === "browser-back") {
      page.once("dialog", (dialog) => dialog.accept());
      await page.goBack();
      await page.locator("#e1-navigation button").waitFor();
      assert.equal(page.url(), scheduleURL);
      await page.goForward();
      await page.locator("[name=sync_mode]").waitFor();
      assert.equal(page.url(), roomURL);
      assert.ok(!(await page.locator("[name=sync_mode]").isChecked()));
      assert.equal(await page.evaluate(() => calls.filter((msg) => msg.type.endsWith("/save")).length), 0);
    }
  });
}

test("room preview requires a confirmed native Schedule report before enabling a plan", async (t) => {
  const page = await open(t, { step: 3 });
  await page.locator("#e1-add").click();
  await page.locator("#e1-enabled").check();
  const save = page.locator("#e1-save");
  for (const state of ["off", "on"]) {
    for (const attributes of [{ assumed_state: true }, {}, { restored: true }, {}]) {
      await page.evaluate(({ state, attributes }) => {
        hass.states["switch.t3"] = { state, attributes };
        editor.hass = hass;
      }, { state, attributes });
      const waiting = !!(attributes.assumed_state || attributes.restored);
      assert.equal(await save.isDisabled(), waiting);
      if (waiting) assert.match(await page.locator("#e1-warning").innerText(), /t3 .*unavailable/);
    }
  }
  assert.equal(await page.evaluate(() => calls.length), 1);
});

test("room preview rounds the final Celsius reading like the Python controller", async (t) => {
  const page = await open(t, { step: 1 });
  const result = page.locator(".room-form .apart output").first();
  const preview = async (values, expected) => {
    await page.evaluate((values) => {
      ["sensor.first", "sensor.second", "sensor.third"].forEach((id, i) => {
        const [value, unit = "°C"] = values[i] ?? ["unavailable"];
        hass.states[id] = { state: String(value), attributes: { unit_of_measurement: unit } };
      });
      editor.hass = hass;
    }, values);
    assert.equal(await result.innerText(), expected + " °C");
  };
  await preview([[20], [20.5]], 20.2);
  await preview([[20.5], [21]], 20.8);
  await preview([[20], [68.9, "°F"]], 20.2);
  await page.locator('[name="temperature_sensors"]').selectOption("sensor.third");
  await preview([[20], [20.05], [20.4]], 20.2);
  // An older WebView must produce the same result without Math.sumPrecise.
  await page.evaluate(() => { delete Math.sumPrecise; });
  await preview([[20.4], [20.05], [20]], 20.2);
  await page.locator('[data-group="temperature_mode"] button').last().click();
  await preview([[20.25], [22]], 20.2);
  await preview([[20.15], [22]], 20.1);
  await preview([[20.25001], [22]], 20.3);
  await preview([[-0.25], [65.39, "°F"]], 18.6);
});

test("a saved room that failed to load is only reloaded, never created twice", async (t) => {
  const page = await open(t, { error: { code: "reload_failed", entry_id: "room42" }, entry: "new" });
  await page.locator('[name="thermostats"]').selectOption(ids[0]);
  await page.locator(".forward").click();
  await page.locator('[name="temperature_sensors"]').selectOption(sensors[0]);
  for (let i = 0; i < 3; i++) await page.locator(".forward").click();
  await page.locator("#e1-save").click();
  assert.match(await page.locator("#e1-error").innerText(), /Settings saved/);
  assert.match(page.url(), /entry_id=room42/);
  assert.ok(await page.locator("#e1-save").isHidden());
  await page.locator("#e1-reload").click();
  assert.deepEqual(await page.evaluate(() => calls[2]), { type: "aqara_e1/room/get", entry_id: "room42" });
});

test("a lost input is named and cancelling its removal sends no confirmation", async (t) => {
  const missing = "sensor.retired";
  const page = await open(t, {
    error: { code: "confirm_removal", entities: [missing] },
    override: { hidden: [missing] },
  });
  assert.match(await page.locator(".room-alert").innerText(), /sensor.retired/);
  page.once("dialog", (d) => d.dismiss());
  await page.locator("#e1-save").click();
  assert.equal(await page.evaluate(() => calls.length), 2);
  assert.ok(await page.locator("#e1-save").isEnabled());
});

for (const snapshotValue of ["on", "unavailable", "off"]) {
  for (const during of [false, true]) {
    test("received native OFF " + (during ? "during" : "after") + " WS load from " + snapshotValue, async (t) => {
      const page = await open(t, { step: 3 });
      await page.evaluate(({ snapshotValue, during }) => {
        const original = hass.callWS;
        const readback = new Promise((resolve) => { window.confirmOff = resolve; });
        window.updateNative = (state, name) => {
          const sw = { state, attributes: { friendly_name: name } };
          window.hass = { ...hass, states: { ...hass.states, "switch.t3": sw } };
          editor.hass = hass;
        };
        updateNative(snapshotValue, "Before");
        let first = true;
        hass.callWS = async (message) => {
          const data = await original(message);
          if (!first) {
            await readback;
            return data;
          }
          first = false;
          const native = snapshotValue === "unavailable" ? null : snapshotValue === "on";
          data.members[1].native = data.candidates.thermostats[1].native = native;
          data.can_enable = native !== null;
          if (during) updateNative("off", "During");
          return data;
        };
      }, { snapshotValue, during });

      const reload = async () => {
        page.once("dialog", (dialog) => dialog.accept());
        await page.locator("#e1-reload").click();
        await page.locator("#e1-rows>.empty").waitFor({ state: "visible" });
      };
      const addPlan = async () => {
        await page.locator("#e1-add").click();
        await page.locator("#e1-enabled").check();
      };
      await page.locator("#e1-add").click();
      await reload();
      await addPlan();
      if (!during) await page.evaluate(() => updateNative("off", "After"));
      await page.evaluate(() => updateNative("off", "Same value"));
      const save = page.locator("#e1-save");
      const warning = page.locator("#e1-warning");
      const conflict = during && snapshotValue !== "off";
      if (conflict) {
        // An attribute-only update cannot clear a stale warning without a second read.
        assert.equal(await save.isDisabled(), snapshotValue === "unavailable");
        assert.ok(await warning.isVisible());
      }
      await page.evaluate(() => confirmOff());
      await warning.waitFor({ state: "hidden" });
      assert.ok(await save.isEnabled());
      assert.equal(await page.locator("#e1-rows>div").count(), 1);
      assert.ok(await page.locator("#e1-enabled").isChecked());
      const reads = await page.evaluate(() => calls);
      assert.equal(reads.length, conflict ? 3 : 2);
      for (const msg of reads) assert.deepEqual(msg, { type: "aqara_e1/room/get", entry_id: "room42" });
      await reload();
      await addPlan();
      assert.ok(await save.isEnabled());
      assert.ok(await warning.isHidden());
    });
  }
}

for (const during of [false, true]) {
  for (const kind of ["assumed_state", "restored", "unknown", "unavailable", "on"]) {
    test("Native " + kind + (during ? " while reloading" : " after reload"), async (t) => {
      const page = await open(t, { step: 3 });
      await page.evaluate(({ kind, during }) => {
        const original = hass.callWS;
        const uncertain = kind === "assumed_state" || kind === "restored";
        window.changeNative = () => {
          const state = uncertain ? { state: "off", attributes: { [kind]: true } } : { state: kind };
          window.hass = { ...hass, states: { ...hass.states, "switch.t3": state } };
          editor.hass = hass;
        };
        hass.callWS = async (message) => {
          const snapshot = await original(message);
          if (during) changeNative();
          return snapshot;
        };
      }, { kind, during });
      await page.locator("#e1-add").click();
      page.once("dialog", (dialog) => dialog.accept());
      await page.locator("#e1-reload").click();
      await page.locator("#e1-rows>.empty").waitFor({ state: "visible" });
      await page.locator("#e1-add").click();
      if (!during) await page.evaluate(() => changeNative());
      await page.locator("#e1-enabled").check();
      const save = page.locator("#e1-save");
      const warning = page.locator("#e1-warning");
      assert.equal(await save.isDisabled(), kind !== "on");
      assert.match(await warning.innerText(), kind === "on" ? /t3 .*turns off Schedule/ : /t3 .*unavailable/);
      // A fresh confirmed Off recovers the open draft without a second reload.
      await page.evaluate(() => {
        hass.states["switch.t3"] = { state: "off" };
        editor.hass = hass;
      });
      assert.ok(await save.isEnabled());
      assert.ok(await warning.isHidden());
      assert.equal(await page.locator("#e1-rows>div").count(), 1);
      assert.equal(await page.evaluate(() => calls.length), 2);
    });
  }
}

for (const action of ["save", "reload", "confirm"]) {
  test("Priority drag during " + action, async (t) => {
    const hidden = ["sensor.lost"];
    const page = await open(t, {
      step: 1,
      override: action === "confirm" ? { hidden } : {},
      error: action === "confirm" ? { code: "confirm_removal", entities: hidden } : undefined,
    });
    const result = page.locator(".room-form .apart output").first();
    const priority = page.locator('[data-group="temperature_mode"] button').last();
    const handle = page.locator(".drag").first();
    const destination = page.locator(".room-item").last();
    const submit = page.locator(action === "reload" ? "#e1-reload" : "#e1-save");
    await priority.click();
    assert.equal(await result.innerText(), "20 °C");
    await page.evaluate(() => {
      const send = hass.callWS;
      window.gates = [];
      hass.callWS = async (message) => {
        await new Promise((resolve) => gates.push(resolve));
        return send(message);
      };
    });
    page.on("dialog", (dialog) => dialog.accept());

    // A keyboard activation can overlap a pointer already dragging a row.
    const start = await handle.boundingBox();
    const end = await destination.boundingBox();
    await page.mouse.move(start.x + start.width / 2, start.y + start.height / 2);
    await page.mouse.down();
    await page.mouse.move(end.x + end.width / 2, end.y + end.height / 2, { steps: 4 });
    assert.ok(await destination.evaluate((el) => el.classList.contains("target")));
    await submit.press("Enter");
    await page.mouse.up();

    const count = action === "confirm" ? 2 : 1;
    for (let i = 0; i < count; i++) {
      await page.waitForFunction((n) => gates.length === n, i + 1);
      assert.ok(await page.locator(".room-form").evaluate((n) => n.disabled));
      assert.equal(await page.locator(".room-item.target").count(), 0);
      await handle.dragTo(destination);
      assert.equal(await result.innerText(), "20 °C");
      assert.deepEqual(await page.evaluate(() => editor.room.settings.temperature_sensors), sensors);
      await page.evaluate((index) => gates[index](), i);
    }
    await page.waitForFunction(() => !editor.busy);
    const sent = await page.evaluate(() => calls.slice(1));
    assert.equal(sent.length, count);
    assert.equal(await result.innerText(), action === "reload" ? "22 °C" : "20 °C");
    if (action === "reload") {
      assert.equal(sent[0].type, "aqara_e1/room/get");
      await priority.click();
    } else {
      assert.equal(sent[0].type, "aqara_e1/room/save");
      assert.deepEqual(sent[0].settings.temperature_sensors, sensors);
      if (action === "confirm") assert.deepEqual(sent[1], { ...sent[0], confirm: hidden });
    }
    await handle.dragTo(destination);
    assert.equal(await result.innerText(), "24 °C");
    assert.ok(await page.locator("#e1-save").isEnabled());
  });
}

for (const move of ["up", "down"]) {
  test("Two keyboard activations of Move " + move + " in a three-sensor list", async (t) => {
    const page = await open(t, { step: 1 });
    const order = () => page.locator(".room-item [data-reading]").evaluateAll((els) => els.map((e) => e.dataset.reading));
    await page.locator('[data-group="temperature_mode"] button').last().click();
    await page.locator('[name=temperature_sensors]').selectOption("sensor.third");
    const up = move === "up";
    const action = up ? "Move up · third" : "Move down · first";
    const selected = page.getByRole("button", { name: action });
    await selected.press("Enter");
    assert.deepEqual(await order(), up
      ? ["sensor.first", "sensor.third", "sensor.second"]
      : ["sensor.second", "sensor.first", "sensor.third"]);
    assert.ok(await selected.evaluate((b) => b.matches(":focus")));
    await page.keyboard.press("Enter");
    const end = up
      ? ["sensor.third", "sensor.first", "sensor.second"]
      : ["sensor.second", "sensor.third", "sensor.first"];
    assert.deepEqual(await order(), end);
    assert.ok(await selected.isDisabled());
    const reverse = page.getByRole("button", { name: up ? "Move down · third" : "Move up · first" });
    assert.ok(await reverse.evaluate((b) => b.matches(":focus")));
    assert.equal(await page.evaluate(() => calls.filter((v) => v.type.endsWith("/save")).length), 0);
    await page.locator("#e1-save").click();
    assert.deepEqual(await page.evaluate(() => calls.at(-1).settings.temperature_sensors), end);
    assert.deepEqual(await order(), end);
  });
}

for (const language of ["en", "ru", "uk"]) {
  test(language + " room save checks exactly the new selections from the open draft", async (t) => {
    const chosen = { "climate.t4": "valve", "sensor.third": "probe", "binary_sensor.w1": "contact" };
    const page = await open(t, {
      language,
      override: { candidate_versions: { ...chosen, "binary_sensor.w2": "other" } },
    });
    await page.locator('[name="thermostats"]').selectOption("climate.t4");
    await page.locator("nav button").nth(1).click();
    await page.locator('[name="temperature_sensors"]').selectOption("sensor.third");
    await page.locator("nav button").nth(2).click();
    await page.locator('[name="windows"]').selectOption("binary_sensor.w1");
    await page.locator("#e1-save").click();
    const saved = await page.evaluate(() => calls.filter((m) => m.type === "aqara_e1/room/save"));
    assert.equal(saved.length, 1);
    assert.deepEqual(saved[0].candidate_versions, chosen);
    assert.equal(saved[0].version, "r1");
  });
}
