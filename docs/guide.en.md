[Overview](../README.md) · [Русский](guide.ru.md)

# Aqara E1 for Home Assistant

**User guide · Version 0.5.11** · [MIT license](../LICENSE)

Control one or more [Aqara Radiator Thermostat E1 (SRTS-A01)](https://www.zigbee2mqtt.io/devices/SRTS-A01.html) devices through Zigbee2MQTT. Create one integration entry per room. Its thermostats share temperature sensors, window contacts and a weekly heating schedule. You can also link their target temperatures, heating modes or both. The setup wizard handles this without YAML or separate automations.

![Two living room thermostats showing a 21 °C target and a 20.5 °C room reading.](images/linked-thermostats.png)

*The screenshots use sample data. Both radiators share a room reading and a schedule. Each has its own child lock.*

## Contents

- [Marketplace](#install-with-marketplace) · [HACS](#install-with-hacs) · [Manual installation](#manual-installation)
- [Set up a room](#set-up-a-room) · [Change room settings](#change-room-settings)
- [Thermostat card](#thermostat-card) · [Choosing Away or Auto](#choosing-away-or-auto) · [Calendar colors](#calendar-colors)
- [Weekly heating schedule](#weekly-heating-schedule) · [Wednesday example](#wednesday-example)
- [Thermostat synchronization](#thermostat-synchronization) · [Returning from Away](#returning-from-away)
- [Room temperature](#room-temperature) · [Sensor fallback](#sensor-fallback) · [Check MQTT delivery](#check-mqtt-delivery)
- [Ventilation](#ventilation) · [Disabling a room](#disabling-a-room) · [Replacing a thermostat](#replacing-a-thermostat)
- [Upgrades](#upgrades) · [Combine or remove thermostats](#combine-or-remove-thermostats)
- [Development and testing](#development-and-testing)

## Installation

Use Home Assistant Core **2026.10.4 or later**. Set up MQTT and Zigbee2MQTT, pair each E1 and check that Home Assistant has discovered it. Enable these MQTT entities for each thermostat.

| Entity | Purpose |
| --- | --- |
| Thermostat (`climate`) | Reports the target temperature, heating mode and preset, and accepts changes |
| **Sensor** (`select`) | Selects the `external` or `internal` temperature sensor |
| **External temperature input** (`number`) | Receives the room temperature |
| **Schedule** (`switch`) | Required for the Home Assistant room schedule. Keep the entity enabled and its switch **off** |

Choose one installation method. The integration includes the dashboard card and schedule editor. If you already have this room set up, keep the existing entry and follow [Upgrades](#upgrades).

### Install with Marketplace

Home Assistant 2026.11 and later include [Marketplace](https://www.home-assistant.io/integrations/marketplace/#custom-repositories).

1. As an administrator, open **Settings → Marketplace**, review the first-use warning and search for **Aqara E1** by **4hot**.
2. If the project is missing, choose **Add from link**. Connect GitHub if prompted. Under **GitHub link**, enter `https://github.com/4hot/ha-aqara-e1` and select **Add**. If Marketplace asks for a **Type**, choose **Integration** and select **Add** again.
3. Open **Aqara E1**, select **Install**, check the version and select **Install** again. Restart Home Assistant if prompted.
4. If the setup wizard opens, [set up the room](#set-up-a-room). You can also start the wizard later from **Settings → Devices & services**.

If you upgraded Home Assistant from a version that used HACS, Marketplace migrates the existing HACS installation automatically. Check the installed repositories before adding the project again.

### Install with HACS

On Home Assistant 2026.10 starting at 2026.10.4, use HACS.

1. Open **HACS** and search for **Aqara E1** by **4hot**.
2. If the project is missing, open **⋮ → Custom repositories**. Enter `https://github.com/4hot/ha-aqara-e1`, choose **Integration** and select **Add**.
3. Open **Aqara E1** in HACS, select **Download**, confirm the version and restart Home Assistant.
4. [Set up a room](#set-up-a-room).

### Manual installation

1. Download [`aqara-e1-0.5.11.zip`](https://github.com/4hot/ha-aqara-e1/releases/download/v0.5.11/aqara-e1-0.5.11.zip) from **Releases**. To build it yourself, run `python3 scripts/build.py` from the project root. The build extracts the Home Assistant icons from `assets` and writes the ZIP to `dist/`.
2. Extract the ZIP into your Home Assistant configuration directory. Check that the manifest is at `/config/custom_components/aqara_e1/manifest.json` if your configuration directory is `/config/`.
3. Restart Home Assistant and [set up a room](#set-up-a-room).

## Set up a room

Close the windows and let any existing ventilation cycle finish. Disable old automations that send temperature readings to these thermostats or control them when windows open. If one automation manages several radiators, move the whole group together.

Go to **Settings → Devices & services → Add integration → Aqara E1**. The wizard uses the language of your Home Assistant profile. English, Russian and Ukrainian are available.

1. **Select thermostats**. Select all the E1s in this room at once. The first is the primary thermostat. Enable either or both [synchronization options](#thermostat-synchronization) if needed.
2. **Temperature**. Select the room sensors, choose averaging or ordered backups, then set the delay before switching to the built-in sensor.
3. **Ventilation**. Choose the window contacts, action and delays. Select **Save room**.
4. **Heating schedule**. Select **Open the weekly schedule editor** or finish setup with the schedule off. You can come back to this step later.

Use a separate entry for each room. An E1 can belong to only one entry at a time.

| Setting | Options | Default |
| --- | --- | --- |
| Sync target temperature | Let any E1 set the target for the room | Off |
| Sync heating mode and preset | Share heating on/off and Manual, Away or Auto | Off |
| Room temperature sensors | One or more `sensor` entities with the `temperature` device class | Select at least one |
| Temperature source | Average temperature or backup sensors in priority order | Average temperature |
| Delay before switching to the internal sensor | 1–60 minutes | 5 minutes |
| Window sensors | Up to five `binary_sensor` entities. The `on` state must mean open. Door contacts work too | Leave empty to disable |
| Action when a window stays open | **Set Away preset** or **Turn off heating** | Set Away preset |
| Opening delay | 3–5 minutes | 3 minutes |
| Delay after all windows close | 1–60 minutes | 20 minutes |

Before using **Set Away preset**, check `away_preset_temperature` on each E1's device page. Each thermostat keeps its own Away temperature. Ventilation leaves these values and the stored schedule intact.

### Change room settings

The first time beta.3 loads a room, it records the Home Assistant registry identities of its temperature and window sensors. Renaming a registered sensor keeps its place in the list even while the room is disabled. Select replacement devices again. Removing a missing sensor requires confirmation. Removing the last window contact can resume heating immediately. Sensors outside the Home Assistant entity registry are matched by entity name only. Check the selection if you replaced devices before the first run of beta.3.

Open **Settings → Devices & services → Aqara E1** and select the gear next to the room. The entry title includes all thermostat names, for example **Living room · A + B**. A custom room name stays at the beginning.

| Room settings | What you can change |
| --- | --- |
| **Select thermostats** | Edit **Additional thermostats** and the two synchronization options. The primary thermostat stays in the room |
| **Temperature** | Change the sensors and the fallback delay |
| **Ventilation** | Change the window contacts, action and delays |
| **Heating schedule** | Select **Open the weekly schedule editor**. Editing requires a Home Assistant administrator account |

## Thermostat card

After restarting Home Assistant, refresh the dashboard with **Ctrl+F5**. Select **Edit dashboard → Add card → Aqara E1 Thermostat**. Pick a thermostat from the integration. For two radiators, add two cards and select a different thermostat on each, for example `climate.t2` and `climate.t3`.

The card finds related entities through Home Assistant's entity registry. You can change **Device name**, **Illustration size**, **Transparent background** and **Transparent detail tiles** on each card.

The integration registers the bundled card automatically. You do not need to add a Lovelace resource. The display and dial controls are adapted from **ha-home-card v0.2.2**. Existing `custom:aqara-e1-card` cards continue to work independently.

For a YAML dashboard, specify the card type and the thermostat's entity ID.

```yaml
type: custom:aqara-e1-thermostat-card
climate_entity: climate.t2
```

### Controls and indicators

Hover over an icon or focus it with **Tab** to read its tooltip. A switch updates when Home Assistant confirms the change. If an entity is missing, its control is unavailable.

| Control or reading | How to use it |
| --- | --- |
| White dial | While heating is on, drag the rim with a mouse or finger to change the target. You can also use the arrow keys |
| Center of the display | The large digits show the target. Tap to see the room temperature, selected sensor, ventilation and synchronization settings |
| Temperature above the icons | The integration's **External temperature** entity shows the reading from the selected sensor or the average of valid readings. A dash means no valid reading |
| Power | Switch between `heat` and `off`. With mode synchronization enabled, the other thermostats follow |
| Battery | The fill shows the remaining charge. Green means above 50%, yellow means 21–50%, flashing red means 20% or less, and gray means unavailable. Red stays steady with reduced motion enabled. Tap for the exact value |
| Lock | Toggle the child lock on this E1 |
| Valve | Toggle valve detection (`valve_detection`). Light blue means on and gray means off. Check the tooltip if the switch is unavailable |
| Wrench at the lower right | Check `valve_alarm`. Green means no alarm, red means a valve problem and gray means no data. Tap for details |
| Window | See the actual room contact state and tap for ventilation details |
| Calendar | Toggle the shared room schedule. Administrators can hold the icon or press **Shift+Enter** to edit it. If there are no intervals, a tap opens the editor for an administrator |
| Preset, to the right of the calendar | Choose **Manual** (hand), **Away** (house with an arrow) or **Auto** (Ⓐ) on the display. The **Preset** row in the details opens the same menu |
| Other indicators | Tap to see the corresponding Home Assistant entity |

The window icon follows the `window_open` attribute of the integration's **Ventilation** sensor. It opens as soon as any contact opens and closes when all contacts close, even during the delay before heating resumes. A question mark means no contacts are configured or their state is unknown. The card does not read or toggle the E1's built-in window detection.

### Choosing Away or Auto

The preset menu highlights the current mode. Use the arrow keys and **Enter**, or tap a choice. Select the current mode, click outside the menu or press **Esc** to dismiss it.

![Preset menu on one E1 and a warning that choosing Away will pause the heating schedule on all linked E1s.](images/away-confirmation.png)

When the room schedule is on, choosing **Away** or **Auto** on the card asks you to confirm the pause. The warning applies to this thermostat or, with mode synchronization enabled, to all linked thermostats in the room.

- Select **Use Away** or **Use Auto** to send the command. **Cancel** or **Esc** keeps the current preset.
- When the schedule is off, the card sends the command immediately. If its state is unknown, the card asks for confirmation.
- Window control, changes from another E1 and automations run without a prompt. The card displays the reported preset.

After a preset or power change, the card waits up to **30 seconds** for the selected E1 to confirm. The icon updates as soon as the reply arrives. The card blocks duplicate commands while waiting. If the command fails, it displays an error and keeps the last confirmed state.

For a temperature change the card waits up to **6 seconds**. If the E1 confirms the target first, you can use the controls again immediately. A missing response does not permanently lock the card. Check the reported target before retrying.

The room schedule stays enabled and keeps its intervals. To resume the current interval, turn heating on, select **Manual** and leave the E1's built-in **Schedule** off. Choosing a preset on the card sends no command to the built-in schedule.

To remove **Auto** from the menu, edit that card, enable **Hide Auto mode** and save. In YAML, set `hide_auto: true`. Auto is visible by default. If a linked E1 or an automation selects Auto, the card still shows Ⓐ and lets you return to Manual.

### Calendar colors

Each E1 has a **Heating schedule** switch for the same room schedule. Leave each switch available so the cards can find it. Toggling either switch affects the entire room, even with both synchronization options off. Different rooms have independent schedules.

| Calendar | Meaning for this thermostat |
| --- | --- |
| Gray | Schedule off |
| Light blue | Between intervals |
| Orange | Active interval |
| Purple | Paused, for example during ventilation |
| Yellow | Manual override |

Two E1s can show different colors if one is off or paused. Check the tooltip if the calendar is unavailable. To enable the schedule from the card, save at least one interval, connect MQTT and make sure every E1 reports its built-in **Schedule** as `off`. If a built-in program is active, use the [weekly editor](#weekly-heating-schedule). You can turn the room schedule off even if MQTT is disconnected. The intervals remain saved.

## Weekly heating schedule

**Keep heating on, select Manual and leave the E1's built-in Schedule off.** In Manual, the valve still regulates heat to reach its target. Home Assistant changes that target during the intervals you set.

The room schedule starts off for a new room. Open **Room settings → Heating schedule → Open the weekly schedule editor**. An administrator can also hold the calendar on a thermostat card.

1. Select a weekday and choose **Add interval**.
2. Set **Start**, **End** and **Temperature**. Times use 15-minute steps. Choose 5–30 °C in 0.5 °C steps. Intervals cannot overlap. To cross midnight, end the first interval at 24:00 and start the next day's interval at 00:00.
3. Use **Copy day** to apply those intervals to other days. Review the destination days before choosing **Replace**.
4. Turn on the **Home Assistant** switch, check the graph and select **Save**.

The editor warns you if a thermostat's built-in **Schedule** is on. Saving an enabled room schedule turns off the built-in program and waits for confirmation. The E1 keeps its `schedule_settings`. You can re-enable its program manually after disabling the room schedule. Keep the MQTT **Schedule** entity available so the integration can read its state.

**If activation fails**, the editor shows the result for each E1. Home Assistant waits up to 12 seconds for all valves to confirm. If one fails to respond, the new room schedule is not saved. The integration tries to restore only the programs that were on and confirmed switching off during this save. It checks the device identity and skips switches that were already off or changed by the user. Restoration can take up to another 12 seconds.

For example, if A confirmed and B did not, the editor may show that A was restored and B needs checking. A missing reply can also mean the E1 switched off but its confirmation was delayed. Check **Schedule** on the affected E1 in Zigbee2MQTT before retrying. Leave it off to use the room schedule. If you want to keep using the built-in program, first turn off the room schedule.

### Wednesday example

![Wednesday with heating set to 21 °C from 10:00 to 14:00 and 23 °C from 18:00 to 20:00.](images/heating-schedule.png)

Add **10:00–14:00 at 21 °C** and **18:00–20:00 at 23 °C** on Wednesday. Leave the other days empty. If you set 22.5 °C manually at 16:00, heating follows the evening interval at 18:00 and returns to 22.5 °C at 20:00.

The temperatures next to the thermostat names show their manual settings when the editor loaded. Selecting an E1 changes the graph preview. The room still has one schedule.

### What happens during an interval

- The scheduler sets a target only when the E1 reports `heat` and `manual`. It leaves `off`, `auto`, `away` and the selected temperature sensor unchanged. A built-in schedule that is on or has an unknown state also prevents scheduled changes on that device.
- Home Assistant saves each E1's manual temperature before sending a temporary target. Outside intervals, each valve returns to its own manual setting.
- Turning the dial or changing the target in Home Assistant during an interval saves the new manual value and overrides the schedule until the next interval. Temperature synchronization can share this edit with the room.
- An open window pauses the schedule. When the closing delay ends, the integration checks which interval applies then. It restores that target or the manual temperature as appropriate.
- The schedule uses the local time and time zone configured in Home Assistant. Home Assistant stores the intervals. If Home Assistant or MQTT stops, a valve may keep its last target. Once communication resumes, the scheduler checks the current interval.
- You can disable the schedule while an E1 is unavailable. Restoring its manual value requires a connection. Wait for restoration and any ventilation cycle to finish before removing a thermostat.

If an interval ends during a disconnect, allow five seconds for a fresh manual target. For example, with 22.5 °C before the interval and 21 °C during it, a new report of 24 °C takes priority. If the E1 still shows 21 °C, the integration restores 22.5 °C. A manual choice of exactly 21 °C looks identical to the scheduled target.

## Thermostat synchronization

In **Room settings → Select thermostats**, two independent switches control which changes travel between radiators. Both work in either direction. The primary E1 identifies the room entry. Any E1 in the room can initiate a change.

| Option | What the other available thermostats receive |
| --- | --- |
| **Sync target temperature** | A new target from a dial or Home Assistant. For example, when Zigbee2MQTT reports a change to 22.5 °C, the other E1s receive a command for 22.5 °C. Changes in measured room temperature do not alter this target |
| **Sync heating mode and preset** | Heating on or off (`heat`, `off`) and preset changes (`manual`, `auto`, `away`). Each E1 retains its own Away temperature |

Enabling synchronization leaves existing targets and modes in place. The integration skips unavailable E1s and filters confirmations of scheduled temperatures. Commands from other automations can propagate like dial adjustments.

**After a disconnect.** For the first five seconds after an E1 becomes available, it can receive changes from another valve, but its own reports stay local. This avoids copying cached values or a delayed preset to other radiators. If you want to change the whole room, use a valve that stayed online or wait five seconds before turning the dial on the returning E1.

**Calibration, restarts and valve alarms.** Enable the optional diagnostic entities for each E1 in Home Assistant. During setup (`setup=on`), incomplete calibration (`calibrated=off`) or a valve alarm (`valve_alarm=on`), the affected E1 pauses its schedule and stops sending and receiving room changes. Other E1s continue working. The integration discards pending sync commands. The pause ends 30 seconds after the last warning clears, the calibration button is pressed in Home Assistant or `power_outage_count` changes. If an alarm persists, check the valve and thermostat.

**Sudden drop to 5 °C (beta.5).** The integration waits 30 seconds before sharing a new minimum target with other E1s. If the E1 also reports Off during this time, both changes stay local. Switching off at an established minimum still syncs. A fault reported after 30 seconds may arrive too late to prevent the change from spreading.

**Recovery (beta.5).** With target synchronization enabled, an E1 still at the minimum in Manual after the fault pause can recover its target from a healthy E1. If several healthy E1s are available, their targets must agree. For example, if both radiators are off and A still shows 22.5 °C while B reset to 5 °C, only B receives 22.5 °C. Both stay off and keep their presets. With heating on, an active room schedule takes priority and preserves the manual target. Installing the update alone leaves existing differences in place.

Synchronization pauses as soon as a window opens and remains paused until restoration finishes. This lets each radiator return to its own settings.

### Returning from Away

An E1 may report a temperature and a preset in separate messages. The integration remembers the target on each valve before it enters Away. It recognizes the temporary temperature using that E1's `away_preset_temperature` or its minimum temperature if the entity is unavailable.

Suppose both E1s were set to **23.5 °C** and use **5 °C** for Away.

1. **Entering Away.** If the minimum of 5 °C arrives before the Away preset, the integration waits up to 30 seconds before syncing it or treating it as a manual schedule override. For an Away target above the minimum, the usual wait is 5 seconds. A linked E1 can take up to 30 seconds to confirm a pending Away command.
2. **Leaving Away.** Each E1 gets 5 seconds from its own confirmation of Manual or Auto to restore the previous target. If one returns to 23.5 °C and the other stays at 5 °C, only the second receives a correction. If both stay at 5 °C, each receives its own correction.
3. **Other changes.** A new temperature chosen during the transition takes priority. In Manual, an active Home Assistant interval resumes immediately. The integration leaves an active built-in Schedule alone.

For manual preset changes, the integration keeps the previous target in memory. If Home Assistant restarts or the connection drops during the transition, it does not guess the previous target. [Automatic ventilation](#ventilation) saves the original settings on disk.

## Room temperature

Open **Configure → Temperature**. The first setup wizard offers the same choices. Both modes use the same list and round the final value to 0.1 °C.

- **Average temperature** is the default for new and existing rooms. Sensors at 20 °C and 21 °C produce 20.5 °C.
- **Backup sensors in priority order** uses the first valid reading. Drag the handles to set the order, then save. The numbered list at the top shows the saved order when you reopen the form. A backup takes over immediately if the primary becomes unavailable. Any higher-priority sensor takes over again as soon as its reading is valid.

| Ordered sensors | All online | 1 offline | 1 and 2 offline | 1 recovers |
| --- | --- | --- | --- | --- |
| 1. Desk 20 °C, 2. Sofa 21 °C, 3. Shelf 22 °C | 20 °C | 21 °C | 22 °C | 20 °C |

The delay applies only to falling back to the internal probe. Readings in °F or K are converted to °C. Missing entities, nonnumeric values, `unknown`, `unavailable` and temperatures outside the E1's 0–55 °C input range are excluded.

### Sensor fallback

| Sensor availability | What happens in the room |
| --- | --- |
| At least one valid reading | Each E1 receives the current room temperature in `external` mode |
| All readings lost | Transmission pauses and the room timer starts |
| One E1 loses its input or writes repeatedly fail | Only this E1 starts a fallback timer. Other valves still receive readings |
| A reading returns before the delay expires | The timer is canceled and transmission resumes |
| No valid readings throughout the delay | The integration requests `internal` on every E1. Each radiator uses its own sensor |
| A reading returns after fallback | The integration immediately requests `external` on each E1 and sends the current reading as each one confirms |

The countdown starts when Home Assistant has no valid values. An unchanged number remains valid. If a sensor stops reporting and its last value remains visible, check device availability monitoring in Zigbee2MQTT. Restarting Home Assistant or reloading the entry restarts the countdown. Commands to an offline broker or thermostat must wait for reconnection.

### Check MQTT delivery

The integration locates the associated MQTT entities by their Zigbee2MQTT identifiers. You do not have to enter device names, broker addresses or MQTT topics.

1. The integration selects `external` using `select.select_option` and waits for each E1 to confirm.
2. It calls `number.set_value` separately to send the room temperature through the MQTT Discovery entity.
3. Normal changes are sent at most once per minute. The first reading after switching back to external mode bypasses that delay. A stable reading is refreshed about every five minutes. Reconnecting to MQTT triggers a fresh update.

On each E1 device page, **External temperature** shows the calculated room reading. Check these attributes to diagnose a single thermostat.

| Attribute | Meaning |
| --- | --- |
| `temperature_mode`, `available_sources` | Selection method and number of valid readings |
| `active_source_index` | Position of the selected sensor in backup order, starting at 1. Empty when averaging or when no readings are valid |
| `sensor_mode`, `fallback_at` | E1 sensor selection and planned fallback time in UTC |
| `feed_status` | Per-device status. `sent` means Home Assistant accepted the write. Zigbee delivery still needs separate confirmation |

When `feed_status` shows `no_reading`, check the room sensors. For `input_unavailable` or `write_error`, check the affected E1's **External temperature input**. For `selector_unavailable`, `selector_error` or `selector_unconfirmed`, check its **Sensor** selector and connectivity. The `selecting_external` state means the integration is waiting for a report from this E1. If all devices show `disconnected`, check the broker.

The integration retries when the input becomes available again. After falling back because of persistent service errors or missing confirmation, it waits five minutes before trying external mode again.

The input `number` entity can remain `unknown` because Zigbee2MQTT may not report the written value. To verify delivery, listen to `zigbee2mqtt/<name>/set/#` using your MQTT prefix and the E1's friendly name. Look for messages on `zigbee2mqtt/<name>/set/sensor` and `zigbee2mqtt/<name>/set/external_temperature_input`.

## Ventilation

![Two open-window indicators and paused calendars, with Away targets of 16 °C and 14 °C.](images/ventilation.png)

With **Set Away preset** selected, each E1 switches automatically. Here, radiator A uses 16 °C and B uses 14 °C. The red window indicates an open contact and the purple calendar indicates a paused schedule. The dashboard can stay closed.

1. **A window opens.** A shared timer runs while at least one window is open. If all windows close before the opening delay expires, heating stays as it was.
2. **The opening delay expires.** Home Assistant saves the heating mode, preset and target for each E1 before applying the selected action. A thermostat already off stays off. A thermostat already in Away stays there if the selected action is **Set Away preset**.
3. **All windows close.** The return timer starts only after every contact confirms it is closed. Reopening a window or losing a contact reading resets the timer. If the last window closes at 10:10, reopens and closes again at 10:25, the default 20-minute delay ends at 10:45.
4. **Heating resumes.** The integration restores the previous mode and preset, taking the current schedule interval into account. It keeps each saved state until the E1 confirms restoration.

The **Ventilation** sensor shows the current phase. Its attributes include `window_open`, `deadline` in UTC, `saved_mode`, `saved_preset` and `saved_temperature`. The integration retries unconfirmed commands at increasing intervals. After four unsuccessful attempts, the sensor shows **Check thermostat**. Check the E1 and its Zigbee2MQTT connection. Reconnecting or reloading the entry allows further attempts.

Restarting Home Assistant or changing room settings preserves the saved heating state. Timers restart once reliable contact states are available. Removing all window contacts during ventilation starts restoration immediately.

Restoration may overwrite manual changes made during a ventilation cycle. Wait for it to finish before removing the integration.

### Disabling a room

When you select **Disable** on the room entry, the integration asks each reachable E1 to switch to `internal` before it stops sending temperature readings. It tries to restore a temporary heating change only when it can verify the original device and settings and all configured window contacts report closed. A normal reload preserves the active ventilation cycle.

If a window is open or its state is unknown, the integration leaves the heating paused. **Closing the window while the room is disabled will not restart the heating.** Check **Settings → System → Repairs** for any E1 that needs attention. Verify its sensor selection, preset and target in Zigbee2MQTT. The general log omits the saved heating settings.

When you re-enable a room, check the E1 after all windows report closed.

- **Confirmed pause.** If the E1 confirmed the pause before losing contact and still reports the same settings, the normal return delay applies.
- **Manual change.** If the E1 confirmed the pause and you resumed heating while the room was disabled, the integration keeps your new target. If you switched from **Away** to **Off**, heating stays off.
- **Uncertain state.** If the E1 never confirmed the pause, or if its target or preset changed while it was off, the integration blocks automatic heating recovery and raises a warning in **Repairs**. Once all windows are closed, manually select the desired mode and target and wait for the E1 to confirm them.

If you leave the room disabled, check that each E1 uses `internal` or has another source of external readings. Restore heating manually only after checking that the windows are closed.

## Upgrades

To upgrade from **0.1.0–0.5.10**, use the method that manages your current installation.

- **Marketplace**. Open **Settings → Updates** and install the Aqara E1 update.
- **HACS**. On earlier Home Assistant versions, install the update in HACS.
- **Manual**. Extract [`aqara-e1-0.5.11.zip`](https://github.com/4hot/ha-aqara-e1/releases/download/v0.5.11/aqara-e1-0.5.11.zip) into your Home Assistant configuration directory, replacing the integration files.

Check that `custom_components/aqara_e1/` contains `away.py`, `removal.py`, `switch.py`, `frontend/card.js`, `frontend/editor.js` and all three language files under `translations/`. Restart Home Assistant and refresh the dashboard with **Ctrl+F5**.

Existing room entries, sensors, synchronization settings, schedules and intervals are preserved.

**Custom templates in 0.5.11.** The **External temperature** sensor no longer exposes `active_source`. Update templates to compare `active_source_index` with the sensor’s position in the backup list, starting at 1. Check the order under **Temperature**. Each **Heating schedule** switch now lists only its own valve in `members`. For the number of E1s whose identity the integration has verified in this room, use `member_count`. The bundled card still finds the entities automatically. Toggling any of these switches controls the schedule for the whole room.

- Upgrading from 0.1.0 sets the internal sensor fallback delay to 5 minutes. Upgrades from 0.2.0 or later retain your chosen delay.
- When upgrading from 0.5.0, the formerly ungrouped schedule switch moves to the primary E1 and retains its entity ID. Each additional E1 gets a switch for the same schedule. Existing cards and automations can keep using the original entity.
- The `brand` directory includes two icon sizes. All three tested Core versions serve local integration icons in light and dark themes. Marketplace also serves them in Core 2026.11 and later.

### Combine or remove thermostats

Separate entries stay independent after an upgrade. To combine them, let any ventilation cycle finish and wait for each thermostat to return to its manual target. Record the second room's settings, then remove only its **Aqara E1** integration entry. Zigbee2MQTT pairing and MQTT devices remain in place.

In the first room, open **Select thermostats → Additional thermostats** and add the second E1. If the room schedule is active, the new device's built-in **Schedule** must be available and off. Otherwise, disable the room schedule in the editor before adding the E1.

To remove an additional E1, wait for restoration to finish, then deselect it under **Additional thermostats**. The integration requests `internal` on the removed E1. Other room members keep their own configuration.

Keep the room enabled and loaded when removing a valve. If the thermostat has been permanently lost and all three MQTT controls have disappeared from the registry, deselect it and confirm removal in the separate prompt. Leave the confirmation unchecked to cancel. A temporary outage alone does not qualify. Review **Settings → System → Repairs** before reusing a recovered device.

On permanent room deletion the integration checks each device identity and requests the built-in sensor. It restores saved settings only when the temporary change is still identifiable and the window contacts confirm closure. A manual change, an open window or an offline device may prevent restoration. Check **Settings → System → Repairs** for the affected E1 and its saved values. Once the window is closed and the E1 is reachable, check the sensor, preset and target manually. The removed room no longer controls the valve.

### Replacing a thermostat

Home Assistant may reuse an entity ID such as `climate.t3` after a valve is replaced. Aqara E1 checks the saved MQTT `unique_id` and the associated controls. If the same name points to a different device, the integration pauses commands to that valve. Check **Settings → System → Repairs** and compare the devices in Zigbee2MQTT. If the original valve and its controls return, the integration can resume control without a new setup.

Aqara E1 follows a renamed thermostat, sensor selector or external temperature input by its original MQTT identity. If the available devices change while a setup form is open, reopen the form and check the selection before saving.

Before a planned replacement, finish ventilation, turn off the room schedule and let the E1 return to its manual target.

If a new E1 has already taken the old entity ID during a temporary heating change, you can explicitly remove the old extra thermostat. Check Repairs for saved values if the original cannot be reached. The replacement does not inherit the pending change.

- **Additional E1.** Open **Select thermostats → Additional thermostats**, deselect the old E1 and save. Reopen this section, select the replacement and save again, even if it has the same entity ID.
- **Primary E1.** Record the room settings and weekly intervals. Remove only the room entry in **Aqara E1**, then [set up the room](#set-up-a-room) again with the replacement as the first thermostat.

Check the selected E1 on each dashboard card and confirm that the new device's built-in **Schedule** is off before re-enabling the room schedule.

## Development and testing

[Physical tests and firmware](hardware.md#english) document the observed E1 reports separately. CI runs Home Assistant Core 2026.10.4, 2026.11.3 and 2026.12.3 with MQTT Discovery, a simulated broker and simulated E1 devices. To run them locally, use Python 3.14.2 or a later 3.14 release. Run these commands from the project root.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements-test.txt
.venv/bin/python scripts/build.py
.venv/bin/python -m pytest -q
```

The browser tests use Node.js 22.17 or later and Chromium. Linux CI uses the browser supplied by the test dependencies.

```sh
npm ci --prefix browser_tests --ignore-scripts --no-audit --no-fund
node --test browser_tests/*.test.mjs
```

The CI pipeline builds the ZIP, extracts it into a separate directory and tests that installation. The **editor** job loads the bundled thermostat card and schedule editor in Chromium against a simulated Home Assistant API. The **package** job verifies and publishes the same ZIP.

Tests cover icon delivery, room setup and membership changes, upgrades, MQTT commands, temperature averaging, sensor fallback, multiple windows, timer cancellation and individual restoration after a restart. Paired E1 tests exercise A → B and B → A with all four combinations of synchronization settings. They cover temperature changes, power, all three presets, delayed or repeated reports, feedback prevention and recovery after ventilation.

Away regression tests replay the timing between split reports, including a missing reply to a restoration command. The device model uses a 5–30 °C range in 0.5 °C increments. One scenario uses a 23.8 °C reading, a 23.5 °C target and a 5 °C Away temperature.
