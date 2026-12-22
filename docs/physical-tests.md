# Aqara E1 v0.5.12 · Physical tests / Испытания на устройствах

[English](#english) · [Русский](#русский)

## English

**Tested on v0.5.12-beta.9** · 22 December 2026 · Home Assistant Core **2026.12.3** · Zigbee2MQTT

We installed beta.9 over beta.8 through HACS, restarted Home Assistant (HA) and verified the loaded version. All three Aqara E1 thermostats (SRTS-A01) reported firmware `0.0.0_1030`. We checked HA state history and Zigbee2MQTT reports. The results below apply to this beta.9 run.

| E1 | Room and external sensors | Saved manual target before and after | Active target at start → finish |
| --- | --- | ---: | ---: |
| t1 | Separate room, four sensors in priority order | 24 °C | 20 → 20 °C |
| t2 | Shared room, average of two sensors | 22.5 °C | 22.5 → 23.5 °C |
| t3 | Same room and sensors as t2 | 22.5 °C | 22.5 → 23.5 °C |

The weekly schedule advanced to 23.5 °C during follow-up. Both thermostats retained their 22.5 °C manual targets.

### Two-way synchronization

**42/42 steps matched the expected state on both thermostats**, including restoration steps. We paused the shared schedule, issued 21 commands to t2 and 21 to t3, and read both states again after each step.

| Target sync | Mode sync | Passed | Observed behavior |
| --- | --- | ---: | --- |
| On | On | 14/14 | Targets, Manual, Away, Auto, Off and Heat followed in both directions. |
| Off | On | 10/10 | Off/Heat and Away round trips preserved separate targets of 23 °C on t2 and 22 °C on t3. |
| On | Off | 10/10 | Targets followed both ways. Auto, Manual and Off/Heat stayed local. |
| Off | Off | 8/8 | Target changes and Away round trips stayed local. |

Across six synchronized Off/Heat changes, HA recorded the second thermostat **1.642–2.686 s** after the first (median **2.109 s**). In 20 individual transitions into or out of Away, the target changed **1.187–1.206 s** before the preset. The card can briefly show the previous preset during that interval.

### Window detection and delayed reports

With external contacts configured, Automatic disabled the built-in detector on all three E1s. We then ended automatic control in both rooms together, twice. Each time, t2 and t3 shared a single room save.

| Run | t1 | t2 and t3 | HA Repairs polls during the run |
| --- | --- | --- | ---: |
| 1 | Returned to On | Both On, t2 first by 0.755 s | 7 |
| 2 | Stayed Off after a repeated manual Off command | Both On, t3 first by 0.469 s | 10 |

Across six phases, 16 state changes matched Zigbee2MQTT reports. Two further reports confirmed that t1 remained Off. Neither established a new transition. All three finished with the original Off rule.

**No related warning appeared in the 17 polls or four additional checks before and after the runs.** The first poll in run 2 began after both replies. Brief warnings between polls could have gone undetected. The gaps above measure HA event spacing. Command send times were unavailable. The 15-second confirmation timeout and subsequent 60-second late-reply handling were exercised separately with simulated MQTT reports. In the simulations, a late On report cleared only the reporting E1’s warning. We did not force these delays on the physical thermostats.

### Protection and recovery

- **5 °C followed by Off.** With the schedule and both sync options enabled, we tested each direction. The peer stayed in Heat at 22.5 °C. While still Off, the source recovered 22.5 °C after 33.393 s on t2 and 33.363 s on t3. We re-enabled each source separately. Away intentionally used 5 °C.
- **Settings.** All three recovered Child lock and Valve detection to On and Window detection to Off within 34.90–34.94 s. With external readings available, all returned from internal to external within 32.06–32.16 s.
- **Calibration.** All six cases with an invalid confirmation token were rejected, with and without mounting confirmation on each E1. None of these requests started calibration.
- **Ventilation on t1.** A real external contact opened. After the four-minute delay, HA recorded Off at 4 min 2.4 s. A brief reopening restarted the close timer. Restoration began 20 minutes after the final closure. HA recorded Heat, Manual and 20 °C at 20 min 6.8 s, and ventilation returned to idle without a manual resume command.

### Follow-up after a restart

During a subsequent restart of t2, HA reported Setup and incomplete calibration. The lock switched off and built-in Window detection switched on. After a calibration request and a confirmed result, the lock returned to On and Window detection to Off about 37 seconds later. The pair retained its 23.5 °C targets, separate 22.5 °C manual baselines, external sensing and both sync settings. We checked these states passively without another sequence of commands.

### Final checks and limits

Room bindings, weekly plans, protection rules and saved manual targets matched the initial settings. Both schedules and both sync options for the pair were enabled. All three E1s reported Heat, Manual, external sensing and calibration complete, with built-in Schedule off. The secondary internal setpoint on t1 still showed 5 °C from the pause when HA and the active setpoint already showed 20 °C.

We did not deliberately interrupt power or connectivity, disable every sensor or induce a mechanical fault. We verified reported states. Valve travel, water flow and physical dial operation were outside the test scope. Timings describe this run only.

## Русский

**Проверенная версия — v0.5.12-beta.9** · 22 декабря 2026 года · Home Assistant Core **2026.12.3** · Zigbee2MQTT

Установили beta.9 поверх beta.8 через HACS, перезапустили Home Assistant (HA) и проверили загруженную версию. Все три термоголовки Aqara E1 (SRTS-A01) сообщили версию прошивки `0.0.0_1030`. Сверили историю состояний HA с сообщениями Zigbee2MQTT. Результаты относятся к этому прогону beta.9.

| E1 | Комната и внешние датчики | Ручная уставка до и после | Активная уставка в начале → в конце |
| --- | --- | ---: | ---: |
| t1 | Отдельная комната, четыре датчика по приоритету | 24 °C | 20 → 20 °C |
| t2 | Общая комната, среднее двух датчиков | 22,5 °C | 22,5 → 23,5 °C |
| t3 | Та же комната и датчики, что у t2 | 22,5 °C | 22,5 → 23,5 °C |

Во время наблюдения начался следующий интервал недельного графика с уставкой 23,5 °C. Обе головки сохранили ручную уставку 22,5 °C.

### Синхронизация в обе стороны

**На 42 из 42 шагов состояния обеих термоголовок совпали с ожидаемыми**, включая шаги возврата настроек. Приостановили график общей комнаты, подали 21 команду на t2 и 21 на t3. После каждого шага повторно проверяли обе головки.

| Синхронизация уставки | Синхронизация режима | Пройдено | Наблюдение |
| --- | --- | ---: | --- |
| Вкл. | Вкл. | 14/14 | Уставка, «Вручную», «Не дома», «Авто», OFF и HEAT передавались в обе стороны. |
| Выкл. | Вкл. | 10/10 | После OFF/HEAT и выхода из «Не дома» сохранились разные уставки — 23 °C у t2 и 22 °C у t3. |
| Вкл. | Выкл. | 10/10 | Уставка передавалась в обе стороны. «Авто», «Вручную» и OFF/HEAT менялись только на выбранной головке. |
| Выкл. | Выкл. | 8/8 | Изменение уставки, вход в «Не дома» и выход из него оставались локальными. |

В шести синхронных переключениях OFF/HEAT HA регистрировал изменение на второй головке через **1,642–2,686 с** после первой (медиана **2,109 с**). При 20 отдельных переходах в «Не дома» и обратно уставка менялась на **1,187–1,206 с** раньше предустановки. В этот момент карточка может ещё показывать прежний значок.

### Встроенное обнаружение окна и запоздалые ответы

При настроенных внешних контактах автоматическое правило выключило встроенную функцию Window detection на всех трёх E1. Дважды одновременно отключали автоматическое управление в обеих комнатах. Для t2 и t3 оба раза сохраняли настройки общей комнаты одной командой.

| Серия | t1 | t2 и t3 | Опросы раздела «Исправления» в серии |
| --- | --- | --- | ---: |
| 1 | Вернулась в ON | Обе ON, первой ответила t2 с разницей 0,755 с | 7 |
| 2 | Осталась в OFF после повторной ручной команды OFF | Обе ON, первой ответила t3 с разницей 0,469 с | 10 |

За шесть этапов 16 переходов совпали с сообщениями Zigbee2MQTT. Ещё два отчёта подтвердили сохранение OFF у t1 без нового перехода. В конце у всех трёх головок действовало исходное правило «Выключено».

**В 17 опросах и четырёх контрольных проверках до и после серий предупреждений по этой функции не обнаружили.** Во второй серии первый опрос начался после обоих ответов. Краткое предупреждение между опросами могло остаться незамеченным. В таблице приведены интервалы между событиями HA. Точное время отправки команд неизвестно. Ожидание подтверждения в течение 15 секунд и обработку поздних ответов в следующие 60 секунд проверяли отдельно на имитации сообщений MQTT. В этих тестах поздний ответ ON снимал предупреждение только у ответившей E1. На реальных головках такие задержки искусственно не создавали.

### Защита и восстановление

- **5 °C и следом OFF.** Проверили оба направления при включённых графике и обеих синхронизациях. Вторая головка оставалась в HEAT с уставкой 22,5 °C. У выключенной головки уставка вернулась к 22,5 °C через 33,393 с у t2 и 33,363 с у t3. Каждую включили отдельно. Для «Не дома» значение 5 °C было задано в настройках.
- **Параметры.** У всех трёх E1 блокировка от детей и контроль клапана вернулись в ON, встроенное обнаружение окна — в OFF за 34,90–34,94 с. При доступных внешних датчиках все три вернулись с internal на external за 32,06–32,16 с.
- **Калибровка.** Для каждой E1 проверили запрос с недействительным идентификатором подтверждения как с отметкой о креплении, так и без неё. Во всех шести случаях интеграция отклонила запрос. Ни один из них не запустил калибровку.
- **Проветривание t1.** Сработал реальный внешний контакт. При задержке четыре минуты HA зарегистрировал OFF через 4 мин 2,4 с после открытия. Краткое повторное открытие перезапустило отсчёт. Через 20 минут после окончательного закрытия началось восстановление. Через 20 мин 6,8 с HA зарегистрировал HEAT, «Вручную» и 20 °C. Проветривание завершилось без ручной команды.

### Наблюдение после повторного перезапуска

После перезапуска t2 в HA появились режим установки и признак незавершённой калибровки. Блокировка выключилась, а встроенное обнаружение окна включилось. Примерно через 37 секунд после подтверждения результата запрошенной калибровки блокировка вернулась во включённое состояние, а обнаружение окна выключилось. Обе E1 сохранили уставки 23,5 °C, ручные значения по 22,5 °C, внешний датчик и обе настройки синхронизации. Проверили состояния без дополнительной серии команд.

### Итоговая сверка и ограничения

Привязки, недельные графики, правила защиты и ручные уставки совпали с исходными. Оба графика включены, у пары активны обе синхронизации. На всех трёх E1 подтверждены режим HEAT, предустановка «Вручную», внешний датчик и завершённая калибровка. Встроенный Schedule выключен. Дополнительное поле внутренней уставки t1 ещё сохраняло 5 °C со времени паузы, когда в HA и в поле активной уставки уже было 20 °C.

В ходе испытаний не имитировали потерю питания, обрыв связи, отказ всех датчиков или механическую неисправность. Проверяли состояния по отчётам устройств. Ход штока, расход воды и работу физической ручки не измеряли. Временные интервалы относятся только к этому прогону.
