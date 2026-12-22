# Aqara E1 · Physical tests / Проверки на устройствах

## English

### 22 December 2026 · v0.5.12 release validation

[Physical results for t1, t2 and t3](physical-tests.md#english) cover the beta.9 code shipped in v0.5.12. Only the manifest version differs inside the installation ZIP. Both directions passed all 42 synchronization steps across four configurations on Core 2026.12.3. We observed no Window detection warning in 17 polls across two simultaneous handoffs. The report includes the timing, limitations and the recovery of t1 after a real window contact closed.

The wrench menu also received a visual check on beta.7. The earlier results below describe their respective builds.

### 22 December 2026 · v0.5.12-beta.8 on three physical E1s

We upgraded through HACS, restarted Home Assistant Core **2026.12.3** and checked the loaded manifest. Three SRTS-A01s reported firmware `0.0.0_1030` via Zigbee2MQTT. Two E1s shared one room.

**Window detection.** With external contacts, Automatic turned the built-in detector off on all three devices. Ending automatic control restored the original On setting. During simultaneous restoration, the paired E1s reported On **1.927 s and 2.689 s after** Home Assistant had already raised separate warnings. Repeating the handoff individually cleared both. A repeated manual Off on the third E1 prevented an automatic return to On. The [beta.9 regression tests](../tests/test_window_detection_pair.py) use simulated MQTT reports at about 6.93 s and 7.69 s, based on the previous five-second timeout. Those are modeled delays, not direct radio latency measurements.

**Other checks.** All 42 paired steps matched expectations across all four combinations of target and mode synchronization. In six synchronized power changes, HA reported the other valve 1.81–3.45 s later. With the schedule active, a 5 °C target followed by Off on either E1 left its peer heating at 22.5 °C. Both affected targets returned to 22.5 °C while still off, about 33.4 s after Off. We switched heating back on separately.

All three E1s recovered their child lock, valve detection and external probe settings. Six requests with an invalid calibration revision were rejected, with and without the mounting flag. No calibration started. We did not simulate a mechanical failure, cut power or open physical windows. We verified the original room settings, schedules and manual targets after testing.

### 22 December 2026 · v0.5.12-beta.6 on three physical E1s

We upgraded beta.5 through HACS, restarted Home Assistant Core **2026.12.3** and verified the loaded version. Three SRTS-A01s on firmware `0.0.0_1030` used Zigbee2MQTT. One E1 was in a separate room and two were linked. The room editor’s server operations ran on this installation. Browser tests ran separately in Chromium.

With the linked room’s schedule disabled, we sent each command to one thermostat and checked both reports in Home Assistant and a sample of Zigbee2MQTT messages. **All 30 steps matched expectations**, including steps that restored targets and presets. The separate E1 did not affect the pair during its own Away, target and power tests.

| Target sync | Mode sync | Steps | Observed behavior |
| --- | --- | ---: | --- |
| On | On | 8/8 | Targets and Away round trips worked both ways. Off from one valve and Heat from the other reached both. |
| Off | On | 8/8 | Power and Away followed in the opposite direction. Manual targets remained distinct after Away. |
| On | Off | 6/6 | Targets followed both ways. Auto and Manual stayed local. |
| Off | Off | 8/8 | Targets and Away stayed local on both valves. |

**Recovery.** We changed switches over MQTT and reloaded the room entries without interrupting power. The E1s recovered individual valve detection and lock values. A confirmed lock change in Home Assistant became the new remembered value. With external contacts configured, the built-in detector returned to off on all three devices in about 35 seconds. The separate E1 also switched between the internal sensor, the first available external sensor and the average of four sensors.

**Minimum target.** With the schedule active, we set one E1 to 5 °C and turned it off within 30 seconds. We repeated this with the other E1. The affected thermostat reported the scheduled 22.5 °C again while still off, 33.39 and 33.36 seconds after each Off report. Its peer stayed in Heat at 22.5 °C. We re-enabled each affected E1 separately. A single 5 °C request can still be intentional. Report intervals do not measure motor travel or guarantee future timing.

**Restoration and limits.** After reloading both rooms, we compared the effective sensor order, bindings, schedules, manual targets, ventilation settings, protection and synchronization with the initial snapshots. The original settings were back, both schedules were active and all three E1s reported ready. We left beta.6 installed. We did not open windows, disconnect all temperature sensors or the broker, remove batteries, obstruct a valve or run calibration.

### 21 December 2026 · v0.5.11 on two physical valves

We installed **Aqara E1 v0.5.11** through Home Assistant Marketplace and restarted **Home Assistant Core 2026.12.3**. Both Zigbee2MQTT devices were Aqara SRTS-A01 valves with hardware revision 1 and firmware `0.0.0_1030`. After the restart the schedule paused while the window state was unknown. We waited for a closed report and both external temperature sensors before starting the test.

With mode and temperature synchronization enabled, we paused the shared Home Assistant schedule. Both valves returned from the scheduled 23 °C to their saved manual setting of 23.5 °C. For each row we sent a command through Home Assistant to **one** valve and checked both reports in recorder history.

| Command sent | Other valve | Result on both | Time between reports |
| --- | --- | --- | ---: |
| t2 → 22.5 °C | t3 | Heat, Manual, 22.5 °C | 0.99 s |
| t3 → 23.5 °C | t2 | Heat, Manual, 23.5 °C | 1.01 s |
| t3 → Off | t2 | Off, 23.5 °C retained | 2.01 s |
| t2 → Heat | t3 | Heat, Manual, 23.5 °C | 3.43 s |

These times measure the gap between the two Home Assistant state reports in one run. They do not measure mechanical valve travel.

**Restoration.** We re-enabled the room schedule and compared the room settings and the saved weekly plan with the pre-test snapshot. Both valves returned to Heat, Manual and 23 °C with a saved manual target of 23.5 °C. The average of two sensors was active on both E1s (`external`). Child locks and both sync options were on, both native schedules were off, ventilation was idle and neither valve reported an alarm. Each room schedule switch reported `member_count: 2` and only its own valve in `members`.

**Test scope.** The [six interrupted ventilation scenarios](../tests/test_window_disable_availability.py) passed on Core 2026.10.4, 2026.11.3 and 2026.12.3 using simulated MQTT reports. They cover Off → 24 °C, Away → 24 °C and Away → Off with and without connectivity when the room is disabled. We left the physical window closed and did not disconnect the live valves or disable the room.

### 21 December 2026 · Pair observations and v0.5.10 replay

Home Assistant Core 2026.12.3 reported **Aqara E1 v0.5.9** installed. Both physical SRTS-A01 valves reported firmware `0.0.0_1030`. We checked the live states and recorder history without sending commands. Both valves reported Heat, Manual and external with two averaging sensors. The HA room schedule and both sync options were on. Both native Schedule switches were off.

The window opened for about eight seconds and then three seconds. Both ventilation sensors went from `waiting_open` back to `idle` each time. The target changed from 23.5 to 23 °C around 20:00 local time. t3 reported first, followed by t2 about 2.3 seconds later. In a separate update the external temperature changed from 24.4 to 24.3 °C. Both climate readings followed within four seconds. The timestamps reflect this observation only.

[The paired-valve replay](../tests/test_recorded_pair.py) models the two short openings and the order of target reports using a simulated interval boundary. The v0.5.10 tests use Home Assistant and simulated MQTT devices for [device replacement](../tests/test_identity.py), [partial schedule confirmation](../tests/test_schedule_recovery.py) and [disabling a room](../tests/test_disable.py). We did not install v0.5.10 on the live system, replace hardware or interrupt heating. The failure cases still need physical validation on a test installation.

### 20 December 2026 · Two external sensors

On 20 December 2026 we checked the Home Assistant device registry and recorded states for two physical valves. The installation ran **Aqara E1 v0.5.8** on **Home Assistant Core 2026.12.3** via Zigbee2MQTT. Both thermostats shared two external sensors. Temperature and mode synchronization were enabled.

| Valve | Model | Hardware | Firmware | Observed mode | Target |
| --- | --- | --- | --- | --- | --- |
| t2 | Aqara SRTS-A01 | 1 | `0.0.0_1030` | Heat, Manual, external | 23.5 °C |
| t3 | Aqara SRTS-A01 | 1 | `0.0.0_1030` | Heat, Manual, external | 23.5 °C |

The two external readings changed from 24.01 and 23.84 °C to 24.10 and 23.84 °C. Both **External temperature** entities changed from 23.9 to 24.0 °C. The recorded climate temperatures reached 24.0 °C about 2.3 seconds later on t2 and 4.3 seconds later on t3. Both input numbers showed `unknown` when inspected. This is a valid state for a write-only Zigbee2MQTT input. The timing is from one observation and does not guarantee delivery.

The check used existing records and sent no commands. [The v0.5.9 regression test](../tests/test_temperature_order.py) replays those readings and adds a simulated third sensor. [Feed failures](../tests/test_feed.py), [room removal](../tests/test_removal.py) and [both directions of synchronization](../tests/test_pair_sync.py) run against simulated E1 devices. Physical failover and room removal on v0.5.9 remain unverified.

## Русский

### 22 декабря 2026 года · проверка перед выпуском v0.5.12

[Испытания на t1, t2 и t3](physical-tests.md#русский) проводили на beta.9. В установочном ZIP стабильной v0.5.12 отличается только версия в манифесте. На Core 2026.12.3 прошли все 42 шага двусторонней синхронизации при четырёх сочетаниях настроек. При двух одновременных возвратах Window detection за 17 опросов предупреждений не обнаружили. В отчёте приведены измерения, ограничения проверки и результат возобновления обогрева t1 после закрытия внешнего контакта.

На beta.7 также визуально проверили меню ключа. Ниже приведены результаты для предыдущих сборок.

### 22 декабря 2026 года · v0.5.12-beta.8 на трёх физических E1

После обновления через HACS перезапустили Home Assistant Core **2026.12.3** и проверили загруженный манифест. Три SRTS-A01 с прошивкой `0.0.0_1030` работали через Zigbee2MQTT. Две E1 входили в одну комнату.

**Window detection.** При внешних контактах автоматическое управление выключило встроенный детектор на трёх E1. После прекращения управления восстановилось исходное состояние «Включено». При одновременном возврате настроек двух E1 подтверждения пришли **через 1,927 и 2,689 с после** появления предупреждений в HA. При повторной проверке по одной E1 оба предупреждения исчезли. Повторная ручная команда OFF на третьей головке отменила автоматический возврат в ON. В [тестах beta.9](../tests/test_window_detection_pair.py) смоделированы ответы MQTT примерно через 6,93 и 7,69 с с учётом прежнего пятисекундного тайм-аута. Радиозадержку напрямую не измеряли.

**Остальные проверки.** Все 42 шага при четырёх сочетаниях синхронизации температуры и режима дали ожидаемый результат. В шести синхронных переключениях отопления интервал между отчётами в HA составил 1,81–3,45 с. При активном графике по очереди установили каждой E1 5 °C и выключили отопление. Соседняя E1 сохраняла обогрев и 22,5 °C. Обе уставки вернулись к 22,5 °C примерно через 33,4 с после OFF. Затем каждую E1 включили отдельно.

Все три E1 восстановили блокировку, контроль клапана и внешний датчик. Сервер отклонил шесть запросов калибровки с недействительным идентификатором подтверждения, с флагом крепления и без него. Калибровка не запускалась. Клапаны не блокировали, питание не отключали, окна не открывали. После теста сверили исходные настройки комнат, графики и ручные уставки.

### 22 декабря 2026 года · v0.5.12-beta.6 на трёх физических E1

После обновления с beta.5 через HACS перезапустили Home Assistant Core **2026.12.3** и проверили загруженную версию. Три SRTS-A01 с прошивкой `0.0.0_1030` работали через Zigbee2MQTT. Одна E1 была в отдельной комнате, две — в общей. В рабочей системе проверяли серверные команды редактора, интерфейс проверяли отдельно в Chromium.

У пары выключили график комнаты. Каждую команду отправляли одной E1, сверяли ответы обеих в Home Assistant и выборку сообщений Zigbee2MQTT. **Все 30 шагов дали ожидаемый результат**, включая возврат температур и предустановок. Проверки температуры, режима «Не дома» и питания в отдельной комнате не повлияли на пару.

| Синхронизация температуры | Синхронизация режима | Шаги | Наблюдение |
| --- | --- | ---: | --- |
| Вкл. | Вкл. | 8/8 | Передача температуры и возврат из «Не дома» сработали в обе стороны. Выключение с одной E1 и включение с другой передались обеим. |
| Выкл. | Вкл. | 8/8 | Питание и режим «Не дома» передавались в обратном направлении. После выхода из «Не дома» ручные температуры остались разными. |
| Вкл. | Выкл. | 6/6 | Температура передавалась в обе стороны. «Авто» и «Вручную» менялись только на выбранной E1. |
| Выкл. | Выкл. | 8/8 | Температура и «Не дома» менялись только на выбранной E1. |

**Восстановление.** Меняли переключатели через MQTT и перезагружали записи комнат без отключения питания. Восстановились индивидуальные значения контроля клапана и блокировки. Подтверждённое изменение блокировки в Home Assistant стало новым запомненным значением. При настроенных внешних контактах встроенный детектор на всех трёх E1 снова выключился примерно за 35 секунд. В отдельной комнате проверили встроенный датчик, первый доступный внешний и среднее по четырём датчикам.

**Минимальная температура.** При активном графике задали 5 °C и до истечения 30 секунд выключили эту E1. Повторили на второй. Через 33,39 и 33,36 секунды после отчёта Off проверяемая E1 снова сообщила 22,5 °C по графику, оставаясь выключенной. Соседняя E1 сохранила обогрев и 22,5 °C. Каждую проверенную E1 включили отдельно. Одиночная команда 5 °C может считаться намеренной. Интервалы между отчётами не показывают время хода клапана и не гарантируют такую же скорость в дальнейшем.

**Возврат и ограничения.** После перезагрузки обеих записей сверили порядок и привязки датчиков, графики, ручные температуры, проветривание, защиту и синхронизацию с исходными снимками. Действующие настройки совпали, графики работали, все три E1 сообщили о готовности. Оставили beta.6. Окна не открывали, полную потерю датчиков и отключение брокера не вызывали, батарейки не вынимали, клапан не блокировали, калибровку не запускали.

### 21 декабря 2026 года · v0.5.11 на двух физических термоголовках

Установили **Aqara E1 v0.5.11** через Marketplace и перезапустили **Home Assistant Core 2026.12.3**. Обе головки Aqara SRTS-A01 работали через Zigbee2MQTT. Аппаратная версия обеих головок — 1, прошивка — `0.0.0_1030`. После перезапуска график находился на паузе, пока состояние окна оставалось неизвестным. Перед тестом дождались подтверждения закрытого окна и показаний обоих внешних датчиков температуры.

Синхронизация температуры и режима была включена. Приостановили общий график Home Assistant. Обе головки вернулись с 23 °C по графику на сохранённые вручную 23,5 °C. В каждой строке команду отправляли через Home Assistant **одной** головке, затем проверяли ответы обеих по истории состояний.

| Команда | Вторая головка | Результат на обеих | Интервал между ответами |
| --- | --- | --- | ---: |
| t2 → 22,5 °C | t3 | Обогрев, вручную, 22,5 °C | 0,99 с |
| t3 → 23,5 °C | t2 | Обогрев, вручную, 23,5 °C | 1,01 с |
| t3 → Выключено | t2 | Выключено, сохранены 23,5 °C | 2,01 с |
| t2 → Обогрев | t3 | Обогрев, вручную, 23,5 °C | 3,43 с |

Время показывает разницу между двумя записями состояния в Home Assistant за один прогон. Время физического перемещения клапана не измеряли.

**Восстановление.** Включили график комнаты и сверили настройки и недельное расписание с исходными. Обе головки вернулись в режим обогрева с предустановкой «Вручную» и уставкой 23 °C. Ручная уставка сохранилась на уровне 23,5 °C. Обе головки использовали среднее двух датчиков в режиме `external`. Защита от детей и обе функции синхронизации включены, встроенные Schedule выключены, проветривание не активно, ошибок клапанов нет. Каждый переключатель графика показал `member_count: 2` и только свою головку в `members`.

**Границы проверки.** [Шесть сценариев прерванного проветривания](../tests/test_window_disable_availability.py) прошли на Core 2026.10.4, 2026.11.3 и 2026.12.3 с имитацией MQTT. Проверили переходы «Выключено → 24 °C», «Не дома → 24 °C» и «Не дома → Выключено» при наличии и потере связи в момент отключения комнаты. Во время физического теста окно оставалось закрытым, связь с термоголовками не прерывали, запись комнаты не отключали.

### 21 декабря 2026 года · Наблюдения за парой и воспроизведение в v0.5.10

На Home Assistant Core 2026.12.3 установлена **Aqara E1 v0.5.9**. Обе физические головки SRTS-A01 сообщили версию прошивки `0.0.0_1030`. Проверили текущее состояние и историю без отправки команд. Обе головки работали в режиме «Обогрев», с предустановкой «Вручную» и источником `external`. Температура усреднялась по двум датчикам. График комнаты и обе функции синхронизации были включены. Встроенный Schedule был выключен на обоих E1.

Окно дважды открывалось примерно на восемь и три секунды. Оба датчика проветривания каждый раз переходили из `waiting_open` в `idle`. Около 20:00 по местному времени уставка изменилась с 23,5 до 23 °C. Первой ответила t3, примерно через 2,3 секунды — t2. При отдельном изменении внешней температуры с 24,4 до 24,3 °C обе головки обновили показания в течение четырёх секунд. Время указано для конкретного наблюдения.

[Тест пары](../tests/test_recorded_pair.py) воспроизводит два коротких открытия окна и порядок подтверждений уставки при смоделированном начале интервала. В v0.5.10 проверки [замены устройства](../tests/test_identity.py), [частичного ответа при настройке графика](../tests/test_schedule_recovery.py) и [отключения комнаты](../tests/test_disable.py) используют Home Assistant и имитацию MQTT. На рабочую систему v0.5.10 не устанавливали, устройства не заменяли, отопление не прерывали. Проверка этих отказов на физических головках остаётся задачей для тестовой установки.

### 20 декабря 2026 года · Два внешних датчика

20 декабря 2026 года мы проверили реестр устройств и историю двух физических термоголовок в Home Assistant. На момент проверки использовались **Aqara E1 v0.5.8**, **Home Assistant Core 2026.12.3** и Zigbee2MQTT. У двух термостатов было два общих внешних датчика. Синхронизация температуры и режима была включена.

| Термостат | Модель | Аппаратная версия | Прошивка | Режим | Задано |
| --- | --- | --- | --- | --- | --- |
| t2 | Aqara SRTS-A01 | 1 | `0.0.0_1030` | Обогрев, вручную, внешний датчик | 23,5 °C |
| t3 | Aqara SRTS-A01 | 1 | `0.0.0_1030` | Обогрев, вручную, внешний датчик | 23,5 °C |

Первый датчик изменил показание с 24,01 до 24,10 °C, второй показывал 23,84 °C. На обоих E1 сенсор **Внешняя температура** изменился с 23,9 на 24,0 °C. В истории термостатов значение 24,0 °C появилось примерно через 2,3 секунды на t2 и 4,3 секунды на t3. Оба числовых входа при проверке показывали `unknown`. Это допустимо для входа Zigbee2MQTT, работающего только на запись. Время одного обновления не гарантирует доставку следующих команд.

Проверка проводилась по имеющимся данным без отправки команд. [Тест v0.5.9](../tests/test_temperature_order.py) воспроизводит эти показания и добавляет третий имитируемый датчик. [Ошибки передачи](../tests/test_feed.py), [удаление комнаты](../tests/test_removal.py) и [синхронизация в обе стороны](../tests/test_pair_sync.py) проверяются на имитированных E1. Переключение резервных датчиков и удаление комнаты на физических термоголовках с v0.5.9 пока не проверялись.
