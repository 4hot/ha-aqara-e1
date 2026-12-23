<img src="custom_components/aqara_e1/brand/logo.png" alt="Aqara E1" width="240">

# Aqara E1 for Home Assistant

[English](#english) · [Русский](#русский) · [Release notes / Что нового в v0.5.13](releases/v0.5.13.md) · [MIT](LICENSE)

[v0.5.13 · Stable / Стабильная версия](https://github.com/4hot/ha-aqara-e1/releases/tag/v0.5.13) · [t1, t2, t3 · Physical tests / Испытания v0.5.12](docs/physical-tests.md) · [Beta](RELEASING.md#beta) · [v0.5.14-beta.2 · Pre-release / Для тестирования](https://github.com/4hot/ha-aqara-e1/releases/tag/v0.5.14-beta.2)

Control all the [Aqara Radiator Thermostat E1 (SRTS-A01)](https://www.zigbee2mqtt.io/devices/SRTS-A01.html) valves in a room through Zigbee2MQTT. Use the temperature where you sit, pause heating when a window opens and set a weekly schedule.

Управляйте всеми термоголовками Aqara E1 в комнате через Zigbee2MQTT. Выберите датчики у рабочего стола или дивана, настройте проветривание и задайте график отопления.

![Two linked E1s in a living room. Both target 21 °C and show a room reading of 20.5 °C.](docs/images/linked-thermostats.png)

## English

[Setup and troubleshooting](docs/guide.en.md) · [Weekly schedule](docs/images/heating-schedule.png) · [Release notes](releases/v0.5.13.md)

| In your room | What the integration does |
| --- | --- |
| One or more temperature sensors | Under **Temperature**, average the valid readings or drag sensors into backup order. The first valid sensor wins and takes over again when it recovers. |
| External input unavailable | Each E1 tracks its own input. After the configured delay (default 5 minutes), an affected E1 switches to its internal sensor if reachable. |
| Several radiators | Lets you turn either dial to control the room. Sync target temperatures and heating modes independently. |
| Up to five window sensors | Selects Away or turns heating off after a delay. Once **all** windows have stayed closed for the return delay, each valve resumes its previous mode and the appropriate temperature. |
| Different hours each day | Schedules only the intervals you choose. Outside them, each E1 returns to its last manual setting. |
| Dashboard | Finds related entities when you select a thermostat. The card controls presets, child lock, valve detection and the room schedule. |

**[Testing v0.5.14-beta.2](https://github.com/4hot/ha-aqara-e1/releases/tag/v0.5.14-beta.2).** External readings follow the current Home Assistant unit settings. A pending switch back to `external` needs confirmation even after a room reload or MQTT reconnect. Manual targets return in 0.5 °C steps. [Check how rounded °F values affect recovery](docs/guide.en.md#weekly-heating-schedule). The installation links below still point to **v0.5.13**.

**New in v0.5.13.** If the window sensor goes offline after opening, the room waits for confirmed closure even after a settings reload. A reset to 5 °C during a valve fault no longer replaces the target saved for ventilation. The card handles rapid corrections and changes of temperature units.

See [upgrade instructions](docs/guide.en.md#upgrades), [the five-step wizard](docs/guide.en.md#set-up-a-room), [individual protection rules](docs/guide.en.md#protection-and-recovery) and [all card icons](docs/guide.en.md#controls-and-indicators). Tap the wrench to check what needs attention [after a battery change](docs/guide.en.md#after-a-battery-change). Calibration requires confirmation.

### Installation

Requires Home Assistant Core **2026.10.4 or newer**. [Physical E1 observations and firmware](docs/hardware.md#english)

Pair the E1s with Zigbee2MQTT and enable MQTT discovery. Each thermostat needs its **Climate**, **Sensor** and **External temperature input** entities. The dashboard card is bundled with the integration.

**Home Assistant 2026.11 and later · [Marketplace](https://www.home-assistant.io/integrations/marketplace/#custom-repositories)**

1. As an administrator, open **Settings → Marketplace** and search for **Aqara E1** by **4hot**.
2. If the project is missing, choose **Add from link**. Connect GitHub if prompted. Enter `https://github.com/4hot/ha-aqara-e1` under **GitHub link** and select **Add**. Choose **Integration** if asked for the type.
3. Open **Aqara E1**, select **Install** and confirm the version. Restart Home Assistant if prompted.

**Home Assistant 2026.10.4+ in the 2026.10 series · HACS**

1. Search for **Aqara E1** by **4hot** in **HACS**.
2. If the project is missing, open **⋮ → Custom repositories**. Enter `https://github.com/4hot/ha-aqara-e1`, choose **Integration** and select **Add**.
3. Open **Aqara E1**, select **Download**, confirm the version and restart Home Assistant.

**Manual installation.** Extract [`aqara-e1-0.5.13.zip`](https://github.com/4hot/ha-aqara-e1/releases/download/v0.5.13/aqara-e1-0.5.13.zip) into `/config/`. Check for `/config/custom_components/aqara_e1/manifest.json` and restart Home Assistant.

**Set up a room.** Disable older automations that send the same commands. Open **Settings → Devices & services → Add integration → Aqara E1**. Select the thermostats, temperature sensors and optional window sensors for one room. Add **Aqara E1 Thermostat** to your dashboard. The card registers automatically. The interface supports English, Russian and Ukrainian.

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

[Настройка и диагностика](docs/guide.ru.md) · [Редактор графика](docs/images/heating-schedule-ru.png) · [Что нового](releases/v0.5.13.md)

![Две термоголовки в гостиной. Задано 21 °C, в комнате 20,5 °C.](docs/images/linked-thermostats-ru.png)

| В комнате | Как работает интеграция |
| --- | --- |
| Один или несколько датчиков температуры | В разделе **Температура** выберите среднее или резервный режим. Перетащите основной датчик наверх, ниже расположите резервные. Первый доступный датчик в списке всегда имеет приоритет. |
| Потеря связи с датчиком | Для каждого E1 интеграция отдельно проверяет передачу. Если проблема сохраняется, через заданное время (по умолчанию 5 минут) она переключает затронутый E1 на встроенный датчик при наличии связи. |
| Несколько радиаторов | Позволяет менять настройки всей комнаты ручкой любой E1. Синхронизацию температуры и режимов можно включать отдельно. |
| До пяти датчиков окон | После задержки включает «Не дома» или отключает обогрев. Когда **все** окна закрыты в течение заданного времени, возвращает каждой E1 прежний режим и температуру с учётом графика. |
| Разные планы на каждый день | Поддерживает заданную температуру только в выбранные часы. В остальное время каждая E1 возвращается к своей ручной настройке. |
| Панель управления | Карточка сама находит связанные сущности. На ней можно менять режим, управлять блокировкой, проверкой клапана и графиком комнаты. |

**[Тестовая версия v0.5.14-beta.2](https://github.com/4hot/ha-aqara-e1/releases/tag/v0.5.14-beta.2).** Передача внешней температуры учитывает текущие единицы Home Assistant. Если переход на `external` ещё не подтверждён, интеграция ждёт ответа и после перезагрузки комнаты или восстановления связи с MQTT. Ручная уставка восстанавливается с шагом 0,5 °C. [Как влияет округление в °F](docs/guide.ru.md#недельный-график). Ссылки для установки ниже ведут на стабильную **v0.5.13**.

**Новое в v0.5.13.** Если датчик открытого окна пропал из сети, комната ждёт подтверждения закрытия даже после перезагрузки настроек. Сброс до 5 °C при ошибке клапана больше не подменяет температуру для возврата после проветривания. Карточка учитывает быстрые поправки уставки и смену единиц температуры.

В руководстве описаны [обновление](docs/guide.ru.md#обновление), [пять шагов мастера](docs/guide.ru.md#настройка-комнаты), [защита каждой E1](docs/guide.ru.md#защита-и-восстановление) и [все значки карточки](docs/guide.ru.md#карточка-термостата). [После замены батареек](docs/guide.ru.md#после-замены-батареек) нажмите на ключ и проверьте, нужна ли калибровка. Запуск требует подтверждения.

### Установка

Требуется Home Assistant Core **2026.10.4 или новее**. [Проверки на физических E1 и прошивка](docs/hardware.md#русский)

Подключите E1 к Zigbee2MQTT и включите обнаружение MQTT в Home Assistant. На каждой E1 нужны сущности **Climate**, **Sensor** и **External temperature input**. Карточка термостата входит в комплект.

**Home Assistant 2026.11 и новее · [Marketplace](https://www.home-assistant.io/integrations/marketplace/#custom-repositories)**

1. Войдите как администратор, откройте **Настройки → Marketplace** и найдите **Aqara E1** от **4hot**.
2. Если проект не найден, выберите **Добавить по ссылке** (Add from link). При необходимости подключите GitHub. В поле **GitHub link** вставьте `https://github.com/4hot/ha-aqara-e1` и нажмите **Добавить**. Если потребуется указать тип, выберите **Интеграция** (Integration).
3. Откройте **Aqara E1**, нажмите **Установить** и подтвердите версию. Если появится запрос, перезапустите Home Assistant.

**Home Assistant 2026.10 начиная с 2026.10.4 · HACS**

1. В **HACS** найдите **Aqara E1** от **4hot**.
2. Если проект не найден, откройте **⋮ → Пользовательские репозитории** (Custom repositories). Вставьте `https://github.com/4hot/ha-aqara-e1`, выберите **Интеграция** и нажмите **Добавить**.
3. Откройте **Aqara E1**, нажмите **Скачать**, подтвердите версию и перезапустите Home Assistant.

**Ручная установка.** Распакуйте [`aqara-e1-0.5.13.zip`](https://github.com/4hot/ha-aqara-e1/releases/download/v0.5.13/aqara-e1-0.5.13.zip) в `/config/`. Проверьте путь `/config/custom_components/aqara_e1/manifest.json` и перезапустите Home Assistant.

**Настройка комнаты.** Отключите старые автоматизации, которые отправляют те же команды. Откройте **Настройки → Устройства и службы → Добавить интеграцию → Aqara E1**. Выберите термостаты, датчики температуры и при необходимости датчики окон одной комнаты. Добавьте на панель карточку **Aqara E1 Thermostat**. Она регистрируется автоматически. Интерфейс поддерживает русский, украинский и английский языки.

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
