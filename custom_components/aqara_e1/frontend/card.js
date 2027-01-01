// Thermostat artwork and bezel controls adapted from ha-home-card v0.2.2.
// This card binds only to the per-room metadata published by aqara_e1.
const AQARA_CARD = 'aqara-e1-thermostat-card';
const ICON_ROWS = [
  ['battery', 'child_lock', 'valve_detection', 'connected'],
  ['window_open', 'schedule', 'preset', 'fault'],
];
const PRESETS = ['manual', 'away', 'auto'];
const SWITCH_FIELDS = new Set(['child_lock', 'valve_detection', 'schedule']);
const DISPLAY_FIELDS = [
  'setpoint',
  'mean',
  'sensor',
  'ventilation',
  ...ICON_ROWS.flat(),
  'sync_temperature',
  'sync_mode',
];
const RADIANS_PER_STEP = Math.PI / 12;
const CONFIRMATION_TIMEOUT = 6000;
const MAX_PENDING_TARGETS = 64;
// Wait for an E1 mode report for as long as room sync recognises its acknowledgement.
const MODE_CONFIRMATION_TIMEOUT = 30_000;
const HOLD_DELAY = 650;

const HEALTH_TEXT = {
  en: {
    title: 'Thermostat health', ok: 'Ready', recovering: 'Restoring settings', offline: 'Unavailable',
    uncalibrated: 'Calibration required', setup: 'Check the mounting and calibration',
    calibration_unknown: 'Calibration status unknown',
    calibrated: 'Calibration complete',
    calibration: { on: 'Complete', off: 'Required', unknown: 'No data', unavailable: 'Unavailable', missing: 'No sensor' },
    blocked: 'Calibration cannot start. Check the connection, valve and protection settings.',
    noButton: 'The calibration button is unavailable.',
    admin: 'Only administrators can start calibration.', close: 'Close',
    valve_alarm: 'Valve alarm. Check the radiator valve.', failed: 'Check the settings and sensor connection',
    mounted: 'I confirm this E1 is securely mounted on its radiator. The motor will move.',
    start: 'Start calibration', settings: 'Protection and recovery', details: 'Valve alarm details',
    shortcuts: { details: 'Valve', settings: 'Protection', calibrate: 'Calibration' },
    managed: 'Controlled by protection settings', sent: 'Request sent. Wait for the thermostat to report the result.',
    error: 'Could not start calibration. Check the valve and its connection before trying again.',
  },
  ru: {
    title: 'Состояние термоголовки', ok: 'Всё в порядке', recovering: 'Восстановление настроек', offline: 'Нет связи',
    uncalibrated: 'Требуется калибровка', setup: 'Проверьте установку и калибровку',
    calibration_unknown: 'Статус калибровки неизвестен',
    calibrated: 'Калибровка выполнена',
    calibration: { on: 'Выполнена', off: 'Требуется', unknown: 'Нет данных', unavailable: 'Недоступно', missing: 'Нет датчика' },
    blocked: 'Запуск недоступен. Проверьте связь, клапан и настройки защиты.',
    noButton: 'Кнопка калибровки недоступна.',
    admin: 'Запустить калибровку может только администратор.', close: 'Закрыть',
    valve_alarm: 'Ошибка клапана. Проверьте клапан радиатора.', failed: 'Проверьте настройки и связь с датчиками',
    mounted: 'Подтверждаю, что эта E1 надёжно закреплена на радиаторе. Привод начнёт движение.',
    start: 'Запустить калибровку', settings: 'Защита и восстановление', details: 'Состояние клапана',
    shortcuts: { details: 'Клапан', settings: 'Защита', calibrate: 'Калибровка' },
    managed: 'Управляется настройками защиты', sent: 'Команда отправлена. Дождитесь ответа термоголовки.',
    error: 'Не удалось запустить калибровку. Проверьте клапан и связь с термоголовкой.',
  },
  uk: {
    title: 'Стан термоголовки', ok: 'Усе гаразд', recovering: 'Відновлення налаштувань', offline: 'Немає зв’язку',
    uncalibrated: 'Потрібне калібрування', setup: 'Перевірте встановлення та калібрування',
    calibration_unknown: 'Стан калібрування невідомий',
    calibrated: 'Калібрування виконано',
    calibration: { on: 'Виконано', off: 'Потрібне', unknown: 'Немає даних', unavailable: 'Недоступно', missing: 'Без датчика' },
    blocked: 'Запуск недоступний. Перевірте зв’язок, клапан і налаштування захисту.',
    noButton: 'Кнопка калібрування недоступна.',
    admin: 'Запустити калібрування може лише адміністратор.', close: 'Закрити',
    valve_alarm: 'Помилка клапана. Перевірте клапан радіатора.', failed: 'Перевірте налаштування та зв’язок із датчиками',
    mounted: 'Підтверджую, що ця E1 надійно закріплена на радіаторі. Привід почне рух.',
    start: 'Запустити калібрування', settings: 'Захист і відновлення', details: 'Стан клапана',
    shortcuts: { details: 'Клапан', settings: 'Захист', calibrate: 'Калібрування' },
    managed: 'Керування в налаштуваннях захисту', sent: 'Команду надіслано. Дочекайтеся відповіді термоголовки.',
    error: 'Не вдалося запустити калібрування. Перевірте клапан і зв’язок із термоголовкою.',
  },
};

const AQARA_TEXT = {
  en: {
    climate: 'Thermostat',
    details: 'Thermostat information',
    setpoint: 'Target temperature',
    battery: 'Battery',
    charge: { good: 'Good', warning: 'Normal', low: 'Low' },
    fault: 'Valve',
    child_lock: 'Child lock',
    connected: 'Connection',
    window_open: 'Window',
    valve_detection: 'Valve detection',
    schedule: 'Home Assistant room schedule',
    preset: 'Preset',
    choose_preset: 'Select a preset.',
    waitingPreset: 'Waiting for mode',
    preset_failed: 'The thermostat did not confirm the new preset.',
    presets: { manual: 'Manual', away: 'Away', auto: 'Auto' },
    hide_auto: 'Hide Auto mode',
    preset_warning: '{preset} will pause the heating schedule on this thermostat.',
    preset_warning_sync: '{preset} will pause the heating schedule on all linked E1s in this room.',
    preset_warning_unknown: 'The heating schedule does not run in {preset} mode.',
    cancel: 'Cancel',
    confirm_preset: 'Use {preset}',
    status: {
      fault: ['No alarm', 'Alarm'],
      window_open: ['Closed', 'Open'],
      connected: ['Offline', 'Connected'],
    },
    name: 'Device name',
    illustration_size: 'Illustration size',
    transparent: 'Transparent background',
    hide_tile_background: 'Transparent detail tiles',
    on: 'On',
    off: 'Off',
    unknown: 'Unavailable',
    waitingUnits: 'Waiting for updated temperature units',
    invalidTarget: 'Target outside the allowed range. Wait for a new reading.',
    unconfirmed: 'No confirmation from the thermostat yet',
    heating: 'Heating',
    heat_on: 'Turn on heating',
    heat_off: 'Turn off heating',
    failed: 'Could not change the target temperature.',
    power_failed: 'Could not switch the heating mode.',
    switch_failed: 'The switch did not confirm the change. Check the connection.',
    select: 'Select a thermostat configured in the Aqara E1 integration.',
    create: 'Add intervals in the schedule editor.',
    admin: 'Only administrators can edit the schedule.',
    cannot: 'Check the MQTT connection. The built-in Schedule on every E1 must be available and off.',
    edit: 'Hold or press Shift + Enter to edit.',
    toggle: 'Tap to switch.',
    info: 'Show details.',
    mean: 'Room temperature',
    sensor: 'Temperature sensor',
    external: 'External',
    internal: 'Built-in',
    sync_temperature: 'Sync target temperature',
    sync_mode: 'Sync heating mode',
    ventilation: 'Ventilation',
    phases: {
      disabled: 'Off',
      manual: 'Between intervals',
      active: 'Active interval',
      paused: 'Paused',
      overridden: 'Manual override',
      unavailable: 'Unavailable',
    },
    airing: {
      disabled: 'Off',
      idle: 'Closed',
      waiting_open: 'Waiting to pause',
      paused: 'Airing',
      waiting_close: 'Waiting to resume',
      restoring: 'Restoring',
      unknown_contacts: 'Unknown',
      unconfirmed: 'No response',
      unchanged: 'Unchanged',
    },
  },
  ru: {
    climate: 'Термостат',
    details: 'Параметры термостата',
    setpoint: 'Заданная температура',
    battery: 'Заряд батареи',
    charge: { good: 'Высокий', warning: 'Нормальный', low: 'Низкий' },
    fault: 'Клапан',
    child_lock: 'Блокировка от детей',
    connected: 'Связь',
    window_open: 'Окно',
    valve_detection: 'Проверка клапана',
    schedule: 'График комнаты в Home Assistant',
    preset: 'Предустановка',
    choose_preset: 'Выберите режим.',
    waitingPreset: 'Ожидание режима',
    preset_failed: 'Термостат не подтвердил смену предустановки.',
    presets: { manual: 'Вручную', away: 'Не дома', auto: 'Авто' },
    hide_auto: 'Скрыть режим «Авто»',
    preset_warning: '«{preset}» приостановит график отопления на этом термостате.',
    preset_warning_sync: '«{preset}» приостановит график отопления на всех связанных E1 в комнате.',
    preset_warning_unknown: 'В режиме «{preset}» график отопления не действует.',
    cancel: 'Отмена',
    confirm_preset: 'Включить «{preset}»',
    status: {
      fault: ['Без ошибок', 'Ошибка'],
      window_open: ['Закрыто', 'Открыто'],
      connected: ['Нет связи', 'На связи'],
    },
    name: 'Название устройства',
    illustration_size: 'Масштаб изображения',
    transparent: 'Прозрачный фон',
    hide_tile_background: 'Прозрачные плитки параметров',
    on: 'Вкл.',
    off: 'Выкл.',
    unknown: 'Недоступно',
    waitingUnits: 'Ожидание обновления единиц температуры',
    invalidTarget: 'Заданная температура вне диапазона. Дождитесь нового показания.',
    unconfirmed: 'Пока нет подтверждения от термостата',
    heating: 'Обогрев',
    heat_on: 'Включить обогрев',
    heat_off: 'Выключить обогрев',
    failed: 'Не удалось изменить заданную температуру.',
    power_failed: 'Не удалось переключить обогрев.',
    switch_failed: 'Нет подтверждения от переключателя. Проверьте подключение.',
    select: 'Выберите термостат из интеграции Aqara E1.',
    create: 'Добавьте интервалы в редакторе графика.',
    admin: 'Редактировать график может только администратор.',
    cannot: 'Проверьте связь с MQTT. Встроенный Schedule каждого E1 должен быть доступен и выключен.',
    edit: 'Для настройки удерживайте значок или нажмите Shift + Enter.',
    toggle: 'Нажмите для переключения.',
    info: 'Подробнее.',
    mean: 'Температура в комнате',
    sensor: 'Датчик температуры',
    external: 'Внешний',
    internal: 'Встроенный',
    sync_temperature: 'Синхронизация температуры',
    sync_mode: 'Синхронизация режима',
    ventilation: 'Проветривание',
    phases: {
      disabled: 'Выкл.',
      manual: 'Вне интервала',
      active: 'По графику',
      paused: 'Пауза',
      overridden: 'Изменено вручную',
      unavailable: 'Недоступно',
    },
    airing: {
      disabled: 'Выкл.',
      idle: 'Закрыто',
      waiting_open: 'До проветривания',
      paused: 'Проветривание',
      waiting_close: 'До возврата',
      restoring: 'Возврат',
      unknown_contacts: 'Нет данных',
      unconfirmed: 'Нет ответа',
      unchanged: 'Без изменений',
    },
  },
  uk: {
    climate: 'Термостат',
    details: 'Параметри термостата',
    setpoint: 'Задана температура',
    battery: 'Заряд батареї',
    charge: { good: 'Високий', warning: 'Нормальний', low: 'Низький' },
    fault: 'Клапан',
    child_lock: 'Захист від дітей',
    connected: 'Зв’язок',
    window_open: 'Вікно',
    valve_detection: 'Перевірка клапана',
    schedule: 'Графік кімнати в Home Assistant',
    preset: 'Режим термостата',
    choose_preset: 'Виберіть режим.',
    waitingPreset: 'Очікування режиму',
    preset_failed: 'Термостат не підтвердив зміну режиму.',
    presets: { manual: 'Вручну', away: 'Немає вдома', auto: 'Авто' },
    hide_auto: 'Приховати режим «Авто»',
    preset_warning: '«{preset}» призупинить графік опалення на цьому термостаті.',
    preset_warning_sync: '«{preset}» призупинить графік опалення на всіх пов’язаних E1 у кімнаті.',
    preset_warning_unknown: 'У режимі «{preset}» графік опалення не діє.',
    cancel: 'Скасувати',
    confirm_preset: 'Увімкнути «{preset}»',
    status: {
      fault: ['Без помилок', 'Помилка'],
      window_open: ['Зачинено', 'Відчинено'],
      connected: ['Немає зв’язку', 'На зв’язку'],
    },
    name: 'Назва пристрою',
    illustration_size: 'Масштаб зображення',
    transparent: 'Прозоре тло',
    hide_tile_background: 'Прозорі плитки параметрів',
    on: 'Увімк.',
    off: 'Вимк.',
    unknown: 'Недоступно',
    waitingUnits: 'Очікування оновлення одиниць температури',
    invalidTarget: 'Задана температура поза діапазоном. Зачекайте на нове показання.',
    unconfirmed: 'Поки немає підтвердження від термостата',
    heating: 'Обігрів',
    heat_on: 'Увімкнути обігрів',
    heat_off: 'Вимкнути обігрів',
    failed: 'Не вдалося змінити задану температуру.',
    power_failed: 'Не вдалося перемкнути обігрів.',
    switch_failed: 'Немає підтвердження від перемикача. Перевірте з’єднання.',
    select: 'Виберіть термостат з інтеграції Aqara E1.',
    create: 'Додайте інтервали в редакторі графіка.',
    admin: 'Редагувати графік може лише адміністратор.',
    cannot: 'Перевірте зв’язок з MQTT. Вбудований Schedule кожного E1 має бути доступним і вимкненим.',
    edit: 'Для налаштування утримуйте значок або натисніть Shift + Enter.',
    toggle: 'Натисніть для перемикання.',
    info: 'Докладніше.',
    mean: 'Температура в кімнаті',
    sensor: 'Датчик температури',
    external: 'Зовнішній',
    internal: 'Вбудований',
    sync_temperature: 'Синхронізація температури',
    sync_mode: 'Синхронізація режиму',
    ventilation: 'Провітрювання',
    phases: {
      disabled: 'Вимк.',
      manual: 'Поза інтервалом',
      active: 'За графіком',
      paused: 'Пауза',
      overridden: 'Змінено вручну',
      unavailable: 'Недоступно',
    },
    airing: {
      disabled: 'Вимк.',
      idle: 'Зачинено',
      waiting_open: 'До провітрювання',
      paused: 'Провітрювання',
      waiting_close: 'До повернення',
      restoring: 'Повернення',
      unknown_contacts: 'Немає даних',
      unconfirmed: 'Немає відповіді',
      unchanged: 'Без змін',
    },
  },
};

function roomFor(states, climate, previous) {
  function manages(id) {
    const a = states[id]?.attributes;
    return (
      id.startsWith('switch.') &&
      a?.aqara_e1 === true &&
      !a.restored &&
      a.members &&
      Object.hasOwn(a.members, climate)
    );
  }
  if (previous && manages(previous) && states[previous].attributes.climate_entity === climate) {
    return previous;
  }
  let legacy;
  for (const id of Object.keys(states)) {
    if (!manages(id)) continue;
    const attributes = states[id].attributes;
    if (attributes.climate_entity === climate) return id;
    // Before v0.5.1 a room had only one switch with no per-valve link.
    if (!Object.hasOwn(attributes, 'climate_entity')) legacy ??= id;
  }
  return legacy;
}

function managedThermostats(hass) {
  const climates = new Set();
  for (const [id, state] of Object.entries(hass?.states ?? {})) {
    const a = state.attributes;
    if (!id.startsWith('switch.') || a?.aqara_e1 !== true || a.restored) continue;
    for (const climate of Object.keys(a.members ?? {})) {
      if (Object.hasOwn(a, 'climate_entity') && a.climate_entity !== climate) continue;
      if (climate.startsWith('climate.')) climates.add(climate);
    }
  }
  return [...climates].sort();
}

function reported(entity) {
  return entity && !entity.attributes?.restored && hasValue(entity.state) ? entity.state : undefined;
}

function binary(entity) {
  const state = reported(entity);
  return state === 'on' ? true : state === 'off' ? false : null;
}

function aqaraState(hass, config, previous) {
  const states = hass.states ?? {};
  const climate = config.climate_entity;
  if (typeof climate !== 'string' || !climate.startsWith('climate.')) return;
  const roomId = roomFor(states, climate, previous);
  if (!roomId) return;
  const room = states[roomId].attributes;
  const member = { ...room.members[climate] };
  const thermostat = states[climate];
  const mode = reported(thermostat);
  const attributes = thermostat?.attributes ?? {};
  // The E1's preset and the HA room timetable are independent controls.
  // Hiding Auto only limits the menu. Always show the actual preset reported by the E1.
  const presetModes =
    mode && Array.isArray(attributes.preset_modes)
      ? PRESETS.filter(
          (value) =>
            (value !== 'auto' || config.hide_auto !== true) && attributes.preset_modes.includes(value),
        )
      : [];
  const preset = mode && PRESETS.includes(attributes.preset_mode) ? attributes.preset_mode : 'unknown';
  const controlUnit = temperatureUnit(hass, thermostat);
  // Both readings belong to the integration. A valve's local probe or built-in
  // window detector would misrepresent the room when these sources are missing.
  const mean = states[member.mean];
  const ventilation = states[member.ventilation];
  const opened = reported(ventilation) ? ventilation.attributes?.window_open : null;
  const battery = numberValue(reported(states[member.battery]));
  const percent = battery !== null && battery >= 0 && battery <= 100 ? battery : null;
  const enabled = binary(states[roomId]);
  const health = member.health && (mode ? member.health : 'unavailable');
  const reason = health === 'unavailable' ? 'offline' : member.health_reason;
  let phase = enabled === false ? 'disabled' : 'unavailable';
  if (enabled === true && Object.hasOwn(AQARA_TEXT.en.phases, member.phase)) phase = member.phase;

  const sources = {
    setpoint: climate,
    battery: member.battery,
    connected: climate,
    preset: climate,
    fault: member.valve_alarm,
    child_lock: member.child_lock,
    valve_detection: member.valve_detection,
    window_open: member.ventilation,
    schedule: roomId,
    mean: member.mean,
    sensor: member.sensor,
    ventilation: member.ventilation,
  };
  const icons = {
    battery: percent === null ? null : true,
    connected: !!mode,
    preset: preset === 'unknown' ? null : true,
    fault: health ? (health === 'unavailable' ? null : health === 'attention') : binary(states[member.valve_alarm]),
    window_open: typeof opened === 'boolean' ? opened : null,
    schedule: enabled,
  };
  for (const field of SWITCH_FIELDS) {
    if (field === 'schedule') continue;
    const id = member[field];
    // Only device switches explicitly linked by the integration can be written.
    const control = id?.startsWith('switch.') && id !== roomId ? states[id] : null;
    // An optimistic MQTT update must not complete the pending command.
    icons[field] = control?.attributes?.assumed_state ? null : binary(control);
  }
  // Before 0.5.11 every switch carried the full room map.
  if ((room.member_count ?? Object.keys(room.members).length) > 1) {
    for (const key of ['sync_temperature', 'sync_mode']) {
      if (typeof room[key] === 'boolean') {
        sources[key] = roomId;
        icons[key] = room[key];
      }
    }
  }

  const modes = attributes.hvac_modes;
  const power =
    (mode === 'heat' || mode === 'off') &&
    Array.isArray(modes) &&
    modes.includes('heat') &&
    modes.includes('off')
      ? { entity: climate, mode }
      : null;
  const target = mode ? numberValue(attributes.temperature) : null;
  const min = numberValue(attributes.min_temp);
  const max = numberValue(attributes.max_temp);
  const targetIssue = dialIssue(hass, controlUnit, min, max, target);
  // HA converts the E1's limits and target to °F, but MQTT's temp_step
  // still describes native °C. Leave custom ranges and explicit steps alone.
  const reportedStep = numberValue(attributes.target_temp_step);
  const e1Fahrenheit = controlUnit === '°F' && min === 41 && max === 86 &&
    (reportedStep === 0.5 || reportedStep === null);
  const step = e1Fahrenheit ? 0.9 : reportedStep ?? (controlUnit === '°F' ? 1 : 0.5);
  const control =
    mode === 'heat' &&
    !targetIssue &&
    target !== null &&
    min !== null &&
    max !== null &&
    max > min &&
    step > 0 &&
    (attributes.supported_features == null || (attributes.supported_features & 1) !== 0)
      ? { entity: climate, target, min, max, step, unit: controlUnit, e1Fahrenheit }
      : null;
  return {
    climate,
    roomId,
    room,
    member,
    health,
    reason,
    calibration: member.calibration_state && (health === 'unavailable' ? 'unavailable' : member.calibration_state),
    phase,
    sources,
    icons,
    preset,
    waitingPreset: !!mode && attributes.preset_mode === 'none',
    presetModes,
    percent,
    charge: percent === null ? 'unknown' : percent > 50 ? 'good' : percent > 20 ? 'warning' : 'low',
    control,
    power,
    mode,
    unit: controlUnit,
    currentUnit: temperatureUnit(hass, mean),
    off: mode === 'off',
    setpoint: targetIssue ? null : target,
    targetIssue,
    current: numberValue(reported(mean)),
  };
}

function normalizedState(value) {
  return String(value ?? '')
    .trim()
    .toLowerCase();
}

function hasValue(value) {
  return !['', 'unavailable', 'unknown', 'none'].includes(normalizedState(value));
}

function numberValue(value) {
  if ((typeof value !== 'number' && typeof value !== 'string') || !hasValue(value)) return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function normalizeIllustrationSize(value) {
  const size = numberValue(value) ?? 100;
  return Math.max(30, Math.min(300, Math.round(size)));
}

function temperatureUnit(hass, entity) {
  const declared = entity?.attributes?.unit_of_measurement ?? entity?.attributes?.temperature_unit;
  return normalizedState(declared ?? hass.config?.unit_system?.temperature).endsWith('f') ? '°F' : '°C';
}

function dialIssue(hass, unit, min, max, target) {
  if (target === null) return;
  // climate.set_temperature takes the live HA unit. The MQTT climate can
  // still report its previous scale, and older Core omits temperature_unit.
  if (hass.config?.unit_system?.temperature && unit !== temperatureUnit(hass)) return 'waitingUnits';
  if (min === null || max === null || min >= max) return;
  if (min >= 5 && max <= 30 && unit !== '°C') return 'waitingUnits';
  if (min >= 41 && max <= 86 && unit !== '°F') return 'waitingUnits';
  // Only clamp steps from a valid starting point. Otherwise a step up
  // from an invalid 31 °C report would actually request a lower target.
  if (target < min || target > max) return 'invalidTarget';
}

function sameTemperatureControl(previous, current) {
  // A new setpoint is a report. A new scale invalidates any value from the old dial.
  return current && previous.entity === current.entity && previous.unit === current.unit &&
    previous.min === current.min && previous.max === current.max && previous.step === current.step &&
    previous.e1Fahrenheit === current.e1Fahrenheit;
}

function matchesTemperature(control, requested) {
  if (!control) return false;
  const reported = control.target;
  if (reported === requested) return true;
  if (!control.e1Fahrenheit) return false;
  // HA can display whole or half °F. Exact ties round to the even integer
  // (72.5 → 72). A tenth-degree request never falls on a quarter degree.
  if (!Number.isInteger(reported)) return reported === Math.round(requested * 2) / 2;
  const distance = Math.abs(reported - requested);
  return distance < 0.5 || (distance === 0.5 && reported % 2 === 0);
}

function stepTarget(control, value, steps) {
  // Snap relative to HA's minimum and round away binary floating-point residue.
  const index = Math.round((value - control.min) / control.step) + steps;
  const next = Number((control.min + index * control.step).toFixed(6));
  return Math.max(control.min, Math.min(control.max, next));
}

function angleDelta(previous, next) {
  const fullTurn = Math.PI * 2;
  return ((next - previous + Math.PI + fullTurn) % fullTurn) - Math.PI;
}

function aqaraLocale(hass, config) {
  const language = config?.language || hass?.language || hass?.locale?.language || 'en';
  const locale = typeof language === 'string' ? language.split(/[-_]/)[0].toLowerCase() : 'en';
  return Object.hasOwn(AQARA_TEXT, locale) ? locale : 'en';
}

function formattedTemp(value, unit, locale) {
  return value === null
    ? '—'
    : `${value.toLocaleString(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 })} ${unit}`;
}

const AQARA_STYLE = `
  :host {
    display: block;
    color: var(--primary-text-color, #e4e9ef);
  }
  [hidden] {
    display: none !important;
  }
  ha-card {
    display: block;
    container-type: inline-size;
    padding: 10px 12px 12px;
  }
  ha-card[data-transparent] {
    background: transparent !important;
    box-shadow: none !important;
    border-color: transparent !important;
  }
  .e1-name {
    margin: 0 auto 8px;
    text-align: center;
    font-size: 1rem;
    font-weight: 600;
    overflow-wrap: anywhere;
  }
  .e1-face {
    position: relative;
    width: min(100%, calc(324px * var(--illustration-scale, 1)));
    aspect-ratio: 1;
    margin: auto;
    user-select: none;
    -webkit-user-select: none;
  }
  .e1-ring,
  .e1-glass {
    position: absolute;
    border-radius: 50%;
    clip-path: circle(50%);
    box-sizing: border-box;
  }
  .e1-ring {
    inset: 0;
    overflow: hidden;
    touch-action: none;
    cursor: grab;
  }
  .e1-ring[aria-disabled="true"] {
    cursor: default;
  }
  .e1-ring[data-turning] {
    cursor: grabbing;
  }
  .e1-bezel {
    position: absolute;
    inset: 0;
    border-radius: 50%;
    pointer-events: none;
    transform: rotate(var(--turn, 0deg));
    background:
      radial-gradient(circle closest-side, transparent 85%, #b1b5b8 86.4%, transparent 88.3%),
      linear-gradient(145deg, #fff 15%, #f7f7f7 50%, #dedfe0 100%);
    box-shadow:
      inset 0 0 0 1px #ffffff90,
      inset 0 -2px 6px #00000014;
  }
  .e1-bezel::after {
    content: "";
    position: absolute;
    top: 1.9%;
    left: calc(50% - 1.5px);
    width: 3px;
    height: 7px;
    border-radius: 4px;
    background: #a5a9ac;
    box-shadow: 0 1px 1px #fff;
  }
  .e1-glass {
    inset: 6.7%;
    width: 86.6%;
    height: 86.6%;
    padding: 0;
    border: 1px solid #747b80;
    color: #f8feff;
    cursor: pointer;
    touch-action: manipulation;
    -webkit-tap-highlight-color: transparent;
    background: radial-gradient(ellipse at 29% 15%, #17191b, transparent 55%), #060709;
    box-shadow: inset 0 0 12px #fff1;
  }
  .e1-glass svg {
    display: block;
    width: 100%;
    height: 100%;
    pointer-events: none;
  }
  .e1-power {
    position: absolute;
    left: 50%;
    bottom: 7.1%;
    transform: translateX(-50%);
    width: min(23%, 48px);
    height: min(14%, 46px);
    display: grid;
    place-items: center;
    padding: 0;
    border: 0;
    border-radius: 50%;
    background: transparent;
    cursor: pointer;
    touch-action: manipulation;
    -webkit-tap-highlight-color: transparent;
  }
  .e1-power svg {
    width: 48%;
    max-width: 22px;
    pointer-events: none;
  }
  .e1-power[aria-pressed="false"] svg {
    color: #8e98a3;
    filter: none;
  }
  .e1-power[aria-disabled="true"] {
    cursor: default;
  }
  .e1-power[aria-disabled="true"] svg {
    opacity: 0.55;
  }
  .e1-power[aria-busy="true"] {
    cursor: wait;
  }
  .e1-power:focus-visible {
    outline: 2px solid #00a9ef;
    outline-offset: -3px;
  }
  .e1-glass:focus-visible,
  .e1-ring:focus-visible .e1-bezel {
    outline: 2px solid #00a9ef;
    outline-offset: -4px;
  }
  .e1-current {
    fill: #fff;
    font:
      500 27px system-ui,
      sans-serif;
    letter-spacing: 0.1px;
  }
  .e1-value {
    fill: #faffff;
    filter: drop-shadow(0 0 5px #f0fbff38);
  }
  .e1-value text {
    font:
      500 92px ui-monospace,
      monospace;
  }
  .e1-power .e1-icon {
    color: #f35a5d;
    filter: drop-shadow(0 0 3px currentColor);
  }

  .e1-details {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(178px, 100%), 1fr));
    gap: 4px 12px;
    margin: 10px auto 0;
    padding: 8px 0 0;
    max-width: 444px;
    border-top: 1px solid var(--divider-color, #80808055);
  }
  .e1-details > div {
    position: relative;
    min-width: 0;
    padding: 5px 8px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 6px;
    background: var(--secondary-background-color, #8080801c);
    border-radius: 8px;
  }
  .e1-details[data-transparent] > div {
    background: transparent;
  }
  .e1-details dt {
    overflow-wrap: anywhere;
    font-size: 12px;
    color: var(--secondary-text-color, inherit);
  }
  .e1-details dd {
    margin: 0;
    font-size: 13px;
    font-weight: 600;
    text-align: right;
    flex-shrink: 0;
    max-width: 54%;
    overflow-wrap: break-word;
  }
  .e1-details button {
    position: absolute;
    inset: 0;
    border: 0;
    border-radius: 8px;
    background: transparent;
    cursor: pointer;
  }
  .e1-details button:hover {
    background: #8080801c;
  }
  .e1-details button:focus-visible {
    outline: 2px solid var(--primary-color, #00a9ef);
    outline-offset: -2px;
  }
  .e1-icon-button {
    position: absolute;
    display: grid;
    place-items: center;
    padding: 0;
    width: 12.3%;
    height: 12.3%;
    border: none;
    border-radius: 50%;
    background: transparent;
    color: #727b85;
    cursor: pointer;
    transform: translate(-50%, -50%);
    touch-action: manipulation;
    -webkit-tap-highlight-color: transparent;
    -webkit-touch-callout: none;
  }
  .e1-icon-button svg {
    width: 72%;
    height: 72%;
    pointer-events: none;
  }
  .e1-icon-button[data-active] {
    color: #f35a5d;
  }
  .e1-icon-button[data-active] svg {
    filter: drop-shadow(0 0 2px currentColor);
  }
  [data-icon="connected"][data-active] {
    color: #39bc80;
  }
  [data-icon="battery"] svg {
    width: 82%;
    height: 50%;
  }
  [data-icon="battery"][data-level="good"],
  [data-icon="fault"]:not([data-active]):not([data-unknown]) {
    color: #43d68e;
  }
  [data-icon="battery"][data-level="warning"] {
    color: #ffd44e;
  }
  [data-icon="battery"][data-level="low"] {
    color: #ff6268;
  }
  @keyframes e1-battery-alert {
    50% {opacity: 0.55}
  }
  @media (prefers-reduced-motion: no-preference) {
    [data-icon="battery"][data-level="low"] {
      animation: e1-battery-alert 1.6s ease-in-out infinite;
    }
  }
  [data-icon="fault"]:not([data-unknown]) svg {
    filter: drop-shadow(0 0 2px currentColor);
  }
  [data-icon="fault"][data-health="recovering"]:not([data-active]):not([data-unknown]) {
    color: #ffac47;
  }
  .e1-health {
    box-sizing: border-box;
    background: var(--card-background-color, #202020);
    color: var(--primary-text-color, #eee);
    border: 1px solid var(--divider-color, #555);
    width: min(390px, 94vw);
    padding: 21px;
    border-radius: 20px;
    font: 14px/1.45 var(--primary-font-family, sans-serif);
    overflow-wrap: anywhere;
  }
  .e1-health::backdrop { background: #0008 }
  .e1-health h3 { font-size: 17px; margin: 0 }
  .e1-health small { display: block; opacity: .8; font: 12px/1.5 monospace }
  .e1-health label { display: flex; gap: 10px; align-items: flex-start; margin: 14px 0 }
  .e1-health input { width: 20px; height: 20px; flex-shrink: 0; accent-color: var(--primary-color, #009cc9) }
  .e1-health button {
    font: inherit; font-weight: 500; border: 0; border-radius: 24px;
    padding: 10px 12px; min-height: 44px; cursor: pointer; background: transparent;
    color: var(--primary-color, #05aada); width: 100%; margin-top: 4px;
  }
  .e1-health button[data-run] { background: var(--primary-color, #008fb8); color: var(--text-primary-color, white) }
  .e1-health button:disabled { opacity: .48; cursor: default }
  .e1-icon-button .e1-alternate {
    display: none;
  }
  .e1-icon-button[data-unknown]:not([data-waiting]) .e1-unknown,
  .e1-icon-button[data-waiting] .e1-preset-waiting,
  .e1-icon-button[data-active] .e1-window-open,
  .e1-icon-button:not([data-active]):not([data-unknown]) .e1-window-closed {
    display: block;
  }
  [data-icon="valve_detection"][data-active] {
    color: #68c8ef;
  }
  .e1-icon-button[data-preset="away"] {
    color: #ffbf64;
  }
  .e1-icon-button[data-preset="auto"] {
    color: #6ccafa;
  }
  .e1-icon-button[data-preset="manual"] .e1-preset-manual,
  .e1-icon-button[data-preset="away"] .e1-preset-away,
  .e1-icon-button[data-preset="auto"] .e1-preset-auto {
    display: block;
  }
  [data-icon="schedule"][data-active] {
    color: #38d9f9;
  }
  [data-phase="active"][data-active] {
    color: #ff993b;
  }
  [data-phase="paused"][data-active] {
    color: #bd9dff;
  }
  [data-phase="overridden"][data-active] {
    color: #ffdb70;
  }
  [data-phase="unavailable"][data-active],
  .e1-icon-button[data-unknown] {
    color: #5b626a;
  }
  .e1-icon-button[data-waiting] { color: #a4afbd }
  [data-icon="schedule"] .phase {
    display: none;
  }
  [data-phase="paused"] .paused,
  [data-phase="overridden"] .overridden {
    display: block;
  }
  .e1-icon-button:hover,
  .e1-icon-button:focus-visible {
    background: #ffffff1a;
  }
  .e1-icon-button:focus-visible {
    outline: 2px solid #00a9ef;
    outline-offset: -1px;
  }
  .e1-icon-button[aria-disabled="true"] {
    cursor: default;
  }
  .e1-icon-button[aria-busy="true"] {
    cursor: wait;
    background: #ffffff20;
  }
  .e1-face[data-choosing] .e1-value,
  .e1-face[data-choosing] .e1-tooltip {
    visibility: hidden;
  }
  .e1-dial-menu {
    position: absolute;
    z-index: 3;
    top: 50%;
    left: 50%;
    transform: translate(-50%, -50%);
    box-sizing: border-box;
    display: flex;
    width: 82%;
    /* A small illustration can be much narrower than the available card area. */
    min-width: min(230px, 100cqi);
    max-width: 380px;
    container-type: inline-size;
    padding: 4px;
    gap: 3px;
    border-radius: 17px;
    border: 1px solid #ffffff24;
    background: #171b20;
    box-shadow: 0 4px 16px #0006;
  }
  .e1-preset-options {display: contents}
  .e1-dial-menu button {
    display: flex;
    align-items: center;
    justify-content: center;
    flex: 1 1 0;
    min-width: 0;
    flex-direction: column;
    gap: 4px;
    min-height: clamp(44px, 24cqi, 70px);
    padding: 4px 0;
    border-radius: 12px;
    border: 1px solid transparent;
    color: #d7dce2;
    background: transparent;
    font: 500 clamp(11px, 4.8cqi, 15px)/1.15 system-ui, sans-serif;
    cursor: pointer;
    touch-action: manipulation;
  }
  .e1-dial-menu button > * {pointer-events: none}
  .e1-dial-menu svg {width: 25px; height: 25px}
  .e1-dial-menu button:hover {background: #ffffff10}
  .e1-preset-menu button[aria-pressed=true],
  .e1-health-menu button:is(:hover, :focus-visible) {
    border-color: #65cffa85;
    background: #153c50;
    color: #99e2ff;
  }
  .e1-dial-menu button:focus-visible {outline: 2px solid #93dfff; outline-offset: -2px}
  .e1-health-menu {flex-wrap: wrap; row-gap: 2px}
  /* At miniature sizes keep the wrench reachable and the controls full size. */
  ha-card > .e1-health-menu {
    position: static;
    transform: none;
    width: min(230px, 100%);
    margin: 8px auto 0;
  }
  .e1-health-status {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    width: 100%;
    margin: 2px 6px 0;
    font: 500 clamp(11px, 4.8cqi, 14px)/1.2 system-ui, sans-serif;
    text-align: center;
    text-wrap: balance;
    color: #b7c1cc;
  }
  .e1-health-status::before {
    content: '';
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: currentColor;
    flex-shrink: 0;
  }
  .e1-health-menu[data-health="ok"] .e1-health-status {color: #61dfa4}
  .e1-health-menu[data-health="recovering"] .e1-health-status {color: #ffbb62}
  .e1-health-menu[data-health="attention"] .e1-health-status {color: #ff8889}
  .e1-health-menu button {
    min-height: clamp(44px, 20cqi, 60px);
    gap: 2px;
    overflow-wrap: anywhere;
    padding-block: 2px;
  }
  .e1-health-menu [data-health-action="calibrate"] {flex-grow: 1.4}
  .e1-health-menu [data-health-action="calibrate"] svg {color: #ffbc65}
  .e1-health-menu [data-calibration] svg {display: none}
  .e1-health-menu small {
    display: grid;
    place-items: center;
    min-height: 20px;
    padding: 0 5px;
    border-radius: 12px;
    font-size: clamp(10px, 4.3cqi, 14px);
    color: #c4cdd8;
    background: color-mix(in srgb, currentColor 12%, transparent);
  }
  .e1-health-menu [data-calibration="on"] small {color: #61dfa4}
  .e1-health-menu [data-calibration="off"] small {color: #ffbc65}
  @container (width > 215px) {
    .e1-health-menu small {margin-block: 2.5px}
  }
  @container (max-width: 255px) {
    .e1-dial-menu {width: 98%}
  }
  @container (max-width: 215px) {
    .e1-dial-menu svg {width: 20px; height: 20px}
  }
  @container (max-width: 202px) {
    .e1-preset-menu {flex-direction: column; width: 100%; gap: 1px}
    .e1-preset-menu button {flex-direction: row; min-height: 28px; padding: 2px}
  }
  .e1-preset-confirm {
    display: grid;
    grid-template-columns: 2fr 3fr;
    align-items: stretch;
    gap: 5px;
    width: 100%;
    text-align: center;
    overflow-wrap: anywhere;
    font: 500 clamp(11px, 5cqi, 15px)/1.3 system-ui, sans-serif;
  }
  .e1-preset-confirm p {
    grid-column: 1 / -1;
    margin: 4px 5px 2px;
    color: #ffcd8b;
    text-wrap: balance;
  }
  .e1-preset-confirm button {
    min-height: clamp(32px, 15cqi, 44px);
    padding: 4px;
    background: #ffffff10;
    font-weight: 600;
  }
  .e1-preset-confirm [data-confirm-preset] {
    border-color: #ffb45670;
    background: #482f1d;
    color: #ffd297;
  }
  .e1-preset-confirm button:hover {filter: brightness(1.25)}
  @container (max-width: 190px) {
    .e1-preset-confirm {grid-template-columns: 44fr 56fr}
    .e1-preset-confirm button {padding-inline: 1px}
  }
  .e1-tooltip {
    position: absolute;
    left: 50%;
    top: 50%;
    transform: translate(-50%, -50%);
    z-index: 2;
    width: max-content;
    max-width: 95%;
    box-sizing: border-box;
    padding: 6px 9px;
    border-radius: 8px;
    color: #f8feff;
    background: #15202ff5;
    box-shadow: 0 2px 6px #0006;
    pointer-events: none;
    overflow-wrap: anywhere;
    font-size: 13px;
    line-height: 1.35;
    text-align: center;
  }
  .e1-error {
    margin: 8px 0 0;
    font-size: 12px;
    text-align: center;
    color: var(--error-color, #db4437);
  }
`;

const SEGMENTS = {
  a: '2,0 85,0 69,16 18,16',
  b: '87,2 87,70 71,62 71,18',
  c: '87,77 87,145 71,129 71,85',
  d: '2,147 85,147 69,131 18,131',
  e: '0,77 16,85 16,129 0,145',
  f: '0,2 16,18 16,62 0,70',
  g: '2,73.5 18,65.5 69,65.5 85,73.5 69,81.5 18,81.5',
};
const GLYPHS = {
  0: 'abcdef',
  1: 'bc',
  2: 'abdeg',
  3: 'abcdg',
  4: 'bcfg',
  5: 'acdfg',
  6: 'acdefg',
  7: 'abc',
  8: 'abcdefg',
  9: 'abcdfg',
  C: 'adef',
  F: 'aefg',
  '-': 'g',
};

function glyph(character, x, y, width = 87, height = 147) {
  const polygons = [...GLYPHS[character]]
    .map((segment) => `<polygon points="${SEGMENTS[segment]}"/>`)
    .join('');
  return `<g transform="translate(${x} ${y}) scale(${width / 87} ${height / 147})">${polygons}</g>`;
}

function readout(value, unit, off) {
  if (off) return glyph('0', 110, 175) + glyph('F', 217, 175) + glyph('F', 324, 246, 43, 76);
  if (value === null) return glyph('-', 113, 175) + glyph('-', 213, 175);
  const [whole, fraction] = value.toFixed(1).split('.');
  if (!/^\d{1,2}$/.test(whole))
    return `<text x="246" y="289" text-anchor="middle">${value.toFixed(1)}${unit}</text>`;
  const first = whole.length === 2 ? glyph(whole[0], 101, 175) : '';
  return (
    first +
    glyph(whole.at(-1), 213, 175) +
    '<rect x="322" y="311" width="12" height="12"/>' +
    glyph(fraction, 351, 250, 43, 73) +
    '<circle cx="337" cy="182" r="6" fill="none" stroke="currentColor" stroke-width="2.7"/>' +
    glyph(unit === '°F' ? 'F' : 'C', 358, 175, 34, 54)
  );
}

const AQARA_ICONS = {
  battery:
    '<rect x="-19" y="-9" width="36" height="18" rx="3"/>' +
    '<path d="M21-3V3" stroke-width="3"/>' +
    '<rect class="e1-battery-fill" x="-16" y="-6" width="0" height="12" rx="1" fill="currentColor" stroke="none"/>',
  fault:
    '<path class="e1-wrench" d="M8-15a10 10 0 0 0-13 11l-11 11a5 5 0 0 0 7 7L2 3a10 10 0 0 0 12-13L7-3l-5-5z"/>' +
    '<circle cx="-12.5" cy="10.5" r="1.5" fill="currentColor" stroke="none"/>',
  child_lock:
    '<path d="M-7-2v-5a7 7 0 0 1 14 0v5"/><rect x="-10" y="-2" width="20" height="14" rx="3"/><path d="M0 3v4"/>',
  connected:
    '<circle r="5" fill="currentColor" stroke="none"/><path d="M-11-11a16 16 0 0 0 0 22m22-22a16 16 0 0 1 0 22M-16-16a23 23 0 0 0 0 32m32-32a23 23 0 0 1 0 32"/>',
  window_open:
    '<rect x="-17" y="-12" width="34" height="24" rx="1"/>' +
    '<path class="e1-alternate e1-window-closed" d="M0-12v24M-5 0h1m8 0h1"/>' +
    '<path class="e1-alternate e1-window-open" d="M0-12 12-18v36L0 12zM-22-9v18" fill="#060709"/>' +
    '<path class="e1-alternate e1-unknown" d="M-5-4a5 5 0 1 1 7 5L0 3m0 4v.1"/>',
  valve_detection: '<path d="M-16-9 0 0l16-9V9L0 0l-16 9zM0 0V-14m-7 0H7"/>',
  schedule:
    '<rect x="-15" y="-13" width="30" height="28" rx="4"/><path d="M-15-5h30M-8-17v8M8-17v8"/>' +
    '<path class="phase paused" d="M-4 1v8M4 1v8"/><path class="phase overridden" d="M-7 4h13l-4-4M6 4l-4 4"/>',
  preset:
    '<path class="e1-alternate e1-preset-manual" d="M-13 12l-4-10c-1-3 2-5 4-2l4 5V-12a2.5 2.5 0 0 1 5 0v10-17a2.5 2.5 0 0 1 5 0v17-14a2.5 2.5 0 0 1 5 0v14-9a2.5 2.5 0 0 1 5 0V8l-4 12H-7z" fill="currentColor" stroke="none"/>' +
    '<path class="e1-alternate e1-preset-away" d="M-20 0-4-15 10-2M-16-3v18H-4V5m4 2h20m-7-7 7 7-7 7"/>' +
    '<g class="e1-alternate e1-preset-auto"><circle r="17"/><path d="M-8 9 0-10 8 9M-5 3H5"/></g>' +
    '<path class="e1-alternate e1-preset-waiting" d="M-12-17h24m-24 34h24M-10-17v6C-10-4 10 4 10 11v6M10-17v6C10-4-10 4-10 11v6M-6 12H6"/>' +
    '<path class="e1-alternate e1-unknown" d="M-8-7a8 8 0 1 1 12 7L0 4m0 8v.1"/>',
};

// Separate hit targets over the display. Only the glass itself expands the details.
function iconMarkup() {
  return ICON_ROWS.flatMap((row, index) =>
    row.map((field, i) => {
      const battery = field === 'battery';
      const x = 50 + (i - (row.length - 1) / 2) * 16;
      const y = index === 0 ? 28 : 72;
      const viewBox = battery ? '-24 -12 48 24' : '-25 -25 50 50';
      return `<button class="e1-icon-button" type="button" data-icon="${field}" style="left:${x}%;top:${y}%">
      <svg viewBox="${viewBox}" aria-hidden="true" focusable="false" stroke="currentColor" fill="none"
        stroke-width="2.7" stroke-linecap="round" stroke-linejoin="round">${AQARA_ICONS[field]}</svg>
      </button>`;
    }),
  ).join('');
}

class AqaraE1Card extends HTMLElement {
  static getConfigElement() {
    return document.createElement(`${AQARA_CARD}-editor`);
  }

  static getStubConfig(hass) {
    const [climate_entity] = managedThermostats(hass);
    return climate_entity ? { climate_entity } : {};
  }

  constructor() {
    super();
    this._switches = new Map();
    this.attachShadow({ mode: 'open' });
    this._detailsOpen = false;
    this.shadowRoot.innerHTML = `<style>${AQARA_STYLE}</style>
      <ha-card>
        <p class="e1-name"></p>
        <div class="e1-face">
          <div class="e1-ring" role="slider" tabindex="-1" aria-disabled="true"><div class="e1-bezel"></div></div>
          <button class="e1-glass" type="button" aria-controls="e1-details" aria-expanded="false">
            <svg viewBox="0 0 492 492" aria-hidden="true">
              <text class="e1-current" x="246" y="64" text-anchor="middle"></text>
              <g class="e1-value"></g>
            </svg>
          </button>
          ${iconMarkup()}
          <div class="e1-tooltip" role="tooltip" hidden></div>
          <div class="e1-dial-menu e1-preset-menu" id="e1-preset-menu" role="group" hidden>
            <div class="e1-preset-options">
              ${PRESETS.map(
                (preset) => `<button type="button" data-option="${preset}">
                <svg viewBox="-23 -23 46 46" aria-hidden="true" stroke="currentColor" fill="none"
                  stroke-width="2.7" stroke-linecap="round" stroke-linejoin="round"></svg>
                <span></span>
              </button>`,
              ).join('')}
            </div>
            <div class="e1-preset-confirm" role="group" aria-labelledby="e1-preset-warning" hidden>
              <p id="e1-preset-warning"></p>
              <button type="button" data-cancel-preset></button>
              <button type="button" data-confirm-preset></button>
            </div>
          </div>
          <div class="e1-dial-menu e1-health-menu" id="e1-health-menu" role="group" hidden>
            <p class="e1-health-status" role="status"></p>
            ${Object.entries({
              details: AQARA_ICONS.valve_detection,
              settings: '<path d="M0-18 15-12v11q0 12-15 20Q-15 11-15-1v-11zM-7 0l5 5 9-10"/>',
              calibrate: AQARA_ICONS.fault,
              close: '<path d="M-11-11 11 11m0-22-22 22"/>',
            }).map(([action, symbol]) => `<button type="button" data-health-action="${action}" hidden>
                <svg viewBox="-23 -23 46 46" aria-hidden="true" stroke="currentColor" fill="none"
                  stroke-width="2.7" stroke-linecap="round" stroke-linejoin="round">${symbol}</svg>
                ${action === 'calibrate' ? '<small hidden></small>' : ''}
                <span></span>
              </button>`).join('')}
          </div>
          <button class="e1-power" type="button" disabled>
            <svg class="e1-icon" viewBox="-18 -18 36 36" aria-hidden="true" focusable="false">
              <path d="M0-12v11M-8-7a11 11 0 1 0 16 0" fill="none" stroke="currentColor" stroke-width="2.7" stroke-linecap="round"/>
            </svg>
          </button>
        </div>
        <p class="e1-error" role="status" hidden></p>
        <dl class="e1-details" id="e1-details" hidden>
          ${DISPLAY_FIELDS.map(
            (field) => `<div data-detail="${field}">
            <dt><span id="${field}-label"></span><button type="button" aria-labelledby="${field}-label ${field}-value" hidden></button></dt>
            <dd id="${field}-value"></dd>
          </div>`,
          ).join('')}
        </dl>
      </ha-card>`;
    const root = this.shadowRoot;
    this._surface = root.querySelector('ha-card');
    this._name = root.querySelector('.e1-name');
    this._ring = root.querySelector('.e1-ring');
    this._glass = root.querySelector('.e1-glass');
    this._power = root.querySelector('.e1-power');
    this._details = root.querySelector('.e1-details');
    this._errorElement = root.querySelector('.e1-error');
    this._current = root.querySelector('.e1-current');
    this._readout = root.querySelector('.e1-value');
    this._icons = Object.fromEntries(
      [...root.querySelectorAll('[data-icon]')].map((el) => [el.dataset.icon, el]),
    );
    this._rows = Object.fromEntries(
      [...root.querySelectorAll('[data-detail]')].map((row) => [
        row.dataset.detail,
        {
          row,
          label: row.querySelector('span'),
          value: row.querySelector('dd'),
          button: row.querySelector('button'),
        },
      ]),
    );
    this._batteryFill = root.querySelector('.e1-battery-fill');
    this._tooltip = root.querySelector('.e1-tooltip');
    this._face = root.querySelector('.e1-face');
    this._bindPresets();
    this._bindHealth();
    this._bindControls();
    this._glass.addEventListener('click', () => {
      this._detailsOpen = !this._detailsOpen;
      this._render();
    });
    this._power.addEventListener('click', () => void this._toggleHeating());
    this._details.addEventListener('click', (event) => {
      if (event.target === this._rows.preset.button) {
        this._togglePresetMenu(event.target);
        return;
      }
      const entityId = event.target.dataset?.entityId;
      if (entityId) this._moreInfo(entityId);
    });
    this._ring.addEventListener('pointerdown', (event) => this._startTurn(event));
    this._ring.addEventListener('pointermove', (event) => this._turn(event));
    for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) {
      this._ring.addEventListener(type, (event) => this._finishTurn(event));
    }
    this._ring.addEventListener('keydown', (event) => this._adjustWithKey(event));
  }

  getCardSize() {
    return this._detailsOpen ? 7 : 5;
  }
  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: 'auto' };
  }

  setConfig(config) {
    if (this._config?.climate_entity !== config.climate_entity) {
      this._resetTarget();
      this._detailsOpen = false;
    }
    this._config = config;
    this._surface.style.setProperty(
      '--illustration-scale',
      normalizeIllustrationSize(config.illustration_size) / 100,
    );
    this._sync();
  }

  set hass(hass) {
    this._hass = hass;
    this._sync();
  }

  connectedCallback() {
    // Reusing a card after a dashboard change may not trigger a new hass setter.
    this._sync();
  }

  disconnectedCallback() {
    this._resetTarget();
  }

  _resetTarget() {
    this._cancelTurn();
    this._clearPending();
    this._roundedTarget = undefined;
    this._clearPendingMode();
    for (const field of this._switches.keys()) this._clearSwitch(field);
    this._resetIcons();
    this._owner = undefined;
    this._error = false;
  }

  get _temperatureControl() {
    return this._state?.off || this._pendingMode ? null : this._state?.control;
  }

  get _canToggleHeating() {
    return !!this._state?.power && this._modeReady;
  }

  get _canChoosePreset() {
    return !!this._state?.presetModes.length && this._modeReady;
  }

  get _modeReady() {
    return Boolean(
      typeof this._hass.callService === 'function' &&
        !this._pendingMode &&
        !this._pending &&
        !this._drag,
    );
  }

  _bindPresets() {
    this._presetMenu = this.shadowRoot.querySelector('.e1-preset-menu');
    this._presetOptions = this._presetMenu.querySelector('.e1-preset-options');
    this._presetConfirm = this._presetMenu.querySelector('.e1-preset-confirm');
    this._presetWarning = this._presetConfirm.querySelector('p');
    this._cancelPreset = this._presetConfirm.querySelector('[data-cancel-preset]');
    this._confirmPreset = this._presetConfirm.querySelector('[data-confirm-preset]');
    this._presetTriggers = [this._icons.preset, this._rows.preset.button];
    for (const trigger of this._presetTriggers) {
      trigger.setAttribute('aria-controls', this._presetMenu.id);
      trigger.setAttribute('aria-expanded', 'false');
    }
    this._options = [...this._presetOptions.querySelectorAll('button')];
    for (const option of this._options) {
      const mode = option.dataset.option;
      const symbol = this._icons.preset.querySelector('.e1-preset-' + mode).cloneNode(true);
      symbol.removeAttribute('class');
      option.querySelector('svg').append(symbol);
    }
    this._presetMenu.addEventListener('click', (event) => {
      event.stopPropagation();
      const button = event.target.closest('button');
      if (!button || this._presetMenu.hidden || !this._canChoosePreset) return;
      const confirming = !this._presetConfirm.hidden;
      if (confirming && button === this._cancelPreset) {
        this._closeDialMenu(true);
        return;
      }
      if (confirming !== (button === this._confirmPreset)) return;
      const mode = confirming ? this._presetToConfirm : button.dataset.option;
      if (!this._state.presetModes.includes(mode)) return;
      if (mode === this._state.preset) {
        this._closeDialMenu(true);
        return;
      }
      // Only an explicit choice on this card can prompt. Ventilation and sync are automatic.
      if (!confirming && (mode === 'auto' || mode === 'away') && this._state.icons.schedule !== false) {
        this._presetToConfirm = mode;
        this._renderPresets(AQARA_TEXT[aqaraLocale(this._hass, this._config)]);
        this._presetOptions.hidden = true;
        this._presetConfirm.hidden = false;
        this._cancelPreset.focus({ preventScroll: true });
        return;
      }
      this._closeDialMenu(true);
      void this._sendMode('preset_mode', mode);
    });
  }

  _bindHealth() {
    this._healthMenu = this.shadowRoot.querySelector('.e1-health-menu');
    this._healthStatus = this._healthMenu.querySelector('.e1-health-status');
    this._healthButtons = [...this._healthMenu.querySelectorAll('button')];
    this._healthMenu.addEventListener('click', (event) => {
      event.stopPropagation();
      const button = event.target.closest('button');
      if (!button || button.hidden || this._healthMenu.hidden) return;
      this._closeDialMenu(true);
      switch (button.dataset.healthAction) {
        case 'details': this._moreInfo(this._state.sources.fault); break;
        case 'settings': this._openSchedule(true); break;
        case 'calibrate': this._openCalibration(); break;
      }
    });
  }

  // Both panels occupy the display. They share dismissal and focus handling.
  _openDialMenu(menu, opener, triggers, first) {
    this._closeDialMenu();
    this._hideTooltip(this._hint);
    menu.hidden = false;
    if (menu.parentElement === this._face) this._face.setAttribute('data-choosing', '');
    for (const trigger of triggers) trigger.setAttribute('aria-expanded', 'true');
    const listeners = new AbortController();
    this._dialMenu = { menu, opener, triggers, listeners };
    // On small screens the expanded details can be a full screen below the dial.
    first?.focus({ preventScroll: opener !== this._rows.preset.button });
    const dismiss = (event) => {
      const path = event.composedPath();
      if (!path.includes(menu) && !triggers.some((trigger) => path.includes(trigger)))
        this._closeDialMenu();
    };
    for (const type of ['pointerdown', 'focusin']) {
      this.ownerDocument.addEventListener(type, dismiss, { capture: true, signal: listeners.signal });
    }
    menu.addEventListener('keydown', (event) => {
      const buttons = [...menu.querySelectorAll('button:not(:disabled)')].filter(
        (button) => !button.closest('[hidden]'),
      );
      const index = buttons.indexOf(event.target);
      let next;
      switch (event.key) {
        case 'Escape':
          this._closeDialMenu(true);
          break;
        case 'ArrowDown':
        case 'ArrowRight':
          next = (index + 1) % buttons.length;
          break;
        case 'ArrowUp':
        case 'ArrowLeft':
          next = (index + buttons.length - 1) % buttons.length;
          break;
        case 'Home':
          next = 0;
          break;
        case 'End':
          next = buttons.length - 1;
          break;
        default:
          return;
      }
      event.preventDefault();
      event.stopPropagation();
      buttons[next]?.focus({ preventScroll: true });
    }, { signal: listeners.signal });
  }

  _preferredPresetButton() {
    const active = this._options.find(
      (button) => !button.disabled && button.dataset.option === this._state.preset,
    );
    return active || this._options.find((button) => !button.disabled);
  }

  _togglePresetMenu(trigger) {
    if (!this._presetMenu.hidden) return this._closeDialMenu(true);
    if (!this._canChoosePreset) return;
    this._openDialMenu(this._presetMenu, trigger, this._presetTriggers, this._preferredPresetButton());
  }

  _toggleHealthMenu() {
    if (!this._healthMenu.hidden) return this._closeDialMenu(true);
    const trigger = this._icons.fault;
    // The lower row starts to overlap a two-line warning on dials under 200px.
    if (this._face.clientWidth < 200) this._face.after(this._healthMenu);
    else if (this._healthMenu.parentElement !== this._face) this._power.before(this._healthMenu);
    this._openDialMenu(this._healthMenu, trigger, [trigger], this._healthButtons.find((b) => !b.hidden));
  }

  _closeDialMenu(restoreFocus = false) {
    if (!this._dialMenu) return;
    const { menu, opener, triggers, listeners } = this._dialMenu;
    this._dialMenu = null;
    listeners.abort();
    menu.hidden = true;
    if (menu === this._presetMenu) {
      this._presetOptions.hidden = false;
      this._presetConfirm.hidden = true;
      this._presetToConfirm = null;
    }
    this._face.removeAttribute('data-choosing');
    for (const trigger of triggers) trigger.setAttribute('aria-expanded', 'false');
    if (restoreFocus) opener.focus({ preventScroll: opener !== this._rows.preset.button });
    this._hideTooltip(this._hint);
  }

  _renderPresets(text) {
    const { presetModes, preset, icons } = this._state;
    this._presetMenu.setAttribute('aria-label', text.preset);
    if (this._presetToConfirm) {
      const label = text.presets[this._presetToConfirm];
      const message =
        icons.schedule === null
          ? text.preset_warning_unknown
          : icons.sync_mode
            ? text.preset_warning_sync
            : text.preset_warning;
      this._presetWarning.textContent = message.replace('{preset}', label);
      this._cancelPreset.textContent = text.cancel;
      this._confirmPreset.textContent = text.confirm_preset.replace('{preset}', label);
    }
    for (const trigger of this._presetTriggers) {
      trigger.setAttribute('aria-busy', this._pendingMode?.field === 'preset_mode');
      trigger.setAttribute('aria-disabled', !this._canChoosePreset);
    }
    // Disabling a focused option moves focus out of the menu before the next keydown.
    const focused = this.shadowRoot.activeElement;
    for (const button of this._options) {
      const mode = button.dataset.option;
      button.disabled = button.hidden = !presetModes.includes(mode);
      button.setAttribute('aria-pressed', mode === preset);
      button.querySelector('span').textContent = text.presets[mode];
    }
    if (this._presetMenu.hidden) return;
    if (!this._canChoosePreset || (this._presetToConfirm && !presetModes.includes(this._presetToConfirm))) {
      this._closeDialMenu(this._presetMenu.contains(focused));
    } else if (this._options.includes(focused) && focused.hidden) {
      this._preferredPresetButton()?.focus({ preventScroll: true });
    }
  }

  _bindControls() {
    for (const [field, button] of Object.entries(this._icons)) {
      button.addEventListener('pointerenter', (event) => {
        if (event.pointerType !== 'touch') this._showTooltip(button);
      });
      button.addEventListener('pointerleave', () => this._hideTooltip(button));
      button.addEventListener('focus', () => {
        if (button.matches(':focus-visible')) this._showTooltip(button);
      });
      button.addEventListener('blur', () => this._hideTooltip(button));
      button.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') this._hideTooltip(button);
      });
      button.addEventListener('click', (event) => {
        event.stopPropagation();
        this._hideTooltip(button);
        if (field === 'schedule' && this._held) {
          this._held = false;
          return;
        }
        if (field === 'preset') this._togglePresetMenu(button);
        else if (field === 'fault' && this._state?.health) this._toggleHealthMenu();
        else if (SWITCH_FIELDS.has(field)) void this._toggleSwitch(field);
        else this._moreInfo(this._state?.sources[field]);
      });
    }
    const calendar = this._icons.schedule;
    calendar.addEventListener('contextmenu', (event) => event.preventDefault());
    calendar.addEventListener('pointerdown', (event) => {
      if (event.button !== 0 || !event.isPrimary) return;
      this._held = false;
      this._cancelHold();
      const hold = { pointer: event.pointerId, x: event.clientX, y: event.clientY };
      this._hold = hold;
      hold.timer = setTimeout(() => {
        this._held = true;
        this._hold = null;
        this._hideTooltip(calendar);
        this._openSchedule();
      }, HOLD_DELAY);
    });
    calendar.addEventListener('pointermove', (event) => {
      const hold = this._hold;
      if (hold?.pointer !== event.pointerId) return;
      if (Math.hypot(event.clientX - hold.x, event.clientY - hold.y) > 10) {
        this._held = true;
        this._cancelHold();
      }
    });
    for (const type of ['pointerup', 'pointercancel', 'pointerleave', 'lostpointercapture']) {
      calendar.addEventListener(type, (event) => {
        if (event.pointerId === this._hold?.pointer) this._cancelHold();
      });
    }
    calendar.addEventListener('keydown', (event) => {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      this._held = false;
      if (event.shiftKey && event.key === 'Enter') {
        event.preventDefault();
        if (!event.repeat) this._openSchedule();
      }
    });
  }

  _showTooltip(button) {
    if (this._dialMenu) return;
    this._hint = button;
    this._tooltip.textContent = button.getAttribute('aria-label');
    this._tooltip.hidden = false;
  }

  _hideTooltip(button) {
    if (this._hint === button) {
      this._hint = null;
      this._tooltip.hidden = true;
    }
  }

  _cancelHold() {
    clearTimeout(this._hold?.timer);
    this._hold = null;
  }

  _resetIcons() {
    this._healthDialog?.close();
    this._closeDialMenu();
    this._cancelHold();
    this._held = false;
    this._hideTooltip(this._hint);
  }

  _moreInfo(entityId) {
    if (!entityId || !this._hass?.states?.[entityId]) return;
    this.dispatchEvent(
      new CustomEvent('hass-more-info', { detail: { entityId }, bubbles: true, composed: true }),
    );
  }

  _hasCalibrationButton(state) {
    // Buttons report the last press time, or "unknown" until the first press.
    // Neither value describes whether calibration succeeded.
    const button = this._hass.states[state.member.calibration_button];
    return button && button.state !== 'unavailable' && !button.attributes?.restored && !button.attributes?.assumed_state;
  }

  _canCalibrate(state) {
    if (!this._hass.user?.is_admin || !state?.member.calibration_revision ||
        !state.room.entry_id || typeof this._hass.callWS !== 'function') return false;
    const alarm = this._hass.states[state.sources.fault];
    if (state.sources.fault && (alarm?.attributes?.assumed_state || binary(alarm) !== false)) return false;
    if (state.calibration) {
      if (!['on', 'off'].includes(state.calibration) || !this._hasCalibrationButton(state)) return false;
      if (state.health === 'ok' && state.reason === 'ok') return true;
      if (state.calibration === 'on') return false;
      if (state.health === 'recovering' && ['uncalibrated', 'recovering'].includes(state.reason)) return true;
    }
    // Older servers only offered the control in response to a confirmed fault.
    return state.health === 'attention' && ['uncalibrated', 'setup'].includes(state.reason);
  }

  _renderHealth(locale) {
    const trigger = this._icons.fault;
    const state = this._state;
    if (!state.health) {
      if (!this._healthMenu.hidden) this._closeDialMenu();
      trigger.removeAttribute('aria-controls');
      trigger.removeAttribute('aria-expanded');
      return;
    }
    const text = HEALTH_TEXT[locale];
    trigger.setAttribute('aria-controls', this._healthMenu.id);
    trigger.setAttribute('aria-expanded', String(!this._healthMenu.hidden));
    this._healthMenu.setAttribute('aria-label', text.title);
    this._healthMenu.dataset.health = state.health;
    const message = text[state.reason] || text.offline;
    if (this._healthStatus.textContent !== message) this._healthStatus.textContent = message;
    const visible = {
      details: !!this._hass.states[state.sources.fault],
      settings: !!(this._hass.user?.is_admin && state.room.entry_id),
      calibrate: !!state.calibration || this._canCalibrate(state),
    };
    visible.close = !Object.values(visible).some(Boolean);
    const focused = this.shadowRoot.activeElement;
    for (const button of this._healthButtons) {
      const action = button.dataset.healthAction;
      const label = action === 'close' ? AQARA_TEXT[locale].cancel : text.shortcuts[action];
      button.hidden = !visible[action];
      button.querySelector('span').textContent = label;
      let description = text[action] || label;
      if (action === 'calibrate') {
        const status = button.querySelector('small');
        status.hidden = !state.calibration;
        if (state.calibration) {
          button.dataset.calibration = state.calibration;
          status.textContent = text.calibration[state.calibration] || text.calibration.unknown;
          description = label + ' · ' + status.textContent;
        } else delete button.dataset.calibration;
      }
      button.setAttribute('aria-label', description);
    }
    // A live update can withdraw an action while its button has keyboard focus.
    if (!this._healthMenu.hidden && this._healthButtons.includes(focused) && focused.hidden)
      this._healthButtons.find((button) => !button.hidden)?.focus({ preventScroll: true });
  }

  _openCalibration() {
    const state = this._state;
    const canStart = this._canCalibrate(state);
    if ((!state?.calibration && !canStart) || this._healthDialog?.open) return;
    const locale = aqaraLocale(this._hass, this._config);
    const text = HEALTH_TEXT[locale];
    const popup = document.createElement('dialog');
    this._healthDialog = popup;
    popup.className = 'e1-health';
    const title = text.shortcuts.calibrate + ' · ' + this._name.textContent;
    popup.setAttribute('aria-label', title);
    const add = (tag, value) => {
      const el = document.createElement(tag);
      el.textContent = value;
      popup.append(el);
      return el;
    };
    add('h3', title);
    if (state.calibration) {
      const status = state.calibration === 'on' ? text.calibrated :
        state.calibration === 'off' ? text.uncalibrated : text.calibration_unknown;
      add('p', status);
    }
    add('small', state.climate);
    if (this._hass.user?.is_admin && state.member.calibration_button)
      add('small', state.member.calibration_button);
    const result = add('p', state.calibration && ['ok', 'uncalibrated', 'calibration_unknown'].includes(state.reason)
      ? '' : text[state.reason] || text.offline);
    result.setAttribute('role', 'status');
    if (canStart) {
      this._confirmCalibration(state, popup, text, add, result);
    } else {
      add('p', !this._hass.user?.is_admin ? text.admin : this._hasCalibrationButton(state) ? text.blocked : text.noButton);
    }
    add('button', canStart ? AQARA_TEXT[locale].cancel : text.close).onclick = () => popup.close();
    popup.onclose = () => {
      popup.remove();
      if (this._healthDialog === popup) this._healthDialog = null;
    };
    this.shadowRoot.append(popup);
    popup.showModal();
  }

  _confirmCalibration(state, popup, text, add, result) {
    const revision = state.member.calibration_revision;
    const mounted = document.createElement('input');
    mounted.type = 'checkbox';
    add('label', text.mounted).prepend(mounted);
    const run = add('button', text.start);
    run.dataset.run = '';
    run.disabled = true;
    mounted.onchange = () => { run.disabled = !mounted.checked; };
    run.onclick = async () => {
      if (!popup.open || !mounted.checked || mounted.disabled || !this._canCalibrate(this._state) ||
          this._state.room.entry_id !== state.room.entry_id ||
          this._state?.climate !== state.climate || revision !== this._state.member.calibration_revision) return;
      mounted.disabled = run.disabled = true;
      try {
        await this._hass.callWS({
          type: 'aqara_e1/calibrate', entry_id: state.room.entry_id, climate: state.climate,
          revision, mounted: true,
        });
        result.textContent = text.sent;
      } catch {
        result.textContent = text.error;
      }
    };
  }

  _openSchedule(protection = false) {
    const id = this._state?.room.entry_id;
    if (!this._hass.user?.is_admin || !id) {
      this._error = id ? 'admin' : 'cannot';
      this._render();
      return;
    }
    const section = protection ? '&room=1&step=4' : '';
    history.pushState(null, '', '/aqara-e1-schedule?entry_id=' + encodeURIComponent(id) + section);
    window.dispatchEvent(new CustomEvent('location-changed', { detail: { replace: false } }));
  }

  _clearSwitch(field) {
    clearTimeout(this._switches.get(field)?.timer);
    this._switches.delete(field);
  }

  async _toggleSwitch(field) {
    const state = this._state;
    if (!state || this._switches.has(field) || state.member[field + '_policy']) return;
    const entity = state.sources[field];
    const current = state.icons[field];
    if (field === 'schedule' && current !== true) {
      if (!state.room.has_intervals) {
        if (this._hass.user?.is_admin) this._openSchedule();
        else {
          this._error = 'create';
          this._render();
        }
        return;
      }
      if (!state.room.can_enable || current === null) {
        this._error = 'cannot';
        this._render();
        return;
      }
    }
    if (
      typeof current !== 'boolean' ||
      !entity?.startsWith('switch.') ||
      typeof this._hass.callService !== 'function'
    )
      return;
    // Only the role and registry reference follow a rename. Never queue a
    // second service call, and never write to a remembered entity ID.
    const pending = { ref: state.member[field + '_ref'], value: !current };
    const fail = () => {
      if (this._switches.get(field) !== pending) return;
      this._clearSwitch(field);
      this._error = 'switch_failed';
      this._render();
    };
    this._switches.set(field, pending);
    this._error = false;
    pending.timer = setTimeout(fail, CONFIRMATION_TIMEOUT);
    this._render();
    try {
      await this._hass.callService('switch', current ? 'turn_off' : 'turn_on', {}, { entity_id: entity });
    } catch {
      fail();
    }
  }

  _sync() {
    if (!this._hass || !this._config) return;
    const previous = this._state;
    this._state = aqaraState(this._hass, this._config, previous?.roomId);
    // The room switch disappears briefly during a reload. Keep the original
    // deadlines across that gap, but discard waits on a different room or E1.
    if (this._state) {
      const { room, roomId, member, climate } = this._state;
      const entry = room.entry_id ?? roomId;
      const valve = member.valve_ref;
      const owner = this._owner;
      if (owner && (owner.entry !== entry || owner.climate !== climate || owner.valve !== valve)) {
        this._resetTarget();
      }
      this._owner = { entry, climate, valve };
    }
    if (this._healthDialog?.open && (!this._state ||
        this._state.room.entry_id !== previous?.room.entry_id || this._state.reason !== previous?.reason ||
        this._state.calibration !== previous?.calibration ||
        this._state.member.calibration_button !== previous?.member.calibration_button ||
        this._state.member.calibration_revision !== previous?.member.calibration_revision ||
        this._canCalibrate(this._state) !== !!this._healthDialog.querySelector('[data-run]')))
      this._healthDialog.close();
    if (this._state?.roomId !== previous?.roomId) this._resetIcons();
    // Discard a pending choice if its target, preset or schedule context has changed.
    if (
      this._presetToConfirm &&
      (this._state.preset !== previous.preset ||
        this._state.mode !== previous.mode ||
        this._state.icons.window_open !== previous.icons.window_open ||
        this._state.icons.schedule !== previous.icons.schedule ||
        this._state.icons.sync_mode !== previous.icons.sync_mode)
    ) {
      this._closeDialMenu();
    }
    this._face.hidden = !this._state;
    if (!this._state) {
      this._cancelTurn();
      this._roundedTarget = undefined;
      // Keep the last submitted step and its original deadline across a room
      // reload only when _owner can identify the returning physical valve.
      if (!this._owner?.valve) this._clearPending();
      this._name.textContent = AQARA_TEXT[aqaraLocale(this._hass, this._config)].select;
      this._details.hidden = this._errorElement.hidden = true;
      return;
    }
    for (const [field, pending] of this._switches) {
      if (!this._state.sources[field]) continue;
      if (this._state.member[field + '_ref'] !== pending.ref || this._state.icons[field] === pending.value) {
        this._clearSwitch(field);
      }
    }
    if (this._pendingMode) {
      const { entity, field, value } = this._pendingMode;
      const confirmed = field === 'preset_mode' ? this._state.preset : this._state.mode;
      if (entity !== this._state.climate || confirmed === value) this._clearPendingMode();
    }
    const control = this._temperatureControl;
    if (this._drag && !sameTemperatureControl(this._drag.control, control)) this._cancelTurn();
    if (this._roundedTarget && (!sameTemperatureControl(this._roundedTarget.control, control) ||
        this._roundedTarget.control.target !== control.target)) this._roundedTarget = undefined;
    const pending = this._pending;
    if (pending) {
      if (!sameTemperatureControl(pending.control, control)) this._clearPending();
      // Reversing a step can request the very value still in HA's cache.
      // A room update or an unrelated attribute is not a setpoint report.
      else if (control.target !== pending.reported) {
        pending.reported = control.target;
        // HA may skip intermediate steps. Match the earliest occurrence so
        // the first 23.5 in 23.5 → 24 → 23.5 cannot confirm the correction.
        const index = pending.expected?.findIndex(value => matchesTemperature(control, value)) ?? -1;
        if (index >= 0) {
          // A report of 72 °F can mean 71.6 or 72.5. Keep the matching
          // command as the next step's origin until this valve's target changes.
          const value = pending.expected[index];
          if (control.e1Fahrenheit && value !== stepTarget(control, control.target, 0)) {
            this._roundedTarget = { control, value };
          }
          pending.expected.splice(0, index + 1);
          if (!pending.expected.length) this._clearPending();
        }
      }
    }
    this._render();
  }

  _renderIcons(text, labels) {
    const state = this._state;
    for (const [field, button] of Object.entries(this._icons)) {
      const value = state.icons[field];
      const calendar = field === 'schedule';
      const writable = SWITCH_FIELDS.has(field);
      const pending = this._switches.has(field);
      const available = !!this._hass.states[state.sources[field]];
      const hint = field === 'preset' ? text.choose_preset : writable ? text.toggle : text.info;
      const label = [text[field], labels[field]];
      const diagnostic = field === 'fault' && !!state.health;
      if (field === 'fault') button.dataset.health = state.health || '';
      const managed = writable && state.member[field + '_policy'];
      if (managed) label.push(HEALTH_TEXT[aqaraLocale(this._hass, this._config)].managed);
      if (field === 'preset') {
        button.dataset.preset = state.preset;
        button.toggleAttribute('data-waiting', state.waitingPreset);
      }
      if (field === 'battery') {
        button.dataset.level = state.charge;
        this._batteryFill.setAttribute('width', String(((state.percent ?? 0) * 30) / 100));
      }
      if (writable) {
        button.setAttribute('aria-busy', pending);
        if (value !== null) button.setAttribute('aria-pressed', value);
        else button.removeAttribute('aria-pressed');
      }
      button.toggleAttribute('data-active', value === true);
      button.toggleAttribute('data-unknown', value === null);
      const disabled =
        (field === 'preset' && !this._canChoosePreset) ||
        pending ||
        !!managed ||
        (!calendar && !diagnostic &&
          (!available || (writable && (value === null || typeof this._hass.callService !== 'function'))));
      button.setAttribute('aria-disabled', disabled);
      if (calendar) {
        button.dataset.phase = state.phase;
        if (!state.room.has_intervals && !value) label.push(text.create);
        else if (!state.room.can_enable && !value) label.push(text.cannot);
        else label.push(hint);
        if (this._hass.user?.is_admin) {
          button.setAttribute('aria-keyshortcuts', 'Shift+Enter');
          label.push(text.edit);
        } else button.removeAttribute('aria-keyshortcuts');
      } else if (!disabled && !(field === 'preset' && state.waitingPreset)) label.push(hint);
      const title = label.filter(Boolean).join(' · ');
      button.setAttribute('aria-label', title);
      if (this._hint === button) this._tooltip.textContent = title;
    }
  }

  _render() {
    if (!this._state) return;
    const state = this._state;
    const locale = aqaraLocale(this._hass, this._config);
    const text = AQARA_TEXT[locale];
    const changing = this._drag ?? this._pending;
    const displayed = changing?.value ?? state.setpoint;
    const unit = changing ? state.control.unit : state.unit;
    const off = state.off && !changing;
    const currentText = formattedTemp(state.current, state.currentUnit, locale);
    this._surface.toggleAttribute('data-transparent', this._config.transparent !== false);
    this._current.textContent = currentText;
    const svg = readout(displayed, unit, off);
    if (svg !== this._lastReadout) {
      this._lastReadout = svg;
      this._readout.innerHTML = svg;
    }
    const states = this._hass.states;
    const sensor = reported(states[state.sources.sensor]);
    const ventilation = reported(states[state.sources.ventilation]);
    const targetNotice = state.targetIssue ? text[state.targetIssue] : null;
    const labels = {
      setpoint: off
        ? [text.off, targetNotice].filter(Boolean).join(' · ')
        : targetNotice ?? formattedTemp(displayed, unit, locale),
      battery: text.charge[state.charge] ?? text.unknown,
      mean: currentText,
      preset: state.waitingPreset ? text.waitingPreset : text.presets[state.preset] ?? text.unknown,
      sensor: sensor === 'external' ? text.external : sensor === 'internal' ? text.internal : text.unknown,
      ventilation: Object.hasOwn(text.airing, ventilation) ? text.airing[ventilation] : text.unknown,
      fault: state.health ? HEALTH_TEXT[locale][state.reason] : undefined,
      schedule: text.phases[state.phase],
    };
    for (const [key, value] of Object.entries(state.icons)) {
      if (key === 'child_lock' || key === 'valve_detection') {
        const control = states[state.sources[key]];
        if (control?.attributes?.assumed_state && binary(control) !== null) labels[key] = text.unconfirmed;
      }
      labels[key] ??=
        value === null ? text.unknown : (text.status[key]?.[Number(value)] ?? (value ? text.on : text.off));
    }
    this._renderIcons(text, labels);
    this._renderPresets(text);
    this._renderHealth(locale);

    const configuredName = typeof this._config.name === 'string' ? this._config.name.trim() : '';
    const name = configuredName || states[state.climate]?.attributes?.friendly_name || state.climate;
    this._name.textContent = name;
    this._glass.setAttribute(
      'aria-label',
      [
        name,
        text.details,
        `${text.setpoint}: ${labels.setpoint}`,
        state.current !== null && `${text.mean}: ${currentText}`,
      ]
        .filter(Boolean)
        .join(', '),
    );
    this._glass.setAttribute('aria-expanded', this._detailsOpen);
    this._renderPower(text);
    this._ring.setAttribute('aria-label', text.setpoint);
    this._ring.toggleAttribute('data-turning', Boolean(this._drag));
    this._renderSlider(state.control, locale);
    this._details.hidden = !this._detailsOpen;
    this._details.toggleAttribute('data-transparent', this._config.hide_tile_background !== false);
    if (this._detailsOpen) {
      for (const [field, { row, label, value, button }] of Object.entries(this._rows)) {
        const entityId = state.sources[field];
        row.hidden = !entityId;
        if (row.hidden) continue;
        label.textContent = text[field];
        value.textContent = labels[field];
        button.hidden = !states[entityId];
        button.dataset.entityId = states[entityId] ? entityId : '';
      }
    }
    this._errorElement.hidden = !this._error;
    this._errorElement.textContent = text[this._error] ?? '';
  }

  _renderPower(text) {
    const heating = this._state.mode === 'heat';
    this._power.setAttribute('aria-label', text.heating);
    this._power.setAttribute('aria-pressed', heating);
    this._power.title = this._state.power ? (heating ? text.heat_off : text.heat_on) : text.heating;
    this._power.disabled = !this._state.power || typeof this._hass.callService !== 'function';
    this._power.setAttribute('aria-disabled', !this._canToggleHeating);
    this._power.setAttribute('aria-busy', this._pendingMode?.field === 'hvac_mode');
  }

  _renderSlider(control, locale) {
    const enabled = Boolean(this._temperatureControl && typeof this._hass.callService === 'function');
    this._ring.setAttribute('aria-disabled', !enabled);
    this._ring.tabIndex = enabled ? 0 : -1;
    const value = this._drag?.value ?? this._pending?.value ?? control?.target;
    // Keep the marker within a 270° arc so the minimum and maximum have distinct positions.
    const ratio = control
      ? Math.max(0, Math.min(1, (value - control.min) / (control.max - control.min)))
      : 0.5;
    this._ring.style.setProperty('--turn', `${ratio * 270 - 135}deg`);
    const attributes = {
      'aria-valuemin': control?.min,
      'aria-valuemax': control?.max,
      'aria-valuenow': value,
      'aria-valuetext': enabled ? formattedTemp(value, control.unit, locale) : undefined,
    };
    for (const [key, content] of Object.entries(attributes)) {
      if (content === undefined) this._ring.removeAttribute(key);
      else this._ring.setAttribute(key, content);
    }
  }

  _stepBase(control) {
    // A turn out and back to a rounded target must not send a correction.
    return this._pending?.value ?? this._roundedTarget?.value ??
      (control.e1Fahrenheit ? stepTarget(control, control.target, 0) : control.target);
  }

  _startTurn(event) {
    const control = this._temperatureControl;
    if (
      !control ||
      this._drag ||
      this._pending?.sending ||
      event.button !== 0 ||
      !event.isPrimary ||
      typeof this._hass.callService !== 'function'
    )
      return;
    const { left, top, width, height } = this._ring.getBoundingClientRect();
    const x = left + width / 2,
      y = top + height / 2;
    const base = this._stepBase(control);
    this._ring.setPointerCapture(event.pointerId);
    this._drag = {
      pointer: event.pointerId,
      control,
      x,
      y,
      base,
      value: base,
      remainder: 0,
      deadZone: width * 0.18,
      angle: Math.atan2(event.clientY - y, event.clientX - x),
    };
    this._error = false;
    this._render();
  }

  _turn(event) {
    const drag = this._drag;
    if (!drag || drag.pointer !== event.pointerId) return;
    const x = event.clientX - drag.x,
      y = event.clientY - drag.y;
    if (Math.hypot(x, y) < drag.deadZone) {
      drag.angle = null;
      return;
    }
    const angle = Math.atan2(y, x);
    const delta = drag.angle === null ? 0 : angleDelta(drag.angle, angle);
    drag.angle = angle;
    drag.remainder += delta;
    const steps = Math.trunc(drag.remainder / RADIANS_PER_STEP);
    if (steps) {
      drag.remainder -= steps * RADIANS_PER_STEP;
      drag.value = stepTarget(drag.control, drag.value, steps);
    }
    this._render();
  }

  _finishTurn(event) {
    const drag = this._drag;
    if (!drag || drag.pointer !== event.pointerId) return;
    if (event.type !== 'pointerup') {
      this._cancelTurn();
      this._render();
      return;
    }
    this._drag = undefined;
    if (this._ring.hasPointerCapture(drag.pointer)) this._ring.releasePointerCapture(drag.pointer);
    if (drag.value !== drag.base) void this._commitTemperature(drag.value);
    else this._render();
  }

  _cancelTurn() {
    if (!this._drag) return;
    const { pointer } = this._drag;
    this._drag = undefined;
    if (this._ring.hasPointerCapture(pointer)) this._ring.releasePointerCapture(pointer);
  }

  _adjustWithKey(event) {
    const control = this._temperatureControl;
    if (!control || this._pending?.sending || event.repeat || this._drag) return;
    const increments = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, PageUp: 5, PageDown: -5 };
    const steps = Object.hasOwn(increments, event.key) ? increments[event.key] : 0;
    if (!steps && event.key !== 'Home' && event.key !== 'End') return;
    event.preventDefault();
    const value = stepTarget(control, this._stepBase(control), steps || 0);
    const next = event.key === 'Home' ? control.min : event.key === 'End' ? control.max : value;
    void this._commitTemperature(next);
  }

  _clearPending() {
    clearTimeout(this._pending?.timer);
    this._pending = undefined;
  }

  _clearPendingMode() {
    clearTimeout(this._pendingMode?.timer);
    this._pendingMode = undefined;
  }

  _toggleHeating() {
    if (this._canToggleHeating) {
      void this._sendMode('hvac_mode', this._state.power.mode === 'heat' ? 'off' : 'heat');
    }
  }

  async _sendMode(field, value) {
    const entity = this._state.climate;
    const pending = { entity, field, value };
    const fail = () => {
      if (this._pendingMode !== pending) return;
      this._clearPendingMode();
      this._error = field === 'preset_mode' ? 'preset_failed' : 'power_failed';
      this._render();
    };
    this._pendingMode = pending;
    this._error = false;
    pending.timer = setTimeout(fail, MODE_CONFIRMATION_TIMEOUT);
    this._render();
    try {
      await this._hass.callService('climate', 'set_' + field, { [field]: value }, { entity_id: entity });
    } catch {
      fail();
    }
  }

  _trackTemperature(pending) {
    this._clearPending();
    this._pending = pending;
    pending.timer = setTimeout(() => {
      if (this._pending !== pending) return;
      this._clearPending();
      // Coalesced replies may leave HA at the requested value throughout.
      // Release the wait at the original deadline, without retrying.
      if (pending.sending || !matchesTemperature(this._temperatureControl, pending.value)) this._error = 'failed';
      this._render();
    }, pending.deadline - performance.now());
  }

  async _commitTemperature(value) {
    const control = this._temperatureControl;
    if (!control || this._pending?.sending || typeof this._hass.callService !== 'function') {
      this._render();
      return;
    }
    const target = Math.max(control.min, Math.min(control.max, value));
    if (target === this._stepBase(control)) {
      this._render();
      return;
    }
    const previous = this._pending;
    const expected = previous ? previous.expected : [];
    // A report, timeout or target change can retire this request before
    // callService resolves. Only the current request may block the dial.
    const pending = {
      control,
      deadline: performance.now() + CONFIRMATION_TIMEOUT,
      value: target,
      reported: control.target,
      sending: true,
      // On overflow, wait for the deadline instead of guessing which
      // occurrence was acknowledged. These are reports to match, never retries.
      expected: expected && expected.length < MAX_PENDING_TARGETS ? [...expected, target] : null,
    };
    this._trackTemperature(pending);
    this._error = false;
    this._render();
    try {
      await this._hass.callService(
        'climate',
        'set_temperature',
        { temperature: pending.value },
        { entity_id: control.entity },
      );
      pending.sending = false;
    } catch {
      if (this._pending !== pending) return;
      // Drop only the rejected step. Earlier reports may have arrived while
      // this call was in flight. Never revive a confirmed or expired target.
      pending.expected?.pop();
      if (previous && pending.expected?.length !== 0 && previous.deadline > performance.now()) {
        previous.reported = pending.reported;
        previous.expected = pending.expected;
        this._trackTemperature(previous);
      } else {
        this._clearPending();
      }
      this._error = 'failed';
      this._render();
    }
  }
}

class AqaraE1Editor extends HTMLElement {
  setConfig(config) {
    this._config = config;
    this._render();
  }
  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _build() {
    this._general = document.createElement('ha-form');
    this._general.style.marginBottom = '12px';
    this._empty = document.createElement('p');
    this.append(this._general, this._empty);
    this._general.addEventListener('value-changed', (event) => {
      const data = event.detail?.value;
      if (!data) return;
      const config = { ...this._config };
      for (const key of ['name', 'climate_entity']) {
        if (!Object.hasOwn(data, key)) continue;
        const value = data[key];
        if (typeof value === 'string' && value.trim()) config[key] = value;
        else delete config[key];
      }
      if (Object.hasOwn(data, 'illustration_size')) {
        const size = normalizeIllustrationSize(data.illustration_size);
        if (size === 100) delete config.illustration_size;
        else config.illustration_size = size;
      }
      for (const key of ['transparent', 'hide_tile_background', 'hide_auto']) {
        if (typeof data[key] === 'boolean') config[key] = data[key];
      }
      this._config = config;
      this._render();
      this.dispatchEvent(
        new CustomEvent('config-changed', {
          detail: { config },
          bubbles: true,
          composed: true,
        }),
      );
    });
  }

  _render() {
    if (!this._config || !this._hass) return;
    if (!this._general) this._build();
    const locale = aqaraLocale(this._hass, this._config);
    const text = AQARA_TEXT[locale];
    this._general.hass = this._hass;
    const climates = managedThermostats(this._hass);
    const signature = climates.join(',');
    if (this._renderedConfig === this._config && this._locale === locale && this._signature === signature)
      return;
    this._renderedConfig = this._config;
    this._locale = locale;
    this._empty.textContent = text.select;
    this._empty.hidden = climates.length > 0;
    this._general.style.display = climates.length ? 'block' : 'none';
    if (this._signature !== signature) {
      this._signature = signature;
      this._general.schema = [
        {
          name: 'climate_entity',
          required: true,
          selector: { entity: { filter: { domain: 'climate' }, include_entities: climates } },
        },
        { name: 'name', selector: { text: {} } },
        { name: 'hide_auto', selector: { boolean: {} } },
        {
          name: 'illustration_size',
          selector: { number: { min: 30, max: 300, step: 5, mode: 'slider', unit_of_measurement: '%' } },
        },
        { name: 'transparent', selector: { boolean: {} } },
        { name: 'hide_tile_background', selector: { boolean: {} } },
      ];
    }
    this._general.computeLabel = ({ name }) => (name === 'climate_entity' ? text.climate : text[name]);
    this._general.data = {
      name: this._config.name,
      illustration_size: normalizeIllustrationSize(this._config.illustration_size),
      climate_entity: this._config.climate_entity,
      hide_auto: this._config.hide_auto === true,
      transparent: this._config.transparent !== false,
      hide_tile_background: this._config.hide_tile_background !== false,
    };
  }
}

if (!customElements.get(AQARA_CARD)) customElements.define(AQARA_CARD, AqaraE1Card);
if (!customElements.get(AQARA_CARD + '-editor')) customElements.define(AQARA_CARD + '-editor', AqaraE1Editor);

window.customCards ??= [];
if (!window.customCards.some((card) => card.type === AQARA_CARD)) {
  window.customCards.push({ type: AQARA_CARD, name: 'Aqara E1 Thermostat', preview: true });
}
