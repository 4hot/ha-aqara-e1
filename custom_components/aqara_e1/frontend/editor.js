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
      this.decimal = new Intl.NumberFormat(t === MESSAGES.en ? "en" : lang);
      this.mount();
    }
    this.updateRoute();
    if (this.data && !this.busy) this.updateSwitches();
  }

  // The WS response is authoritative at load/save time. Process subsequent
  // switch transitions locally without replacing an in-progress schedule.
  updateSwitches(reset = false) {
    if (reset) this.switchStates = new Map();
    let changed = false;
    for (const member of this.data.members) {
      const id = member.native_entity_id;
      if (!id) continue;
      const state = this._hass.states?.[id];
      const value = state?.attributes?.restored ? null : state?.state;
      if (!reset && value === this.switchStates.get(id)) continue;
      this.switchStates.set(id, value);
      const native = value === "on" ? true : value === "off" ? false : null;
      if (reset || member.native === native) continue;
      member.native = native;
      changed = true;
    }
    if (!changed) return;
    this.data.can_enable = this.data.mqtt_connected && this.data.members.every((m) => m.native !== null);
    this.feedback = null;
    // Keep the result of a failed save visible even if a late MQTT report arrives.
    if (!this.outcomes && ["native_active", "unavailable"].includes(this.error)) this.error = null;
    this.status();
  }

  set route(route) {
    this._route = route;
    this.updateRoute();
  }

  updateRoute() {
    if (!this._hass || !this.isConnected) return;
    const params = new URLSearchParams(location.search || this._route?.path?.split("?")[1]);
    const entry = params.get("entry_id");
    if (this.entry === entry) return;
    this.entry = entry;
    this.data = null;
    this.draft = null;
    this.feedback = null;
    this.member = 0;
    this.resize.observe(this.el("plot"));
    this.load();
  }

  mount() {
    this.resize.disconnect();
    this.shadowRoot.innerHTML = layout(this.t);
    const zone = this._hass.config?.time_zone;
    this.el("zone").textContent = zone ? this.t.localTime + " · " + zone : "";
    this.el("back").onclick = (e) => {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      if (this.dirty && !window.confirm(this.t.discard)) return;
      history.pushState(null, "", this.el("back").pathname);
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    };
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
      const data = await this._hass.callWS({ type: "aqara_e1/schedule/get", entry_id: this.entry });
      if (id !== this.request) return;
      this.data = data;
      this.updateSwitches(true);
      this.draft = structuredClone(data.schedule);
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

  async save() {
    if (this.busy || this.el("save").disabled) return;
    const id = ++this.request;
    this.busy = "saving";
    this.outcomes = null;
    this.feedback = this.error = null;
    this.status();
    try {
      const data = await this._hass.callWS({
        type: "aqara_e1/schedule/save",
        entry_id: this.entry,
        version: this.data.version,
        schedule: structuredClone(this.draft),
      });
      if (id !== this.request) return;
      this.data = data;
      this.updateSwitches(true);
      this.draft = structuredClone(data.schedule);
      this.feedback = data.can_enable ? "saved" : null;
    } catch (e) {
      this.errorFrom(id, e);
    } finally {
      if (id === this.request) {
        this.busy = null;
        if (this.outcomes) this.updateSwitches();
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
    this.error = known.includes(e?.code) ? e.code : "failure";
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
      alert.textContent = this.error ? this.t[this.error] : "";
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
    const unavailable = this.data && !this.data.can_enable;
    const native = this.data?.members.filter((m) => m.native === true) ?? [];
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
      (!this.dirty && !(enabled && native.length))
    );
    this.el("reload").disabled = !!this.busy;
    this.el("reload").hidden = !this.error && !unavailable;
    const notice = this.el("warning");
    const notes = [];
    if (unavailable && !this.busy) {
      if (this.data.mqtt_connected === false) {
        notes.push(t.offline);
      } else {
        for (const m of this.data.members) {
          if (m.native !== null) continue;
          const label = m.name || m.entity_id;
          const id = m.native_entity_id;
          notes.push(id ? label + " (" + id + ") · " + t.noState : label + " · " + t.noSwitch);
        }
        if (!notes.length) notes.push(t.unavailable);
      }
    }
    if (missing) notes.push(t.missing);
    if (enabled && native.length && !unavailable && !this.outcomes) {
      notes.push(native.map((m) => m.name || m.entity_id).join(", ") + " · " + t.native);
    }
    notice.hidden = !notes.length;
    notice.textContent = notes.join(" ");
    this.renderError();
    this.el("status").textContent = message ? t[message] : "";
  }

  render() {
    this.el("room").textContent = this.data?.title || "";
    this.el("body").hidden = !this.data;
    this.el("toggle").hidden = !this.data;
    this.status();
    if (!this.data) return;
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
    this.data.members.forEach((m, i) => {
      const label = (m.name || m.entity_id) + " · " + this.temperature(m.manual);
      if (this.data.members.length === 1) {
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
    const manual = this.data.members[this.member]?.manual;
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
