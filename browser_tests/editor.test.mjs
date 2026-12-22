// Real browser, packaged web component and isolated Home Assistant transport.
import assert from "node:assert/strict";
import { join } from "node:path";
import { describe, test } from "node:test";
import { browser } from "./browser.mjs";

const root = "custom_components/aqara_e1";
const entry_id = "01K8X00YM57A4XK4CGSA59KA0R";
const get = "aqara_e1/schedule/get";
const save = "aqara_e1/schedule/save";
const schedule = {
  enabled: true,
  week: [
    [],
    [],
    [
      [600, 840, 21],
      [1080, 1200, 23],
    ],
    [],
    [],
    [],
    [],
  ],
};
const room = {
  entry_id,
  schedule,
  version: "original",
  title: "t2 + t3",
  can_enable: true,
  mqtt_connected: true,
  members: [
    {
      name: "t2",
      entity_id: "climate.t2",
      manual: 22,
      native: false,
      native_entity_id: "switch.t2_schedule",
    },
    {
      name: "t3",
      entity_id: "climate.t3",
      manual: 20,
      native: false,
      native_entity_id: "switch.t3_schedule",
    },
  ],
};

async function openEditor(t, { language = "ru", width = 770, dark = false, data = room, fail = null } = {}) {
  const page = await browser.newPage({
    viewport: { width, height: 860 },
    colorScheme: dark ? "dark" : "light",
    hasTouch: width < 500,
  });
  const errors = [];
  t.after(async () => {
    await page.close();
    assert.deepEqual(errors, []);
  });
  page.setDefaultTimeout(4000);
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/*", (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname === "/aqara-e1-schedule") {
      return route.fulfill({
        contentType: "text/html",
        body: '<!doctype html><meta charset="utf-8"><style>body{margin:0}</style><script type="module" src="/aqara_e1_static/editor.js?v=1.2.3"></script>',
      });
    }
    if (pathname === "/aqara_e1_static/editor.js") {
      return route.fulfill({ path: join(root, "frontend/editor.js"), contentType: "text/javascript" });
    }
    if (pathname.startsWith("/api/brands/integration/aqara_e1/")) {
      return route.fulfill({ status: 403, body: "Forbidden" });
    }
    if (pathname === "/aqara_e1_static/icon.png") {
      return route.fulfill({ path: join(root, "brand/icon.png"), contentType: "image/png" });
    }
    errors.push(pathname);
    return route.abort();
  });
  await page.goto("https://ha.example.test/aqara-e1-schedule?entry_id=" + entry_id);
  await page.evaluate(
    ({ data, language, dark, fail, get, save }) => {
      window.calls = [];
      window.editor = document.createElement("aqara-e1-schedule");
      window.hass = {
        language,
        locale: { language },
        config: { time_zone: "Europe/Kyiv" },
        themes: { darkMode: dark },
        user: { is_admin: true },
        states: Object.fromEntries(data.members.map((m) => [m.entity_id, { state: "heat" }])),
        async callWS(message) {
          window.calls.push(structuredClone(message));
          if (message.type === get) return structuredClone(data);
          if (message.type !== save) throw Error(message.type);
          if (fail) {
            const error = typeof fail === "string" ? { code: fail } : fail;
            fail = null;
            throw { message: "Internal server message", ...error };
          }
          const members = data.members.map((m) => {
            if (!message.schedule.enabled || m.native !== true) return m;
            window.hass.states[m.native_entity_id] = { state: "off" };
            return { ...m, native: false };
          });
          data = {
            ...data,
            schedule: structuredClone(message.schedule),
            version: "saved",
            members,
            can_enable:
              data.mqtt_connected &&
              members.every(
                (m) => m.native_entity_id && window.hass.states[m.native_entity_id]?.state === "off",
              ),
          };
          return structuredClone(data);
        },
      };
      for (const m of data.members) {
        if (m.native_entity_id) {
          hass.states[m.native_entity_id] = { state: m.native === null ? "unavailable" : m.native ? "on" : "off" };
        }
      }
      editor.panel = { config: {} };
      editor.route = { prefix: location.pathname, path: "" };
      editor.hass = hass;
      document.body.append(editor);
    },
    { data, language, dark, fail, get, save },
  );
  await page.locator("#e1-days button").first().waitFor();
  assert.deepEqual(await calls(page), [{ type: get, entry_id }]);
  return page;
}

const calls = (page) => page.evaluate(() => window.calls);
const day = (page, index) => page.locator("#e1-days button").nth(index);
const rows = (page) => page.locator("#e1-rows .row");

describe("Aqara E1 schedule editor", () => {
  for (const [language, width, dark, title, saveText] of [
    ["ru", 770, true, "График отопления", "Сохранить"],
    ["uk", 320, false, "Графік опалення", "Зберегти"],
    ["en", 390, true, "Heating schedule", "Save"],
  ]) {
    test(language + " – room, schedule graph and navigation at " + width + "px", async (t) => {
      const page = await openEditor(t, { language, width, dark });
      const brand = page.locator("img.brand");
      const icon = new URL(await brand.evaluate((image) => image.src));
      assert.equal(icon.pathname, "/aqara_e1_static/icon.png");
      assert.equal(icon.searchParams.get("v"), "1.2.3", "Use the editor module's cache version");
      assert.ok(
        await brand.evaluate(async (image) => {
          await image.decode();
          return image.naturalWidth > 0;
        }),
      );
      assert.ok(await page.locator("#e1-toggle-label").isVisible());
      assert.match(await page.locator("#e1-toggle-label").innerText(), /Home Assistant/);
      assert.match(
        await page.locator("#e1-behavior").innerText(),
        {
          ru: /Schedule на E1 выключенным/,
          uk: /Schedule на E1 вимкненим/,
          en: /Schedule on the E1 off/,
        }[language],
      );
      assert.ok(await page.locator("#e1-warning").isHidden());
      assert.equal(await page.locator("#e1-title").innerText(), title);
      assert.equal((await page.locator("#e1-save").innerText()).trim(), saveText);
      assert.match(await page.locator("#e1-room").innerText(), /t2.*t3/);
      assert.match(await page.locator("#e1-members").innerText(), /22.*20/s);
      assert.equal(await page.locator("#e1-days button").count(), 7);
      assert.equal(await rows(page).count(), 2);
      await page.locator("#e1-plot *").first().waitFor({ state: "attached" });
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      assert.ok(
        await page
          .locator("#e1-rows .row")
          .evaluateAll((nodes) => nodes.every((el) => el.scrollWidth <= el.clientWidth + 1)),
      );
      await day(page, 0).click();
      assert.equal(await rows(page).count(), 0);
      await page.locator("#e1-add").click();
      assert.equal(await rows(page).count(), 1);
      await rows(page).first().locator(".trash").click();
      assert.equal(await rows(page).count(), 0);
      assert.equal((await calls(page)).length, 1);
    });
  }

  test("Wednesday edits, interval boundaries and copying to two days survive HA state refresh", async (t) => {
    const page = await openEditor(t);
    for (const [minute, target] of [
      [599, 22],
      [600, 21],
      [839, 21],
      [840, 22],
      [1080, 23],
      [1199, 23],
      [1200, 22],
    ]) {
      await page.locator("#e1-clock").evaluate((input, minute) => {
        input.value = minute;
        input.dispatchEvent(new Event("input", { bubbles: true }));
      }, minute);
      assert.ok((await page.locator("#e1-value").innerText()).includes(String(target)));
    }
    await page.locator("#e1-members button").last().click();
    assert.match(await page.locator("#e1-value").innerText(), /20/);
    const row = rows(page).first();
    await row.locator("select").first().selectOption("630");
    await row.locator("select").last().selectOption("900");
    await row.locator(".step button").last().click();
    await page.locator("#e1-copy").click();
    const targets = page.locator("#e1-copy-days button");
    await targets.nth(0).click();
    await targets.nth(5).click();
    await page.locator("#e1-apply").click();
    await page.evaluate(() => {
      editor.hass = { ...hass, states: { ...hass.states, "sensor.other": { state: "on" } } };
    });
    await day(page, 5).click();
    await rows(page).last().locator(".trash").click();
    await page.locator("#e1-save").click();
    assert.match(await page.locator("#e1-status").innerText(), /График сохранён/);
    const edited = [
      [630, 900, 21.5],
      [1080, 1200, 23],
    ];
    assert.deepEqual(await calls(page), [
      { type: get, entry_id },
      {
        type: save,
        entry_id,
        version: "original",
        schedule: { enabled: true, week: [edited, [], edited, [], [], [edited[0]], []] },
      },
    ]);
  });

  test("Device names are plain text and changing language preserves edits", async (t) => {
    const name = "t2 <b>Living room</b>";
    const data = { ...room, title: name, members: [{ ...room.members[0], name }] };
    const page = await openEditor(t, { data });
    assert.match(await page.locator("#e1-room").innerText(), /<b>Living room<\/b>/);
    assert.equal(await page.locator("#e1-room b, #e1-members b").count(), 0);
    await rows(page).last().locator(".trash").click();
    await page.evaluate(() => {
      editor.hass = { ...hass, language: "uk" };
    });
    assert.equal(await page.locator("#e1-title").innerText(), "Графік опалення");
    assert.equal(await rows(page).count(), 1);
    assert.equal((await calls(page)).length, 1);
  });

  test("A missing thermostat schedule switch does not prevent disabling the room schedule", async (t) => {
    const data = {
      ...room,
      can_enable: false,
      members: [{ ...room.members[0], native: null, native_entity_id: null }],
    };
    const page = await openEditor(t, { data });
    await page.locator("#e1-warning").waitFor();
    assert.match(await page.locator("#e1-warning").innerText(), /t2 .*Объект Schedule не найден/);
    await rows(page).last().locator(".step button").last().click();
    assert.ok(await page.locator("#e1-save").isDisabled());
    await rows(page).last().locator(".step button").first().click();
    await page.locator("#e1-enabled").uncheck();
    await page.locator("#e1-save").click();
    assert.doesNotMatch(await page.locator("#e1-status").innerText(), /График сохранён/);
    assert.deepEqual((await calls(page))[1], {
      type: save,
      entry_id,
      version: "original",
      schedule: { ...schedule, enabled: false },
    });
  });

  for (const [language, missing, offline] of [
    ["ru", "Состояние Schedule недоступно", "Нет связи с MQTT"],
    ["uk", "Стан Schedule недоступний", "Немає зв’язку з MQTT"],
    ["en", "Schedule state unavailable", "MQTT is disconnected"],
  ]) {
    test(language + " – switch reports only affect the corresponding valve, never the draft", async (t) => {
      const page = await openEditor(t, { language });
      const setSwitch = (state) =>
        page.evaluate((state) => {
          hass.states["switch.t3_schedule"] = { state };
          editor.hass = hass;
        }, state);
      const warning = page.locator("#e1-warning");
      await rows(page).last().locator(".trash").click();
      await setSwitch("unavailable");
      assert.ok(await warning.isVisible());
      assert.match(await warning.innerText(), /t3 \(switch\.t3_schedule\)/);
      assert.ok((await warning.innerText()).includes(missing));
      assert.doesNotMatch(await warning.innerText(), /t2|включите|увімкніть|turn on/i);
      assert.ok(await page.locator("#e1-save").isDisabled());
      await setSwitch("on");
      assert.ok(await warning.isVisible());
      assert.match(await warning.innerText(), /t3 .*Schedule/);
      assert.ok(await page.locator("#e1-save").isEnabled());
      await setSwitch("off");
      assert.ok(await warning.isHidden());
      await page.evaluate(() => {
        delete hass.states["climate.t3"];
        editor.hass = hass;
      });
      assert.match(await warning.innerText(), /t3/);
      assert.ok(await page.locator("#e1-save").isDisabled());
      await page.evaluate(() => {
        hass.states["climate.t3"] = { state: "off" };
        editor.hass = hass;
      });
      assert.ok(await warning.isHidden());
      assert.equal(await rows(page).count(), 1);
      assert.equal((await calls(page)).length, 1);
      await page.locator("#e1-save").click();
      assert.deepEqual((await calls(page))[1].schedule.week[2], [schedule.week[2][0]]);
      assert.ok(await warning.isHidden());
    });

    test(language + " – MQTT outage is distinct from a missing switch", async (t) => {
      const page = await openEditor(t, {
        language,
        data: {
          ...room,
          mqtt_connected: false,
          can_enable: false,
          members: [{ ...room.members[0], native: null }],
        },
      });
      const warning = await page.locator("#e1-warning").innerText();
      assert.ok(warning.includes(offline));
      assert.doesNotMatch(warning, /Schedule|switch\.t2/);
      assert.ok(await page.locator("#e1-reload").isVisible());
    });
  }

  test("A new room cannot enable an empty week and warns about a built-in timer", async (t) => {
    const data = {
      ...room,
      schedule: { enabled: false, week: [[], [], [], [], [], [], []] },
      members: [{ ...room.members[0], native: true }],
    };
    const page = await openEditor(t, { data });
    await page.locator("#e1-enabled").check();
    assert.ok(await page.locator("#e1-save").isDisabled());
    await day(page, 4).click();
    await page.locator("#e1-add").click();
    await page.locator("#e1-warning").waitFor();
    assert.ok(await page.locator("#e1-save").isEnabled());
    assert.equal((await calls(page)).length, 1);
    await page.locator("#e1-save").click();
    assert.ok(await page.locator("#e1-warning").isHidden());
    assert.match(await page.locator("#e1-status").innerText(), /График сохранён/);
  });

  for (const [language, heading, restored, unconfirmed, retry] of [
    ["ru", "График комнаты не сохранён", "снова включён", "отключения", "повторите попытку"],
    ["uk", "Графік кімнати не збережено", "знову ввімкнено", "вимкнення", "повторіть спробу"],
    ["en", "Room schedule not saved", "turned back on", "turned off", "trying again"],
  ]) {
    test(language + " – partial switch recovery identifies both E1s and preserves edits for retry", async (t) => {
      const data = {
        ...room,
        schedule: { ...schedule, enabled: false },
        members: room.members.map((m) => ({ ...m, native: true })),
      };
      const fail = {
        code: "native_active",
        members: { "climate.t3": "unconfirmed", "climate.t2": "restored", "climate.other": "changed" },
      };
      const page = await openEditor(t, { data, fail, language, width: 320 });
      await page.locator("#e1-enabled").check();
      await rows(page).last().locator(".trash").click();
      await page.locator("#e1-save").click();
      const error = page.locator("#e1-error");
      assert.equal(await error.locator("strong").innerText(), heading);
      assert.deepEqual(await error.locator("dt").allTextContents(), ["t2", "t3"]);
      assert.ok((await error.locator("dd").first().innerText()).includes(restored));
      assert.ok((await error.locator("dd").last().innerText()).includes(unconfirmed));
      assert.ok((await error.locator(".advice").innerText()).includes(retry));
      assert.doesNotMatch(await error.innerText(), /Internal server message|climate.other/);
      assert.ok(await error.evaluate((el) => el.scrollWidth <= el.clientWidth + 1));
      assert.ok(await page.locator("#e1-warning").isHidden());
      await page.evaluate(() => {
        hass.states["switch.t3_schedule"] = { state: "off" };
        editor.hass = hass;
      });
      assert.ok(await error.isVisible());
      assert.equal(await rows(page).count(), 1);
      assert.equal((await calls(page)).length, 2, "No automatic retry");
      await page.locator("#e1-save").click();
      assert.ok(await error.isHidden());
      const requests = await calls(page);
      assert.equal(requests.length, 3);
      assert.deepEqual(requests[2], requests[1]);
      assert.deepEqual(requests[2].schedule.week[2], [schedule.week[2][0]]);
    });
  }

  test("An unconfirmed rollback uses plain text, distinguishes repeated names and keeps the draft", async (t) => {
    const name = "Valve <b>Bedroom</b>";
    const data = {
      ...room,
      members: room.members.map((m, i) => ({ ...m, name, native: i === 1 })),
    };
    const fail = {
      code: "unavailable",
      members: { "climate.t2": "unchanged", "climate.t3": "restore_failed" },
    };
    const page = await openEditor(t, { data, fail, language: "en", width: 390 });
    await rows(page).last().locator(".trash").click();
    await page.locator("#e1-save").click();
    const error = page.locator("#e1-error");
    assert.deepEqual(await error.locator("dt").allTextContents(), [
      name + " (climate.t2)",
      name + " (climate.t3)",
    ]);
    assert.equal(await error.locator("b").count(), 0);
    assert.match(await error.locator("dd").first().innerText(), /already off/);
    assert.match(await error.locator("dd").last().innerText(), /manually/);
    await page.evaluate(() => {
      editor.hass = { ...hass, language: "uk" };
    });
    assert.match(await error.locator("dd").last().innerText(), /вручну/);
    assert.equal(await rows(page).count(), 1);
    page.once("dialog", (dialog) => dialog.dismiss());
    await page.locator("#e1-reload").click();
    assert.equal((await calls(page)).length, 2);
    assert.ok(await error.isVisible());
  });

  test("A conflict with switch outcomes still requires a reload before saving", async (t) => {
    const fail = {
      code: "conflict",
      members: { "climate.t2": "changed", "climate.t3": "unavailable" },
    };
    const page = await openEditor(t, { fail, language: "en" });
    await rows(page).last().locator(".trash").click();
    await page.locator("#e1-save").click();
    const error = page.locator("#e1-error");
    assert.match(await error.locator("dd").first().innerText(), /changed during the save/);
    assert.match(await error.locator("dd").last().innerText(), /connection/);
    assert.match(await error.locator(".advice").innerText(), /Reload/);
    assert.ok(await page.locator("#e1-save").isDisabled());
    page.once("dialog", (dialog) => dialog.accept());
    await page.locator("#e1-reload").click();
    await error.waitFor({ state: "hidden" });
    assert.equal(await rows(page).count(), 2);
  });

  test("A concurrent change offers reload and never retries a stale save", async (t) => {
    const page = await openEditor(t, { fail: "conflict" });
    await rows(page).last().locator(".step button").last().click();
    await page.locator("#e1-save").click();
    await page.locator("#e1-error").waitFor();
    assert.doesNotMatch(await page.locator("#e1-error").innerText(), /Internal server message/);
    page.once("dialog", (dialog) => dialog.accept());
    await page.locator("#e1-reload").click();
    await page.waitForFunction(() => window.calls.length === 3);
    assert.deepEqual(
      (await calls(page)).map((c) => c.type),
      [get, save, get],
    );
  });
});
