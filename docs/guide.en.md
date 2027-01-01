[Overview](../README.md) · [Русский](guide.ru.md)

# Aqara E1 for Home Assistant

**User guide · v0.5.15-beta.1** · [MIT license](../LICENSE) · [Stable installation, v0.5.14](#installation)

Control one or more [Aqara Radiator Thermostat E1 (SRTS-A01)](https://www.zigbee2mqtt.io/devices/SRTS-A01.html) devices through Zigbee2MQTT. Create one integration entry per room. Its thermostats share temperature sensors, window contacts and a weekly heating schedule. You can also link their target temperatures, heating modes or both. The setup wizard handles this without YAML or separate automations.

![Two living room thermostats showing a 21 °C target and a 20.5 °C room reading.](images/linked-thermostats.png)

*The screenshots use sample data. Both radiators share a room reading and a schedule. Each has its own child lock.*

## Contents

- [Marketplace](#install-with-marketplace) · [HACS](#install-with-hacs) · [Manual installation](#manual-installation)
- [Set up a room](#set-up-a-room) · [Change room settings](#change-room-settings)
- [Protection and recovery](#protection-and-recovery) · [Wrench menu](#wrench-menu) · [After a battery change](#after-a-battery-change)
- [Thermostat card](#thermostat-card) · [Choosing Away or Auto](#choosing-away-or-auto) · [Calendar colors](#calendar-colors)
- [Weekly heating schedule](#weekly-heating-schedule) · [Wednesday example](#wednesday-example)
- [Thermostat synchronization](#thermostat-synchronization) · [Returning from Away](#returning-from-away)
- [Room temperature](#room-temperature) · [Sensor fallback](#sensor-fallback) · [Check MQTT delivery](#check-mqtt-delivery)
- [Ventilation](#ventilation) · [Disabling a room](#disabling-a-room) · [Replacing a thermostat](#replacing-a-thermostat)
- [Upgrades](#upgrades) · [Combine or remove thermostats](#combine-or-remove-thermostats)
- [Development and testing](#development-and-testing)

## Installation

See [Upgrades](#upgrades) for the steps to update. [Physical tests on t1, t2 and t3](physical-tests.md#english) cover v0.5.12. Tests for v0.5.14 use simulated MQTT reports.

Use Home Assistant Core **2026.10.4 or later**. Set up MQTT and Zigbee2MQTT, pair each E1 and check that Home Assistant has discovered it. Enable these MQTT entities for each thermostat.

| Entity | Purpose |
| --- | --- |
| Thermostat (`climate`) | Reports the target temperature, heating mode and preset, and accepts changes |
| **Sensor** (`select`) | Selects the `external` or `internal` temperature sensor |
| **External temperature input** (`number`) | Receives the room temperature |
| **Schedule** (`switch`) | Required for the Home Assistant room schedule. Keep the entity enabled and its switch **off** |

For the full set of card controls and recovery checks, enable the MQTT switches `child_lock`, `valve_detection` and `window_detection`, the battery reading, the `setup`, `calibrated`, `valve_alarm` and `power_outage_count` diagnostics and the calibration button where available. Check the entities on **each** E1. Missing diagnostics limit which faults the integration can detect.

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

1. Download [`aqara-e1-0.5.14.zip`](https://github.com/4hot/ha-aqara-e1/releases/download/v0.5.14/aqara-e1-0.5.14.zip) from **Releases**. To build a specific version, check out its tag and run `python3 scripts/build.py` from the project root. The build extracts the Home Assistant icons from `assets` and writes the ZIP to `dist/`.
2. Extract the ZIP into your Home Assistant configuration directory. Check that the manifest is at `/config/custom_components/aqara_e1/manifest.json` if your configuration directory is `/config/`.
3. Restart Home Assistant and [set up a room](#set-up-a-room).

## Set up a room

Close the windows and let any existing ventilation cycle finish. Disable old automations that send temperature readings to these thermostats or control them when windows open. If one automation manages several radiators, move the whole group together.

As an administrator, go to **Settings → Devices & services → Add integration → Aqara E1**. Choose **Open the five-step room wizard**. The interface follows your profile language and supports English, Russian and Ukrainian.

1. **Thermostats**. Select all E1s for this room. The first is the primary thermostat. With two or more, choose whether to [sync the target and heating mode](#thermostat-synchronization) independently.
2. **Temperature**. Add at least one external sensor. Choose **Average** or **Backup**. Drag the primary sensor to the top or use **Move up** and **Move down**. Set the fallback delay.
3. **Ventilation**. Add the window contacts and choose what happens when a window stays open. Skip the contacts to leave ventilation off.
4. **Heating schedule**. Leave it off or [add weekly intervals](#weekly-heating-schedule). Before enabling it, check that each new E1 reports its built-in **Schedule** as **off**.
5. **Protection and recovery**. Review the [rules for each E1](#protection-and-recovery), then select **Create room**.

**Back** and **Next** keep a draft. If you stop setup, you can keep editing or discard it. Create one entry per room. An E1 can belong to only one room. When you use the basic form instead, **Save room** on step 3 creates the entry. Step 4 links to the schedule. You can open the full editor later from the room settings.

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

Open **Settings → Devices & services → Aqara E1**, choose the gear beside the room and select **Open all five sections in one window**. The title lists the thermostat names. If you gave the room a name, it appears first.

- Use the section list or **All sections** on a narrow screen. **Back** and **Next** keep changes as you move between sections. The primary E1 stays in place. You can add or remove other E1s.
- **Save** applies the whole draft and keeps the editor open. **Reload** is available whenever you have unsaved changes. Confirm to discard edits across all sections and read the saved values again. To leave without applying changes, close the editor and select **Discard and exit**. You can also choose **Save and close** or **Keep editing**.
- If someone else saved first, reload and reapply your edits. If the editor reports that it saved the settings but the room is unavailable, check the existing entry and reload. Creating another room could duplicate the setup.

**Sensor priority while saving.** Finish dragging before you save. Save and Reload cancel an unfinished drag. Wait for the reply before changing the order again. If removing an E1 requires confirmation, the editor submits the same settings you just reviewed.

**Reordering with the keyboard.** Use Tab to reach **Move up** or **Move down**. Press Enter or Space repeatedly to move the same sensor. At the top or bottom, focus moves to an available control for that sensor. Choose **Save** to apply the new order.

**Browser Back and Forward.** Before you save, the editor asks before discarding unsaved changes when you switch between the room editor and the schedule. Cancel to keep your draft. Once you select **Save**, the request may already be on its way to Home Assistant. Wait for the result before leaving the editor. Browser navigation cannot cancel a submitted request. If you refresh the page during a save, reopen the room and check the settings.

**Saving after the device list changes.** If another room gains a temperature sensor or loses a window contact while you edit the delay, you can still save. If someone changes this room or replaces a selected device, the editor asks you to reload. This also applies to a device you just picked. Reload and verify your selections before saving again. After upgrading, refresh any open editor tabs before you edit.

**Thermostats with the same name.** Suppose two E1s are both called Kitchen. The schedule shows their entity IDs, such as `climate.t2` and `climate.t3`, alongside the name. If one goes offline, the warning identifies which one needs attention. Distinct names stay short.

**What the editor shows in v0.5.14.**
- **Adding an E1 while turning the room schedule off.** Select the valve, clear the room schedule checkbox and save once. With the default protection policy, the new E1 can keep its own program, even if its Schedule switch has yet to report. To leave the room schedule on, first confirm that the new E1’s built-in Schedule is off.
- A contact restored from Home Assistant's saved state has no confirmed reading yet. Wait for a live report before relying on Open or Closed.
- An assumed Off for the built-in **Schedule** does not confirm that the device has disabled it. Check the switch on each E1 and wait for its report before enabling the room schedule. If the built-in Schedule changes while you reload the editor, check the latest warning before saving. For existing valves, saving an active room schedule turns off a confirmed active built-in program. If its state is uncertain, wait for a live report.
- If a fresh Off arrives while the editor is loading an older On or unknown state, the editor asks Home Assistant to check again. It keeps your draft. If the warning persists, check the E1’s built-in **Schedule** in Home Assistant and wait for a confirmed state. The check itself never changes a valve setting.
- Before turning the room schedule on, check that each E1 is available. If a thermostat is offline, unknown or showing a restored state, the editor blocks activation even when its built-in Schedule already shows Off. Wait for fresh reports from both entities. You can keep editing the draft.
- The room temperature preview uses the same rounding as the integration for both Average and Priority. For example, 20.0 °C and 20.5 °C average to 20.25 °C and the one-decimal reading is 20.2 °C.

You can also open individual sections from the configuration dialog. Wait for ventilation to finish before changing membership. Check the [removal procedure](#combine-or-remove-thermostats) before disconnecting a device.

The integration records temperature and window sensor identities in the Home Assistant registry. A registered sensor keeps its place after a rename, even while the room is disabled. Select replacements again. Check sensors outside the registry by name and review any devices replaced before the integration first recorded their identities. Confirm removal of missing inputs only after checking the list. Removing the last window sensor can resume heating immediately.

## Protection and recovery

![Room controls for recovery and calibration alerts, with individual settings for two thermostats.](images/room-protection.png)

**Restore settings** is on by default. Select an E1 by name. **Apply these rules to all thermostats** copies the choices below. Each E1 keeps its own remembered values. For example, with **Remember** selected, one radiator can stay locked and another unlocked. Save the room to apply changes.

| Setting | Default | Other choices and consequences |
| --- | --- | --- |
| Child lock | Remember | Always on, Always off or Do not control. A fixed rule disables the lock button on the card. |
| Window detection | Automatic | Turns off the E1’s built-in detector when the room has window contacts. Remember, Always on, Always off and Do not control are available. With both detectors active the E1 may also react to a draft. |
| Valve detection | Remember | Always on, Always off or Do not control. A fixed rule disables this switch on the card. The valve alarm is a separate diagnostic. |
| Temperature sensor | Automatic | Uses the room calculation and timed fallback. Always internal stops the external feed. Always external prevents automatic fallback if readings fail. Do not control leaves both sensor selection and temperature delivery to you. |
| Built-in schedule | Automatic | Keeps the native program off while the room schedule runs. Always off also applies outside that period. Remember learns the switch while the room schedule is off. Do not control skips automatic repair of this switch. Check for competing schedules. |
| Calibration | Ask before starting | **Notify only** leaves the status visible and hides the motor control. **Indicator only** also mutes calibration notifications for this E1. |

**Flag calibration problems** is on by default for the room. When the E1 is online, the wrench uses that valve’s `binary_sensor.*_calibrated` report.

- **Off** turns the wrench red immediately. Check the mounting and valve before running calibration.
- **Unknown**, **unavailable** or an unconfirmed reading means the result is unknown. The wrench turns orange while waiting, then red after the recovery delay (30 seconds by default). Check MQTT and the diagnostic entity. A short gap during rediscovery needs no intervention.
- **On** clears the calibration alert. An existing safety pause can continue until the valve settles. A disconnected thermostat remains gray. If the optional sensor was never enabled, the menu shows **No sensor**.

Home Assistant displays a persistent notification for each affected E1 when **Notify on errors** and its individual notification policy allow it. Switching off calibration alerts keeps the status visible and leaves a confirmed uncalibrated E1 isolated with an orange wrench. It does not suppress setup or valve alarms.

**Remember** stores a confirmed on/off value for that E1. A change requested through Home Assistant needs a matching report. Other changes must remain stable through the observation period. An unconfirmed setting or one already lost before first use cannot be restored. **Do not control** leaves that setting outside recovery. Turning **Restore settings** off for the room stops automatic repairs. The ordinary room temperature logic and fault monitoring continue.

**Manual changes after MQTT reconnects.** Suppose Child lock was off. During recovery you turn it on using a Home Assistant label. If HA selects this E1 and the E1 confirms the change within 30 seconds, the lock stays on. This applies to Valve detection and Window detection set to **Remember**, and to the built-in Schedule when the room schedule is off. Direct, label, device and all-switch targets respect HA permissions and exclusions. During recovery the integration tracks commands with a user ID. A service call alone or a report of the previous value cannot teach the integration a new setting.

**Independent confirmations since v0.5.13.** Suppose you turn on Child lock and the Valve detection switch on the same E1 comes back online before the lock responds. The integration keeps waiting for the lock to confirm your choice. The original 30-second deadline still applies.

**Saving while a switch responds (v0.5.13).** If you turn on Child lock or Valve detection during MQTT recovery, the E1 can reply while the editor is saving other room settings. The integration keeps track of that request for the same switch on the same E1. A matching report within the original confirmation period counts even if the room reloads. Saving settings alone cannot confirm a command.

**Changing a switch while saving.** In Remember mode you can also turn Child lock or Valve detection on or off while the room reloads. If you rename the switch before the reply, the integration checks that it is still the same control on the same E1. The original 30-second confirmation period still applies. A replacement device does not inherit the request. This includes an immediate reply between stopping the old room and loading the new settings.

**Returning control of Window detection.** With **Automatic** and external contacts, the integration can restore the built-in detector on an existing or new E1. It must first see a live **on**, send **off** and receive confirmation from the same E1. If you disable or delete the room, remove that E1 or the last window sensor, turn off recovery or select **Do not control**, the integration tries once to restore **on**. You can save a different room setting or rename a control on that same E1 while waiting for the first Off. The original 30 seconds for that reply still apply.

**When to check Repairs.** Each E1 has 15 seconds to confirm the return. You can finish saving the room while it responds. If no confirmation arrives, see **Settings → System → Repairs**. A live **on** report from that E1 during the next 60 seconds clears its warning automatically if the command still applies. No command is repeated. If the device was unavailable at the start, or the warning remains, verify Window detection manually. Renaming Window detection while waiting for the reply keeps the original deadlines. A live On report from the same switch under its new name counts. The rename sends no extra command. Renaming the thermostat, its sensor selector or its external temperature input also keeps the original return deadline.

**Two changes in quick succession.** Suppose you disable a room and delete it three seconds later. If the same Window detection switch confirms On eight seconds after the original request, the confirmation still counts. The same applies if you remove the last external contact or choose **Do not control** before disabling or deleting the room. A second action does not restart the timer or send another On. A different device cannot confirm for the old one.

**If the switch responds first.** An **On** report from Window detection is insufficient while the thermostat is offline. When it reconnects, the integration checks both entities, their association with that E1 and the current room policy. A valid response within 75 seconds of the original request clears the warning. Renaming either entity leaves the deadline unchanged. After the deadline, check the detector manually.

An E1 already reporting **off** at upgrade stays off. The integration does not infer a previous value from missing data or transfer it to a replacement. A manual change through Home Assistant or an explicit new rule takes precedence. Removal does not turn on child lock, valve detection or the built-in Schedule.

A second **Off** counts even when the detector already shows Off. Home Assistant can target the switch directly, by label, by device or through all switches. An excluded switch keeps its previous recovery rule. A device target can skip configuration entities. To address only the detector, choose its specific Window detection switch.

When you disable a room, remove its last contact or choose **Do not control**, the integration watches for a repeated Off until it sends the request to turn the detector back on. Since v0.5.13, this protection also covers the entire room deletion, including the time between unloading the room and removing its entry. If you repeat Off for one E1 during that time, the integration skips turning its detector back on. Each other E1 keeps its own recovery rules. An MQTT request already sent cannot be recalled. Check the final switch state on the E1 if the commands overlapped.

This also applies when saving a different room setting in v0.5.13. For example, if you repeat Off for one built-in detector while the room reloads and later remove the last external contact, that E1's detector stays off. Other E1s retain their own rules.

**Retries and notifications** applies to the whole room. The default wait after reconnection is **30 seconds** (15–120). Each affected setting has an initial attempt and **3 retries** (1–5) at **10-second** intervals (5–60). Home Assistant error notifications start on and success notifications start off. These controls are independent of the sensor fallback delay in minutes. Calibration never runs as a retry.

### After a battery change

1. Check that the E1 is securely mounted and wait for fresh reports. Open the wrench menu for the affected radiator. A valve alarm needs inspection before calibration.
2. If calibration is required, follow the [wrench menu](#wrench-menu) instructions. Leave the motor undisturbed and wait for `setup=off`, `calibrated=on` and a clear valve alarm.
3. Wait for recovery to finish. Check lock, valve detection, window detection, sensor selection and built-in Schedule against this E1’s rules. Verify the heating mode and target separately. For a red wrench, read the reason, check the affected MQTT entities and correct the fault before trying again.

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

Hover over an icon or focus it with **Tab** to read its tooltip. A switch updates when Home Assistant confirms the change. If an entity is missing, its control is unavailable. For Child lock and Valve detection, an estimated state from Home Assistant does not count as a reply from the device. Wait for confirmation before trying again.

| Control or reading | How to use it |
| --- | --- |
| White dial | While heating is on, drag the rim with a mouse or finger to change the target. You can also use the arrow keys |
| Center of the display | The large digits show the target. Tap to see the room temperature, selected sensor, ventilation and synchronization settings |
| Temperature above the icons | The integration's **External temperature** entity shows the reading from the selected sensor or the average of valid readings. A dash means no valid reading |
| Battery | The fill shows the remaining charge. Green means above 50%, yellow means 21–50%, flashing red means 20% or less, and gray means unavailable. Red stays steady with reduced motion enabled. Tap for the exact value |
| Lock | Red means the child lock is on, gray means off. Tap to change it on this E1 |
| Valve | Toggle valve detection (`valve_detection`). Light blue means on and gray means off. Check the tooltip if the switch is unavailable |
| Radio waves | Green when the climate entity reports a state, gray when unavailable. Tap for thermostat details. This indicator cannot measure Zigbee signal strength |
| Window | Red and open if any contact reports open, gray and closed when all are closed. Tap for ventilation details |
| Calendar | Toggle the shared room schedule. Administrators can hold the icon or press **Shift+Enter** to edit it. If there are no intervals, a tap opens the editor for an administrator |
| Preset, right of the calendar | Tap the red hand (**Manual**), amber house and arrow (**Away**) or blue Ⓐ (**Auto**) to choose a preset on the dial. The **Preset** row in the details opens the same menu |
| Wrench at the lower right | Green for ready, orange for recovery, red for attention and gray for unavailable. Tap for the [wrench menu](#wrench-menu) |
| Power at the bottom | Red means heating is enabled, gray means off. Tap to switch between `heat` and `off`. With mode synchronization enabled, the other thermostats follow |

The power symbol tells you whether heating is enabled. The E1 can close its valve when the target is reached. The small temperature above the icons still shows the room reading when the E1 uses its own sensor. Tap the center to check the selected source. A fixed protection rule can disable a switch even when it is online.

The window icon follows the `window_open` attribute of the integration's **Ventilation** sensor. It opens as soon as any contact opens and closes when all contacts close, even during the delay before heating resumes. A question mark means no contacts are configured or their state is unknown. The card does not read or toggle the E1's built-in window detection.

### Wrench menu

![The kitchen E1 is ready. The dining room E1 has a red wrench and needs calibration.](images/card-health.png)

Tap the wrench to see the current reason. On dials under 200 pixels wide, the menu opens below the dial. Tap the wrench again, tap outside or press **Esc** to close. The menu updates as reports arrive.

- **Valve** opens the linked `valve_alarm` entity when available. A red wrench can also mean incomplete calibration, setup mode, failed restoration or a missing input with **Always external** selected. An orange wrench means the E1 is waiting or restoring settings.
- **Protection** opens this room’s rules for administrators.
- **Calibration** shows the result for this E1 and, for administrators, its linked button (for example `button.t2_calibrate`). The button stores the last press time and may read `unknown` before first use. Check the calibration sensor for the result.

To start or repeat calibration, use **Ask before starting**. An administrator must confirm that this E1 is securely mounted on its radiator and choose **Start calibration**. The motor moves. The integration checks the button, the setup and calibration reports, and a clear valve alarm again before sending one request. A missing, stale or conflicting report can prevent the action. The button never operates another thermostat. Wait for fresh reports of `calibrated=on`, `setup=off` and `valve_alarm=off`. A command acknowledgement alone cannot confirm success.

### Choosing Away or Auto

The preset menu highlights the current mode. Use the arrow keys and **Enter**, or tap a choice. Select the current mode, click outside the menu or press **Esc** to dismiss it. If the focused mode disappears, focus moves to the current mode if available, otherwise to the first option. If no options remain, the menu closes and focus returns to its button.

![Preset menu on one E1 and a warning that choosing Away will pause the heating schedule on all linked E1s.](images/away-confirmation.png)

When the room schedule is on, choosing **Away** or **Auto** on the card asks you to confirm the pause. The warning applies to this thermostat or, with mode synchronization enabled, to all linked thermostats in the room.

- Select **Use Away** or **Use Auto** to send the command. **Cancel** or **Esc** keeps the current preset.
- When the schedule is off, the card sends the command immediately. If its state is unknown, the card asks for confirmation.
- Window control, changes from another E1 and automations run without a prompt. The card displays the reported preset.

After a preset or power change, the card waits up to **30 seconds** for the selected E1 to confirm. The icon updates as soon as the reply arrives. The card blocks duplicate commands while waiting. If the command fails, it displays an error and keeps the last confirmed state. If the room schedule entity briefly disappears and returns, wait for the pending action to finish. The same applies to a pending Child lock or Valve detection command when its switch is renamed. Changing the selected thermostat clears the old wait.

The card waits up to **6 seconds** for a target confirmation. A new step becomes available when the service call succeeds or the E1 confirms the change. Until the E1 replies, the next step starts at the last requested temperature. If a request times out, check the reported target before trying again. Selecting another E1 clears the pending change.

**Quick correction.** You raise the target from 23 to 23.5 °C and immediately set it back to 23 °C. A room sensor update cannot confirm that request. Even if a delayed 23.5 °C report arrives first, the next plus step requests 23.5 °C and the next minus step requests 22.5 °C. The card never repeats a command on its own.

**Repeating a target.** Starting at 23 °C, press +, +, −. The last request is 23.5 °C. If the E1 has only reported the first two steps (23.5 and 24 °C), pressing + again requests 24 °C. The same applies to the dial. If replies are ambiguous, the card waits up to six seconds from the last command, then follows the Home Assistant reading.

**If a step fails.** Start at 23 °C and press + twice. If Home Assistant accepts the request for 23.5 °C but rejects 24 °C before the first confirmation arrives, the next + can still request 24 °C. The card does not retry the rejected request by itself.

<a id="fahrenheit"></a>

**One dial step in °F.** On an E1 with the standard 41–86 °F range and a reported step of 0.5 or no step, one click changes the valve target by 0.5 °C (0.9 °F). If HA rounds 21 °C to 70 °F, one click up requests 70.7 °F (21.5 °C). The card respects custom ranges and explicit alternative steps. At whole-degree precision, 22 and 22.5 °C can both appear as 72 °F. The card can use its last matching request for the next step. After a reload, a rounded reading alone cannot identify the original target.

**Changing units.** Switching between °C and °F during a turn cancels that gesture. The card also clears the previous target if the units, range or step change while a reply is pending. Check the new scale before turning again. This avoids applying an old number to a different scale.

If HA changes units before the E1 state catches up, the card shows `--` in heating mode and **Waiting for updated temperature units** in the details. An off valve still shows **OFF**. The dial ignores turns and arrow keys until the setpoint, range and units agree. Wait for a fresh climate report and turn again. The card does not replay the cancelled gesture.

**Target outside the allowed range.** If the E1 reports 31 °C with a maximum of 30 °C, the dial shows `--` while heating is on or keeps `OFF` while off. Open the details to see the explanation alongside the off status, even when heating is off. Neither turning the dial nor pressing the arrow keys sends a target. Wait for a valid reading, then make the adjustment again.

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

**Rounding in °F.** Suppose your manual target is 20 °C (68 °F) and an interval requests 21 °C (69.8 °F). If Home Assistant reports 70 °F, the scheduler recognizes the rounded reply. At the end of the interval the E1 returns to 68 °F. A manual change takes priority when the E1 reports a different value to Home Assistant.

**Choosing precision.** The E1 uses 0.5 °C steps. If your MQTT climate entity lets you choose the precision it reports, use 0.1 °F or 0.5 °F. At whole-degree precision, 22 °C and 22.5 °C can both appear as 72 °F. A turn between those settings can go unnoticed. Changing only the number of decimals on a dashboard cannot recover a fraction that HA never received.

**Whole degrees in °C.** If an E1 reports 21.5 °C as 22 °C, the integration can match that reply to the requested half step. It keeps the original target through a window pause or schedule interval and avoids sending a rounded correction to the other E1. When possible, configure the MQTT climate entity to report half degrees or finer. A turn that produces the same rounded reading may be invisible to Home Assistant.

**Late schedule replies.** Suppose you set 22.5 °C by hand and the schedule requests 16 °C. A matching reply 50 seconds later still belongs to the schedule. The room can restore 22.5 °C when the interval ends. If the retry due at 60 seconds is delayed, the room still recognizes the outstanding command within the same active interval. A different manual target takes priority. A physical turn to the exact pending value may be indistinguishable from a reply.

**When two E1s share a target.** If the schedule requests 16 °C and you then select 24 °C in Home Assistant, a delayed 16 °C reply must not send 16 °C to the other E1. This also applies after a retry and when the interval ends. A physical turn to the exact pending target within 60 seconds of the last request may look like a device reply. To make that choice explicit, select it again in Home Assistant.

**If the schedule replies first.** A report of 16 °C may arrive immediately after you choose 24 °C on an E1 in Home Assistant. The integration checks the target you requested on that E1 before sharing it with the other valve. The old reply cannot replace the saved manual temperature. If 24 °C is never confirmed, check both valves before relying on that setting. You can still deliberately select 16 °C in HA. When both valves are waiting for that value and both confirm the manual change, they keep it after the interval ends.

**Choosing the scheduled temperature yourself.** Suppose the room requests 16 °C and the second E1 has yet to reply. In Home Assistant you select 16 °C yourself and then 23 °C. With target synchronization on, once both E1s confirm 23 °C, the remaining reply for 16 °C should no longer set the other valve back to 16 °C. This also applies if you chose 25 °C first. A turn of the dial to the exact pending value can look like a late report. To choose that value deliberately, use Home Assistant. After a lost connection, check the target on both valves.

**Two quick changes.** If the room was at 25 °C and you select 16 °C followed by 23 °C, the second E1 may acknowledge 16 °C first. While its 23 °C command is pending, the integration avoids sending the previous 25 °C again.

**Changing settings while a reply is pending.** Suppose both E1s have confirmed your 24 °C choice. You save a different sensor fallback delay or rename a linked input. A late reply of 16 °C from the schedule still belongs to the original request. Reloading the room keeps the remaining confirmation time for the same thermostat and schedule. It does not restart the timer. This information is held in memory and expires on a full HA restart. A replacement E1 or a changed schedule does not inherit it.

When restoring a manual target after a schedule interval or ventilation, the integration chooses the nearest 0.5 °C step if only a rounded °F value is available. For example, 70 °F restores 21 °C. With 72 °F the original choice is ambiguous. Check the target on the E1 after it resumes.

**Keep heating on, select Manual and leave the E1's built-in Schedule off.** In Manual, the valve still regulates heat to reach its target. Home Assistant changes that target during the intervals you set.

The room schedule starts off for a new room. Open **Room settings → Heating schedule → Open the weekly schedule editor**. An administrator can also hold the calendar on a thermostat card.

1. Select a weekday and choose **Add interval**.
2. Set **Start**, **End** and **Temperature**. Times use 15-minute steps. Choose 5–30 °C in 0.5 °C steps. Intervals cannot overlap. To cross midnight, end the first interval at 24:00 and start the next day's interval at 00:00.
3. Use **Copy day** to apply those intervals to other days. Review the destination days before choosing **Replace**.
4. Turn on the **Home Assistant** switch, check the graph and select **Save**.

When adding new E1s, switch off their built-in programs before enabling the room schedule. For existing members, the editor warns you if a thermostat's built-in **Schedule** is on. Saving an enabled room schedule turns off the built-in program and waits for confirmation. The E1 keeps its `schedule_settings`. To re-enable its program manually, disable the room schedule and check that the [built-in schedule rule](#protection-and-recovery) allows it. Keep the MQTT **Schedule** entity available so the integration can read its state.

**If activation fails**, the editor shows the result for each E1. Home Assistant waits up to 12 seconds for all valves to confirm. If one fails to respond, the new room schedule is not saved. The integration tries to restore only the programs that were on and confirmed switching off during this save. It checks the device identity and skips switches that were already off or changed by the user. Restoration can take up to another 12 seconds.

**Repeating Off for Schedule.** Suppose one E1 has confirmed that its built-in program is off while the other E1 has yet to reply. If you explicitly send `switch.turn_off` to the first E1 during that wait, a failed save leaves its program off. A group command counts if HA selected that switch. The editor reports a user change. If both E1s confirm Off, repeating Off does not prevent the room schedule from being saved. A command already sent to MQTT may still be in flight. Check the final state on each E1.

For example, if A confirmed and B did not, the editor may show that A was restored and B needs checking. A missing reply can also mean the E1 switched off but its confirmation was delayed. Check **Schedule** on the affected E1 in Zigbee2MQTT before retrying. Leave it off to use the room schedule. If you want to keep using the built-in program, first turn off the room schedule.

### Wednesday example

![Wednesday with heating set to 21 °C from 10:00 to 14:00 and 23 °C from 18:00 to 20:00.](images/heating-schedule.png)

Add **10:00–14:00 at 21 °C** and **18:00–20:00 at 23 °C** on Wednesday. Leave the other days empty. If you set 22.5 °C manually at 16:00, heating follows the evening interval at 18:00 and returns to 22.5 °C at 20:00.

The temperatures next to the thermostat names show their manual settings when the editor loaded. Selecting an E1 changes the graph preview. The room still has one schedule.

### What happens during an interval

- The scheduler sets a target only when the E1 reports `heat` and `manual`. It leaves `off`, `auto`, `away` and the selected temperature sensor unchanged. A built-in schedule that is on or has an unknown state also prevents scheduled changes on that device.
- Home Assistant saves each E1's manual temperature before sending a temporary target. Outside intervals, each valve returns to its own manual setting.
- Turning the dial or changing the target in Home Assistant during an interval saves the new manual value and overrides the schedule until the next interval. Temperature synchronization can share this edit with the room.
- An open window pauses the schedule. When the closing delay ends, the integration checks which interval applies then. It restores that target or the manual temperature as appropriate. If you adjust one E1 during the opening delay and close the window before the room intervenes, that E1 keeps the new manual target. The room does not copy the edit to its peers while the window is open. If ventilation spans the end of the interval, a whole-degree report of 22 °C for a 21.5 °C command does not trigger a second restoration.
- The schedule uses the local time and time zone configured in Home Assistant. Home Assistant stores the intervals. If Home Assistant or MQTT stops, a valve may keep its last target. Once communication resumes, the scheduler checks the current interval.
- You can disable the schedule while an E1 is unavailable. Restoring its manual value requires a connection. Wait for restoration and any ventilation cycle to finish before removing a thermostat.

If an interval ends during a disconnect, allow five seconds for a fresh manual target. For example, with 22.5 °C before the interval and 21 °C during it, a new report of 24 °C takes priority. If the E1 still shows 21 °C, the integration restores 22.5 °C. A manual choice of exactly 21 °C looks identical to the scheduled target.

## Thermostat synchronization

**Waiting for mode.** After MQTT discovery, Home Assistant can temporarily show `none` for the preset. The card displays an hourglass. Heating and the last target can still be visible. The affected thermostat does not mirror changes in either direction until a valid preset returns. The first complete report establishes the current state. The next confirmed edit can synchronize again. If the hourglass persists, check the E1 reports in Zigbee2MQTT before changing a preset. The schedule can pause during this gap.

In **Room settings → Select thermostats**, two independent switches control which changes travel between radiators. Both work in either direction. The primary E1 identifies the room entry. Any E1 in the room can initiate a change.

| Option | What the other available thermostats receive |
| --- | --- |
| **Sync target temperature** | A new target from a dial or Home Assistant. For example, when Zigbee2MQTT reports a change to 22.5 °C, the other E1s receive a command for 22.5 °C. Changes in measured room temperature do not alter this target |
| **Sync heating mode and preset** | Heating on or off (`heat`, `off`) and preset changes (`manual`, `auto`, `away`). Each E1 retains its own Away temperature |

Enabling synchronization leaves existing targets and modes in place. The integration skips unavailable E1s and filters confirmations of scheduled temperatures. Commands from other automations can propagate like dial adjustments.

**After a disconnect.** For the first five seconds after an E1 becomes available, it can receive changes from another valve, but its own reports stay local. This avoids copying cached values or a delayed preset to other radiators. If you want to change the whole room, use a valve that stayed online or wait five seconds before turning the dial on the returning E1.

In v0.5.13, saving a room or renaming an external temperature input during those five seconds preserves the remaining pause. For example, a cached Off, Away or 19 °C report two seconds after reconnection stays on the returning thermostat.

**Calibration, restarts and valve alarms.** Enable the optional diagnostic entities for each E1 in Home Assistant. During setup (`setup=on`), incomplete calibration (`calibrated=off`) or a valve alarm (`valve_alarm=on`), the affected E1 pauses its schedule and stops sending and receiving room changes. Other E1s continue working. The integration discards pending sync commands. The pause ends 30 seconds after the last warning clears, the calibration button is pressed in Home Assistant or `power_outage_count` changes. If an alarm persists, check the valve and thermostat.

**Sudden drop to 5 °C.** The integration waits 30 seconds before sharing a new minimum target with other E1s. If the E1 also reports Off during this time, both changes stay local. Switching off at an established minimum still syncs. A fault reported after 30 seconds may arrive too late to prevent the change from spreading.

**Heat and 5 °C in one report.** Both radiators are off at 23.5 °C. You turn A on. B confirms Heat and reports a sudden drop to 5 °C in the same message. If B reports Off 12 seconds later, A keeps heating. The Heat confirmation does not cancel the 30-second protection or queue a change to 5 °C for A.

**Changing another E1 during those 30 seconds.** Suppose A suddenly drops from 23.5 to 5 °C. Four seconds later, you set B to 24 °C. Sending 24 °C to A does not end the protection. If A still shows 5 °C and sends Off 12 seconds after the drop, B keeps heating. A live report that A has left the minimum or the original timeout ends this protection.

**Reconnecting or briefly opening a window.** Suppose a thermostat reconnects at 23.5 °C and reports 5 °C two seconds later. If Off follows 12 seconds after that, its partner keeps heating. The same protection applies if a contact opens and closes before ventilation starts, even if the drop occurs while the window is open. The 30 seconds start at the drop. Normal ventilation rules still apply if the window stays open.

**Brief disconnect during the 30 seconds (v0.5.13).** If the target drops from 23.5 °C to 5 °C, the E1 or MQTT broker briefly disconnects and the E1 reports Off 12 seconds after the drop, the other radiator keeps its settings. The deadline runs from the original drop. It is not extended by that brief outage. These short pauses apply within the running Home Assistant instance.

**Editing a room during the pause (since v0.5.13).** Saving room settings or renaming an external temperature input preserves the remaining time on the same E1’s 30-second protection period. For example, four seconds after a sudden drop to 5 °C you save a different sensor fallback delay. Eight seconds later the E1 reports Off. The other thermostat continues heating. This applies to room reloads while HA is running. A replacement E1 does not inherit the previous device’s state.

**Two quick changes.** If the first E1 goes from 24 to 25 °C or from Off to Heat and you save the room before the second E1 replies, those replies are still recognised as confirmations. Renaming a temperature input has the same effect as a room reload. The first E1 does not receive its own commands back. This tracking is temporary and does not survive a full Home Assistant restart.

**Choosing an earlier value in Home Assistant.** After A sends 24 °C and then 25 °C, B may confirm 25 °C first. If you now set B to 24 °C directly in HA, a matching report carrying the new command’s context can update A immediately, even during the 30-second confirmation period. The integration checks the thermostat, requested temperature and user context. HA keeps that context for up to five seconds. A service call alone never causes a second write.

**Out-of-order reports without a clear origin.** A late 24 °C report from B could also be a turn of its dial. While the older reply is pending, A stays at 25 °C and B may display 24 °C. The integration does not force either setting onto the other valve. This also applies when the schedule interval ends. If they differ, use HA to adjust the valve showing the unwanted value. Once the original 30 seconds have elapsed you can also turn its dial.

**Repeated values.** You set A to 24 → 25 → 24 → 26 °C before B replies. If B confirms these changes in sequence, its second 24 °C reply must not send A back to 24 °C. This also applies to Off → Heat → Off → Heat. Each request has its own confirmation deadline. Allow both E1s to report the final setting before making a correction.

**Brief interruptions.** A short MQTT outage, a brief loss of contact with the receiving E1 or an open window that closes before ventilation starts can delay replies. Each sent change has its own 30-second confirmation period. The integration drops unsent edits and filters matching replies without extending that period. A manual adjustment to the exact same value can look like a reply. If it does not propagate, check both valves before adjusting again.

**Recovery.** With target synchronization enabled, an E1 still at the minimum in Manual after the fault pause can recover its target from a healthy E1. If several healthy E1s are available, their targets must agree. For example, if both radiators are off and A still shows 22.5 °C while B reset to 5 °C, only B receives 22.5 °C. Both stay off and keep their presets. With heating on, an active room schedule takes priority and preserves the manual target. Installing the update alone leaves existing differences in place.

Synchronization pauses as soon as a window opens and remains paused until restoration finishes. This lets each radiator return to its own settings.

**Switching units with paired valves.** Home Assistant can update one E1 before its partner. The integration checks the receiving valve’s limits in the correct units and sends the target using the current HA scale. A change of scale alone does not count as a manual adjustment. This also applies when restoring a target after Away or a reset to 5 °C while off. Correcting a target while off leaves heating off.

### Returning from Away

An E1 may report a temperature and a preset in separate messages. The integration remembers the target on each valve before it enters Away. It recognizes the temporary temperature using that E1's `away_preset_temperature` or its minimum temperature if the entity is unavailable.

HA can show **8 °C** as **46 °F** on the Away number and **46.4 °F** or **46.5 °F** on the thermostat. These reports describe the same Away setting even if the preset arrives later. The integration checks the unit of the Away number, including a separately selected unit, and the precision of the thermostat. A distinct manual step remains a manual change. Whole-degree displays can hide a difference between two steps.

Suppose both E1s were set to **23.5 °C** and use **5 °C** for Away.

1. **Entering Away.** If the minimum of 5 °C arrives before the Away preset, the integration waits up to 30 seconds before syncing it or treating it as a manual schedule override. For an Away target above the minimum, the usual wait is 5 seconds. A linked E1 can take up to 30 seconds to confirm a pending Away command.
2. **Leaving Away.** Each E1 gets 5 seconds from its own confirmation of Manual or Auto to restore the previous target. If one returns to 23.5 °C and the other stays at 5 °C, only the second receives a correction. If both stay at 5 °C, each receives its own correction.
3. **Other changes.** A new temperature chosen during the transition takes priority. In Manual, an active Home Assistant interval resumes immediately. The integration leaves an active built-in Schedule alone.

**Brief opening.** A contact opening for a second and closing before ventilation starts preserves each E1’s target from before Away. The five seconds start when that valve leaves Away. If the time expires while the window is open, the integration checks the target once the window closes. Once ventilation starts, its own recovery rules apply.

**Late reply to an earlier command.** Suppose you set 24 °C, then 25 °C, enter Away and return. The second E1 confirms 25 °C, then reports the pending 24 °C within 30 seconds of the original request. The integration keeps that report local. A dial change to that exact unconfirmed target during the same period can look like a late reply. Check both targets. If they differ, set the desired temperature on the affected E1 after the period expires.

For manual preset changes, the integration keeps the previous target in memory. If Home Assistant restarts or the connection drops during the transition, it does not guess the previous target. [Automatic ventilation](#ventilation) saves the original settings on disk.

## Room temperature

Open **Configure → Temperature**. The first setup wizard offers the same choices. Both modes use the same list and round the final value to 0.1 °C.

- **Average temperature** is the default. Upgrades keep a saved choice of backup sensors. Sensors at 20 °C and 21 °C produce 20.5 °C.
- **Backup sensors in priority order** uses the first valid reading. Drag the handles to set the order, then save. The numbered list at the top shows the saved order when you reopen the form. A backup takes over immediately if the primary becomes unavailable. Any higher-priority sensor takes over again as soon as its reading is valid.

| Ordered sensors | All online | 1 offline | 1 and 2 offline | 1 recovers |
| --- | --- | --- | --- | --- |
| 1. Desk 20 °C, 2. Sofa 21 °C, 3. Shelf 22 °C | 20 °C | 21 °C | 22 °C | 20 °C |

The delay applies only to falling back to the internal probe. Readings in °F or K are converted to °C. Missing entities, nonnumeric values, `unknown`, `unavailable` and temperatures outside the E1's 0–55 °C input range are excluded.

### Sensor fallback

This table describes **Automatic** sensor selection. Check each E1 under [Protection and recovery](#protection-and-recovery) for overrides.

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
3. Normal changes are sent at most once per minute. The first reading after switching back to external mode bypasses that delay. A stable reading is refreshed about every five minutes. Reconnecting to MQTT triggers a fresh update once the sensor selection is confirmed.

**After changing units.** The **External temperature input** is a separate `number` entity. For a Zigbee2MQTT input in °C, the integration uses the current HA unit system and respects an explicit unit override on that entity. For example, a room at 20 °C should still produce 20 °C on MQTT when HA switches to °F and shows 68 °F. The 0.5 °C step for thermostat targets does not apply to room readings.

**When a sensor switch is pending.** If the room sensors recover before the E1 confirms `internal`, the integration requests `external` again. The old `external` state does not confirm the new request, even after reloading the room or reconnecting MQTT. An optimistic MQTT **Sensor** selector can also show the requested mode before the valve responds. A value marked `assumed_state` cannot confirm delivery. Check for a fresh selector report from that E1 in Zigbee2MQTT. In **Automatic** mode, if confirmation never arrives, the integration requests `internal` after the fallback delay. With **Always external** selected, it keeps waiting for external confirmation.

**If the selector appears stuck.** Neither a long disconnect nor a retry confirms a switch. Renaming **Sensor**, changing its icon or repeating the cached mode also leaves the request pending. HA may suppress an identical report. If you see `selector_unconfirmed`, check whether **Sensor** actually changes mode in HA and compare it with the reports from that valve in Zigbee2MQTT.

**Changing the sensor rule.** Saving the room while a switch is pending does not confirm the requested mode. If you change your choice before the valve responds, the integration checks the new request against reports from that same E1. Another valve cannot confirm it. Check **Sensor** on the affected device before changing the rule again.

On each E1 device page, **External temperature** shows the calculated room reading. Check these attributes to diagnose a single thermostat.

| Attribute | Meaning |
| --- | --- |
| `temperature_mode`, `available_sources` | Selection method and number of valid readings |
| `active_source_index` | Position of the selected sensor in backup order, starting at 1. Empty when averaging or when no readings are valid |
| `sensor_mode`, `fallback_at` | E1 sensor selection and planned fallback time in UTC |
| `feed_status` | Per-device status. `sent` means Home Assistant accepted the write. Zigbee delivery still needs separate confirmation |

When `feed_status` shows `no_reading`, check the room sensors. For `input_unavailable` or `write_error`, check the affected E1's **External temperature input**. For `selector_unavailable`, `selector_error` or `selector_unconfirmed`, check its **Sensor** selector and connectivity. The `selecting_external` state means the integration is waiting for a report from this E1. If all devices show `disconnected`, check the broker.

The integration retries when the input becomes available again. After falling back because of persistent service errors or missing confirmation, it waits five minutes before trying external mode again.

Reconnecting MQTT or reloading the same room does not shorten or restart this five-minute wait. Each E1 has its own retry time. If the switch still needs confirmation when the wait ends, temperature delivery waits for that confirmation.

**Automatic fallback after reconnecting.** If the E1 never confirms `external`, protection retries keep the original fallback deadline. At that deadline the room requests `internal` even if recovery has run out of retries. After a confirmed fallback it waits five minutes before trying `external` again, then waits for confirmation before sending a temperature. This automatic switch does not override an explicit external-only rule.

The input `number` entity can remain `unknown` because Zigbee2MQTT may not report the written value. To verify delivery, listen to `zigbee2mqtt/<name>/set/#` using your MQTT prefix and the E1's friendly name. Look for messages on `zigbee2mqtt/<name>/set/sensor` and `zigbee2mqtt/<name>/set/external_temperature_input`.

## Ventilation

**Changing units during a pause.** The integration keeps the v0.5.13 storage format and converts targets at restore time. If you switch Home Assistant from °C to °F while the window is open, it converts a saved target of 22.5 °C to 72.5 °F when restoring it, even after a room reload. This applies to both **Off** and **Away**.

**Out-of-range setpoints.** Before pausing for an open window or starting a schedule interval, the integration checks the reported target against the thermostat’s own range and unit. For a valve reporting 5–30 °C, values of 41 or 55 °C cannot become a saved target of 5 or 13 °C. If no valid target is available, check the climate entity and wait for a valid report. This check applies to setpoints, not room temperature readings. An older snapshot without a unit cannot be checked retroactively. If upgrading during a pause, verify the restored target.

The E1’s distinct setpoint ranges (5–30 °C or 41–86 °F) identify the scale. If Home Assistant had already rounded the original reading to whole °F, the lost fraction cannot be recovered. Check each E1’s target after upgrading.

**Before heating resumes.** All selected contacts must confirm that they are closed. A restored or assumed Closed reading (`assumed_state`) cannot end a pause. Wait for a live reading. Check the sensor connection if no update arrives.

**Changing the target as heating resumes.** Suppose the E1 was set to 22.5 °C before airing. After the window closes, heating resumes and you choose 18 °C for this E1 in Home Assistant. Once the E1 confirms 18 °C, the integration skips restoring the previous 22.5 °C or the scheduled 21 °C. A confirmed choice also takes priority when you disable or remove a room during recovery. Without a new command the usual restore rules apply.

**If the E1 takes time to reply.** While Home Assistant is running, the integration keeps waiting for the same E1 through a room reload or a brief loss of contact with the closed window’s sensor. For example, the sensor goes offline for a second and then reports Closed again. The confirmed 18 °C still applies after the closing delay runs again. If the window reopens, the usual ventilation rules apply. If the E1 never confirms your choice or you restart Home Assistant, check the target on the valve and set it again if needed.

**If a window sensor stops reporting.** Even before the opening delay expires, an open window followed by an unknown or unavailable reading can delay recovery after Away or a valve fault. Once all contacts confirm closure, the integration checks which changes are still needed. With no window contacts configured there is no such wait.

**While the window opens.** If the opening delay expires during setup, incomplete calibration or a valve alarm, the integration waits before saving that E1’s target. If you turn the valve off manually during the save, before the first ventilation command, closing the window leaves it off.

**Late temperature after a fault.** Suppose the E1 was set to 22.5 °C and reported 5 °C during a valve fault. The 30-second pause can end before the correct target arrives. The integration protects against saving this reset minimum as the temperature to restore. A previously selected 5 °C remains a valid choice. If the E1 keeps reporting an unexpected minimum, check its calibration and target before resuming heat.

**Saving a room while recovery is pending.** Changing a setting or renaming an entity can reload the room. If a window opened and the contact then became unavailable, wait for a live Closed report. After closure the integration rechecks the affected valve before restoring its target. A reload is different from a full Home Assistant restart. Check the valve if you restarted Home Assistant during a fault.

**If one E1 reports a fault.** That valve waits during setup, incomplete calibration, a valve alarm or loss of an enabled diagnostic. Each other E1 is checked separately. Both the close delay and the 30 seconds following fault clearance must elapse. The timers can overlap. If the schedule changed from 21 to 24 °C while the window was open, no 24 °C command is sent during the fault. The integration checks the contacts and the current interval again before resuming. If you have already resumed heating manually after a confirmed pause, check the selected preset and target.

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

**Removing a room before MQTT starts.** If possible, wait for the broker connection and a fresh report from each E1 before deleting the room. When the MQTT client is missing, the integration skips device commands. Open **Settings → System → Repairs** to see what needs attention. When the E1 reconnects, check the selected temperature sensor, heating mode and target in Zigbee2MQTT. If the room had switched off **Window detection**, check that setting separately. Only resume heating after confirming the windows are closed.

When you select **Disable** on the room entry, the integration asks each reachable E1 to switch to `internal` before it stops sending temperature readings. It tries to restore a temporary heating change only when it can verify the original device and settings and all configured window contacts report closed. A normal reload preserves the active ventilation cycle.

**When heating cannot be restored safely.** Before each climate command that would undo ventilation or a schedule on disable or removal, the integration checks the enabled E1 diagnostics. If setup is active, calibration is incomplete, a valve alarm is active or an enabled diagnostic cannot be verified, it skips the heating command. Missing optional diagnostics do not block restoration. The built-in sensor and Window detection are handled separately. Open **Settings → System → Repairs**, resolve the valve issue, then check the windows, power, preset and target on that E1. Do not rely on an automatic restart after deletion.

**Immediately after clearing a fault.** Wait for the 30-second pause to end and confirm that all windows are closed before disabling or removing the room. If you proceed earlier, the integration skips the unsafe heating command and leaves details in Repairs. It will not issue a delayed command when the timer expires after removal.

**If a fault occurs during removal.** The integration checks the E1 while reading the saved settings and switching back to the internal sensor. A power interruption or a valve alarm that clears during this step still triggers a pause. Check **Settings → System → Repairs** before turning heating back on.

**Confirming the internal sensor.** When disabling or deleting a room, the integration can request `internal` even if an MQTT selector is optimistic. If Home Assistant marks the value as assumed (`assumed_state`), the integration cannot verify the sensor switch and skips the heating commands. Check the actual selection in Zigbee2MQTT and the MQTT state reports. If you use custom MQTT discovery, use a selector that reports the real device state.

**If a switch to external is still pending.** Before disabling or deleting the room or removing that E1, wait for the requested selection if you can. An old `internal` reading alone cannot confirm the handoff. The integration requests `internal` and waits up to 12 seconds for that E1 to report `external` followed by `internal`. Replaying `internal` after going offline does not count. Without confirmation it skips heating restoration for that E1. Check **Settings → System → Repairs** and verify the sensor and heating mode on the device.

**If the switch reverses or the connection drops.** The same confirmation is required if automatic fallback requested the built-in sensor before the first switch was confirmed. Losing the thermostat, its selector or MQTT during the exchange invalidates that attempt, even if the device immediately comes back online. When you delete a disabled room, the integration checks which selector confirmed the earlier switch. A missing or incomplete record requires a fresh confirmation. If the check fails, the integration skips heating restoration. Check Repairs and verify the E1 before turning heating back on.

**Disabling or removing a room after closing a window.** Monitoring starts before the room controller stops and continues while Window detection and the temperature sensor are restored. An early disconnect can cause MQTT to repeat a saved `internal` reading. The integration skips automatic heating restoration on the affected E1 if the connection drops during this handoff. Check **Settings → System → Repairs** and verify the actual sensor and mode on the E1 before resuming heat. Each valve is checked separately.

If a window is open or its state is unknown, the integration leaves the heating paused. **Closing the window while the room is disabled will not restart the heating.** Check **Settings → System → Repairs** for any E1 that needs attention. Verify its sensor selection, preset and target in Zigbee2MQTT. The general log omits the saved heating settings.

When you re-enable a room, check the E1 after all windows report closed.

- **Confirmed pause.** If the E1 confirmed the pause before losing contact and still reports the same settings, the normal return delay applies.
- **Manual change.** If the E1 confirmed the pause and you resumed heating while the room was disabled, the integration keeps your new target. If you switched from **Away** to **Off**, heating stays off.
- **Uncertain state.** If the E1 never confirmed the pause, or if its target or preset changed while it was off, the integration blocks automatic heating recovery and raises a warning in **Repairs**. Once all windows are closed, manually select the desired mode and target and wait for the E1 to confirm them.

If you leave the room disabled, check that each E1 uses `internal` or has another source of external readings. Restore heating manually only after checking that the windows are closed.

## Upgrades

**Before upgrading.** Back up Home Assistant and check the switches on each E1. After updating, refresh the dashboard or reopen the app. Open the five sections of each room and check the reported settings. With external contacts, [Automatic](#protection-and-recovery) disables built-in Window detection in existing rooms too. Check which settings were learned before relying on recovery. Restore the backup if you need to roll back both configuration and software.

**Installing v0.5.14.** Use the same installation method as before. If you have a beta installed, explicitly select the stable **v0.5.14** release. Keep your existing rooms.

- **Marketplace**. Open **Settings → Updates** and install the Aqara E1 update.
- **HACS**. On earlier Home Assistant versions, install the update in HACS.
- **Manual**. Extract [`aqara-e1-0.5.14.zip`](https://github.com/4hot/ha-aqara-e1/releases/download/v0.5.14/aqara-e1-0.5.14.zip) into your Home Assistant configuration directory, replacing the integration files.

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

On permanent room deletion the integration checks each device identity and requests the built-in sensor. It restores saved settings only when the temporary change is still identifiable and the window contacts confirm closure. A manual change, an open window or an offline device may prevent restoration. Check **Settings → System → Repairs** for the affected E1 and its saved values. Once the window is closed and the E1 is reachable, check the sensor, preset and target manually. The removed room no longer controls the valve. Check the [diagnostic conditions for restoration](#disabling-a-room) before deleting the room.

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

CI builds the ZIP, extracts it into a separate directory and tests that installation. In GitLab, the **editor** job loads the bundled thermostat card and schedule editor in Chromium against a simulated Home Assistant API. The **package** job verifies and saves the tested ZIP as an artifact. GitHub Actions runs the browser tests and packaging steps in the **verify** job.

Tests cover icon delivery, room setup and membership changes, upgrades, MQTT commands, temperature averaging, sensor fallback, multiple windows, timer cancellation and individual restoration after a restart. Paired E1 tests exercise A → B and B → A with all four combinations of synchronization settings. They cover temperature changes, power, all three presets, delayed or repeated reports, feedback prevention and recovery after ventilation.

Away regression tests replay the timing between split reports, including a missing reply to a restoration command. The device model uses a 5–30 °C range in 0.5 °C increments. One scenario uses a 23.8 °C reading, a 23.5 °C target and a 5 °C Away temperature.
