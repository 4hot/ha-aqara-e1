# Aqara E1 · t2 + t3

## English

On 20 December 2026 we checked the Home Assistant device registry and recorded states for two physical valves. The installation ran **Aqara E1 v0.5.8** on **Home Assistant Core 2026.12.3** via Zigbee2MQTT. Both thermostats shared two external sensors. Temperature and mode synchronization were enabled.

| Valve | Model | Hardware | Firmware | Observed mode | Target |
| --- | --- | --- | --- | --- | --- |
| t2 | Aqara SRTS-A01 | 1 | `0.0.0_1030` | Heat, Manual, external | 23.5 °C |
| t3 | Aqara SRTS-A01 | 1 | `0.0.0_1030` | Heat, Manual, external | 23.5 °C |

The two external readings changed from 24.01 and 23.84 °C to 24.10 and 23.84 °C. Both **External temperature** entities changed from 23.9 to 24.0 °C. The recorded climate temperatures reached 24.0 °C about 2.3 seconds later on t2 and 4.3 seconds later on t3. Both input numbers showed `unknown` when inspected. This is a valid state for a write-only Zigbee2MQTT input. The timing is from one observation and does not guarantee delivery.

The check used existing records and sent no commands. [The v0.5.9 regression test](../tests/test_temperature_order.py) replays those readings and adds a simulated third sensor. [Feed failures](../tests/test_feed.py), [room removal](../tests/test_removal.py) and [both directions of synchronization](../tests/test_pair_sync.py) run against simulated E1 devices. Physical failover and room removal on v0.5.9 remain unverified.

## Русский

20 декабря 2026 года мы проверили реестр устройств и историю двух физических термоголовок в Home Assistant. На момент проверки использовались **Aqara E1 v0.5.8**, **Home Assistant Core 2026.12.3** и Zigbee2MQTT. У двух термостатов было два общих внешних датчика. Синхронизация температуры и режима была включена.

| Термостат | Модель | Аппаратная версия | Прошивка | Режим | Задано |
| --- | --- | --- | --- | --- | --- |
| t2 | Aqara SRTS-A01 | 1 | `0.0.0_1030` | Обогрев, вручную, внешний датчик | 23,5 °C |
| t3 | Aqara SRTS-A01 | 1 | `0.0.0_1030` | Обогрев, вручную, внешний датчик | 23,5 °C |

Первый датчик изменил показание с 24,01 до 24,10 °C, второй показывал 23,84 °C. На обоих E1 сенсор **Внешняя температура** изменился с 23,9 на 24,0 °C. В истории термостатов значение 24,0 °C появилось примерно через 2,3 секунды на t2 и 4,3 секунды на t3. Оба числовых входа при проверке показывали `unknown`. Это допустимо для входа Zigbee2MQTT, работающего только на запись. Время одного обновления не гарантирует доставку следующих команд.

Проверка проводилась по имеющимся данным без отправки команд. [Тест v0.5.9](../tests/test_temperature_order.py) воспроизводит эти показания и добавляет третий имитируемый датчик. [Ошибки передачи](../tests/test_feed.py), [удаление комнаты](../tests/test_removal.py) и [синхронизация в обе стороны](../tests/test_pair_sync.py) проверяются на имитированных E1. Переключение резервных датчиков и удаление комнаты на физических термоголовках с v0.5.9 пока не проверялись.
