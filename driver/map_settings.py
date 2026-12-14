"""V1 map settings. Perform one authorized write and verify it with an independent read.

Formats follow python-roborock v7.40.1, docs/V1_API_COMMANDS.md and traits/v1/{maps,rooms},
DonSidro/LocalRock@1435535, MapEditCommands.kt and MapEditCommandsTest.kt,
mark-schultz-wu/roborock-p20-offline@eb6d100, COMMANDS.md, and
Hypfer/Valetudo@08162e5, RoborockValetudoRobot.js and the Gen4 capabilities
RoborockMultiMapPersistentMapControlCapability and RoborockMapSegmentRenameCapability.
"""

import re

from roborock import RoborockCommand as Command

if __package__:
    from . import models
    from .connection import PublicError
else:
    import models
    from connection import PublicError


SPECS = {
    "SET_OFFLINE_MAP_STATUS": {
        "title": "Изменить режим локальной карты", "write": True,
        "fields": {"enabled": ["Локальная карта", {"0": "Выключить", "1": "Включить"}]},
        "note": "Изменит настройку на роботе. Прошивка должна поддерживать локальную карту.",
    },
    "SET_LAB_STATUS": {
        "title": "Включить сохранение первой карты", "write": True, "cloud": "read",
        "note": "Доступно, только если сохранённых карт ещё нет. Робот сможет сохранять план. Объезд не начнётся.",
    },
    "NAME_MULTI_MAP": {
        "title": "Переименовать текущую карту", "write": True, "cloud": "read",
        "fields": {"floor": ["Этаж", 0, 62], "title": ["Название", "text", 24]},
        "note": "Название изменится и в Roborock. До 24 знаков, латинские буквы, цифры, пробелы и дефис.",
    },
    "NAME_SEGMENT": {
        "title": "Переименовать комнату на роботе", "write": True,
        "fields": {"floor": ["Этаж", 0, 62], "room": ["Комната", 1, 63], "title": ["Название", "text", 23]},
        "note": "Робот должен хранить названия комнат. В названии до 23 знаков и хотя бы одна латинская буква. "
                "Комнаты из облака переименовывайте в Roborock.",
    },
}
INVALID = "Проверьте параметры команды."
MAP_CHANGED = "Не удалось подтвердить текущую карту. Обновите список карт и проверьте этаж."
ROOM_CHANGED = "Список комнат изменился. Обновите карту перед переименованием."
NO_NAMES = "Робот не подтвердил текстовые названия всех комнат. Переименуйте комнату в Roborock."
UNCERTAIN = "Не удалось подтвердить изменение карты. Сверьте её с Roborock перед следующей командой."
NO_MAP = "Включить сохранение можно, только если карт ещё нет и режим нескольких этажей выключен."


def _check(ok, message):
    if not ok:
        raise PublicError(message)


def _int(value, minimum, maximum):
    return type(value) is int and minimum <= value <= maximum


def _title(value, limit):
    return (type(value) is str and 1 <= len(value) <= limit and value == value.strip()
            and re.fullmatch(r"[a-zA-Z0-9 -]+", value))


def _validate(name, args):
    _check(type(name) is str and name in SPECS and type(args) is dict, INVALID)
    fields = SPECS[name].get("fields", {})
    _check(args.keys() == fields.keys(), INVALID)
    for key, value in args.items():
        field = fields[key]
        if key == "title":
            _check(_title(value, field[2]), INVALID)
            if name == "NAME_SEGMENT":
                _check(re.search("[a-zA-Z]", value), "Добавьте в название комнаты хотя бы одну букву латиницы.")
        elif key == "enabled":
            _check(_int(value, 0, 1), INVALID)
        else:
            _check(_int(value, field[1], field[2]), INVALID)


async def _idle(driver, v1, floor=None, *, segments=False):
    status = await driver.read_status(v1)
    _check(status["state"] in (3, 8, 100) and status["error_code"] == 0
           and _int(status.get("in_cleaning"), 0, 0),
           "Дождитесь окончания уборки. Убедитесь, что ошибок нет, а робот ждёт или заряжается.")
    if floor is not None:
        code = status.get("map_status")
        # The two low bits indicate map presence and room segmentation.
        _check(_int(code, 0, 251) and code >> 2 == floor and code & 1 and (not segments or code & 2)
               and _int(status.get("map_present", 1), 1, 1)
               and _int(status.get("lab_status"), 1, 3) and status["lab_status"] & 1, MAP_CHANGED)
    return status


async def _maps(v1):
    """Compare names verbatim, preserving whitespace and empty strings."""
    data = await v1.maps.rpc_channel.send_command(Command.GET_MULTI_MAPS_LIST)
    _check(type(data) is list and len(data) == 1 and type(data[0]) is dict, MAP_CHANGED)
    rows = data[0].get("map_info")
    _check(type(rows) is list and len(rows) <= 63
           and _int(data[0].get("multi_map_count"), len(rows), len(rows)), MAP_CHANGED)
    maps = {}
    for row in rows:
        _check(type(row) is dict and not ("mapFlag" in row and "map_flag" in row), MAP_CHANGED)
        flag = row.get("mapFlag", row.get("map_flag"))
        title, created = row.get("name"), row.get("add_time")
        _check(_int(flag, 0, 62) and flag not in maps and type(title) is str and len(title) <= 255
               and (created is None or _int(created, 0, 2**63 - 1)), MAP_CHANGED)
        maps[flag] = (title, created)
    return maps


async def _offline(channel):
    data = await channel.send_command(Command.GET_OFFLINE_MAP_STATUS)
    if type(data) is list and len(data) == 1:
        data = data[0]
    _check(type(data) is dict and _int(data.get("common_switch_status"), 0, 1)
           and "commonSwitchStatus" not in data, "Не удалось проверить режим локальной карты.")
    return data["common_switch_status"]


async def _names(channel):
    # Stock firmware usually stores cloud room IDs here. Never replace those
    # IDs with strings or discard the third column of tags. Accept only the
    # Gen4 table with text names stored directly in miRoomId.
    rows = await channel.send_command(Command.GET_ROOM_MAPPING)
    _check(type(rows) is list and 1 <= len(rows) <= 63, NO_NAMES)
    names = {}
    for row in rows:
        _check(type(row) is list and len(row) == 2, NO_NAMES)
        room, name = row
        _check(_int(room, 1, 63) and room not in names and _title(name, 23)
               and re.search("[a-zA-Z]", name), NO_NAMES)
        names[room] = name
    _check(len({name.casefold() for name in names.values()}) == len(names), NO_NAMES)
    return names


async def _write(driver, v1, command, params, cloud, confirm):
    try:
        await driver.one_command(v1, command, params, cloud=cloud)
    except PublicError:
        raise
    except Exception:
        raise PublicError(UNCERTAIN) from None
    try:
        _check(await confirm(), UNCERTAIN)
    except Exception:
        raise PublicError(UNCERTAIN) from None


async def _enable_saving(driver, v1, cloud):
    _check(not await _maps(v1), NO_MAP)
    status = await _idle(driver, v1)
    # lab_status is a bit field. Writing 1 could disable multi-map mode.
    # Refuse the write if any other bit is set or a floor plan already exists.
    _check(_int(status.get("lab_status"), 0, 0) and _int(status.get("map_present"), 0, 0)
           and _int(status.get("map_status"), 252, 255), NO_MAP)

    async def confirm():
        return _int((await _idle(driver, v1)).get("lab_status"), 1, 1)

    await _write(driver, v1, Command.SET_LAB_STATUS, [{"lab_status": 1}], cloud, confirm)
    return {"Сохранение карты": "Включено"}


async def _rename_map(driver, v1, floor, title, cloud):
    maps = await _maps(v1)
    _check(floor in maps, MAP_CHANGED)
    _check(all(old.casefold() != title.casefold() for old, _ in maps.values()),
           "Карта с таким названием уже есть.")
    await _idle(driver, v1, floor)
    expected = maps | {floor: (title, maps[floor][1])}

    async def confirm():
        await _idle(driver, v1, floor)
        return await _maps(v1) == expected

    payload = [{"length": len(title.encode("ascii")), "multi_map": floor, "name": title}]
    await _write(driver, v1, Command.NAME_MULTI_MAP, payload, cloud, confirm)
    return {"Название карты": title}


async def _rename_room(driver, v1, channel, floor, room, title, cloud):
    _check(driver.snapshot and not driver.rooms_stale and driver.snapshot[0] == floor, ROOM_CHANGED)
    previous = {key: pair[0] for key, pair in driver.snapshot[1].items()}
    names = await _names(channel)
    _check(names == previous and room in names, ROOM_CHANGED)
    _check(all(old.casefold() != title.casefold() for old in names.values()),
           "Комната с таким названием уже есть.")
    await _idle(driver, v1, floor, segments=True)
    expected = names | {room: title}
    payload = [{"miRoomId": value, "robotRoomId": key} for key, value in expected.items()]

    async def confirm():
        await _idle(driver, v1, floor, segments=True)
        return await _names(channel) == expected

    # Invalidate previous mappings even if only the response was lost.
    driver.snapshot = driver.map_selection = None
    driver.rooms_stale = True
    await _write(driver, v1, Command.NAME_SEGMENT, payload, cloud, confirm)
    return {"Название комнаты": title}


async def execute(driver, v1, name, args, *, cloud=False):
    _validate(name, args)
    _check(type(cloud) is bool and models.canonical(driver.device.product.model) in models.MODELS,
           INVALID)
    _check(not driver.status_stale, "Обновите состояние робота перед командой.")
    _check(not driver.device.direct or not (cloud or SPECS[name].get("cloud")),
           "Для этой команды требуется подключение через Roborock.")
    try:
        if name == "SET_LAB_STATUS":
            return await _enable_saving(driver, v1, cloud)
        if name == "NAME_MULTI_MAP":
            return await _rename_map(driver, v1, args["floor"], args["title"], cloud)
        channel = driver.single_channel(v1, cloud=cloud)
        features = driver.firmware_features(await channel.send_command(Command.APP_GET_INIT_STATUS))
        if name == "NAME_SEGMENT":
            _check("is_room_name_supported" in features, NO_NAMES)
            return await _rename_room(driver, v1, channel, args["floor"], args["room"], args["title"], cloud)
        _check(name == "SET_OFFLINE_MAP_STATUS" and "is_offline_map_supported" in features,
               "Робот не подтвердил поддержку локальной карты.")
        target = args["enabled"]
        _check(await _offline(channel) != target, "Режим локальной карты уже установлен.")
        await _idle(driver, v1)

        async def confirm():
            return await _offline(channel) == target

        await _write(driver, v1, Command.SET_OFFLINE_MAP_STATUS, {"status": target}, cloud, confirm)
        return {"Локальная карта": "Включена" if target else "Выключена"}
    except PublicError:
        raise
    except Exception:
        raise PublicError("Не удалось проверить состояние карты. Команда не отправлена.") from None
