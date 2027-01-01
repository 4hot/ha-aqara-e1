// Local Home Assistant panel. Only the server-side scheduler sends commands to E1s.
const PANEL = "aqara-e1-schedule";
const VERSION = encodeURIComponent(new URL(import.meta.url).searchParams.get("v") || "1");
const STEP = 15; // minutes
const MESSAGES = {
  en: {
    title: "Heating schedule",
    back: "Aqara E1 settings",
    loading: "Loading schedule…",
    enabled: "Home Assistant · On",
    disabled: "Home Assistant · Off",
    toggle: "Use the Home Assistant heating schedule",
    days: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    short: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    weekday: "Day of the week",
    graph: "Target temperatures",
    time: "Time to preview",
    manual: "Manual",
    automatic: "Scheduled",
    until: "until",
    midnight: "until midnight",
    intervals: "Intervals",
    copy: "Copy day",
    destination: "Choose days",
    cancel: "Cancel",
    replace: "Replace",
    replacing: "Existing intervals will be replaced for",
    start: "Start",
    end: "End",
    temperature: "Temperature",
    minus: "Decrease",
    plus: "Increase",
    remove: "Remove interval",
    add: "Add interval",
    full: "Day is full",
    empty: "Manual control all day",
    outside: "Outside intervals",
    last: "Last manual setting",
    unknown: "Unknown",
    preview: "Show in graph",
    localTime: "Home Assistant time",
    behavior:
      "Keep Schedule on the E1 off when using Home Assistant. The schedule applies only in Heat and Manual. Turning the dial overrides it until the next interval. Ventilation pauses it.",
    native: "Saving turns off Schedule on the E1. Stored intervals are kept.",
    offline: "MQTT is disconnected. Reload when the connection is restored.",
    noSwitch: "Schedule entity not found. Check the device’s MQTT entities.",
    noState: "Schedule state unavailable. Check the thermostat connection.",
    noClimate: "Wait for a live thermostat report before saving an enabled schedule.",
    unavailable: "The integration is temporarily unavailable. Reload to try again.",
    missing: "Add at least one interval to the week to enable the schedule.",
    save: "Save",
    saving: "Saving…",
    saved: "Schedule saved",
    dirty: "Unsaved changes",
    discard: "Discard unsaved changes?",
    reload: "Reload",
    failure: "Could not reach Home Assistant. Check the connection and try again.",
    conflict: "Settings have changed. Reload before editing again.",
    unauthorized: "Administrator access is required.",
    invalid_schedule: "Check interval times and temperatures.",
    native_active: "Could not confirm that Schedule is off on every E1. Check the devices.",
    saveFailed: "Room schedule not saved",
    checkNative: "Check Schedule on each E1 before trying again. Your edits are still here.",
    outcomes: {
      restored: "Schedule turned back on",
      unconfirmed: "Could not confirm that Schedule turned off",
      restore_failed: "Could not confirm that Schedule turned back on. Check it manually.",
      unchanged: "Schedule was already off",
      changed: "Schedule changed during the save. Left as is.",
      unavailable: "Check the connection and the assigned thermostat",
    },
    not_found: "Room not found. Open the schedule from the Aqara E1 settings.",
  },
  ru: {
    title: "График отопления",
    back: "Настройки Aqara E1",
    loading: "Загрузка графика…",
    enabled: "Home Assistant · Вкл.",
    disabled: "Home Assistant · Выкл.",
    toggle: "Использовать график отопления Home Assistant",
    days: ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"],
    short: ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"],
    weekday: "День недели",
    graph: "Заданная температура",
    time: "Время для просмотра графика",
    manual: "Вручную",
    automatic: "По графику",
    until: "до",
    midnight: "до конца дня",
    intervals: "Интервалы",
    copy: "Копировать день",
    destination: "Выберите дни",
    cancel: "Отмена",
    replace: "Заменить",
    replacing: "Будут заменены интервалы за",
    start: "Начало",
    end: "Конец",
    temperature: "Температура",
    minus: "Уменьшить",
    plus: "Увеличить",
    remove: "Удалить интервал",
    add: "Добавить интервал",
    full: "Весь день занят",
    empty: "Весь день в ручном режиме",
    outside: "В остальное время",
    last: "Последняя ручная настройка",
    unknown: "Нет данных",
    preview: "Показать на графике",
    localTime: "Время Home Assistant",
    behavior:
      "Для графика Home Assistant оставьте Schedule на E1 выключенным. Отопление должно работать в ручном режиме. Поворот ручки имеет приоритет до следующего интервала. При проветривании график приостанавливается.",
    native:
      "При сохранении Home Assistant выключит Schedule на E1. Заданные в термостате интервалы сохранятся.",
    offline: "Нет связи с MQTT. После восстановления связи обновите данные.",
    noSwitch: "Объект Schedule не найден. Проверьте список объектов устройства в MQTT.",
    noState: "Состояние Schedule недоступно. Проверьте связь с термостатом.",
    noClimate: "Чтобы сохранить включённый график, дождитесь свежих данных от термостата.",
    unavailable: "Интеграция временно недоступна. Обновите данные.",
    missing: "Чтобы включить график, добавьте хотя бы один интервал на неделю.",
    save: "Сохранить",
    saving: "Сохранение…",
    saved: "График сохранён",
    dirty: "Есть несохранённые изменения",
    discard: "Отменить несохранённые изменения?",
    reload: "Обновить",
    failure: "Не удалось связаться с Home Assistant. Проверьте подключение и повторите попытку.",
    conflict: "Настройки изменились. Обновите данные перед редактированием.",
    unauthorized: "Требуются права администратора.",
    invalid_schedule: "Проверьте время интервалов и температуру.",
    native_active: "Не удалось подтвердить отключение Schedule на всех E1. Проверьте термостаты.",
    saveFailed: "График комнаты не сохранён",
    checkNative: "Проверьте Schedule на каждом E1 и повторите попытку. Ваши правки остались в редакторе.",
    outcomes: {
      restored: "Schedule снова включён",
      unconfirmed: "Нет подтверждения отключения Schedule",
      restore_failed: "Нет подтверждения повторного включения Schedule. Проверьте вручную.",
      unchanged: "Schedule уже был выключен",
      changed: "При сохранении состояние Schedule изменилось. Оставлено как есть.",
      unavailable: "Проверьте связь и привязку термостата",
    },
    not_found: "Комната не найдена. Откройте график через настройки Aqara E1.",
  },
  uk: {
    title: "Графік опалення",
    back: "Налаштування Aqara E1",
    loading: "Завантаження графіка…",
    enabled: "Home Assistant · Увімк.",
    disabled: "Home Assistant · Вимк.",
    toggle: "Використовувати графік опалення Home Assistant",
    days: ["Понеділок", "Вівторок", "Середа", "Четвер", "П’ятниця", "Субота", "Неділя"],
    short: ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"],
    weekday: "День тижня",
    graph: "Задана температура",
    time: "Час для перегляду графіка",
    manual: "Вручну",
    automatic: "За графіком",
    until: "до",
    midnight: "до кінця дня",
    intervals: "Інтервали",
    copy: "Копіювати день",
    destination: "Виберіть дні",
    cancel: "Скасувати",
    replace: "Замінити",
    replacing: "Буде замінено інтервали за",
    start: "Початок",
    end: "Кінець",
    temperature: "Температура",
    minus: "Зменшити",
    plus: "Збільшити",
    remove: "Видалити інтервал",
    add: "Додати інтервал",
    full: "Увесь день зайнятий",
    empty: "Увесь день у ручному режимі",
    outside: "Решту часу",
    last: "Останнє ручне налаштування",
    unknown: "Немає даних",
    preview: "Показати на графіку",
    localTime: "Час Home Assistant",
    behavior:
      "Для графіка Home Assistant залиште Schedule на E1 вимкненим. Опалення має працювати в ручному режимі. Поворот ручки має пріоритет до наступного інтервалу. Під час провітрювання графік призупиняється.",
    native:
      "Після збереження Home Assistant вимкне Schedule на E1. Задані в термостаті інтервали збережуться.",
    offline: "Немає зв’язку з MQTT. Після відновлення зв’язку оновіть дані.",
    noSwitch: "Сутність Schedule не знайдено. Перевірте перелік сутностей пристрою в MQTT.",
    noState: "Стан Schedule недоступний. Перевірте зв’язок із термостатом.",
    noClimate: "Щоб зберегти ввімкнений графік, дочекайтеся свіжих даних від термостата.",
    unavailable: "Інтеграція тимчасово недоступна. Оновіть дані.",
    missing: "Щоб увімкнути графік, додайте хоча б один інтервал на тиждень.",
    save: "Зберегти",
    saving: "Збереження…",
    saved: "Графік збережено",
    dirty: "Є незбережені зміни",
    discard: "Скасувати незбережені зміни?",
    reload: "Оновити",
    failure: "Не вдалося зв’язатися з Home Assistant. Перевірте підключення та повторіть спробу.",
    conflict: "Налаштування змінилися. Оновіть дані перед редагуванням.",
    unauthorized: "Потрібні права адміністратора.",
    invalid_schedule: "Перевірте час інтервалів і температуру.",
    native_active: "Не вдалося підтвердити вимкнення Schedule на всіх E1. Перевірте термостати.",
    saveFailed: "Графік кімнати не збережено",
    checkNative: "Перевірте Schedule на кожному E1 і повторіть спробу. Ваші зміни залишилися в редакторі.",
    outcomes: {
      restored: "Schedule знову ввімкнено",
      unconfirmed: "Немає підтвердження вимкнення Schedule",
      restore_failed: "Немає підтвердження повторного ввімкнення Schedule. Перевірте вручну.",
      unchanged: "Schedule вже було вимкнено",
      changed: "Під час збереження стан Schedule змінився. Залишено як є.",
      unavailable: "Перевірте зв’язок і прив’язку термостата",
    },
    not_found: "Кімнату не знайдено. Відкрийте графік у налаштуваннях Aqara E1.",
  },
};

const STYLES = /* css */ `
  :host {
    display: block;
    height: 100%;
    overflow: auto;
    font: 14px/1.45 var(--paper-font-body1_-_font-family, Roboto, sans-serif);
    font-variant-numeric: tabular-nums;
    background: var(--primary-background-color, light-dark(#f5f7fa, #121619));
    color-scheme: light dark;
    container-type: inline-size;
    --paper: var(--card-background-color, light-dark(#fff, #1d2226));
    --ink: var(--primary-text-color, light-dark(#17242d, #f0f3f6));
    --hint: var(--secondary-text-color, light-dark(#546570, #b1bfc9));
    --hair: var(--divider-color, light-dark(#dae2e7, #39454e));
    --control: color-mix(in srgb, var(--ink) 6%, var(--paper));
    --mild: color-mix(in srgb, var(--ink) 4%, var(--paper));
    --ha: light-dark(#006c9d, #71ccff);
    --fill: light-dark(#0079b0, #80d2ff);
    --onfill: light-dark(#fff, #062b41);
    --soft: light-dark(#dff2fd, #153f56);
    --warm: light-dark(#a94506, #ffae73);
    --line: light-dark(#e86b18, #ffa461);
    --error: var(--error-color, light-dark(#ac272c, #ff9a99));
    --shadow: light-dark(#1c3e5714, #0003);
  }
  * {
    box-sizing: border-box;
  }
  [hidden] {
    display: none !important;
  }
  main {
    max-width: 706px;
    margin: auto;
    padding: 8px 14px 36px;
    color: var(--ink);
  }
  a {
    color: var(--ha);
    font-weight: 500;
    text-decoration: none;
    min-height: 48px;
    display: inline-flex;
    gap: 8px;
    align-items: center;
  }
  article {
    padding: 22px 24px 18px;
    border-radius: 22px;
    background: var(--paper);
    border: 1px solid var(--hair);
    box-shadow: 0 6px 26px var(--shadow);
  }
  .body {
    border: 0;
    min-width: 0;
    padding: 0;
    margin: 0;
  }
  button,
  select,
  label.toggle,
  input[type="checkbox"] {
    cursor: pointer;
  }
  :disabled {
    opacity: 0.6;
    cursor: default;
  }
  header > div {
    min-width: 0;
  }
  #e1-room {
    overflow-wrap: anywhere;
  }
  #e1-navigation {
    flex-wrap: wrap;
  }
  #e1-members {
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: 5px;
  }
  #e1-members button {
    white-space: normal;
    overflow-wrap: anywhere;
    min-height: 36px;
    background: var(--control);
  }
  #e1-members button[aria-pressed="true"] {
    background: var(--soft);
    color: var(--ha);
    font-weight: 600;
  }
  #e1-members strong {
    overflow-wrap: anywhere;
  }
  #e1-members :only-child {
    color: var(--ink);
  }
  #e1-warning {
    padding: 10px 12px;
    margin: 0 0 14px;
    border-radius: 11px;
    overflow-wrap: anywhere;
    color: var(--warm);
    background: color-mix(in srgb, var(--line) 10%, var(--paper));
  }
  #e1-error {
    color: var(--error);
    margin: 12px 0;
    overflow-wrap: anywhere;
  }
  #e1-error dl {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 2fr);
    gap: 8px 12px;
    margin: 8px 0;
    padding: 10px 12px;
    border-radius: 11px;
    background: var(--mild);
    color: var(--ink);
  }
  #e1-error dt {
    font-weight: 600;
  }
  #e1-error dd {
    margin: 0;
    color: var(--warm);
  }
  #e1-error dd.confirmed {
    color: var(--ink);
  }
  #e1-error .advice {
    color: var(--ink);
  }
  #e1-behavior {
    margin-bottom: 14px;
  }
  #e1-status {
    overflow-wrap: anywhere;
  }
  footer {
    flex-wrap: wrap;
  }
  footer .actions {
    margin-left: auto;
  }
  .manual {
    flex-wrap: wrap;
  }
  .manual > div {
    max-width: 100%;
  }
  @container (max-width:475px) {
    main {
      padding: 0 5px 24px;
    }
    #e1-navigation {
      padding: 0 6px;
      gap: 6px;
    }
    .manual {
      align-items: flex-start;
    }
    #e1-members {
      justify-content: flex-start;
    }
  }
  :is(button, input, select) {
    font: inherit;
    font-variant-numeric: inherit;
    margin: 0;
    color: inherit;
  }
  button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 7px;
    background: none;
    color: var(--ha);
    border: 0;
    min-height: 44px;
    padding: 0 9px;
    border-radius: 11px;
    font-weight: 550;
  }
  button:not(:disabled):hover {
    background: var(--soft);
  }
  :is(button, select):disabled {
    opacity: 0.46;
  }
  svg {
    display: block;
    flex: none;
  }
  .eico {
    width: 19px;
    height: 19px;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.75;
    stroke-linejoin: round;
    stroke-linecap: round;
  }
  :is(h1, h2) {
    color: var(--ink);
    margin: 0;
    font-family: inherit;
    letter-spacing: -0.3px;
    font-weight: 600;
  }
  h1 {
    font-size: 21px;
    line-height: 1.24;
  }
  h2 {
    font-size: 16px;
  }
  .sub {
    font-size: 13px;
    color: var(--hint);
  }
  .flex {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .apart {
    justify-content: space-between;
  }
  .brand {
    width: 46px;
    height: 46px;
    object-fit: contain;
    margin-right: 2px;
  }
  header .sub {
    margin-top: 3px;
  }
  .toggle {
    margin-left: auto;
    display: flex;
    align-items: center;
    min-height: 44px;
    gap: 9px;
    font-size: 13px;
    white-space: nowrap;
    color: var(--hint);
  }
  .toggle input {
    appearance: none;
    width: 45px;
    height: 27px;
    padding: 3px;
    border: none;
    border-radius: 20px;
    background: var(--hint);
    transition: background 0.16s;
    flex: none;
  }
  .toggle input:after {
    content: "";
    display: block;
    width: 21px;
    height: 21px;
    background: var(--paper);
    border-radius: 50%;
    transition: transform 0.16s;
  }
  .toggle input:checked {
    background: var(--fill);
  }
  .toggle input:checked:after {
    transform: translateX(18px);
    background: var(--onfill);
  }
  .week {
    display: grid;
    grid-template-columns: repeat(7, minmax(0, 1fr));
    gap: 6px;
    margin: 21px 0 15px;
  }
  .week button {
    position: relative;
    min-height: 44px;
    padding: 0;
    font-size: 15px;
    font-weight: 500;
    color: var(--hint);
    background: var(--control);
  }
  .week button[data-has="1"]:after {
    content: "";
    position: absolute;
    bottom: 4px;
    background: var(--line);
    width: 5px;
    height: 5px;
    border-radius: 100%;
  }
  .week button[aria-pressed="true"] {
    background: var(--fill);
    color: var(--onfill);
    font-weight: 650;
  }
  .week button[aria-pressed="true"]:after {
    background: var(--onfill);
  }
  .preview {
    padding: 14px 16px 10px;
    background: var(--mild);
    border-radius: 15px;
  }
  .moment {
    display: flex;
    align-items: baseline;
    gap: 7px;
    flex-wrap: wrap;
    line-height: 1.3;
  }
  .moment .when {
    font-size: 15px;
    font-weight: 600;
  }
  .moment strong {
    margin-left: auto;
    font-size: 17px;
    font-weight: 650;
  }
  .moment [data-auto="1"] {
    color: var(--warm);
  }
  .moment .sub {
    font-size: 13px;
  }
  .graph {
    position: relative;
    height: 120px;
    margin-top: 5px;
  }
  .plot {
    width: 100%;
    height: 100%;
    overflow: visible;
  }
  .scrub {
    position: absolute;
    inset: 0;
    appearance: none;
    opacity: 0;
    display: block;
    padding: 0;
    width: 100%;
    height: 100%;
    cursor: ew-resize;
  }
  .scrub::-webkit-slider-thumb {
    appearance: none;
    width: 1px;
    height: 1px;
  }
  .scrub::-moz-range-thumb {
    width: 1px;
    height: 1px;
    border: none;
  }
  .graph:has(input:focus-visible) {
    outline: 2px solid var(--ha);
    outline-offset: 3px;
    border-radius: 6px;
  }
  .fieldhead {
    margin: 14px 0 3px;
    gap: 3px;
  }
  .fieldhead button {
    padding-right: 3px;
    font-size: 13px;
  }
  .inputs {
    display: grid;
    align-items: center;
    grid-template-columns: minmax(0, 1fr) 16px minmax(0, 1fr) minmax(125px, 1.35fr) 40px;
    gap: 10px;
  }
  .headings {
    font-size: 12px;
    color: var(--hint);
    margin-bottom: 5px;
    text-align: center;
  }
  .row {
    margin-bottom: 9px;
  }
  .clock {
    display: flex;
    position: relative;
    align-items: center;
    justify-content: center;
  }
  .clock svg {
    pointer-events: none;
    position: absolute;
    right: 12px;
    color: var(--hint);
    width: 16px;
    height: 16px;
  }
  .clock select {
    width: 100%;
    text-align: center;
    text-align-last: center;
    padding: 0 24px 0 8px;
    appearance: none;
    background: var(--control);
    border: 1px solid transparent;
    border-radius: 11px;
    height: 44px;
    font-size: 16px;
    font-weight: 500;
  }
  .clock select:hover {
    border-color: var(--ha);
  }
  .row .sep {
    color: var(--hint);
    text-align: center;
  }
  .row .trash {
    color: var(--hint);
    padding: 0;
    width: 100%;
  }
  .row .trash:hover {
    color: var(--error);
    background: var(--control);
  }
  .step {
    display: grid;
    grid-template-columns: 42px minmax(0, 1fr) 42px;
    align-items: center;
    height: 44px;
    color: var(--warm);
    background: color-mix(in srgb, var(--line) 10%, var(--paper));
    border-radius: 11px;
  }
  .step output {
    text-align: center;
    font-weight: 600;
    font-size: 16px;
    white-space: nowrap;
  }
  .step button {
    height: 100%;
    min-height: 0;
    padding: 0;
    color: inherit;
  }
  .step button:hover {
    background: color-mix(in srgb, currentColor 10%, transparent);
  }
  .step svg {
    width: 17px;
    height: 17px;
    stroke-width: 2;
  }
  .empty {
    color: var(--hint);
    background: var(--mild);
    border-radius: 12px;
    text-align: center;
    padding: 21px 0;
    margin-bottom: 8px;
  }
  .add {
    width: 100%;
    background: var(--soft);
    min-height: 42px;
  }
  .add:hover {
    background: color-mix(in srgb, var(--soft) 80%, var(--ha));
  }
  .manual {
    padding: 16px 0;
    gap: 12px;
  }
  .manual strong {
    display: block;
    font-weight: 550;
    font-size: 15px;
    margin-bottom: 2px;
  }
  .manual .hand {
    width: 22px;
    height: 22px;
    color: var(--hint);
  }
  footer {
    border-top: 1px solid var(--hair);
    padding-top: 15px;
  }
  button.primary {
    padding: 0 21px;
    color: var(--onfill);
    background: var(--fill);
    border-radius: 22px;
    min-height: 42px;
  }
  button.primary:hover {
    background: var(--ha);
  }
  .copybox {
    background: var(--mild);
    border-radius: 14px;
    padding: 14px;
    margin: 4px 0 12px;
  }
  .copybox .week {
    margin: 12px 0;
  }
  .copybox .week button[aria-pressed="false"] {
    background: var(--paper);
  }
  .copybox .sub {
    margin: 0 0 8px;
  }
  .copybox .flex {
    justify-content: flex-end;
    gap: 5px;
  }
  @container (max-width:530px) {
    article {
      padding: 17px 15px 14px;
      border-radius: 18px;
    }
    .week {
      gap: 4px;
      margin: 17px 0 12px;
    }
    header.flex {
      flex-wrap: wrap;
      row-gap: 6px;
    }
    header > div {
      flex: 1;
    }
    .toggle {
      width: 100%;
      justify-content: space-between;
    }
    .manual .hand {
      display: none;
    }
    .inputs {
      gap: 6px;
      grid-template-columns: minmax(0, 1fr) 8px minmax(0, 1fr) minmax(122px, 1.45fr) 35px;
    }
    .step {
      grid-template-columns: 34px minmax(0, 1fr) 34px;
    }
    .clock svg {
      display: none;
    }
    .clock select {
      padding: 0;
    }
    .preview {
      padding: 12px 11px 9px;
    }
    .moment .sub {
      flex: 0 0 100%;
      text-align: right;
    }
    .moment {
      gap: 1px;
    }
    .fieldhead {
      margin-top: 9px;
    }
    .copybox {
      padding: 9px;
    }
  }
  @container (max-width:395px) {
    article {
      padding: 14px 10px;
    }
    .brand {
      width: 35px;
      height: 35px;
      margin: 0;
    }
    header {
      gap: 7px;
    }
    h1 {
      font-size: 17px;
    }
    .week {
      gap: 2px;
    }
    .week button {
      font-size: 14px;
      border-radius: 9px;
    }
    .inputs {
      gap: 4px;
      grid-template-columns: 1fr 1fr minmax(110px, 1.7fr) 32px;
    }
    .inputs .sep {
      display: none;
    }
    .step {
      grid-template-columns: 30px minmax(0, 1fr) 30px;
    }
    .step output {
      font-size: 14px;
    }
    .manual strong {
      font-size: 14px;
    }
    .sub {
      font-size: 12px;
    }
    .fieldhead button {
      font-size: 12px;
      gap: 5px;
    }
    .copybox .week {
      gap: 1px;
    }
    .copybox .flex {
      flex-wrap: wrap;
    }
    .clock select {
      font-size: 15px;
    }
    .primary {
      padding: 0 16px;
    }
  }
  @container (max-width:310px) {
    .brand {
      display: none;
    }
    .inputs {
      grid-template-columns: 1fr 1fr minmax(105px, 1.65fr) 29px;
      gap: 3px;
    }
    .step {
      grid-template-columns: 28px minmax(0, 1fr) 28px;
    }
    .fieldhead button {
      padding: 0 5px;
    }
  }
`;

const icon = (path, cls = "") =>
  `<svg class="eico ${cls}" viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`;
const two = (n) => String(n).padStart(2, "0");
const time = (minutes) => two(Math.floor(minutes / 60)) + ":" + two(minutes % 60);
const midpoint = ([start, end]) => Math.floor((start + end) / 2);
const filled = (week) => week.some((day) => day.length > 0);

function button(label, content, action) {
  const b = document.createElement("button");
  b.type = "button";
  b.setAttribute("aria-label", label);
  if (typeof content === "string") b.textContent = content;
  else b.append(content);
  b.onclick = action;
  return b;
}

function iconButton(label, path, action) {
  const b = button(label, "", action);
  b.innerHTML = icon(path);
  return b;
}

// The only interpolation here is from the bundled dictionary and fixed icons.
// Titles, device names, errors and other HA values are added via textContent.
function layout(t) {
  return `
  <style>${STYLES}</style>
  <main>
    <div id="e1-navigation" class="flex apart">
      <a id="e1-back" href="/config/integrations/integration/aqara_e1">
        ${icon("M20 12H4m7-7-7 7 7 7")}${t.back}
      </a>
      <span class="sub" id="e1-zone"></span>
    </div>
    <article>
      <header class="flex">
        <img class="brand" alt="" src="/aqara_e1_static/icon.png?v=${VERSION}">
        <div>
          <h1 id="e1-title">${t.title}</h1>
          <div class="sub" id="e1-room"></div>
        </div>
        <label class="toggle" id="e1-toggle" hidden>
          <span id="e1-toggle-label"></span>
          <input id="e1-enabled" type="checkbox" role="switch" aria-label="${t.toggle}">
        </label>
      </header>
      <fieldset class="body" id="e1-body" hidden>
        <div id="e1-days" role="group" aria-label="${t.weekday}" class="week"></div>
        <section class="preview" aria-label="${t.graph}">
          <div class="moment">
            <span class="when" id="e1-when"></span>
            <strong id="e1-value"></strong><span class="sub" id="e1-until"></span>
          </div>
          <div class="graph">
            <svg id="e1-plot" class="plot" role="img"></svg>
            <input id="e1-clock" class="scrub" type="range" min="0" max="1439" step="1" aria-label="${t.time}">
          </div>
        </section>
        <div class="fieldhead flex apart">
          <h2>${t.intervals}</h2>
          <button id="e1-copy" aria-expanded="false" aria-controls="e1-copybox">
            ${icon("M10 8h9q2 0 2 2v9q0 2-2 2h-9q-2 0-2-2v-9q0-2 2-2ZM5 16q-2 0-2-2V5q0-2 2-2h9q2 0 2 2")}
            ${t.copy}
          </button>
        </div>
        <section class="copybox" id="e1-copybox" hidden>
          <div id="e1-copy-title"></div>
          <div id="e1-copy-days" class="week" role="group" aria-label="${t.destination}"></div>
          <div class="sub" id="e1-replace" role="status"></div>
          <div class="flex">
            <button id="e1-cancel">${t.cancel}</button>
            <button id="e1-apply" class="primary">${t.copy}</button>
          </div>
        </section>
        <div class="inputs headings" id="e1-headings">
          <span>${t.start}</span><span class="sep"></span><span>${t.end}</span><span>${t.temperature}</span>
        </div>
        <div id="e1-rows"></div>
        <button class="add" id="e1-add">${icon("M5 12h14M12 5v14")}<span>${t.add}</span></button>
        <div class="manual flex apart">
          <div class="flex">
            ${icon("M7.5 13V5.8a1.5 1.5 0 1 1 3 0V11m0-4V3.5a1.5 1.5 0 1 1 3 0V11m0-4.9a1.5 1.5 0 1 1 3 0v5.6m0-3.1a1.5 1.5 0 1 1 3 0v6.2c0 3.8-2.6 6.7-6.5 6.7h-1.6c-2.4 0-3.7-1-5.2-3.2l-3.3-5a1.6 1.6 0 0 1 2.4-2.1l2.2 1.8", "hand")}
            <div><strong>${t.outside}</strong><div class="sub">${t.last}</div></div>
          </div>
          <div id="e1-members" role="group" class="flex" aria-label="${t.preview}"></div>
        </div>
        <div class="sub" id="e1-behavior">${t.behavior}</div>
      </fieldset>
      <div id="e1-warning" role="status" hidden></div>
      <div id="e1-error" role="alert" hidden></div>
      <footer class="flex apart">
        <div id="e1-status" role="status" class="sub"></div>
        <div class="actions flex">
          <button id="e1-reload">${t.reload}</button>
          <button id="e1-save" class="primary">${t.save}</button>
        </div>
      </footer>
    </article>
  </main>`;
}

// Use a free two-hour gap after the last interval, then morning, then any gap.
function nextSlot(rows) {
  const gaps = [];
  let from = 0;
  for (const [a, b] of rows) {
    if (from < a) gaps.push([from, a]);
    from = b;
  }
  if (from < 1440) gaps.push([from, 1440]);
  if (!gaps.length) return null;
  const [a, b] =
    gaps.find(([a, b]) => a >= 480 && b - a >= 120) ??
    gaps.find(([a, b]) => a <= 480 && b >= 600) ??
    gaps.sort(([a, b], [c, d]) => d - c - (b - a))[0];
  const start = a <= 480 && b >= 600 ? 480 : a;
  return [start, Math.min(start + 120, b), 21];
}

function periods(rows, manual) {
  const result = [];
  let start = 0;
  for (const [a, b, t] of rows) {
    if (a > start) result.push({ a: start, b: a, t: manual, auto: false });
    result.push({ a, b, t, auto: true });
    start = b;
  }
  if (start < 1440) result.push({ a: start, b: 1440, t: manual, auto: false });
  return result;
}

// All room strings use the same language selection as the schedule.
const ROOM_TEXT = {
  en: {
    missing_controls:
      "Enable the climate, Sensor (select) and External temperature input (number) entities for each selected MQTT thermostat.",
    invalid_temperature:
      "Select at least one external temperature sensor. If a sensor changed, select it again.",
    invalid_windows: "Select up to five available window sensors. If a sensor changed, select it again.",
    duplicate: "Select each sensor and thermostat only once.",
    whole_minutes: "Enter a whole number of minutes.",
    already_configured:
      "A selected thermostat already belongs to a room. Remove it from this selection or edit its existing room.",
    replaced_thermostat:
      "Another E1 now uses a saved entity ID. Remove the old thermostat from this list, save, then reopen the settings and select the replacement.",
    reload_failed:
      "Settings saved, but the room is unavailable. Reload the data instead of creating another room.",
    room: "Room settings",
    create: "Create room",
    newRoom: "New room",
    sections: "All sections",
    titles: ["Thermostats", "Temperature", "Ventilation", "Heating schedule", "Protection and recovery"],
    loading: "Loading room…",
    saved: "Changes saved",
    clean: "All saved",
    back: "Back",
    next: "Next",
    close: "Close settings",
    stay: "Keep editing",
    leave: "Discard and exit",
    saveClose: "Save and close",
    saveQuestion: "Save changes?",
    abort: "Stop setup?",
    abortHint: "Your settings will be lost.",
    add: ["Add thermostat", "Add temperature sensor", "Add window sensor"],
    remove: "Remove",
    primary: "Primary",
    backup: "Backup",
    up: "Move up",
    down: "Move down",
    drag: "Drag to reorder",
    need: ["Choose at least one E1 thermostat.", "Choose at least one external temperature sensor."],
    missing: "Missing device",
    hidden:
      "These inputs are missing or have changed identity. Saving may change the room temperature or resume heating.",
    confirm_removal:
      "Remove these devices from the room? Unreachable E1s will keep their last settings. Check them manually. Heating may resume if the last window sensor is removed.",
    sync_temperature: "Sync target temperature",
    syncHint: "A dial change on any E1 applies to the whole room.",
    sync_mode: "Sync heating mode",
    modeHint: "Includes power, Manual, Away and Auto.",
    average: "Average",
    priority: "Backup",
    order: "Sensor priority",
    sensors: "Temperature sensors",
    first: "First available sensor",
    mean: "Average reading",
    fallback_delay: "Switch to internal sensor after",
    fallbackHint:
      "If all readings are lost, the delay starts. Automatic mode returns to the external sensor as soon as one reading is available.",
    minute: "min",
    second: "s",
    windows: "Window sensors",
    offAction: "Turn off",
    away: "Away",
    open: "Open",
    closed: "Closed",
    action: "When a window opens",
    open_delay: "Window stays open for",
    close_delay: "After all windows close",
    ventilationHint: "After the delay, the previous heating mode and temperature are restored.",
    noWindows: "Choose up to five window sensors to pause heating when a window opens.",
    active: "On",
    inactive: "Off",
    enabled: "Restore settings",
    restoreHint: "After a restart or battery change.",
    calibration_alerts: "Flag calibration problems",
    calibrationAlertsHint: "Show a red wrench and notify according to each thermostat’s settings. Missing readings use the recovery delay.",
    disabledHint: "Valve faults and calibration status are still monitored.",
    child_lock: "Child lock",
    window_detection: "Window detection",
    valve_detection: "Valve detection",
    sensor: "Temperature sensor",
    schedule: "Built-in schedule",
    calibration: "Calibration",
    auto: "Automatic",
    remember: "Remember",
    on: "Always on",
    off: "Always off",
    ignore: "Do not control",
    external: "Always external",
    internal: "Always internal",
    indicator: "Indicator only",
    notify: "Notify only",
    prompt: "Ask before starting",
    autoHint:
      "Automatic mode disables built-in window detection when room sensors are selected and turns off the E1 schedule when the room schedule is enabled.",
    calibrationHint: "Calibration only starts after confirmation.",
    doubleWindow: "Built-in window detection can also trigger during ventilation.",
    doubleSchedule: "Two schedules may change the temperature.",
    noFallback: "A fixed external sensor cannot switch to internal if readings stop.",
    noExternal: "This E1 will not use the room’s external sensor settings.",
    copyRules: "Apply these rules to all thermostats",
    copied: "Rules copied. Each E1 keeps its own remembered values.",
    advanced: "Retries and notifications",
    delay: "Wait after reconnection",
    retries: "Attempts",
    retry_delay: "Retry interval",
    notify_error: "Notify on errors",
    notify_success: "Notify on successful recovery",
    invalid_settings: "Check your thermostat and sensor selections.",
    invalid_protection: "Check the recovery rules for each E1.",
    active_ventilation: "Wait for ventilation to finish before changing the room.",
    active_schedule: "Turn off the room schedule and save before changing thermostats.",
    native_schedule: "Turn off Schedule on each new E1 before enabling the room schedule.",
  },
  ru: {
    missing_controls:
      "Проверьте, что у каждого выбранного термостата в MQTT включены сущности climate, Sensor (select) и External temperature input (number).",
    invalid_temperature:
      "Выберите хотя бы один внешний датчик температуры. Если датчик изменился, выберите его заново.",
    invalid_windows:
      "Выберите не более пяти доступных датчиков открытия окон. Если датчик изменился, выберите его заново.",
    duplicate: "Не выбирайте один и тот же датчик или термостат дважды.",
    whole_minutes: "Введите целое число минут.",
    already_configured:
      "Один из термостатов уже входит в другую группу. Уберите его из списка или измените настройки этой группы.",
    replaced_thermostat:
      "Сохранённое имя сущности теперь принадлежит другому E1. Уберите прежнюю головку из списка, сохраните настройки, затем откройте их снова и выберите новую головку.",
    reload_failed:
      "Настройки сохранены, но комната недоступна. Обновите данные. Создавать комнату заново не нужно.",
    room: "Настройки комнаты",
    create: "Создать комнату",
    newRoom: "Новая комната",
    sections: "Все разделы",
    titles: ["Термостаты", "Температура", "Проветривание", "График отопления", "Защита и восстановление"],
    loading: "Загрузка комнаты…",
    saved: "Изменения сохранены",
    clean: "Всё сохранено",
    back: "Назад",
    next: "Далее",
    close: "Закрыть настройки",
    stay: "Остаться в настройках",
    leave: "Выйти без сохранения",
    saveClose: "Сохранить и закрыть",
    saveQuestion: "Сохранить изменения?",
    abort: "Прервать настройку?",
    abortHint: "Заполненные шаги будут потеряны.",
    add: ["Добавить термостат", "Добавить датчик температуры", "Добавить датчик окна"],
    remove: "Удалить",
    primary: "Основной",
    backup: "Резервный",
    up: "Поднять",
    down: "Опустить",
    drag: "Перетащите для сортировки",
    need: ["Выберите хотя бы один термостат E1.", "Выберите хотя бы один внешний датчик температуры."],
    missing: "Устройство потеряно",
    hidden:
      "Эти датчики недоступны или изменились. Сохранение может изменить расчёт температуры или возобновить отопление.",
    confirm_removal:
      "Удалить эти устройства из комнаты? Недоступные E1 сохранят последние настройки. Проверьте их вручную. После удаления последнего датчика окна отопление может возобновиться.",
    sync_temperature: "Синхронизировать температуру",
    syncHint: "Изменения на любом E1 действуют на все термостаты комнаты.",
    sync_mode: "Синхронизировать режим",
    modeHint: "Включение, выключение и выбор режима.",
    average: "Средняя",
    priority: "Резервная",
    order: "Приоритет датчиков",
    sensors: "Датчики температуры",
    first: "По первому доступному датчику",
    mean: "Средняя температура",
    fallback_delay: "Переход на встроенный датчик",
    fallbackHint:
      "Отсчёт начнётся, если пропадут все показания. Как только ответит хотя бы один датчик, в автоматическом режиме термостат вернётся к нему.",
    minute: "мин",
    second: "с",
    windows: "Датчики окон",
    offAction: "Выключить",
    away: "Не дома",
    open: "Открыто",
    closed: "Закрыто",
    action: "При открытии окна",
    open_delay: "Окно открыто",
    close_delay: "После закрытия всех окон",
    ventilationHint: "После задержки вернутся прежний режим и температура.",
    noWindows: "Чтобы приостанавливать отопление при открытии окна, выберите до пяти датчиков.",
    active: "Вкл.",
    inactive: "Выкл.",
    enabled: "Восстанавливать настройки",
    restoreHint: "После перезапуска или замены батареек.",
    calibration_alerts: "Считать отсутствие калибровки проблемой",
    calibrationAlertsHint: "Красный ключ и уведомления по правилам каждой головки. Если нет данных, подождём заданное время восстановления.",
    disabledHint: "Интеграция продолжит отслеживать ошибки клапана и состояние калибровки.",
    child_lock: "Защита от детей",
    window_detection: "Обнаружение окна",
    valve_detection: "Контроль клапана",
    sensor: "Датчик температуры",
    schedule: "Встроенное расписание",
    calibration: "Калибровка",
    auto: "Автоматически",
    remember: "Запоминать",
    on: "Всегда включено",
    off: "Всегда выключено",
    ignore: "Не управлять",
    external: "Всегда внешний",
    internal: "Всегда внутренний",
    indicator: "Только индикация",
    notify: "Только уведомить",
    prompt: "Предложить запуск",
    autoHint:
      "В автоматическом режиме встроенное обнаружение окна отключается при выборе датчиков окон, а расписание E1 отключается при включении графика комнаты.",
    calibrationHint: "Калибровка запускается только после подтверждения.",
    doubleWindow: "Встроенное обнаружение окна может сработать одновременно с проветриванием.",
    doubleSchedule: "Два расписания могут одновременно менять температуру.",
    noFallback: "При потере связи с датчиками перехода на встроенный датчик не будет.",
    noExternal: "Настройки внешней температуры комнаты для этой головки не действуют.",
    copyRules: "Применить правила ко всем термостатам",
    copied: "Правила скопированы. Запомненные значения у каждого E1 свои.",
    advanced: "Повторные попытки и уведомления",
    delay: "Пауза после подключения",
    retries: "Число попыток",
    retry_delay: "Интервал между попытками",
    notify_error: "Сообщать об ошибках",
    notify_success: "Сообщать об успешном восстановлении",
    invalid_settings: "Проверьте выбор термостатов и датчиков.",
    invalid_protection: "Проверьте правила восстановления для каждого E1.",
    active_ventilation: "Дождитесь окончания проветривания перед изменением настроек.",
    active_schedule: "Перед изменением термостатов отключите график комнаты и сохраните настройки.",
    native_schedule: "Перед включением графика комнаты отключите Schedule на каждом новом E1.",
  },
  uk: {
    missing_controls:
      "Переконайтеся, що для кожного вибраного термостата в MQTT увімкнено сутності climate, Sensor (select) та External temperature input (number).",
    invalid_temperature:
      "Виберіть хоча б один зовнішній датчик температури. Якщо датчик змінився, виберіть його знову.",
    invalid_windows:
      "Виберіть до п’яти доступних датчиків відкриття вікон. Якщо датчик змінився, виберіть його знову.",
    duplicate: "Вибирайте кожен датчик чи термостат лише один раз.",
    whole_minutes: "Введіть цілу кількість хвилин.",
    already_configured:
      "Один із термостатів уже належить до іншої групи. Вилучіть його зі списку або змініть налаштування цієї групи.",
    replaced_thermostat:
      "Збережене ім’я сутності тепер належить іншому E1. Вилучіть попередній термостат зі списку, збережіть налаштування, потім відкрийте їх знову та виберіть новий пристрій.",
    reload_failed:
      "Налаштування збережено, але кімната недоступна. Оновіть дані. Створювати кімнату повторно не потрібно.",
    room: "Налаштування кімнати",
    create: "Створити кімнату",
    newRoom: "Нова кімната",
    sections: "Усі розділи",
    titles: ["Термостати", "Температура", "Провітрювання", "Графік опалення", "Захист і відновлення"],
    loading: "Завантаження кімнати…",
    saved: "Зміни збережено",
    clean: "Усе збережено",
    back: "Назад",
    next: "Далі",
    close: "Закрити налаштування",
    stay: "Залишитися в налаштуваннях",
    leave: "Вийти без збереження",
    saveClose: "Зберегти й закрити",
    saveQuestion: "Зберегти зміни?",
    abort: "Перервати налаштування?",
    abortHint: "Заповнені кроки буде втрачено.",
    add: ["Додати термостат", "Додати датчик температури", "Додати датчик вікна"],
    remove: "Видалити",
    primary: "Основний",
    backup: "Резервний",
    up: "Підняти",
    down: "Опустити",
    drag: "Перетягніть для сортування",
    need: ["Виберіть хоча б один термостат E1.", "Виберіть хоча б один зовнішній датчик температури."],
    missing: "Пристрій втрачено",
    hidden:
      "Ці датчики недоступні або змінилися. Збереження може змінити розрахунок температури або відновити опалення.",
    confirm_removal:
      "Вилучити ці пристрої з кімнати? Недоступні E1 збережуть останні налаштування. Перевірте їх вручну. Після вилучення останнього датчика вікна опалення може відновитися.",
    sync_temperature: "Синхронізувати температуру",
    syncHint: "Зміни на будь-якому E1 поширюються на всі термостати кімнати.",
    sync_mode: "Синхронізувати режим",
    modeHint: "Увімкнення, вимкнення та вибір режиму.",
    average: "Середня",
    priority: "Резервна",
    order: "Пріоритет датчиків",
    sensors: "Датчики температури",
    first: "За першим доступним датчиком",
    mean: "Середня температура",
    fallback_delay: "Перехід на вбудований датчик",
    fallbackHint:
      "Відлік почнеться, якщо зникнуть усі показники. Щойно відповість хоча б один датчик, в автоматичному режимі термостат повернеться до нього.",
    minute: "хв",
    second: "с",
    windows: "Датчики вікон",
    offAction: "Вимкнути",
    away: "Не вдома",
    open: "Відчинено",
    closed: "Зачинено",
    action: "Коли вікно відчиняється",
    open_delay: "Вікно відчинене",
    close_delay: "Після зачинення всіх вікон",
    ventilationHint: "Після затримки відновляться попередній режим і температура.",
    noWindows: "Щоб призупиняти опалення під час провітрювання, виберіть до п’яти датчиків.",
    active: "Увімк.",
    inactive: "Вимк.",
    enabled: "Відновлювати налаштування",
    restoreHint: "Після перезапуску або заміни батарейок.",
    calibration_alerts: "Вважати відсутність калібрування проблемою",
    calibrationAlertsHint: "Червоний ключ і сповіщення за правилами кожної термоголовки. Якщо немає даних, зачекаємо час відновлення.",
    disabledHint: "Інтеграція й далі відстежуватиме помилки клапана та стан калібрування.",
    child_lock: "Захист від дітей",
    window_detection: "Виявлення вікна",
    valve_detection: "Контроль клапана",
    sensor: "Датчик температури",
    schedule: "Вбудований розклад",
    calibration: "Калібрування",
    auto: "Автоматично",
    remember: "Запам’ятати",
    on: "Завжди ввімкнено",
    off: "Завжди вимкнено",
    ignore: "Не керувати",
    external: "Завжди зовнішній",
    internal: "Завжди внутрішній",
    indicator: "Лише індикація",
    notify: "Лише сповістити",
    prompt: "Запропонувати запуск",
    autoHint:
      "В автоматичному режимі вбудоване виявлення вікна вимикається після вибору датчиків вікон, а розклад E1 вимикається після ввімкнення графіка кімнати.",
    calibrationHint: "Калібрування запускається лише після підтвердження.",
    doubleWindow: "Вбудоване виявлення вікна може спрацювати одночасно з провітрюванням.",
    doubleSchedule: "Два розклади можуть одночасно змінювати температуру.",
    noFallback: "У разі втрати зв’язку з датчиками переходу на вбудований датчик не буде.",
    noExternal: "Налаштування зовнішньої температури кімнати для цієї головки не діють.",
    copyRules: "Застосувати правила до всіх термостатів",
    copied: "Правила скопійовано. У кожного E1 власні збережені значення.",
    advanced: "Повторні спроби та сповіщення",
    delay: "Пауза після підключення",
    retries: "Кількість спроб",
    retry_delay: "Інтервал між спробами",
    notify_error: "Повідомляти про помилки",
    notify_success: "Повідомляти про успішне відновлення",
    invalid_settings: "Перевірте вибір термостатів і датчиків.",
    invalid_protection: "Перевірте правила відновлення для кожного E1.",
    active_ventilation: "Дочекайтеся завершення провітрювання перед зміною налаштувань.",
    active_schedule: "Перед зміною термостатів вимкніть графік кімнати та збережіть налаштування.",
    native_schedule: "Перед увімкненням графіка кімнати вимкніть Schedule на кожному новому E1.",
  },
};

const ROOM_STYLES = /* css */ `
  .room-editor{max-width:970px;--pad:21px}
  .room-editor article{padding:0;overflow:clip;container:room / inline-size}
  .room-editor .brand{display:block}
  .room-editor header{padding:16px var(--pad);border-bottom:1px solid var(--hair)}
  .room-editor header>div{flex:1}
  .room-editor h1{font-size:19px}
  .room-editor h2{font-size:17px}
  .room-editor #e1-status{margin-left:auto;font-size:12px;flex:none}
  .room-editor [data-dirty=true]{color:var(--warm)}
  .room-editor footer{position:sticky;bottom:0;background:var(--paper);padding:11px var(--pad);z-index:2;gap:6px}
  .room-editor #e1-save,.room-editor #e1-reload{margin-left:auto}
  .room-editor #e1-reload:not([hidden]) + #e1-save{margin-left:0}
  .room-editor #e1-warning,.room-editor #e1-error{margin:12px var(--pad)}
  .room-grid{display:grid;grid-template-columns:30% minmax(0,1fr)}
  .room-grid nav{background:var(--mild);border-right:1px solid var(--hair);padding:14px 9px}
  .room-grid nav button{justify-content:flex-start;gap:10px;width:100%;text-align:left;padding:13px 10px;min-height:67px;color:var(--ink);font-weight:500;line-height:1.3}
  .room-grid nav span{overflow-wrap:anywhere;min-width:0}
  .room-grid nav [aria-current=step]{background:var(--soft);color:var(--ha);font-weight:600}
  .room-editor small{display:block;color:var(--hint);font-size:12px;font-weight:400;margin-top:4px}
  .room-grid nav [aria-current=step] small{color:inherit}
  .room-grid nav [data-dirty=true]:after{content:"";flex:none;width:7px;height:7px;background:var(--warm);border-radius:50%;margin-left:auto}
  .room-pane{container-type:inline-size;min-width:0;padding:var(--pad);min-height:372px}
  .room-form{display:grid;gap:13px}
  .room-editor .toggle{font-size:14px;min-height:45px;color:inherit;width:100%;justify-content:space-between;white-space:normal}
  .room-editor .toggle small{margin-top:3px}
  .room-pane h2{margin-bottom:15px}
  .room-editor #e1-toggle{margin:0;background:var(--mild);padding:10px 13px;border-radius:12px}
  .room-editor :is(select:not(.clock select),input){min-width:0;max-width:100%}
  .room-form select{display:block;background-color:var(--control);width:100%;font-size:14px;border:1px solid var(--hair);border-radius:10px;padding:10px}
  .room-form input[type=range]{display:block;width:100%;height:28px;accent-color:var(--ha)}
  .room-form output{color:var(--ha);font-weight:600}
  .room-policies{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:13px}
  .room-policies label{font-size:13px}
  .room-policies select{margin-top:5px}
  .room-info{background:var(--soft);font-size:13px;color:var(--ha);padding:11px 13px;border-radius:10px}
  .room-alert{color:var(--warm);background:color-mix(in srgb,var(--warm) 10%,var(--paper))}
  .room-cols{display:flex;flex-wrap:wrap;background:var(--control);gap:4px;border-radius:13px;padding:4px}
  .room-cols button{flex:1;min-width:96px;font-size:13px;gap:6px;padding:6px;min-height:38px;color:var(--hint);overflow-wrap:anywhere}
  .room-cols button[aria-pressed=true]{color:var(--ha);background:var(--paper);font-weight:600;box-shadow:0 1px 3px var(--shadow)}
  .room-item{border-radius:12px;background:var(--control);padding:9px 10px;margin-bottom:5px;min-height:53px;gap:6px}
  .room-item button{padding:0;min-width:30px;min-height:38px}
  .room-item .name{flex:1;min-width:0;overflow-wrap:anywhere}
  .room-item output{white-space:nowrap;font-size:13px}
  .room-item .ordinal{background:var(--soft);color:var(--ha);border-radius:50%;width:24px;flex:none;text-align:center;font-size:12px;line-height:24px}
  .room-item .drag{touch-action:none;cursor:grab;color:var(--hint);padding:8px 0}
  .room-form:disabled .drag{touch-action:auto;cursor:default;opacity:.5}
  .room-item.target{outline:2px solid var(--ha)}
  .room-editor .jump{display:none}
  .room-editor .forward{background:var(--soft);border-radius:24px;padding:0 16px}
  .room-editor .progress{display:flex;gap:6px;padding:16px var(--pad) 0}
  .room-editor .progress span{height:4px;border-radius:6px;background:var(--hair);flex:1}
  .room-editor .progress .done{background:var(--ha)}
  .room-editor.wizard{max-width:680px}
  .room-editor.wizard .room-grid{display:block}
  .room-editor.wizard .forward{margin-left:auto}
  .room-editor dialog{max-width:min(400px,95%);color:var(--ink);background:var(--paper);padding:22px;border-radius:17px;border:1px solid var(--hair)}
  .room-editor dialog::backdrop{background:#0007}
  .room-editor dialog button{width:100%;margin-top:5px}
  .room-editor dialog .discard{color:var(--error)}
  @container room (max-width:710px){
    .room-grid{display:block}
    .room-grid nav{display:none;border:0}
    .room-grid.menu nav{display:block}
    .room-grid.menu .room-pane{display:none}
    .room-grid .jump{display:flex;padding-inline:0}
    .room-editor header{flex-wrap:wrap;gap:7px}
    .room-editor #e1-status{order:5;flex-basis:100%}
    .room-editor #e1-status:empty{display:none}
    .room-editor .forward span{display:none}
  }
  @container(max-width:500px){
    .room-editor{--pad:13px}
    .room-editor footer{gap:4px;padding:10px}
    .room-editor footer button{font-size:13px;padding:0 10px}
    .room-editor footer svg{display:none}
    .room-editor h1{font-size:17px}
    .room-pane{padding-top:10px}
    .room-policies{grid-template-columns:minmax(0,1fr)}
    .room-form select{font-size:16px}
    .room-item{gap:4px;padding:7px}
    .room-item .name{font-size:13px}
    .room-item .actions{display:grid}
    .room-item .actions button{min-height:31px}
  }
  @container(max-width:360px){
    .room-item{display:grid;grid-template-columns:auto auto minmax(0,1fr) auto auto}
    .room-item .name{grid-column:3/4}
    .room-item output{grid-column:3/4;grid-row:2}
    .room-item :is(.actions,button,.drag,.ordinal){grid-row:1/3}
    .room-item .actions{grid-column:4}
    .room-item>button{grid-column:5}
  }
`;

const RULES = {
  child_lock: ["remember", "on", "off", "ignore"],
  window_detection: ["auto", "remember", "on", "off", "ignore"],
  valve_detection: ["remember", "on", "off", "ignore"],
  sensor: ["auto", "internal", "external", "ignore"],
  schedule: ["auto", "off", "remember", "ignore"],
  calibration: ["prompt", "notify", "indicator"],
};
const ROOM_FIELDS = [
  ["thermostats", "sync_temperature", "sync_mode"],
  ["temperature_sensors", "temperature_mode", "fallback_delay"],
  ["windows", "action", "open_delay", "close_delay"],
  ["schedule"],
  ["protection"],
];
const ROOM_ICONS = [
  "M3 9H1m22 6h-2M6 5H5a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2Zm8 2a2 2 0 0 0-4 0v10a2 2 0 0 0 4 0V7Zm5-2h-1a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2Z",
  "M14 13.5a4.5 4.5 0 1 1-5 0v-9a2.5 2.5 0 0 1 5 0v9ZM11.5 10v7m6-12H20m-2.5 4H19",
  "M3 4h12v16H3ZM9 4v16M3 12h12m0-7 6-3v20l-6-3",
  "M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2ZM7 3v4M17 3v4M3 10h18M8 14h2m4 0h2m-8 3h2",
  "M12 2c2 2 6 3 8 3v7c0 4-4 8-8 10-4-2-8-6-8-10V5c2 0 6-1 8-3ZM8 12l3 3 5-6",
];
function node(tag, cls = "", text) {
  const item = document.createElement(tag);
  item.className = cls;
  if (text !== undefined) item.textContent = text;
  return item;
}

// Check the full selection even when only one thermostat has a warning.
function memberLabel({ name, entity_id }, members) {
  const duplicate = name && members.some((m) => m.entity_id !== entity_id && (m.name || m.entity_id) === name);
  return duplicate ? name + " · " + entity_id : name || entity_id;
}

function roomReading(state) {
  if (!state || state.attributes?.restored || !state.state.trim()) return null;
  let v = Number(state.state);
  switch (state.attributes?.unit_of_measurement) {
    case "°C":
      break;
    case "°F":
      // Use HA's conversion order to avoid moving a reading across a rounding boundary.
      v = (v - 32) / 1.8;
      break;
    case "K":
      v -= 273.15;
      break;
    default:
      return null;
  }
  return v >= 0 && v <= 55 ? v : null;
}

function roomMean(readings) {
  if (!readings.length) return null;
  // Match statistics.fmean. Older WebViews need compensated summation.
  if (Math.sumPrecise) return Math.sumPrecise(readings) / readings.length;
  let sum = 0;
  let correction = 0;
  for (const value of readings) {
    const next = sum + value;
    correction += sum >= value ? sum - next + value : value - next + sum;
    sum = next;
  }
  return (sum + correction) / readings.length;
}

function roundReading(value) {
  if (!Number.isFinite(value)) return null;
  // For round(value, 1), only .25 and .75 are exact binary ties. Choose the
  // even tenth there. Otherwise toFixed rounds the original double directly.
  if (Math.abs(value % 0.5) === 0.25) return Math.round(value * 5) / 5;
  return Number(value.toFixed(1));
}

// The room owns one draft alongside the existing schedule draft. Navigation never saves.
class RoomSettings {
  constructor(editor, step) {
    this.p = editor;
    this.step = step;
    this.el = (id) => editor.el(id);
    this.unit = 0;
  }
  get t() {
    return this.p.roomText;
  }
  get wizard() {
    return this.p.entry === "new";
  }
  get changed() {
    if (!this.p.data || !this.settings) return [];
    return ROOM_FIELDS.map((keys, i) =>
      i === 3
        ? this.p.scheduleDirty
        : keys.some((k) => JSON.stringify(this.settings[k]) !== JSON.stringify(this.p.data.settings[k])),
    );
  }
  get invalid() {
    const s = this.settings;
    if (!s) return -1;
    if (!s.thermostats.length) return 0;
    if (!s.temperature_sensors.length) return 1;
    if (this.p.draft.enabled && !filled(this.p.draft.week)) return 3;
    return -1;
  }
  get devices() {
    const { candidates, members } = this.p.data;
    return this.settings.thermostats.map((entity_id) => ({
      entity_id,
      ...candidates.thermostats.find((c) => c.entity_id === entity_id),
      ...members.find((c) => c.entity_id === entity_id),
    }));
  }
  accept(data) {
    this.settings = structuredClone(data.settings);
    this.unit = 0;
    this.copied = false;
    this.removed = new Map();
    if (this.wizard && data.entry_id !== "new") this.useEntry(data.entry_id);
  }
  useEntry(id) {
    this.p.entry = id;
    this.step = 0;
    const url = new URL(location.href);
    url.searchParams.set("entry_id", id);
    url.searchParams.delete("step");
    history.replaceState(history.state, "", url);
    this.p.editorURL = url;
  }
  mount() {
    const p = this.p,
      t = this.t;
    const root = p.shadowRoot,
      main = root.querySelector("main"),
      article = root.querySelector("article");
    root.append(node("style", "", ROOM_STYLES));
    this.main = main;
    main.className = "room-editor";
    const header = article.querySelector("header");
    const close = iconButton(t.close, "M6 6l12 12M6 18L18 6", () => this.close());
    header.append(this.el("status"), close);
    this.el("back").onclick = (e) => {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      this.close();
    };
    this.progress = node("div", "progress");
    this.grid = node("div", "room-grid");
    this.nav = node("nav");
    this.nav.setAttribute("aria-label", t.sections);
    this.pane = node("section", "room-pane");
    this.jump = button(t.sections, t.sections, () => {
      this.grid.classList.add("menu");
      this.nav.children[this.step].focus();
    });
    this.jump.className = "jump";
    this.heading = node("h2");
    this.heading.tabIndex = -1;
    this.heading.setAttribute("aria-live", "polite");
    this.form = node("fieldset", "body room-form");
    this.pane.append(this.jump, this.heading, this.form, this.el("toggle"), this.el("body"));
    this.grid.append(this.nav, this.pane);
    header.after(this.progress, this.grid);
    t.titles.forEach((name, i) => {
      const label = node("span", "", name);
      label.append(node("small"));
      const item = iconButton(name, ROOM_ICONS[i], () => this.go(i));
      item.append(label);
      this.nav.append(item);
      this.progress.append(node("span"));
    });
    this.prev = button(t.back, t.back, () => this.go(this.step - 1));
    this.next = button(t.next, t.next, () => this.go(this.step + 1));
    this.next.className = "forward";
    this.next.append(node("span"));
    const footer = article.querySelector("footer");
    footer.className = "flex";
    footer.replaceChildren(this.prev, this.next, this.el("reload"), this.el("save"));
    this.dialog = node("dialog");
    article.append(this.dialog);
  }
  go(i) {
    if (i < 0 || i > 4 || this.p.busy) return;
    this.step = i;
    this.grid.classList.remove("menu");
    this.copied = false;
    this.p.render();
    this.p.scrollTop = 0;
    this.heading.focus({ preventScroll: true });
  }
  close() {
    const { p, t } = this;
    if (p.busy) return;
    if (!p.dirty && !(this.wizard && this.step)) return p.exit();
    const dlg = this.dialog;
    const choice = (label, cls, action) => {
      const b = button(label, label, () => {
        dlg.close();
        action?.();
      });
      b.className = cls;
      dlg.append(b);
      return b;
    };
    const title = this.wizard ? t.abort : t.saveQuestion;
    dlg.setAttribute("aria-label", title);
    dlg.replaceChildren(
      node("h2", "", title),
      node("p", "sub", this.wizard ? t.abortHint : t.titles.filter((_, i) => this.changed[i]).join(", ")),
    );
    if (!this.wizard) choice(t.saveClose, "primary", () => p.save(true)).disabled = this.el("save").disabled;
    const stay = choice(t.stay, this.wizard ? "primary" : "");
    choice(t.leave, "discard", () => p.exit());
    dlg.showModal();
    stay.focus();
  }
  status() {
    const { p, t, settings: s } = this;
    const ready = !!(p.data && s);
    const wizard = this.wizard;
    this.grid.hidden = !ready;
    this.main.classList.toggle("wizard", wizard);
    this.nav.hidden = wizard;
    this.progress.hidden = !ready || !wizard;
    this.el("title").textContent = wizard ? t.newRoom : t.room;
    this.prev.hidden = !ready;
    this.prev.disabled = !!p.busy || !this.step;
    this.next.hidden = !ready || this.step === 4;
    this.next.querySelector("span").textContent = " · " + (t.titles[this.step + 1] || "");
    this.next.disabled = !!p.busy || (wizard && this.invalid !== -1 && this.invalid <= this.step);
    this.el("save").hidden = !ready || (wizard && this.step < 4);
    this.el("save").textContent = wizard ? t.create : p.t.save;
    const status = this.el("status");
    if (p.busy === "loading") status.textContent = t.loading;
    if (!ready) return;
    this.form.disabled = !!p.busy;
    if (p.busy) this.cancelDrag?.();
    const save = this.el("save");
    save.disabled ||= this.invalid !== -1;
    if (this.invalid === 0 || this.invalid === 1) {
      if (!wizard || this.invalid <= this.step) {
        this.el("warning").hidden = false;
        this.el("warning").textContent = t.need[this.invalid];
      }
    }
    const names = this.devices.map((m) => m.name || m.entity_id).join(" + ");
    this.el("room").textContent = names || (wizard ? "Aqara E1" : p.data.title);
    const changed = this.changed;
    status.dataset.dirty = String(p.dirty);
    if (!p.busy) status.textContent = p.feedback ? t.saved : p.dirty ? p.t.dirty : wizard ? "" : t.clean;
    const summaries = [
      names,
      t[s.temperature_mode] + " · " + s.temperature_sensors.length,
      s.windows.length ? s.windows.length + " · " + s.open_delay + " " + t.minute : t.inactive,
      p.draft.enabled ? t.active : t.inactive,
      s.protection.enabled ? t.active : t.inactive,
    ];
    Array.from(this.nav.children).forEach((item, i) => {
      item.setAttribute("aria-current", i === this.step ? "step" : "false");
      item.dataset.dirty = String(changed[i]);
      item.disabled = !!p.busy;
      item.querySelector("small").textContent = summaries[i];
      this.progress.children[i].classList.toggle("done", i <= this.step);
    });
  }
  render() {
    if (!this.settings || !this.p.data) return;
    this.cancelDrag?.();
    this.jump.hidden = this.wizard;
    this.jump.textContent = this.t.sections + "  ▾";
    this.heading.textContent = this.t.titles[this.step] + " · " + (this.step + 1) + "/5";
    this.form.hidden = this.step === 3;
    this.el("body").hidden = this.el("toggle").hidden = this.step !== 3;
    this.form.replaceChildren();
    if (this.step === 0) this.thermostats();
    if (this.step === 1) this.temperature();
    if (this.step === 2) this.windows();
    if (this.step === 4) this.protection();
    if (this.p.data.hidden?.length && this.step !== 3)
      this.note(this.t.hidden + " " + this.p.data.hidden.join(", "), true);
    this.live();
  }
  edit(focus) {
    this.p.feedback = null;
    this.copied = false;
    if (!["conflict", "not_found", "unauthorized"].includes(this.p.error)) this.p.error = null;
    this.render();
    this.p.status();
    if (focus) this.form.querySelector(focus)?.focus({ preventScroll: true });
  }
  note(text, warn = false) {
    this.form.append(node("div", "room-info" + (warn ? " room-alert" : ""), text));
  }
  toggle(obj, key, hint) {
    const label = node("label", "toggle"),
      name = node("span", "", this.t[key]);
    if (hint) name.append(node("small", "", hint));
    const input = node("input");
    input.type = "checkbox";
    input.name = key;
    input.setAttribute("role", "switch");
    input.checked = obj[key];
    input.onchange = () => {
      obj[key] = input.checked;
      this.edit('[name="' + key + '"]');
    };
    label.append(name, input);
    this.form.append(label);
  }
  slider(obj, key, min, max, unit = this.t.minute) {
    const label = node("label"),
      head = node("span", "flex apart", this.t[key]),
      out = node("output");
    const input = node("input");
    Object.assign(input, { type: "range", name: key, min, max, value: obj[key] });
    input.setAttribute("aria-label", this.t[key]);
    const update = () => {
      out.textContent = input.value + " " + unit;
      input.setAttribute("aria-valuetext", out.textContent);
    };
    update();
    input.oninput = () => {
      obj[key] = Number(input.value);
      update();
      this.p.feedback = null;
      this.p.status();
    };
    head.append(out);
    label.append(head, input);
    this.form.append(label);
  }
  tabs(key, choices, value, select) {
    const tabs = node("div", "room-cols");
    choices.forEach(([v, label], i) => {
      const item = button(label, label, () => {
        select(v);
        this.edit('[data-group="' + key + '"] button:nth-child(' + (i + 1) + ")");
      });
      item.setAttribute("aria-pressed", String(v === value));
      tabs.append(item);
    });
    tabs.dataset.group = key;
    this.form.append(tabs);
  }

  // Capture the pointer on the handle so scrolling and taps elsewhere still work.
  sortable(row, rows, i, move, label) {
    const t = this.t;
    const handle = node("span", "drag");
    handle.title = t.drag;
    handle.innerHTML = icon("M4 6h16M4 12h16M4 18h16");
    // A disabled fieldset stops inputs, but not pointer events on this span.
    handle.onpointerdown = (e) => {
      if (this.p.busy || this.cancelDrag || !e.isPrimary || e.button !== 0) return;
      const { pointerId } = e;
      handle.setPointerCapture(pointerId);
      const items = Array.from(rows.children);
      let target = i;
      handle.onpointermove = (event) => {
        if (event.pointerId !== pointerId) return;
        items[target].classList.remove("target");
        target = items.findIndex((el) => event.clientY < el.getBoundingClientRect().bottom);
        if (target < 0) target = items.length - 1;
        items[target].classList.add("target");
      };
      this.cancelDrag = () => {
        this.cancelDrag = null;
        handle.onpointermove = handle.onpointerup = handle.onpointercancel = handle.onlostpointercapture = null;
        items[target].classList.remove("target");
        if (handle.hasPointerCapture(pointerId)) handle.releasePointerCapture(pointerId);
      };
      handle.onpointerup = handle.onpointercancel = handle.onlostpointercapture = (event) => {
        if (event.pointerId !== pointerId) return;
        this.cancelDrag();
        if (event.type === "pointerup" && !this.p.busy && target !== i) move(target);
      };
    };
    row.prepend(handle);
    const controls = node("div", "actions");
    const up = iconButton(t.up + " · " + label, "M6 15l6-6 6 6", () => move(i - 1));
    const down = iconButton(t.down + " · " + label, "M6 9l6 6 6-6", () => move(i + 1));
    up.dataset.move = "up";
    down.dataset.move = "down";
    up.disabled = i === 0;
    down.disabled = i === this.settings.temperature_sensors.length - 1;
    controls.append(up, down);
    row.append(controls);
  }
  picker(index) {
    const { p, t, settings: s } = this;
    const key = ROOM_FIELDS[index][0],
      ids = s[key],
      options = p.data.candidates[key];
    const box = node("div"),
      rows = node("div");
    box.append(rows);
    const focus = 'select[name="' + key + '"]';
    ids.forEach((id, i) => {
      const item = options.find((v) => v.entity_id === id);
      const name = item?.name || id;
      const row = node("div", "room-item flex");
      const desc = node("div", "name", name);
      const detail = [];
      if (index === 0 && i === 0) detail.push(t.primary);
      if (index === 0 && p.data.lost?.includes(id)) detail.push(t.missing);
      if (index === 1 && s.temperature_mode === "priority") {
        row.append(node("span", "ordinal", String(i + 1)));
        detail.push(i ? t.backup : t.primary);
      }
      if (name !== id) detail.push(id);
      if (detail.length) desc.append(node("small", "", detail.join(" · ")));
      row.append(desc);
      if (index !== 0) {
        const value = node("output");
        value.dataset.reading = id;
        row.append(value);
      }
      if (index === 1 && ids.length > 1) {
        this.sortable(
          row,
          rows,
          i,
          (target) => {
            ids.splice(i, 1);
            ids.splice(target, 0, id);
            // Repeat Enter on the same sensor and direction until it reaches an edge.
            const direction = target < i ? "up" : "down";
            const edge = target === 0 || target === ids.length - 1;
            const button = edge ? "button:not(:disabled)" : `[data-move="${direction}"]`;
            this.edit(`.room-item:nth-child(${target + 1}) .actions ${button}`);
          },
          name,
        );
      }
      if (index !== 0 || i > 0 || this.wizard) {
        const remove = iconButton(t.remove + " · " + name, "M6 6l12 12M6 18L18 6", () => {
          ids.splice(i, 1);
          if (index === 0) {
            const uid = item.unique_id;
            this.removed.set(uid, s.protection.members[uid]);
            delete s.protection.members[uid];
            this.unit = 0;
            p.member = 0;
          }
          this.edit(focus);
        });
        row.append(remove);
      }
      rows.append(row);
    });
    const picker = node("select");
    picker.name = key;
    picker.setAttribute("aria-label", t.add[index]);
    picker.append(new Option("+ " + t.add[index], ""));
    for (const item of options) {
      if (ids.includes(item.entity_id) || p.data.lost?.includes(item.entity_id)) continue;
      picker.append(
        new Option(
          item.name && item.name !== item.entity_id ? item.name + " · " + item.entity_id : item.entity_id,
          item.entity_id,
        ),
      );
    }
    picker.disabled = picker.length <= 1 || (index === 2 && ids.length >= 5);
    picker.onchange = () => {
      if (!picker.value || picker.disabled) return;
      ids.push(picker.value);
      if (index === 0) {
        const uid = options.find((v) => v.entity_id === picker.value).unique_id;
        const rules =
          this.removed.get(uid) ?? Object.fromEntries(Object.entries(RULES).map(([k, opts]) => [k, opts[0]]));
        // A unique ID is device data, never an object property accessor.
        s.protection.members = { ...s.protection.members, [uid]: rules };
      }
      this.edit(focus);
    };
    box.append(picker);
    this.form.append(box);
  }
  thermostats() {
    this.picker(0);
    if (this.settings.thermostats.length > 1) {
      this.toggle(this.settings, "sync_temperature", this.t.syncHint);
      this.toggle(this.settings, "sync_mode", this.t.modeHint);
    }
  }
  temperature() {
    const { settings: s, t } = this;
    this.tabs(
      "temperature_mode",
      [
        ["average", t.average],
        ["priority", t.priority],
      ],
      s.temperature_mode,
      (v) => (s.temperature_mode = v),
    );
    const priority = s.temperature_mode === "priority";
    this.form.append(node("strong", "", priority ? t.order : t.sensors));
    this.picker(1);
    const summary = node("div", "flex apart", priority ? t.first : t.mean);
    this.measure = node("output");
    summary.append(this.measure);
    this.form.append(summary);
    this.slider(s, "fallback_delay", 1, 60);
    this.form.append(node("div", "sub", t.fallbackHint));
  }
  windows() {
    const { settings: s, t } = this;
    this.form.append(node("strong", "", t.windows + " · " + s.windows.length + "/5"));
    this.picker(2);
    if (!s.windows.length) return this.note(t.noWindows);
    this.form.append(node("strong", "", t.action));
    this.tabs(
      "action",
      [
        ["off", t.offAction],
        ["away", t.away],
      ],
      s.action,
      (v) => (s.action = v),
    );
    this.slider(s, "open_delay", 3, 5);
    this.slider(s, "close_delay", 1, 60);
    this.note(t.ventilationHint);
  }
  live() {
    if (!this.settings || ![1, 2].includes(this.step)) return;
    const readings = [];
    for (const out of this.form.querySelectorAll("[data-reading]")) {
      const state = this.p._hass.states?.[out.dataset.reading];
      if (this.step === 1) {
        const v = roomReading(state);
        if (v !== null) readings.push(v);
        out.textContent = this.p.temperature(v);
      } else {
        const contact = state?.attributes?.restored || state?.attributes?.assumed_state ? null : state?.state;
        out.textContent = contact === "on" ? this.t.open : contact === "off" ? this.t.closed : "—";
      }
    }
    if (this.step === 1 && this.measure) {
      const v = this.settings.temperature_mode === "priority" ? readings[0] : roomMean(readings);
      this.measure.textContent = this.p.temperature(roundReading(v));
    }
  }
  protection() {
    const { settings: s, t, p } = this;
    const policy = s.protection;
    this.toggle(policy, "enabled", t.restoreHint);
    this.toggle(policy, "calibration_alerts", t.calibrationAlertsHint);
    if (!policy.enabled) return this.note(t.disabledHint);
    const devices = this.devices;
    if (!devices.length) return this.note(t.need[0], true);
    if (devices.length > 1)
      this.tabs(
        "device",
        devices.map((m, i) => [i, memberLabel(m, devices)]),
        this.unit,
        (v) => (this.unit = v),
      );
    const device = devices[this.unit],
      rules = policy.members[device.unique_id];
    const fields = node("div", "room-policies");
    for (const [key, values] of Object.entries(RULES)) {
      const label = node("label", "", t[key]),
        select = node("select");
      select.name = key;
      for (const value of values) select.append(new Option(t[value], value));
      select.value = rules[key];
      select.onchange = () => {
        rules[key] = select.value;
        this.edit('[name="' + key + '"]');
      };
      label.append(select);
      fields.append(label);
    }
    this.form.append(fields);
    if (s.windows.length && rules.window_detection === "on") this.note(t.doubleWindow, true);
    if (rules.sensor === "external") this.note(t.noFallback, true);
    if (["internal", "ignore"].includes(rules.sensor)) this.note(t.noExternal, true);
    if (p.draft.enabled && ["remember", "ignore"].includes(rules.schedule)) this.note(t.doubleSchedule, true);
    this.form.append(node("div", "sub", t.autoHint + " " + t.calibrationHint));
    if (devices.length > 1) {
      const copy = button(t.copyRules, t.copyRules, () => {
        for (const m of devices) policy.members[m.unique_id] = structuredClone(rules);
        this.copied = true;
        this.render();
        p.feedback = null;
        p.status();
      });
      this.form.append(copy);
      if (this.copied) {
        const notice = node("small", "", t.copied);
        notice.setAttribute("role", "status");
        this.form.append(notice);
      }
    }
    const advanced = button(t.advanced, (this.advanced ? "▴ " : "▾ ") + t.advanced, () => {
      this.advanced = !this.advanced;
      this.render();
      this.form.querySelector("[aria-expanded]").focus({ preventScroll: true });
    });
    advanced.setAttribute("aria-expanded", String(!!this.advanced));
    this.form.append(advanced);
    if (this.advanced) {
      this.slider(policy, "delay", 15, 120, t.second);
      this.slider(policy, "retries", 1, 5, "");
      this.slider(policy, "retry_delay", 5, 60, t.second);
      this.toggle(policy, "notify_error");
      this.toggle(policy, "notify_success");
    }
  }
}

class ScheduleEditor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.day = 0;
    this.minute = 720;
    this.member = 0;
    this.request = 0;
    this.copyTo = new Set();
    this.resize = new ResizeObserver(() => this.draw());
    this.navigate = () => this.updateRoute();
    this.leave = (e) => {
      if (!this.dirty) return;
      e.preventDefault();
      e.returnValue = true;
    };
  }

  get dirty() {
    return this.scheduleDirty || this.room?.changed.some(Boolean);
  }
  get scheduleDirty() {
    return this.data && JSON.stringify(this.data.schedule) !== JSON.stringify(this.draft);
  }

  get rows() {
    return this.draft.week[this.day];
  }

  el(id) {
    return this.shadowRoot.getElementById("e1-" + id);
  }

  connectedCallback() {
    window.addEventListener("popstate", this.navigate);
    window.addEventListener("location-changed", this.navigate);
    window.addEventListener("beforeunload", this.leave);
    this.updateRoute();
  }

  disconnectedCallback() {
    window.removeEventListener("popstate", this.navigate);
    window.removeEventListener("location-changed", this.navigate);
    window.removeEventListener("beforeunload", this.leave);
    this.resize.disconnect();
    this.request++;
    this.entry = undefined;
  }

  set hass(value) {
    this._hass = value;
    if (!value) return;
    const dark = value.themes?.darkMode;
    if (typeof dark === "boolean") this.style.colorScheme = dark ? "dark" : "light";
    const lang = (value.language || value.locale?.language || "en").split("-")[0];
    const t = Object.hasOwn(MESSAGES, lang) ? MESSAGES[lang] : MESSAGES.en;
    if (this.t !== t) {
      this.t = t;
      this.roomText = Object.hasOwn(ROOM_TEXT, lang) ? ROOM_TEXT[lang] : ROOM_TEXT.en;
      this.decimal = new Intl.NumberFormat(t === MESSAGES.en ? "en" : lang);
      this.mount();
    }
    this.updateRoute();
    if (this.data && !this.busy) {
      this.updateSwitches();
      this.room?.live();
    }
  }

  watchedSwitches(data) {
    // Include possible additions. A new E1 must already have Schedule off,
    // and the user may change that switch while the room draft is open.
    return this.room
      ? [
          ...data.members,
          ...data.candidates.thermostats.filter((m) => !data.settings.thermostats.includes(m.entity_id)),
        ]
      : data.members;
  }

  // Reports can arrive while a load/save is in flight. Check the current
  // climate and switch before accepting the response as our new baseline.
  updateSwitches(reset = false) {
    if (reset) this.switchStates = new Map();
    let changed = false;
    const recheck = [];
    for (const member of this.watchedSwitches(this.data)) {
      const id = member.entity_id;
      const climate = this._hass.states?.[id];
      const offline =
        !climate?.state || !!climate.attributes?.restored || ["unknown", "unavailable"].includes(climate.state);
      const state = this._hass.states?.[member.native_entity_id];
      const value = state?.attributes?.restored || state?.attributes?.assumed_state ? null : state?.state;
      const previous = this.switchStates.get(id);
      if (previous?.offline === offline && previous.value === value) continue;
      const report = { offline, value };
      this.switchStates.set(id, report);
      const live = !offline && (value === "on" || value === "off") ? value === "on" : null;
      // On initial disagreement, never infer Off from missing data or hide
      // an active program. Later reports replace the snapshot as usual.
      if (reset && live === false && member.native !== false) recheck.push({ member, report });
      if (!reset) member.native = live;
      else if (live === null || member.native == null) member.native = null;
      else member.native = live || member.native;
      changed = true;
    }
    if (!changed) return;
    this.data.can_enable = (!reset || this.data.can_enable) && this.data.mqtt_connected &&
      this.data.members.every((m) => m.native !== null);
    if (reset) {
      if (recheck.length && this.data.mqtt_connected) void this.confirmNativeOff(recheck);
      return;
    }
    this.feedback = null;
    // Keep the result of a failed save visible even if a late MQTT report arrives.
    if (!this.outcomes && ["native_active", "unavailable"].includes(this.error)) this.error = null;
    this.status();
  }

  // One read for the whole room. Never replay a save or replace the draft.
  async confirmNativeOff(pending) {
    const { request, data } = this;
    let fresh;
    try {
      fresh = await this._hass.callWS({
        type: this.room ? "aqara_e1/room/get" : "aqara_e1/schedule/get",
        entry_id: data.entry_id,
      });
    } catch {
      // Keep the conservative warning until a live change or manual reload.
      return;
    }
    if (this.request !== request || this.data !== data || !fresh?.mqtt_connected ||
        fresh.entry_id !== data.entry_id || fresh.version !== data.version) return;
    const watched = this.watchedSwitches(fresh);
    let changed = false;
    for (const { member, report } of pending) {
      // A newer report wins even if the state went On and back to Off.
      if (this.switchStates.get(member.entity_id) !== report) continue;
      const current = watched.find((m) => m.entity_id === member.entity_id);
      if (current?.native !== false || current.native_entity_id !== member.native_entity_id) continue;
      member.native = false;
      changed = true;
    }
    if (!changed) return;
    data.can_enable = fresh.can_enable && data.members.every((m) => m.native !== null);
    this.status();
  }

  set route(route) {
    this._route = route;
    this.updateRoute();
  }

  keepEditor() {
    // A dispatched save cannot be discarded. Keep its revision and show the result.
    return this.busy === "saving" || (this.dirty && !window.confirm(this.t.discard));
  }

  updateRoute() {
    if (!this._hass || !this.isConnected) return;
    const params = new URLSearchParams(location.search || this._route?.path?.split("?")[1]);
    const entry = params.get("entry_id");
    const isRoom = params.get("room") === "1";
    if (this.entry === entry && !!this.room === isRoom) return;
    // Same-panel history navigation skips beforeunload.
    if (
      this.entry &&
      this.editorURL?.pathname === location.pathname && this.editorURL.href !== location.href &&
      this.keepEditor()
    ) {
      history.pushState(null, "", this.editorURL);
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
      return;
    }
    this.editorURL = new URL(location.href);
    const remount = !!this.room || isRoom;
    this.entry = entry;
    const step = Number(params.get("step"));
    this.room = isRoom
      ? new RoomSettings(this, entry !== "new" && Number.isInteger(step) && step >= 0 && step < 5 ? step : 0)
      : null;
    this.data = null;
    this.draft = null;
    this.feedback = null;
    this.member = 0;
    if (remount) this.mount();
    this.resize.observe(this.el("plot"));
    this.load();
  }

  exit() {
    const path = this.el("back").pathname;
    this.data = this.draft = null;
    history.pushState(null, "", path);
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
  }
  mount() {
    this.resize.disconnect();
    this.shadowRoot.innerHTML = layout(this.t);
    const zone = this._hass.config?.time_zone;
    this.el("zone").textContent = zone ? this.t.localTime + " · " + zone : "";
    this.el("back").onclick = (e) => {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      if (this.keepEditor()) return;
      this.exit();
    };
    if (this.room) this.room.mount();
    else {
      this.roomButton = button(this.roomText.room, this.roomText.room, () => {
        if (this.dirty || this.busy) return;
        const url = new URL(location.href);
        url.searchParams.set("room", "1");
        history.pushState(null, "", url);
        window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
      });
      this.el("navigation").append(this.roomButton);
    }
    this.el("save").onclick = () => this.save();
    this.el("reload").onclick = () => {
      if (!this.dirty || window.confirm(this.t.discard)) this.load();
    };
    this.el("clock").oninput = (e) => {
      this.minute = Number(e.target.value);
      this.draw();
    };
    this.el("enabled").onchange = (e) => {
      this.draft.enabled = e.target.checked;
      this.changed();
    };
    this.el("add").onclick = () => {
      const row = nextSlot(this.rows);
      if (!row) return;
      this.rows.push(row);
      this.rows.sort((a, b) => a[0] - b[0]);
      this.edited(row, 0);
    };
    this.el("copy").onclick = () => this.copyPanel(this.el("copybox").hidden);
    this.el("cancel").onclick = () => this.copyPanel(false);
    this.el("apply").onclick = () => {
      for (const d of this.copyTo) this.draft.week[d] = structuredClone(this.rows);
      this.copyPanel(false);
      this.changed();
      this.el("copy").focus();
    };
    this.t.days.forEach((name, i) => {
      const short = this.t.short[i];
      this.el("days").append(
        button(name, short, () => {
          this.day = i;
          this.render();
        }),
      );
      this.el("copy-days").append(
        button(name, short, () => {
          if (this.copyTo.has(i)) this.copyTo.delete(i);
          else this.copyTo.add(i);
          this.updateCopy();
        }),
      );
    });
    this.resize.observe(this.el("plot"));
    this.render();
  }

  async load() {
    const id = ++this.request;
    this.outcomes = null;
    this.error = null;
    this.feedback = null;
    if (!this.entry) {
      this.busy = null;
      this.error = "not_found";
      this.render();
      return;
    }
    this.busy = "loading";
    this.render();
    try {
      const data = await this._hass.callWS({
        type: this.room ? "aqara_e1/room/get" : "aqara_e1/schedule/get",
        entry_id: this.entry,
      });
      if (id !== this.request) return;
      this.data = data;
      this.updateSwitches(true);
      this.draft = structuredClone(data.schedule);
      this.room?.accept(data);
      const first = this.draft.week.findIndex((rows) => rows.length);
      this.day = Math.max(0, first);
      this.minute = this.rows.length ? midpoint(this.rows[0]) : 720;
      this.member = 0;
    } catch (e) {
      this.errorFrom(id, e);
    } finally {
      if (id === this.request) {
        this.busy = null;
        this.render();
      }
    }
  }

  async save(close = false) {
    if (this.busy || this.el("save").disabled) return;
    const id = ++this.request;
    this.busy = "saving";
    this.outcomes = null;
    this.feedback = this.error = null;
    this.status();
    try {
      const message = {
        type: this.room ? "aqara_e1/room/save" : "aqara_e1/schedule/save",
        ...(this.room ? { settings: structuredClone(this.room.settings) } : {}),
        entry_id: this.entry,
        version: this.data.version,
        schedule: structuredClone(this.draft),
      };
      // Existing bindings are part of the room revision. Echo only the
      // additional devices selected from this draft's original picker.
      if (this.room && this.data.candidate_versions) {
        const { thermostats, temperature_sensors, windows } = message.settings;
        const versions = this.data.candidate_versions;
        message.candidate_versions = Object.fromEntries(
          [...thermostats, ...temperature_sensors, ...windows]
            .filter((name) => Object.hasOwn(versions, name))
            .map((name) => [name, versions[name]]),
        );
      }
      let data;
      try {
        data = await this._hass.callWS(message);
      } catch (e) {
        if (id !== this.request) return;
        if (!this.room || e?.code !== "confirm_removal" || !Array.isArray(e.entities)) throw e;
        if (!window.confirm(this.roomText.confirm_removal + "\n\n" + e.entities.join("\n"))) return;
        // Keep the form locked and confirm the exact revision and draft already submitted.
        data = await this._hass.callWS({ ...message, confirm: e.entities });
      }
      if (id !== this.request) return;
      this.data = data;
      this.updateSwitches(true);
      this.draft = structuredClone(data.schedule);
      this.room?.accept(data);
      this.member = 0;
      this.feedback = this.room || data.can_enable ? "saved" : null;
      if (close) this.exit();
    } catch (e) {
      if (id !== this.request) return;
      if (this.room && e?.code === "reload_failed" && typeof e.entry_id === "string") {
        this.room.useEntry(e.entry_id);
        this.data = this.draft = null;
        this.room.settings = null;
      }
      this.errorFrom(id, e);
    } finally {
      if (id === this.request) {
        this.busy = null;
        if (this.data) this.updateSwitches();
        this.render();
        if (this.outcomes) this.el("error").scrollIntoView({ block: "nearest" });
      }
    }
  }

  errorFrom(id, e) {
    if (id !== this.request) return;
    const known = [
      "conflict",
      "not_found",
      "invalid_schedule",
      "native_active",
      "unavailable",
      "unauthorized",
    ];
    const roomError =
      this.room && Object.hasOwn(this.roomText, e?.code) && typeof this.roomText[e.code] === "string";
    this.error = roomError || known.includes(e?.code) ? e.code : "failure";
    if (this.busy !== "saving" || !["native_active", "unavailable", "conflict"].includes(this.error)) return;
    // Only show outcomes for this room, using the names already loaded from HA.
    const results = [];
    for (const { entity_id, name } of this.data.members) {
      const state = e.members?.[entity_id];
      if (typeof state !== "string" || !Object.hasOwn(this.t.outcomes, state)) continue;
      const duplicate = name && this.data.members.some((m) => m.name === name && m.entity_id !== entity_id);
      results.push([duplicate ? name + " (" + entity_id + ")" : name || entity_id, state]);
    }
    if (results.length) this.outcomes = results;
  }

  renderError() {
    const alert = this.el("error");
    alert.hidden = !this.error;
    if (!this.outcomes) {
      alert.textContent = this.error ? (this.t[this.error] ?? this.roomText[this.error]) : "";
      return;
    }
    const heading = document.createElement("strong");
    heading.textContent = this.t.saveFailed;
    const list = document.createElement("dl");
    for (const [label, state] of this.outcomes) {
      const name = document.createElement("dt");
      name.textContent = label;
      const outcome = document.createElement("dd");
      outcome.textContent = this.t.outcomes[state];
      if (state === "restored" || state === "unchanged") outcome.className = "confirmed";
      list.append(name, outcome);
    }
    const advice = document.createElement("div");
    advice.className = "advice";
    advice.textContent = this.error === "conflict" ? this.t.conflict : this.t.checkNative;
    alert.replaceChildren(heading, list, advice);
  }

  status() {
    const t = this.t;
    const enabled = this.draft?.enabled;
    const missing = enabled && !filled(this.draft.week);
    const members = this.data ? (this.room ? this.room.devices : this.data.members) : [];
    const offline = members.filter((m) => this.switchStates.get(m.entity_id)?.offline);
    const fresh = this.room && enabled
      ? members.filter((m) => !this.data.settings.thermostats.includes(m.entity_id) && m.native !== false)
      : [];
    const unavailable =
      this.data &&
      (this.room
        ? enabled && (offline.length > 0 || !this.data.mqtt_connected || members.some((m) => m.native === null) || fresh.length > 0)
        : offline.length > 0 || !this.data.can_enable);
    const native = members.filter((m) => m.native === true);
    const conflict = ["conflict", "not_found", "unauthorized"].includes(this.error);
    const message = this.busy || this.feedback || (this.dirty ? "dirty" : "");
    this.el("body").disabled = !!this.busy;
    this.el("enabled").disabled = !!this.busy;
    this.el("save").hidden = !this.data;
    this.el("save").disabled = !!(
      this.busy ||
      conflict ||
      missing ||
      (enabled && unavailable) ||
      (!this.dirty && !(enabled && native.length) && !this.data?.hidden?.length)
    );
    this.el("reload").disabled = !!this.busy;
    this.el("reload").hidden = !this.error && !unavailable && !(this.dirty && !this.room?.wizard);
    const notice = this.el("warning");
    const notes = [];
    if (unavailable && !this.busy) {
      if (this.data.mqtt_connected === false) {
        notes.push(t.offline);
      } else if (offline.length) {
        for (const m of offline) notes.push(memberLabel(m, members) + " · " + t.noClimate);
      } else if (fresh.length) {
        notes.push(fresh.map((m) => memberLabel(m, members)).join(", ") + " · " + this.roomText.native_schedule);
      } else {
        for (const m of members) {
          if (m.native !== null) continue;
          const label = memberLabel(m, members);
          const id = m.native_entity_id;
          notes.push(id ? label + " (" + id + ") · " + t.noState : label + " · " + t.noSwitch);
        }
        if (!notes.length) notes.push(t.unavailable);
      }
    }
    if (missing) notes.push(t.missing);
    if (enabled && native.length && !unavailable && !this.outcomes) {
      notes.push(native.map((m) => memberLabel(m, members)).join(", ") + " · " + t.native);
    }
    notice.hidden = !notes.length;
    notice.textContent = notes.join(" ");
    this.renderError();
    this.el("status").textContent = message ? t[message] : "";
    if (this.room) this.room.status();
    else {
      this.roomButton.hidden = !this.data;
      this.roomButton.disabled = !!(this.busy || this.dirty);
    }
  }

  render() {
    this.el("room").textContent = this.data?.title || "";
    this.el("body").hidden = !this.data;
    this.el("toggle").hidden = !this.data;
    this.status();
    if (!this.data) return;
    this.room?.render();
    this.el("enabled").checked = this.draft.enabled;
    this.copyPanel(false);
    this.renderMembers();
    this.renderRows();
    this.refreshDay();
  }

  refreshDay() {
    this.el("toggle-label").textContent = this.draft.enabled ? this.t.enabled : this.t.disabled;
    Array.from(this.el("days").children).forEach((b, i) => {
      const has = this.draft.week[i].length > 0;
      b.setAttribute("aria-pressed", String(i === this.day));
      b.dataset.has = has ? "1" : "0";
      b.setAttribute("aria-label", this.t.days[i] + ", " + (has ? this.t.intervals : this.t.manual));
    });
    this.draw();
  }

  changed() {
    this.feedback = null;
    if (this.error === "invalid_schedule") this.error = null;
    this.refreshDay();
    this.status();
  }

  edited(row, key) {
    this.minute = midpoint(row);
    this.copyPanel(false);
    this.renderRows();
    this.changed();
    const current = this.el("rows").children[this.rows.indexOf(row)];
    current.querySelectorAll("select")[key].focus({ preventScroll: true });
  }

  temperature(value) {
    return Number.isFinite(value) ? this.decimal.format(value) + " °C" : this.t.unknown;
  }

  renderMembers() {
    // Switching the preview affects only this graph. Manual settings are read-only.
    const host = this.el("members");
    host.replaceChildren();
    const members = this.room ? this.room.devices : this.data.members;
    members.forEach((m, i) => {
      const label = memberLabel(m, members) + " · " + this.temperature(m.manual);
      if (members.length === 1) {
        const name = document.createElement("strong");
        name.textContent = label;
        host.append(name);
        return;
      }
      const option = button(this.t.preview + " · " + label, label, () => {
        this.member = i;
        for (const b of host.children) b.setAttribute("aria-pressed", String(b === option));
        this.draw();
      });
      option.setAttribute("aria-pressed", String(i === this.member));
      host.append(option);
    });
  }

  copyPanel(open) {
    this.copyTo.clear();
    this.el("copybox").hidden = !open;
    this.el("copy").setAttribute("aria-expanded", String(open));
    this.el("copy-title").textContent = this.t.days[this.day] + " → " + this.t.destination;
    if (open) this.updateCopy();
  }

  updateCopy() {
    Array.from(this.el("copy-days").children).forEach((b, i) => {
      b.disabled = i === this.day;
      b.setAttribute("aria-pressed", String(this.copyTo.has(i)));
    });
    const replaced = [...this.copyTo].sort().filter((d) => this.draft.week[d].length);
    const names = replaced.map((d) => this.t.short[d]).join(", ");
    this.el("replace").textContent = names ? this.t.replacing + " " + names : "";
    this.el("apply").disabled = !this.copyTo.size;
    this.el("apply").textContent = names ? this.t.replace : this.t.copy;
  }

  timeSelect(row, i, key, from, to) {
    // Bound the choices by neighbouring intervals. End times can include 24:00.
    const label = document.createElement("label");
    label.className = "clock";
    label.innerHTML = icon("M6 9l6 6 6-6");
    const sel = document.createElement("select");
    sel.setAttribute("aria-label", (key ? this.t.end : this.t.start) + " " + (i + 1));
    for (let m = from; m <= to; m += STEP) sel.add(new Option(time(m), String(m), false, m === row[key]));
    sel.onchange = () => {
      // Allow selecting evening starts for a new morning slot in one gesture.
      // Preserve the interval length when moving beyond its former end.
      const duration = row[1] - row[0];
      row[key] = Number(sel.value);
      if (key === 0 && row[0] >= row[1]) {
        row[1] = Math.min(row[0] + duration, to + STEP);
      }
      this.edited(row, key);
    };
    label.prepend(sel);
    return label;
  }

  stepper(row) {
    const box = document.createElement("div");
    box.className = "step";
    const out = document.createElement("output");
    const caption = this.t.temperature + " " + time(row[0]) + "–" + time(row[1]);
    out.setAttribute("aria-label", caption);
    const minus = iconButton(this.t.minus + " · " + caption, "M5 12h14", () => adjust(-0.5));
    const plus = iconButton(this.t.plus + " · " + caption, "M5 12h14M12 5v14", () => adjust(0.5));
    box.append(minus, out, plus);
    const update = () => {
      out.textContent = this.temperature(row[2]);
      minus.disabled = row[2] <= 5;
      plus.disabled = row[2] >= 30;
    };
    const adjust = (delta) => {
      row[2] = Math.min(30, Math.max(5, row[2] + delta));
      this.minute = midpoint(row);
      update();
      this.changed();
    };
    update();
    return box;
  }

  renderRows() {
    const rows = this.rows;
    const container = this.el("rows");
    container.replaceChildren();
    this.el("copy").disabled = !rows.length;
    this.el("headings").hidden = !rows.length;
    if (!rows.length) {
      const empty = document.createElement("div");
      empty.className = "empty";
      empty.textContent = this.t.empty;
      container.append(empty);
    }
    rows.forEach((interval, i) => {
      const row = document.createElement("div");
      row.className = "inputs row";
      const sep = document.createElement("span");
      sep.className = "sep";
      sep.textContent = "–";
      const label = this.t.remove + " " + time(interval[0]) + "–" + time(interval[1]);
      const remove = iconButton(
        label,
        "M3 6h18M9 6V3h6v3M5.5 6l1 14a1.2 1.2 0 0 0 1.2 1h8.6a1.2 1.2 0 0 0 1.2-1l1-14M10 10v7m4-7v7",
        () => {
          rows.splice(i, 1);
          this.copyPanel(false);
          this.renderRows();
          this.changed();
          this.el("add").focus({ preventScroll: true });
        },
      );
      remove.className = "trash";
      row.append(
        this.timeSelect(interval, i, 0, rows[i - 1]?.[1] ?? 0, (rows[i + 1]?.[0] ?? 1440) - STEP),
        sep,
        this.timeSelect(interval, i, 1, interval[0] + STEP, rows[i + 1]?.[0] ?? 1440),
        this.stepper(interval),
        remove,
      );
      container.append(row);
    });
    const full = !nextSlot(rows);
    this.el("add").disabled = full;
    this.el("add").querySelector("span").textContent = full ? this.t.full : this.t.add;
  }

  draw() {
    if (!this.data) return;
    const svg = this.el("plot");
    const manual = (this.room ? this.room.devices : this.data.members)[this.member]?.manual;
    const parts = periods(this.draft.enabled ? this.rows : [], manual);
    const active = parts.find((p) => p.a <= this.minute && this.minute < p.b);
    const desc =
      (active.auto ? this.t.automatic : this.t.manual) +
      " " +
      (active.b < 1440 ? this.t.until + " " + time(active.b) : this.t.midnight);
    const value = this.temperature(active.t);
    this.el("when").textContent = this.t.days[this.day] + " · " + time(this.minute);
    this.el("value").textContent = value;
    this.el("value").dataset.auto = active.auto ? "1" : "0";
    this.el("until").textContent = desc;
    this.el("clock").value = this.minute;
    this.el("clock").setAttribute("aria-valuetext", time(this.minute) + ", " + value + ", " + desc);
    svg.setAttribute(
      "aria-label",
      parts
        .map(
          (p) =>
            time(p.a) +
            "–" +
            time(p.b) +
            " " +
            this.temperature(p.t) +
            " " +
            (p.auto ? this.t.automatic : this.t.manual),
        )
        .join(", "),
    );
    drawGraph(svg, parts, this.minute, active, this.decimal);
  }
}

// Draw at actual container width, including narrow HA companion app layouts.
function drawGraph(svg, parts, minute, active, decimal) {
  const width = svg.clientWidth;
  if (!width) return;
  const height = svg.clientHeight;
  const base = height - 23;
  const temps = parts.map((p) => p.t).filter(Number.isFinite);
  const low = Math.min(...temps);
  const high = Math.max(...temps);
  const x = (t) => (t * width) / 1440;
  const y = (t) =>
    Number.isFinite(t) ? 25 + (high === low ? 0.5 : (high - t) / (high - low)) * (base - 44) : base - 10;
  const draw = (tag, attrs) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    svg.append(node);
    return node;
  };
  const line = (x1, y1, x2, y2, stroke, w, dash = "none") =>
    draw("line", { x1, y1, x2, y2, stroke, "stroke-width": w, "stroke-dasharray": dash });
  const label = (x, y, text, fill, anchor = "middle", bold = false) => {
    draw("text", {
      x,
      y,
      fill,
      "text-anchor": anchor,
      "font-weight": bold ? 600 : 400,
      "font-size": bold ? 13 : 11.5,
    }).textContent = text;
  };

  svg.replaceChildren();
  for (const hr of [0, 6, 12, 18, 24]) {
    const pos = x(hr * 60);
    if (hr && hr < 24) line(pos, 10, pos, base, "var(--hair)", 1, "2 4");
    label(pos, height - 4, two(hr) + ":00", "var(--hint)", hr === 0 ? "start" : hr === 24 ? "end" : "middle");
  }
  line(0, base, width, base, "var(--hair)", 1);
  parts.forEach((p, i) => {
    const a = x(p.a),
      b = x(p.b),
      top = y(p.t);
    const color = p.auto ? "var(--line)" : "var(--fill)";
    const known = Number.isFinite(p.t);
    if (known) {
      draw("rect", {
        x: a,
        y: top,
        width: b - a,
        height: base - top,
        fill: color,
        "fill-opacity": p.auto ? 0.14 : 0.067,
      });
    }
    if (i) line(a, top, a, y(parts[i - 1].t), "var(--hint)", 1.35, "3 3");
    line(a, top, b, top, color, p.auto ? 3 : 2.2, known ? "none" : "5 4");
    const title = known ? decimal.format(p.t) + "°" : "—";
    if (b - a >= title.length * 7) {
      label(
        (a + b) / 2,
        top - (p === active ? 13 : 9),
        title,
        p.auto ? "var(--warm)" : "var(--ha)",
        "middle",
        true,
      );
    }
  });
  const cx = x(minute),
    cy = y(active.t);
  const col = active.auto ? "var(--warm)" : "var(--ha)";
  line(cx, cy, cx, base, col, 1.3);
  draw("circle", { cx, cy, r: 7, fill: "var(--paper)", stroke: col, "stroke-width": 2.4 });
  draw("circle", { cx, cy, r: 2.8, fill: col });
}

if (!customElements.get(PANEL)) customElements.define(PANEL, ScheduleEditor);
