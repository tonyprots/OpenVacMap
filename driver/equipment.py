"""Schedules, routines, manual control and additional model data.

The contracts follow docs/V1_API_COMMANDS.md in python-roborock v7.40.1 and the Vacuum
and Timer implementations in python-miio (9a00e088). The UI supplies no regional URLs or IDs.
"""
import re
import secrets
import time

from roborock import RoborockCommand as Command
from roborock.web_api import RoborockApiClient

if __package__:
    from . import models
    from .advanced import require_dock, WASH
    from .connection import PublicError
else:
    import models
    from advanced import require_dock, WASH
    from connection import PublicError


def check(ok, text="Робот вернул данные в неизвестном формате."):
    if not ok:
        raise PublicError(text)


DAYS = {"0": "Каждый день", "1": "Понедельник", "2": "Вторник", "3": "Среда", "4": "Четверг",
        "5": "Пятница", "6": "Суббота", "7": "Воскресенье", "8": "По будням", "9": "По выходным"}
WEEK = ["*", "1", "2", "3", "4", "5", "6", "0", "1,2,3,4,5", "0,6"]
ZONES = {str(i): zone for i, zone in enumerate((
    "Europe/Moscow", "Europe/Kaliningrad", "Europe/Samara", "Asia/Yekaterinburg", "Asia/Omsk",
    "Asia/Novosibirsk", "Asia/Krasnoyarsk", "Asia/Irkutsk", "Asia/Yakutsk", "Asia/Vladivostok",
    "Asia/Magadan", "Asia/Kamchatka", "Asia/Almaty", "Asia/Yerevan", "Asia/Tbilisi", "Asia/Dubai",
    "Europe/London", "Europe/Berlin", "Europe/Paris", "Europe/Madrid", "Europe/Istanbul",
    "America/New_York", "America/Los_Angeles", "Asia/Shanghai", "Asia/Tokyo", "UTC"))}
SWITCH = {"0": "Выключить", "1": "Включить"}
ROBOT_KEYS = ("identify_room_status", "clean_direction_status", "long_haired_carpet_clean_status",
              "common_obs_avoidance_status", "object_detect_avoidance_status")
TIMER = ["Расписание", 1, 2147483647]
IDENTIFIERS = {"GET_SERIAL_NUMBER": ("Серийный номер", ("serial_number", "serialNumber", "sn")),
               "GET_TESTID": ("Тестовый идентификатор", ("testid", "test_id", "testId"))}
REASONS = {
    "APP_GET_WIFI_LIST": "Список может содержать имена соседних сетей. Связь с выбранным роботом можно проверить в разделе «Доступ».",
    "SET_WASH_DEBUG_PARAMS": "Для сервисных настроек мойки неизвестны безопасные пределы. Доступна только диагностика.",
}
SPECS = {
    **{key: dict(title=title, write=False, local=True,
                 note="Проверка совместимости. Только по домашней сети. Покажем последние четыре знака.")
       for key, (title, _) in IDENTIFIERS.items()},
    "GET_WASH_DEBUG_PARAMS": dict(title="Диагностика мойки", local=True, write=False,
                        note="Проверка совместимости. Только по домашней сети, для станции с мойкой салфетки. Покажем только распознанные параметры."),
    "GET_TIMEZONE": dict(title="Часовой пояс робота", write=False),
    "SET_TIMEZONE": dict(title="Изменить часовой пояс", write=True, fields={"zone": ["Часовой пояс", ZONES]},
                         note="Поменяется время всех уборок по расписанию, тихих часов и отложенной зарядки."),
    "GET_TIMER": dict(title="Расписания на роботе", write=False),
    "SET_TIMER": dict(title="Добавить уборку по расписанию", write=True,
                      fields={"days": ["Дни недели", DAYS], "hour": ["Час", 0, 23], "minute": ["Минуты", 0, 59]},
                      note="Время по часам робота. Вся квартира, один проход, обычная мощность и средняя подача воды. Уборки запускаются без Mac."),
    "GET_TIMER_DETAIL": dict(title="Детали расписания", write=False, source="GET_TIMER", fields={"choice": TIMER}),
    "APP_GET_ROBOT_SETTING": dict(title="Прочитать настройку робота", write=False, fields={"setting": [
        "Параметр", {"0":"Распознавание комнат", "1":"Направление уборки", "2":"Ковры с длинным ворсом",
                     "3":"Объезд препятствий", "4":"Распознавание предметов"}]}),
    "UPD_TIMER": dict(title="Включить или выключить расписание", write=True, source="GET_TIMER",
                      fields={"choice": TIMER, "enabled": ["Расписание", SWITCH]}),
    "DEL_TIMER": dict(title="Удалить расписание с робота", write=True, source="GET_TIMER",
                      fields={"choice": TIMER}, note="Восстановить расписание можно только вручную."),
    "GET_SCENES_VALID_TIDS": dict(title="Комнаты в сценариях", write=False),
    "GET_PROP": dict(title="Проверить заряд отдельным запросом", write=False),
    "GET_LOG_UPLOAD_STATUS": dict(title="Статус передачи журналов", write=False),
    "APP_GET_LOCALE": dict(title="Регион и язык робота", write=False),
    "APP_STAT": dict(title="Ответ робота на проверку связи", write=False),
    "GET_CAMERA_STATUS": dict(title="Код состояния камеры", write=False,
                              note="На моделях с видеонаблюдением. Изображение и звук не запрашиваются."),
    "MANUAL_BAK_MAP": dict(title="Создать резервную копию карты", write=True, cloud="read", fields={"floor": ["Этаж", 0, 62]},
                           note="Сохранится текущая карта. Если свободных мест нет, операция отменится."),
    "SET_SEGMENT_GROUND_MATERIAL": dict(title="Указать покрытие комнаты на роботе", write=True,
                        fields={"floor": ["Этаж", 0, 62], "room": ["Комната", 1, 63],
                                "surface": ["Покрытие", {"0":"По умолчанию", "3":"Дерево, 0°", "4":"Плитка", "5":"Дерево, 90°"}]},
                        note="Карта изменится на самом роботе. Его прошивка должна поддерживать изменение покрытия."),
    "APP_RC_START": dict(title="Включить ручное управление", local=True, write=True,
                         note="Оставайтесь рядом с роботом. Он должен ждать вне базы."),
    "APP_RC_MOVE": dict(title="Сделать короткий манёвр", local=True, write=True,
                        fields={"step": ["Направление", {"0":"Вперёд", "1":"Назад", "2":"Поворот влево", "3":"Поворот вправо"}]},
                        note="Убедитесь, что видите робота и путь свободен. Манёвр длится полсекунды."),
    "APP_RC_STOP": dict(title="Остановить манёвр", local=True, write=True),
    "APP_RC_END": dict(title="Выйти из ручного управления", local=True, write=True),
    "STOP_GOTO_TARGET": dict(title="Остановить движение к точке", write=True),
    "get_scenes": dict(title="Мои сценарии Roborock", write=False, cloud="read"),
    "execute_scene": dict(title="Запустить сценарий Roborock", write=True, cloud="write", source="get_scenes",
                          fields={"choice": ["Сценарий", 1, 2147483647]},
                          note="Сценарий может запустить уборку и затронуть другие устройства. Roborock передаёт только его название. Перед запуском проверьте действия в приложении на телефоне."),
    "get_schedules": dict(title="Расписания из облака Roborock", write=False, cloud="read"),
    "get_firmware_info": dict(title="Проверить обновления прошивки", write=False, cloud="read"),
    "set_silent_ota": dict(title="Автообновление прошивки", write=True, cloud="write",
                           fields={"enabled": ["Обновления", SWITCH]},
                           note="При включении Roborock сможет устанавливать прошивки без дальнейших подтверждений."),
}
# Only reads without arguments are allowed. Keep unknown strings, addresses,
# binary data, internal configuration details and identifiers out of the UI.
PROBES = {
    "GET_MOP_MOTOR_STATUS": "Мотор салфетки", "GET_SEGMENT_STATUS": "Состояние комнат",
    "APP_GET_CLEAN_ESTIMATE_INFO": "Оценка времени уборки", "GET_RT_CLEAN_DETAIL": "Текущая уборка",
    "GET_WASH_TOWEL_PARAMS": "Параметры мойки",
    "GET_MAP_CALIBRATION": "Калибровка карты",
    "GET_TIMER_SUMMARY": "Сводка расписаний", "GET_SERVER_TIMER": "Серверные таймеры",
    "GET_OFFLINE_MAP_STATUS": "Состояние локальной карты", "GET_RECOVER_MAPS": "Список резервных карт",
    "GET_MOP_TEMPLATE_PARAMS_SUMMARY": "Шаблоны мойки",
    "MATTER_GET_STATUS": "Подключение к Matter", "GET_FAN_MOTOR_WORK_TIMEOUT": "Время работы мотора",
    "APP_GET_AMETHYST_STATUS": "Состояние модуля Amethyst",
}
for key, title in PROBES.items():
    SPECS[key] = dict(title=title, write=False,
                      note="Проверка совместимости. Покажем только распознанные параметры или число записей.")
LABELS = {"status": "Статус", "enabled": "Включено", "enable": "Включено", "mode": "Режим",
          "dock_type": "Тип станции", "dock_status": "Состояние станции", "map_status": "Код карты",
          "clean_time": "Время, с", "common_switch_status": "Переключатель", "clean_percent": "Убрано, %",
          "remaining_time": "Осталось времени", "estimate_time": "Оценка времени",
          "count": "Количество", "time": "Время", "timeout": "Тайм-аут", "state": "Состояние",
          "battery": "Заряд, %", "level": "Уровень", "switch": "Переключатель", "value": "Значение",
          "total": "Всего", "fan_power": "Мощность", "water_box_mode": "Вода", "mop_mode": "Проход"}


def unwrap(data):
    return data[0] if isinstance(data, list) and len(data) == 1 else data


def describe(raw):
    value = unwrap(raw)
    if type(value) is int and 0 <= value <= 65535:
        return {"Значение": value}
    if type(value) is dict:
        out = {label: value[k] for k, label in LABELS.items()
               if type(value.get(k)) is int and 0 <= value[k] <= 65535}
        area = value.get("clean_area")
        if type(area) is int and 0 <= area < 2**40:
            out["Площадь, м²"] = f"{area/1e6:.1f}".replace(".", ",")
        if out:
            return out
        for key in ("timers", "timer", "list", "maps", "templates"):
            if isinstance(value.get(key), list):
                return {"Записей": len(value[key])}
    check(type(raw) is list and len(raw) != 1 and all(type(r) in (dict, list) for r in raw),
          "«OpenVacMap» не распознала параметры в ответе робота.")
    return {"Записей": len(raw)}


def label(value):
    check(type(value) is str)
    return "".join(c for c in value if c.isprintable()).strip()[:80]


def cron_text(cron):
    check(type(cron) is str and re.fullmatch(r"[0-9*/,-]+(?: [0-9*/,-]+){4,5}", cron) and len(cron) <= 64)
    parts = cron.split()
    if len(parts) == 5 and all(x.isdigit() for x in parts[:2]) and parts[2:4] == ["*", "*"] and parts[-1] in WEEK:
        return f"{int(parts[1]):02}:{int(parts[0]):02} · {DAYS[str(WEEK.index(parts[-1]))]}"
    return cron


def timers(raw):
    check(type(raw) is list and len(raw) <= 64)
    out = {}
    for item in raw:
        check(type(item) is list and len(item) == 3)
        uid, mode, action = item
        check(type(uid) is str and re.fullmatch("[0-9]{1,18}", uid) and uid not in out
              and mode in ("on", "off") and type(action) is list and len(action) == 2
              and type(action[1]) is list and len(action[1]) == 2 and action[1][0] == "start_clean")
        out[uid] = (cron_text(action[0]) + (" · вкл." if mode == "on" else " · выкл."), item)
    return out


def choices(driver, source, items, choice=None):
    """The random ID is valid only for the unchanged object on the current robot."""
    if choice is not None:
        previous = driver.choices.pop(source, {}).get(choice)
        check(previous and items.get(previous[0]) == previous[1], "Список изменился. Откройте его заново.")
        return previous[0]
    table, display = {}, {}
    for index, (uid, item) in enumerate(items.items(), 1):
        key = secrets.randbelow(2147483647) + 1
        check(key not in table)
        table[key] = (uid, item)
        display[str(key)] = f"{index}. {item[0]}"
    driver.choices[source] = table
    return display


def idle(s):
    check(s["state"] in (3, 8, 100) and not s["error_code"] and type(s.get("in_cleaning")) is int
          and s["in_cleaning"] == 0, "Робот должен завершить задание и перейти в ожидание или на зарядку.")


async def web_command(driver, v1, name, args):
    user, device = driver.user, driver.device.device_info
    check(driver.session is not None and user is not None and re.fullmatch("[A-Za-z0-9_-]{1,128}", device.duid))
    client = RoborockApiClient(user.username, base_url=user.base_url, session=driver.session)
    data = user.user_data
    if name == "get_firmware_info":
        fw = await client.get_firmware_info(data, device.duid)
        return {"Установлена": label(fw.current_version or device.fv or "—"), "На сервере": label(fw.version or "—"),
                "Есть обновление": {True:"Да", False:"Нет"}.get(fw.updatable, "Неизвестно")}
    if name == "get_schedules":
        entries = await client.get_schedules(data, device.duid)
        check(len(entries) <= 64)
        return {f"Задание {i}": cron_text(item.cron) + (" · вкл." if item.enabled else " · выкл.")
                for i, item in enumerate(entries, 1)} or {"Заданий": 0}
    if name == "set_silent_ota":
        check(getattr(driver.session, "_retry_connection", True) is False)
        await driver.control_check()
        await client.set_silent_ota(data, device.duid, bool(args["enabled"]))
        return {}
    scenes = await client.get_scenes(data, device.duid)
    check(len(scenes) <= 64 and all(type(s.id) is int and s.id > 0 and label(s.name) for s in scenes))
    items = {s.id: (label(s.name), s.name) for s in scenes}
    check(len(items) == len(scenes) == len({row[0] for row in items.values()}),
          "Сценарии нельзя однозначно различить. Проверьте названия на телефоне.")
    if name == "get_scenes":
        return choices(driver, name, items)
    check(name == "execute_scene")
    uid = choices(driver, "get_scenes", items, args["choice"])
    idle(await driver.read_status(v1))
    await driver.control_check()
    await client.execute_scene(data, uid)
    return {"Сценарий": items[uid][0]}


async def execute(driver, v1, name, args, *, cloud=False):
    if name.islower():
        return await web_command(driver, v1, name, args)
    cmd = Command[name]

    async def read(method, params=None):
        return await driver.single_channel(v1, cloud=not driver.device.direct).send_command(method, params=params)

    async def send(params=None):
        await driver.one_command(v1, cmd, params, cloud=cloud)
        return {}

    if name in IDENTIFIERS or name == "GET_WASH_DEBUG_PARAMS":
        # Keep internal data on the local network even if the SDK switches to MQTT
        # after the Wi-Fi check. The web interface never receives the raw response.
        local = driver.single_channel(v1, cloud=False)
        if name == "GET_WASH_DEBUG_PARAMS":
            current = unwrap(await local.send_command(Command.GET_STATUS))
            check(type(current) is dict)
            require_dock(current, WASH)
            return describe(await local.send_command(cmd))
        title, aliases = IDENTIFIERS[name]
        raw = unwrap(await local.send_command(cmd))
        if type(raw) is dict:
            matches = [raw[k] for k in aliases if k in raw]
            check(len(matches) == 1)
            raw = matches[0]
        if type(raw) is int and 0 <= raw < 2**64:
            raw = str(raw)
        check(type(raw) is str and re.fullmatch(r"[a-zA-Z0-9_-]{8,64}", raw))
        return {title: "•••• " + raw[-4:]}
    if name == "APP_GET_ROBOT_SETTING":
        return describe(await read(cmd, {"name": ROBOT_KEYS[args["setting"]]}))
    if name in PROBES or name == "GET_LOG_UPLOAD_STATUS":
        raw = await read(cmd)
        return describe(raw)
    if name == "GET_PROP":
        return describe(await read(cmd, ["battery"]))
    if name == "APP_STAT":
        result = await read(cmd)
        if result == {} or result == ["ok"] or result == "ok":
            return {"Ответ": "Есть связь"}
        return describe(result)
    if name == "APP_GET_LOCALE":
        locale = unwrap(await read(cmd))
        if type(locale) is str and re.fullmatch("[A-Za-z_-]{2,16}", locale):
            return {"Регион": locale}
        check(isinstance(locale, dict))
        fields = {text: locale[key] for key, text in (("language", "Язык"), ("location", "Регион"), ("locale", "Регион"))
                  if type(locale.get(key)) is str and re.fullmatch("[A-Za-z_-]{2,16}", locale[key])}
        check(fields)
        return fields
    if name == "GET_SCENES_VALID_TIDS":
        rows = await read(cmd)
        check(type(rows) is list and len(rows) <= 64)
        out = {}
        for i, row in enumerate(rows, 1):
            ids = [r["sid"] for r in row["segs"]]
            check(all(type(x) is int and 1 <= x <= 63 for x in ids) and len(ids) <= 63)
            out[f"Сценарий {i}, комнаты"] = ", ".join(map(str, ids)) or "—"
        return out or {"Сценариев": 0}
    if name == "GET_CAMERA_STATUS":
        check("is_video_monitor_supported" in driver.firmware_features(await read(Command.APP_GET_INIT_STATUS)),
              "Прошивка не заявила поддержку видеонаблюдения.")
        return describe(await read(cmd))
    if name == "GET_TIMEZONE":
        zone = unwrap(await read(cmd))
        check(type(zone) is str and re.fullmatch(r"[a-zA-Z0-9+_/-]{1,64}", zone))
        return {"Часовой пояс": zone}
    if name in ("GET_TIMER", "GET_TIMER_DETAIL", "UPD_TIMER", "DEL_TIMER", "SET_TIMER"):
        rows = timers(await read(Command.GET_TIMER, [""]))
        if name == "GET_TIMER":
            return choices(driver, name, rows)
        if name == "GET_TIMER_DETAIL":
            uid = choices(driver, "GET_TIMER", rows, args["choice"])
            raw = unwrap(await read(cmd, [uid]))
            if isinstance(raw, list) and len(raw) == 3 and raw[0] == uid:
                check(raw == rows[uid][1])
                raw = raw[2][1][1]
            return {"Время": rows[uid][0], **describe(raw)}
        current = await driver.read_status(v1)
        idle(current)
        if name == "SET_TIMER":
            features = driver.features()
            fans, waters = models.controls(driver.device.product.model, current, features)
            check(102 in fans and 202 in waters and 300 in models.routes(features),
                  "Робот не подтвердил обычную мощность, среднюю подачу воды и стандартный маршрут для расписания.")
            cron = f'{args["minute"]} {args["hour"]} * * {WEEK[args["days"]]}'
            check(not any(item[1][2][0] == cron for item in rows.values()), "Такое время уже есть в расписании.")
            uid = str(time.time_ns() // 1_000_000)
            check(uid not in rows)
            settings = dict(fan_power=102, water_box_mode=202, mop_mode=300, repeat=1, segments="0")
            await send([[uid, [cron, ["start_clean", settings]]]])
        else:
            uid = choices(driver, "GET_TIMER", rows, args["choice"])
            mode = "on" if args.get("enabled") else "off"
            await send([uid] if name == "DEL_TIMER" else [uid, mode])
        driver.choices.pop("GET_TIMER", None)
        updated = timers(await read(Command.GET_TIMER, [""]))
        expected = None
        if name == "SET_TIMER":
            expected = [uid, "on", [cron, ["start_clean", settings]]]
        if name == "UPD_TIMER":
            expected = [uid, mode, rows[uid][1][2]]
        check((updated[uid][1] if uid in updated else None) == expected,
              "Изменение не подтверждено. Проверьте список расписаний на роботе.")
        return {"Расписание": updated[uid][0] if uid in updated else "Удалено"}
    s = await driver.read_status(v1)
    if name.startswith("APP_RC_"):
        if name == "APP_RC_START":
            idle(s)
            check(s["state"] == 3, "Снимите робота с базы.")
            await send()
            driver.choices["manual"] = time.monotonic()
            driver.choices.setdefault("step", 0)
            return {}
        check(s["state"] in (4, 7), "Ручное управление не включено.")
        if name == "APP_RC_MOVE":
            check(time.monotonic() - driver.choices.get("manual", -1000) < 60 and not s["error_code"],
                  "Ручное управление действует минуту. Завершите сеанс и начните новый.")
            driver.choices["step"] += 1
            speed, omega = ((0.1, 0), (-0.1, 0), (0, 0.6), (0, -0.6))[args["step"]]
            return await send([dict(velocity=speed, omega=omega, duration=500, seqnum=driver.choices["step"])])
        if name == "APP_RC_END":
            driver.choices.pop("manual", None)
        return await send()
    if name == "STOP_GOTO_TARGET":
        check(s["state"] == 16, "Робот не движется к точке.")
        return await send()
    idle(s)
    if name == "SET_TIMEZONE":
        zone = ZONES[str(args["zone"])]
        await send([zone])
        check(unwrap(await read(Command.GET_TIMEZONE)) == zone, "Проверьте часовой пояс в Roborock.")
        return {"Часовой пояс": zone}
    floor = args["floor"]
    features = driver.firmware_features(await read(Command.APP_GET_INIT_STATUS))
    if name == "MANUAL_BAK_MAP":
        check("is_support_backup_map" in features, "Робот не подтвердил резервное копирование.")
        maps = unwrap(await v1.maps.rpc_channel.send_command(Command.GET_MULTI_MAPS_LIST))
        slots = maps.get("max_bak_map")
        current, = [item for item in maps["map_info"] if item.get("mapFlag") == floor]
        check(type(slots) is int and type(current.get("bak_maps")) is list and len(current["bak_maps"]) < slots,
              "Не удалось подтвердить, что для резервной копии хватит места.")
        payload = {"map_flag": floor}
    else:
        check(name == "SET_SEGMENT_GROUND_MATERIAL" and "is_support_floor_edit" in features,
              "Робот не подтвердил поддержку покрытий.")
        room, surface = args["room"], args["surface"]
        check(surface not in (3, 5) or "is_support_floor_direction" in features,
              "Робот не подтвердил поддержку направления укладки.")
        check(driver.snapshot and not driver.rooms_stale and driver.snapshot[0] == floor and room in driver.snapshot[1]
              and await driver.read_rooms(v1) == driver.snapshot[1], "Обновите список комнат.")
        payload = {"data": [[room, 3 if surface == 5 else surface, {3:0, 5:90}.get(surface, -1)]]}
    current = await driver.read_status(v1)
    idle(current)
    check(type(current.get("map_status")) is int and current["map_status"] >> 2 == floor, "Изменился этаж.")
    driver.map_selection = None
    return await send(payload)
