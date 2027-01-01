<img src="custom_components/aqara_e1/brand/logo.png" alt="Aqara E1" width="240">

# Aqara E1 for Home Assistant

<!-- ha-marketplace:exclude-start -->

[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=4hot&repository=ha-aqara-e1&category=integration) · [Installation](#installation) · [Установка](#установка)

<!-- ha-marketplace:exclude-end -->

[English](#english) · [Русский](#русский) · [Release notes / Что нового в v0.5.14](releases/v0.5.14.md) · [MIT](LICENSE)

[v0.5.14 · Stable / Стабильная версия](https://github.com/4hot/ha-aqara-e1/releases/tag/v0.5.14) · [t1, t2, t3 · Physical tests / Испытания v0.5.12](docs/physical-tests.md) · [Beta](RELEASING.md#beta)

Control all the [Aqara Radiator Thermostat E1 (SRTS-A01)](https://www.zigbee2mqtt.io/devices/SRTS-A01.html) valves in a room through Zigbee2MQTT. Use the temperature where you sit, pause heating when a window opens and set a weekly schedule.

Управляйте всеми термоголовками Aqara E1 в комнате через Zigbee2MQTT. Выберите датчики у рабочего стола или дивана, настройте проветривание и задайте график отопления.

![Two linked E1s in a living room. Both target 21 °C and show a room reading of 20.5 °C.](docs/images/linked-thermostats.png)

## English

[Setup and troubleshooting](docs/guide.en.md) · [Weekly schedule](docs/images/heating-schedule.png) · [Release notes](releases/v0.5.14.md)

| In your room | What the integration does |
| --- | --- |
| One or more temperature sensors | Under **Temperature**, average the valid readings or drag sensors into backup order. The first valid sensor wins and takes over again when it recovers. |
| External input unavailable | Each E1 tracks its own input. After the configured delay (default 5 minutes), an affected E1 switches to its internal sensor if reachable. |
| Several radiators | Lets you turn either dial to control the room. Sync target temperatures and heating modes independently. |
| Up to five window sensors | Selects Away or turns heating off after a delay. Once **all** windows have stayed closed for the return delay, each valve resumes its previous mode and the appropriate temperature. |
| Different hours each day | Schedules only the intervals you choose. Outside them, each E1 returns to its last manual setting. |
| Dashboard | Finds related entities when you select a thermostat. The card controls presets, child lock, valve detection and the room schedule. |

**New in v0.5.14.** When heat resumes after airing, the E1 keeps a confirmed manual target even if the room reloads while you wait for a reply. Linked valves ignore stale schedule replies. The card respects the E1’s temperature step in °C and °F. [Example](docs/guide.en.md#ventilation)

See [upgrade instructions](docs/guide.en.md#upgrades), [the five-step wizard](docs/guide.en.md#set-up-a-room), [individual protection rules](docs/guide.en.md#protection-and-recovery) and [all card icons](docs/guide.en.md#controls-and-indicators). Tap the wrench to check what needs attention [after a battery change](docs/guide.en.md#after-a-battery-change). Calibration requires confirmation.

### Installation

Requires Home Assistant Core **2026.10.4 or newer**. [Physical E1 observations and firmware](docs/hardware.md#english)

Pair the E1s with Zigbee2MQTT and enable MQTT discovery. Each thermostat needs its **Climate**, **Sensor** and **External temperature input** entities. The dashboard card is bundled with the integration.

<!-- ha-marketplace:exclude-start -->

**Aqara E1 is in the default HACS catalog.** Search for it by name. You don't need to add a custom repository.

**Home Assistant 2026.11 and later · [Marketplace](https://www.home-assistant.io/integrations/marketplace/#finding-something-to-install)**

1. As an administrator, open **Settings → Marketplace** and search for `Aqara E1`.
2. Select **Aqara E1** by **4hot** and choose **Install**.
3. Review the version and select **Install** again. Restart Home Assistant if prompted.

**Home Assistant 2026.10.x (from 2026.10.4) · HACS**

1. Open **HACS** and search for `Aqara E1`.
2. Select **Aqara E1** by **4hot**, choose **Download** and confirm the version.
3. Restart Home Assistant.

<details>
<summary>Manual installation from ZIP</summary>

Extract [`aqara-e1-0.5.14.zip`](https://github.com/4hot/ha-aqara-e1/releases/download/v0.5.14/aqara-e1-0.5.14.zip) into `/config/`. Check for `/config/custom_components/aqara_e1/manifest.json` and restart Home Assistant.

</details>

<!-- ha-marketplace:exclude-end -->

**Set up a room.** Disable older automations that send the same commands. If the setup wizard doesn’t open automatically, go to **Settings → Devices & services → Add integration → Aqara E1**. Select the thermostats, temperature sensors and optional window sensors for one room. Add **Aqara E1 Thermostat** to your dashboard. The card registers automatically. The interface supports English, Russian and Ukrainian.

**Weekly schedule.** Leave the E1's built-in **Schedule** switch available and **off**. Select **Heat** and **Manual**. In the example below, Wednesday has two intervals, 10:00–14:00 at 21 °C and 18:00–20:00 at 23 °C. Turning a dial overrides the current interval.

If activation fails, check the [result for each E1](docs/guide.en.md#weekly-heating-schedule) before retrying. When [replacing a thermostat](docs/guide.en.md#replacing-a-thermostat) or [disabling a room](docs/guide.en.md#disabling-a-room), check **Settings → System → Repairs** for any steps that need your attention. If the integration cannot confirm a ventilation pause after you re-enable a room, it will not restart heating automatically. Close all windows and check the mode and target on the E1.

<details>
<summary>View the schedule editor, Away confirmation and open-window state</summary>

![Wednesday with two heating intervals and separate manual setpoints.](docs/images/heating-schedule.png)

The card asks before pausing an enabled schedule when you choose Away or Auto.

![Preset picker and Away confirmation for linked E1s.](docs/images/away-confirmation.png)

Opening a window needs no confirmation. The red window and purple calendar show that ventilation has paused the schedule.

![Two valves in Away during ventilation, with targets of 16 °C and 14 °C.](docs/images/ventilation.png)

</details>

## Русский

[Настройка и диагностика](docs/guide.ru.md) · [Редактор графика](docs/images/heating-schedule-ru.png) · [Что нового](releases/v0.5.14.md)

![Две термоголовки в гостиной. Задано 21 °C, в комнате 20,5 °C.](docs/images/linked-thermostats-ru.png)

| В комнате | Как работает интеграция |
| --- | --- |
| Один или несколько датчиков температуры | В разделе **Температура** выберите среднее или резервный режим. Перетащите основной датчик наверх, ниже расположите резервные. Первый доступный датчик в списке всегда имеет приоритет. |
| Потеря связи с датчиком | Для каждого E1 интеграция отдельно проверяет передачу. Если проблема сохраняется, через заданное время (по умолчанию 5 минут) она переключает затронутый E1 на встроенный датчик при наличии связи. |
| Несколько радиаторов | Позволяет менять настройки всей комнаты ручкой любой E1. Синхронизацию температуры и режимов можно включать отдельно. |
| До пяти датчиков окон | После задержки включает «Не дома» или отключает обогрев. Когда **все** окна закрыты в течение заданного времени, возвращает каждой E1 прежний режим и температуру с учётом графика. |
| Разные планы на каждый день | Поддерживает заданную температуру только в выбранные часы. В остальное время каждая E1 возвращается к своей ручной настройке. |
| Панель управления | Карточка сама находит связанные сущности. На ней можно менять режим, управлять блокировкой, проверкой клапана и графиком комнаты. |

**Новое в v0.5.14.** После проветривания E1 сохраняет подтверждённую ручную температуру, даже если в ожидании ответа перезагрузилась запись комнаты. Связанные головки игнорируют устаревшие ответы графика. Карточка учитывает шаг E1 и в °C, и в °F. [Пример](docs/guide.ru.md#как-работает-проветривание)

В руководстве описаны [обновление](docs/guide.ru.md#обновление), [пять шагов мастера](docs/guide.ru.md#настройка-комнаты), [защита каждой E1](docs/guide.ru.md#защита-и-восстановление) и [все значки карточки](docs/guide.ru.md#карточка-термостата). [После замены батареек](docs/guide.ru.md#после-замены-батареек) нажмите на ключ и проверьте, нужна ли калибровка. Запуск требует подтверждения.

### Установка

Требуется Home Assistant Core **2026.10.4 или новее**. [Проверки на физических E1 и прошивка](docs/hardware.md#русский)

Подключите E1 к Zigbee2MQTT и включите обнаружение MQTT в Home Assistant. На каждой E1 нужны сущности **Climate**, **Sensor** и **External temperature input**. Карточка термостата входит в комплект.

<!-- ha-marketplace:exclude-start -->

**Aqara E1 входит в стандартный каталог HACS.** Найдите интеграцию по названию. Добавлять пользовательский репозиторий не нужно.

**Home Assistant 2026.11 и новее · [Marketplace](https://www.home-assistant.io/integrations/marketplace/#finding-something-to-install)**

1. Войдите как администратор, откройте **Настройки → Marketplace** и введите в поиске `Aqara E1`.
2. Выберите **Aqara E1** от **4hot** и нажмите **Установить**.
3. Проверьте версию и снова нажмите **Установить**. Если появится запрос, перезапустите Home Assistant.

**Home Assistant 2026.10.x (начиная с 2026.10.4) · HACS**

1. Откройте **HACS** и введите в поиске `Aqara E1`.
2. Выберите **Aqara E1** от **4hot**, нажмите **Скачать** и подтвердите версию.
3. Перезапустите Home Assistant.

<details>
<summary>Ручная установка из ZIP</summary>

Распакуйте [`aqara-e1-0.5.14.zip`](https://github.com/4hot/ha-aqara-e1/releases/download/v0.5.14/aqara-e1-0.5.14.zip) в `/config/`. Проверьте путь `/config/custom_components/aqara_e1/manifest.json` и перезапустите Home Assistant.

</details>

<!-- ha-marketplace:exclude-end -->

**Настройка комнаты.** Отключите старые автоматизации, которые отправляют те же команды. Если мастер настройки не открылся автоматически, выберите **Настройки → Устройства и службы → Добавить интеграцию → Aqara E1**. Выберите термостаты, датчики температуры и при необходимости датчики окон одной комнаты. Добавьте на панель карточку **Aqara E1 Thermostat**. Она регистрируется автоматически. Интерфейс поддерживает русский, украинский и английский языки.

**Недельный график.** Оставьте сущность встроенного переключателя **Schedule** доступной, а сам переключатель — **выключенным**. Включите обогрев и выберите «Вручную». В примере на среду с 10:00 до 14:00 задано 21 °C, с 18:00 до 20:00 — 23 °C. Поворот ручки меняет температуру до следующего интервала.

Если включить график не удалось, перед повторной попыткой проверьте [результат для каждого E1](docs/guide.ru.md#недельный-график). При [замене термостата](docs/guide.ru.md#замена-термостата) или [отключении комнаты](docs/guide.ru.md#отключение-комнаты) проверьте предупреждения в разделе **Настройки → Система → Исправления**. Если после повторного включения комнаты интеграция не сможет подтвердить паузу на время проветривания, она не включит отопление автоматически. Закройте все окна и проверьте режим и заданную температуру на E1.

<details>
<summary>Посмотреть график, выбор режима и проветривание</summary>

![Два интервала на среду и отдельная ручная температура каждой E1.](docs/images/heating-schedule-ru.png)

Если график включён, при выборе «Не дома» или «Авто» карточка предупредит о паузе.

![Выбор предустановки и подтверждение режима «Не дома».](docs/images/away-confirmation-ru.png)

При проветривании подтверждение не требуется. Красное окно показывает открытый контакт, фиолетовый календарь — паузу графика.

![Открыто окно. В режиме «Не дома» на батареях установлены 16 и 14 °C.](docs/images/ventilation-ru.png)

</details>

---

Screenshots use sample data. На снимках тестовые данные. · [Build and release / Сборка и выпуск](RELEASING.md)
