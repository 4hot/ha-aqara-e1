# Aqara E1 · t2 + t3

## English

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
