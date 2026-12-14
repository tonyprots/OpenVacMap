"""Selected Roborock V1 operations. Swift checks every write.

Formats follow python-roborock v7.40.1 (traits/v1, data/v1, map, docs/V1_API_COMMANDS.md),
home-assistant/core@d52a8e2 (roborock/vacuum.py and select.py), ioBroker.roborock@79df16e
(V1MapService.ts), DonSidro/LocalRock@1435535 (CleanSequence.kt and CleanTimeline.kt),
mark-schultz-wu/roborock-p20-offline@eb6d100 (COMMANDS.md), and rytilahti/python-miio@9a00e08
(vacuum.py, fresh_map and persist_map). Support depends on the firmware.
"""

import asyncio
import json
import re
import struct
from itertools import islice

from roborock import RoborockCommand as Command
from roborock.data.v1.dynamic_map import (
    DynamicDataResponse, DynamicMapDiffResponse, dynamic_data_params, dynamic_map_diff_params,
)
from roborock.data.v1.v1_clean_modes import CleaningMode, get_cleaning_mode_parameters
from roborock.devices.traits.v1.clean_summary import CleanSummaryConverter
from roborock.map.dynamic_blocks import decode_nonce_table, find_block, iter_blocks, parse_dynamic_value
from roborock.map.dynamic_state import PATH_ELEMENT_ID, page_limit

if __package__:
    from . import models
    from .connection import PublicError
else:
    import models
    from connection import PublicError


_FAN = {"101": "Тихо", "102": "Обычная", "103": "Турбо", "104": "Максимум", "108": "Макс+"}
_WATER = {"200": "Без воды", "201": "Низкая", "202": "Средняя", "203": "Высокая"}
_ROUTES = {"300": "Обычный", "301": "Тщательный", "303": "Особо тщательный", "304": "Быстрый"}
_MODE_NAMES = {"1": "Только пылесос", "2": "Пылесос и мытьё", "3": "Только мытьё", "4": "По комнатам"}
_FAN_READ = {**_FAN, "105": "Без всасывания", "106": "По комнатам", "110": "Автоматически"}
_WATER_READ = {**_WATER, "204": "По комнатам", "209": "Автоматически"}
_ROUTE_READ = {**_ROUTES, "305": "Особо тщательный", "302": "По комнатам", "306": "Автоматически"}
_STOP = {
    "STOP_SEGMENT_CLEAN": (3, (18, 6304, 6305, 6306), Command.STOP_SEGMENT_CLEAN),
    "STOP_ZONED_CLEAN": (2, (17, 6307, 6308, 6309), Command.STOP_ZONED_CLEAN),
}
_MAP_READS = {
    "GET_FRESH_MAP": (Command.GET_FRESH_MAP, "Проверить свежий снимок карты"),
    "GET_PERSIST": (Command.GET_PERSIST, "Проверить сохранённый план"),
    "GET_MAP": (Command.GET_MAP, "Прочитать карту в старом формате"),
    "GET_MAP_V2": (Command.GET_MAP_V2, "Прочитать карту версии 2"),
}
_INVALID = "Робот не подтвердил данные в ожидаемом формате."
_NOT_READY = "Дождитесь окончания уборки. Убедитесь, что ошибок нет, а робот ждёт или заряжается."
_ROOMS_CHANGED = "Не удалось подтвердить комнаты и этаж. Обновите список на карте."
_NOT_CONFIRMED = "Результат не подтверждён. Проверьте состояние в Roborock перед повтором."
_NO_PATH = "Робот не передал данные для обновления маршрута."
_SETTLE = 1


SPECS = {
    "GET_FW_FEATURES": {"title": "Проверить функции прошивки", "write": False},
    "GET_DOCK_INFO": {"title": "Проверить версию станции", "write": False},
    "APP_SPOT": {"title": "Убрать вокруг робота", "write": True,
                 "note": "Снимите робота с базы и поставьте на пол. После подтверждения он сразу начнёт уборку вокруг себя."},
    "APP_START_BUILD_MAP": {
        "title": "Построить первую карту", "write": True, "cloud": "read",
        "note": "Робот начнёт объезд дома с базы. Доступно, только если сохранённых карт ещё нет.",
    },
    "APP_RESUME_BUILD_MAP": {
        "title": "Продолжить построение карты", "write": True,
        "note": "Робот продолжит начатый объезд после паузы.",
    },
    "STOP_SEGMENT_CLEAN": {"title": "Завершить уборку комнат", "write": True,
                           "note": "Завершает текущее задание по комнатам целиком."},
    "STOP_ZONED_CLEAN": {"title": "Завершить уборку зоны", "write": True,
                         "note": "Завершает текущее задание по зонам целиком."},
    "GET_CUSTOM_MODE": {"title": "Проверить мощность всасывания", "write": False},
    "GET_CLEAN_MOTOR_MODE": {"title": "Посмотреть режим уборки", "write": False},
    "GET_WATER_BOX_CUSTOM_MODE": {"title": "Проверить подачу воды", "write": False},
    "SET_CLEAN_MOTOR_MODE": {
        "title": "Выбрать способ уборки", "write": True, "fields": {"mode": ["Способ уборки", _MODE_NAMES]},
        "note": "Обычная мощность, средняя подача воды и стандартный маршрут для включённых функций. "
                "Режим «По комнатам» берёт сохранённые настройки. Уборка не начнётся.",
    },
    "SET_MOP_MODE": {
        "title": "Изменить маршрут мытья", "write": True,
        "fields": {"route": ["Маршрут", _ROUTES]},
        "note": "При включённой подаче воды. Доступные маршруты зависят от прошивки.",
    },
    "GET_CUSTOMIZE_CLEAN_MODE": {"title": "Посмотреть настройки комнат", "write": False},
    "GET_CLEAN_SEQUENCE": {"title": "Посмотреть порядок уборки комнат", "write": False},
    "SET_CLEAN_SEQUENCE": {
        "title": "Поставить комнату первой", "write": True,
        "fields": {"floor": ["Этаж", 0, 62], "room": ["Комната", 1, 63]},
        "note": "Робот запомнит, с какой комнаты начинать уборку. Порядок остальных комнат не изменится.",
    },
    "SET_CLEAN_REPEAT_TIMES": {
        "title": "Задать число проходов", "write": True,
        "fields": {"repeat": ["Проходы", {"1": "Один", "2": "Два", "3": "Три"}]},
        "note": "Робот сохранит настройку. Для уборки комнат или зоны задайте число проходов отдельно.",
    },
    "SET_CUSTOMIZE_CLEAN_MODE": {
        "title": "Настроить уборку комнаты", "write": True,
        "fields": {"floor": ["Этаж", 0, 62], "room": ["Комната", 1, 63], "fan": ["Мощность", _FAN],
                   "water": ["Подача воды", _WATER], "route": ["Маршрут", _ROUTES]},
        "note": "Сохранит настройки комнаты на роботе. Они действуют в режиме «По комнатам». "
                "Остальные комнаты останутся без изменений.",
    },
    "GET_MULTI_MAPS_LIST": {"title": "Посмотреть сохранённые карты", "write": False, "cloud": "read"},
    **{name: {"title": title, "write": False, "cloud": "read",
              "note": "Проверка совместимости. Покажет размер сетки и число комнат, если прошивка вернёт план. "
                      "Активная карта не изменится."} for name, (_, title) in _MAP_READS.items()},
    "GET_MAP_STATUS": {"title": "Проверить активную карту", "write": False},
    "GET_MULTI_MAP": {
        "title": "Проверить сохранённую карту", "write": False, "cloud": "read",
        "fields": {"map": ["Номер карты из списка", 0, 62]},
        "note": "Загрузит сохранённый план без переключения этажа.",
    },
    "LOAD_MULTI_MAP": {
        "title": "Сменить активную карту", "write": True, "cloud": "write",
        "fields": {"map": ["Номер карты из списка", 0, 62]},
        "note": "Проверьте, что робот находится на нужном этаже. Карта изменится и в Roborock. Уборка не начнётся.",
    },
    "GET_CLEAN_DETAIL": {
        "title": "Посмотреть события уборки", "write": False,
        "fields": {"record": ["Номер уборки, начиная с последней", 1, 10]},
        "note": "Покажет первую страницу событий, если робот передаёт их в истории.",
    },
    "GET_CLEAN_RECORD_MAP": {
        "title": "Посмотреть сведения о пройденном маршруте", "write": False, "cloud": "read",
        "fields": {"record": ["Номер уборки, начиная с последней", 1, 10]},
        "note": "Загрузит карту уборки и покажет статистику пути. Активная карта не изменится.",
    },
    "GET_DYNAMIC_MAP_DIFF": {
        "title": "Проверить обновления карты", "write": False, "cloud": "read",
        "note": "Во время уборки загрузит текущую карту и проверит, передаёт ли робот изменения отдельно.",
    },
    "GET_DYNAMIC_DATA": {
        "title": "Проверить последний отрезок пути", "write": False, "cloud": "read",
        "note": "Во время уборки запросит текущую карту и до 500 последних точек маршрута.",
    },
}

REASONS = {
    "GET_RECOVER_MAP": "Не удалось подтвердить, что резервную копию можно прочитать без восстановления карты.",
    "APP_SKIP_CURRENT_CLEANING_AREA": "Не подтверждено, как пропустить один участок, сохранив остальную уборку.",
    "GET_MOP_MOTOR_STATUS": "В SDK нет описания ответа для мотора швабры.",
    "GET_SEGMENT_STATUS": "Формат статуса отдельного сегмента для этих моделей не подтверждён.",
    "APP_GET_CLEAN_ESTIMATE_INFO": "Если прошивка передаёт процент уборки, он виден в данных о состоянии робота.",
    "GET_RT_CLEAN_DETAIL": "Площадь и длительность доступны на карте. Формат отдельного ответа не подтверждён.",
}


def _check(condition, message=_INVALID):
    if not condition:
        raise PublicError(message)


def _int(value, minimum, maximum):
    return type(value) is int and minimum <= value <= maximum


def _one(raw):
    return raw[0] if isinstance(raw, list) and len(raw) == 1 else raw


def _mode(labels, code):
    _check(type(code) is int and str(code) in labels)
    return labels[str(code)]


def _floor(status):
    value = status.get("map_status")
    _check(_int(value, 0, 251), _ROOMS_CHANGED)
    return value >> 2


def _idle(status):
    _check(status["state"] in (3, 8, 100) and status["error_code"] == 0
           and _int(status.get("in_cleaning"), 0, 0), _NOT_READY)


def _read(driver, v1, command, params=None):
    return driver.single_channel(v1, cloud=not driver.device.direct).send_command(command, params=params)


async def _features(driver, v1):
    raw = await _read(driver, v1, Command.APP_GET_INIT_STATUS)
    fields = driver.firmware_fields(raw)
    features = models.decode(driver.device.product.model, *fields)
    _check(features is not None, "Модель не подтвердила эту функцию.")
    return features


async def _check_route(driver, v1, route):
    features = await _features(driver, v1)
    _check(features.new_feature_info and route in models.routes(features),
           "Робот не подтвердил выбранный маршрут.")
    return features


def _check_motors(status):
    _mode(_FAN_READ, status.get("fan_power"))
    _mode(_WATER_READ, status.get("water_box_mode"))
    _mode(_ROUTE_READ, status.get("mop_mode"))


async def _set_mode(driver, v1, name, args, cloud):
    if name == "SET_MOP_MODE":
        route = args["route"]
        await _check_route(driver, v1, route)
        expected = {"mop_mode": route}
        command, params = Command.SET_MOP_MODE, [route]
    else:
        features = await _features(driver, v1)
        _check(features.new_feature_info and args["mode"] in models.modes(features),
               "Робот не подтвердил выбранный режим уборки.")
        mode = models.MODES[args["mode"]]
        if mode == CleaningMode.CUSTOM:
            rooms = await _room_modes(driver, v1)
            _check(rooms, "На роботе пока нет настроек комнат.")
        params = get_cleaning_mode_parameters(mode, features)
        expected, = params
        command = Command.SET_CLEAN_MOTOR_MODE
    status = await driver.read_status(v1)
    _idle(status)
    _check_motors(status)
    if name == "SET_MOP_MODE":
        _check(status["fan_power"] not in (106, 110) and status["mop_mode"] not in (302, 306)
               and _int(status["water_box_mode"], 201, 203), "Выберите обычный режим с подачей воды.")
    _check(any(status[k] != value for k, value in expected.items()), "Эти настройки уже действуют.")
    driver.status_stale = True
    await driver.one_command(v1, command, params, cloud=cloud)
    await asyncio.sleep(_SETTLE)
    after = await driver.read_status(v1)
    _check(all(type(after.get(k)) is int and after[k] == value for k, value in expected.items()), _NOT_CONFIRMED)
    driver.status_stale = False
    if name == "SET_MOP_MODE":
        return {"Маршрут": _mode(_ROUTES, route)}
    return {"Способ уборки": _mode(_MODE_NAMES, args["mode"])}


async def _room_modes(driver, v1):
    raw = await _read(driver, v1, Command.GET_CUSTOMIZE_CLEAN_MODE)
    _check(isinstance(raw, list) and len(raw) <= 63)
    modes = {}
    for row in raw:
        _check(isinstance(row, dict) and _int(row.get("segment"), 1, 63) and row["segment"] not in modes)
        _check_motors(row)
        _check(row["fan_power"] not in (106, 110) and row["water_box_mode"] not in (204, 209)
               and row["mop_mode"] not in (302, 306))
        if "repeat" in row:
            _check(_int(row["repeat"], 1, 3))
        if "seq_type" in row:
            _check(_int(row["seq_type"], 0, 1))
        modes[row["segment"]] = row
    return modes


def _describe_room(row):
    parts = [_mode(_FAN_READ, row["fan_power"]), _mode(_WATER_READ, row["water_box_mode"]),
             _mode(_ROUTE_READ, row["mop_mode"])]
    if "repeat" in row:
        parts.append(f'×{row["repeat"]}')
    if row.get("seq_type") == 1:
        parts.append("сначала пылесос, затем мытьё")
    return " · ".join(parts)


async def _set_room(driver, v1, args, cloud):
    floor, room = args["floor"], args["room"]
    snapshot = driver.snapshot
    _check(snapshot and not driver.rooms_stale and snapshot[0] == floor and room in snapshot[1], _ROOMS_CHANGED)
    _check(args["fan"] in models.fan_codes(driver.device.product.model), "Эта мощность недоступна на выбранной модели.")
    _check(args["water"] != 200 or args["route"] == 300, "Без воды выберите обычный маршрут.")
    features = await _check_route(driver, v1, args["route"])
    _check(4 in models.modes(features) and args["water"] in models.water_codes(features),
           "Робот не подтвердил настройки уборки по комнатам.")
    _check(await driver.read_rooms(v1) == snapshot[1], _ROOMS_CHANGED)
    # SET replaces the entire table. Keep the original fields for each segment
    # and omit unknown parameters and IDs from other floors.
    modes = await _room_modes(driver, v1)
    _check(modes.keys() <= snapshot[1].keys(), _ROOMS_CHANGED)
    known = {"segment", "fan_power", "water_box_mode", "mop_mode", "repeat", "seq_type"}
    _check(all(row.keys() <= known for row in modes.values()), "У комнат есть дополнительные параметры. Сохраните изменения в Roborock.")
    new = {**modes.get(room, {}), "segment": room, "fan_power": args["fan"],
           "water_box_mode": args["water"], "mop_mode": args["route"]}
    _check(new != modes.get(room), "Для комнаты уже заданы эти настройки.")
    _check(not new.get("seq_type") or new["water_box_mode"] != 200,
           "В этой комнате включено мытьё после уборки пылесосом.")
    modes[room] = new
    status = await driver.read_status(v1)
    _idle(status)
    _check(_floor(status) == floor and driver.snapshot == snapshot, _ROOMS_CHANGED)
    driver.status_stale = True
    await driver.one_command(v1, Command.SET_CUSTOMIZE_CLEAN_MODE, list(modes.values()), cloud=cloud)
    after = await _room_modes(driver, v1)
    _check(after.keys() == modes.keys() and all(row.items() <= after[key].items() for key, row in modes.items()),
           _NOT_CONFIRMED)
    _check(_floor(await driver.read_status(v1)) == floor, _NOT_CONFIRMED)
    driver.status_stale = False
    return {f"Комната {room}": _describe_room(after[room])}


async def _maps(v1):
    raw = await v1.maps.rpc_channel.send_command(Command.GET_MULTI_MAPS_LIST)
    _check(isinstance(raw, list) and len(raw) == 1 and isinstance(raw[0], dict))
    rows = raw[0].get("map_info")
    _check(isinstance(rows, list) and len(rows) <= 63)
    if "multi_map_count" in raw[0]:
        _check(_int(raw[0]["multi_map_count"], len(rows), len(rows)))
    maps = {}
    for entry in rows:
        _check(isinstance(entry, dict) and not ("mapFlag" in entry and "map_flag" in entry))
        flag = entry.get("mapFlag", entry.get("map_flag"))
        _check(_int(flag, 0, 62) and flag not in maps)
        name = entry.get("name", "")
        _check(isinstance(name, str))
        maps[flag] = "".join(c for c in name if c.isprintable()).strip()[:80] or "Без названия"
    return maps


async def _map_command(driver, v1, name, args, cloud):
    maps = await _maps(v1)
    if name == "GET_MULTI_MAPS_LIST":
        return {f"Карта №{flag}": title for flag, title in maps.items()} or {"Сохранено карт": 0}
    target = args["map"]
    _check(target in maps, "Такой карты нет в свежем списке Roborock.")
    if name == "GET_MULTI_MAP":
        blocks = await _map_blocks(v1, Command.GET_MULTI_MAP, {"map_index": target})
        return {"Карта": maps[target], **_map_stats(blocks)}
    status = await driver.read_status(v1)
    _idle(status)
    current = _floor(status)
    _check(current in maps, "Не удалось подтвердить текущую карту.")
    _check(current != target, "Эта карта уже активна.")
    # If the response is lost, the previous room list and selection may be stale.
    driver.snapshot = driver.map_selection = None
    driver.status_stale = driver.rooms_stale = True
    await driver.one_command(v1, Command.LOAD_MULTI_MAP, [target], cloud=cloud)
    await asyncio.sleep(_SETTLE)
    _check(_floor(await driver.read_status(v1)) == target, _NOT_CONFIRMED)
    return {"Активная карта": f"№{target} · {maps[target]}"}


async def _build_map(driver, v1, name, cloud):
    if name == "APP_START_BUILD_MAP":
        features = await _features(driver, v1)
        _check(features.is_support_quick_map_builder, "Прошивка не подтвердила быстрое построение карты.")
        _check(not await _maps(v1), "В памяти уже есть карты. Создайте новый этаж в Roborock.")
        status = await driver.read_status(v1)
        _idle(status)
        _check(status["state"] in (8, 100) and status["battery"] >= 20, "Поставьте робота на базу. Заряд должен быть не ниже 20 %.")
        _check(_int(status.get("map_status"), 252, 255) and _int(status.get("map_present"), 0, 0)
               and _int(status.get("lab_status"), 1, 1), "Не удалось подтвердить, что карта отсутствует и сохранение включено.")
        command = Command.APP_START_BUILD_MAP
    else:
        status = await driver.read_status(v1)
        _check(status["state"] == 10 and not status["error_code"] and _int(status.get("in_cleaning"), 4, 4),
               "Робот не подтвердил паузу в построении карты.")
        command = Command.APP_RESUME_BUILD_MAP
    driver.snapshot = driver.map_selection = None
    driver.status_stale = driver.rooms_stale = True
    await driver.one_command(v1, command, cloud=cloud)
    return {}


async def _sequence(driver, v1, args, cloud):
    if args:
        features = await _features(driver, v1)
        _check(features.is_order_segment_clean_supported, "Робот не подтвердил настройку порядка комнат.")
        snapshot = driver.snapshot
        _check(snapshot and not driver.rooms_stale and snapshot[0] == args["floor"]
               and args["room"] in snapshot[1], _ROOMS_CHANGED)
        _check(await driver.read_rooms(v1) == snapshot[1], _ROOMS_CHANGED)
    order = await _read(driver, v1, Command.GET_CLEAN_SEQUENCE)
    _check(isinstance(order, list) and len(order) <= 63 and all(_int(i, 1, 63) for i in order)
           and len(set(order)) == len(order))
    if args:
        _check(set(order) <= snapshot[1].keys(), _ROOMS_CHANGED)
        updated = [args["room"]] + [i for i in order if i != args["room"]]
        _check(updated != order, "Комната уже стоит первой.")
        status = await driver.read_status(v1)
        _idle(status)
        _check(_floor(status) == args["floor"] and driver.snapshot == snapshot, _ROOMS_CHANGED)
        driver.status_stale = True
        await driver.one_command(v1, Command.SET_CLEAN_SEQUENCE, updated, cloud=cloud)
        order = await _read(driver, v1, Command.GET_CLEAN_SEQUENCE)
        _check(order == updated and all(type(i) is int for i in order), _NOT_CONFIRMED)
        _check(_floor(await driver.read_status(v1)) == args["floor"], _NOT_CONFIRMED)
        driver.status_stale = False
    return {"Порядок комнат": " → ".join(map(str, order)) if order else "Не задан"}


async def _repeat(driver, v1, count, cloud):
    features = await _features(driver, v1)
    _check(features.is_clean_count_setting_supported, "Робот не подтвердил настройку числа проходов.")
    status = await driver.read_status(v1)
    _idle(status)
    _check(_int(status.get("repeat"), 1, 3))
    _check(status["repeat"] != count, "Это число проходов уже установлено.")
    driver.status_stale = True
    await driver.one_command(v1, Command.SET_CLEAN_REPEAT_TIMES, {"repeat": count}, cloud=cloud)
    after = await driver.read_status(v1)
    _check(_int(after.get("repeat"), count, count), _NOT_CONFIRMED)
    driver.status_stale = False
    return {"Проходов": count}


async def _map_blocks(v1, command, params=None):
    raw = await v1.map_content.rpc_channel.send_command(command, params=params)
    _check(type(raw) is bytes and 20 <= len(raw) <= 8_000_000 and raw.startswith(b"rr"))
    start = struct.unpack_from("<H", raw, 2)[0]
    _check(20 <= start < len(raw))
    blocks = list(islice(iter_blocks(raw, start), 513))
    _check(0 < len(blocks) <= 512)
    return blocks


def _map_stats(blocks):
    """Block 2 holds the V1 grid. Flags 8 and 16 in block 17 mark removed cells."""
    images = [b for b in blocks if b.block_type == 2]
    masks = [b.payload for b in blocks if b.block_type == 17]
    _check(len(images) == 1 and images[0].header_length >= 24 and len(masks) <= 1)
    image = images[0]
    bottom, left, height, width = struct.unpack("<iiii", image.extra_header[-16:])
    _check(0 <= left < left + width <= 1024 and 0 <= bottom < bottom + height <= 1024
           and len(image.payload) == width * height)
    removed = masks[0] if masks else None
    _check(removed is None or len(removed) == len(image.payload))
    rooms = {cell >> 3 for i, cell in enumerate(image.payload)
             if cell & 7 == 7 and cell not in (7, 255) and (removed is None or not removed[i] & 24)}
    return {"Комнат на плане": len(rooms), "Сетка плана": f"{width} × {height} ячеек"}


def _path_stats(blocks):
    path = find_block(blocks, PATH_ELEMENT_ID)
    _check(path is not None and path.header_length == 20, _NO_PATH)
    count, point_size, _ = struct.unpack("<III", path.extra_header)
    _check(point_size == 4 and len(path.payload) == count * point_size, _NO_PATH)
    result = {"Точек маршрута": count}
    mop = find_block(blocks, 18)
    if mop and len(mop.payload) == count and all(i in (0, 1) for i in mop.payload):
        result["Из них с мытьём"] = sum(mop.payload)
    return result


async def _record(driver, v1, name, number):
    raw = await _read(driver, v1, Command.GET_CLEAN_SUMMARY)
    summary = CleanSummaryConverter().convert(raw)
    ids = summary.records
    _check(isinstance(ids, list) and 0 < len(ids) <= 5000 and all(_int(t, 1, 2**32 - 1) for t in ids))
    recent = sorted(set(ids), reverse=True)
    _check(number <= len(recent), "В истории нет уборки с таким номером.")
    start = recent[number - 1]
    if name == "GET_CLEAN_RECORD_MAP":
        return _path_stats(await _map_blocks(v1, Command.GET_CLEAN_RECORD_MAP, {"start_time": start}))
    raw = _one(await _read(driver, v1, Command.GET_CLEAN_DETAIL, {"begin": start, "type": 0, "id": 0, "from": 0}))
    _check(isinstance(raw, dict) and isinstance(raw.get("events"), list) and len(raw["events"]) <= 512)
    _check(_int(raw.get("from", 0), 0, 0) and _int(raw.get("more", 0), 0, 1))
    names = {25: "Начало уборки", 52: "Промывка салфетки", 54: "Выгрузка пыли", 61: "Дополнительная уборка"}
    result = {}
    for event in raw["events"]:
        _check(isinstance(event, dict) and _int(event.get("i"), 0, 65535)
               and _int(event.get("t"), start, start + 7 * 86400))
        title = names.get(event["i"])
        if event["i"] == 42:
            data = event.get("e")
            if isinstance(data, str) and len(data) <= 4096:
                data = json.loads(data)
            if isinstance(data, dict) and _int(data.get("2"), 1, 30) and type(data.get("421")) is int:
                title = f'Комната {data["2"]}'
        if title:
            mins, sec = divmod(event["t"] - start, 60)
            result[f"{len(result) + 1} · {mins}:{sec:02}"] = title
        if len(result) == 64:
            break
    if raw.get("more") or len(result) == 64:
        result["Охват"] = "Часть событий"
    return result or {"Распознано событий": 0}


async def _dynamic(driver, v1, name):
    features = await _features(driver, v1)
    _check(features.is_support_incremental_map, _NO_PATH)
    before = await driver.read_status(v1)
    _check(before["state"] in (5, 11, 17, 18, *range(6301, 6310)) and not before["error_code"],
           "Путь можно проверить во время уборки.")
    _floor(before)
    blocks = await _map_blocks(v1, Command.GET_MAP_V1)
    table = find_block(blocks, 34)
    _check(table is not None and len(table.payload) <= 1280, _NO_PATH)
    nonce = decode_nonce_table(table).map_nonce
    _check(nonce is not None, _NO_PATH)
    raw = _one(await _read(driver, v1, Command.GET_DYNAMIC_MAP_DIFF, dynamic_map_diff_params(nonce)))
    _check(isinstance(raw, dict) and _int(raw.get("result"), 0, 0)
           and _int(raw.get("nonce"), -(2**31), 2**32 - 1) and isinstance(raw.get("diff"), dict)
           and len(raw["diff"]) <= 256, _NO_PATH)
    diff = DynamicMapDiffResponse.from_dict(raw)
    _check(diff.is_for_map(nonce) and _floor(await driver.read_status(v1)) == _floor(before), _NO_PATH)
    if name == "GET_DYNAMIC_MAP_DIFF":
        return {"Обновление карты": "Получено", "Слоёв в ответе": len(diff.diff)}
    path = diff.diff.get(PATH_ELEMENT_ID)
    _check(path and _int(path.nonce, -(2**31), 2**32 - 1) and _int(path.max_len, 1, 2_000_000), _NO_PATH)
    length = min(page_limit(PATH_ELEMENT_ID), path.max_len)
    offset = path.max_len - length
    params = dynamic_data_params(path.nonce, PATH_ELEMENT_ID, offset, length)
    raw = _one(await _read(driver, v1, Command.GET_DYNAMIC_DATA, params))
    _check(isinstance(raw, dict) and isinstance(raw.get("data"), str) and len(raw["data"]) <= 65536
           and _int(raw.get("nonce"), -(2**31), 2**32 - 1)
           and _int(raw.get("start"), offset, offset) and _int(raw.get("len"), 1, length)
           and _int(raw.get("data_id"), PATH_ELEMENT_ID, PATH_ELEMENT_ID), _NO_PATH)
    page = DynamicDataResponse.from_dict(raw)
    _check(page.is_success and (page.nonce & 0xFFFFFFFF) == (path.nonce & 0xFFFFFFFF), _NO_PATH)
    result = _path_stats(parse_dynamic_value(page.decoded_data))
    _check(result["Точек маршрута"] == page.len, _NO_PATH)
    return result


async def _execute(driver, v1, name, args, cloud):
    if name == "GET_FW_FEATURES":
        ids = await _read(driver, v1, Command.GET_FW_FEATURES)
        if isinstance(ids, list) and len(ids) == 1 and isinstance(ids[0], list):
            ids = ids[0]
        _check(isinstance(ids, list) and len(ids) <= 512 and all(_int(i, 1, 65535) for i in ids))
        known = {112: "Разделение комнат", 114: "Порядок комнат", 116: "Сегменты карты",
                 119: "Настройка подсветки", 120: "Несколько этажей", 122: "Обзор таймеров",
                 123: "Порядок уборки", 125: "Дистанционное управление"}
        return {"Признаков прошивки": len(set(ids)), **{title: "Да" for key, title in known.items() if key in ids}}
    if name == "GET_DOCK_INFO":
        info = _one(await _read(driver, v1, Command.GET_DOCK_INFO))
        _check(isinstance(info, dict) and isinstance(info.get("version"), str)
               and re.fullmatch(r"[vV]?\d{1,5}(?:[._-]\d{1,6}){1,4}", info["version"]),
               "Станция не передала номер версии.")
        return {"Версия станции": info["version"]}
    if name == "APP_SPOT":
        status = await driver.read_status(v1)
        _idle(status)
        _check(status["state"] == 3, "Поставьте робота на пол там, где хотите убрать.")
        await driver.one_command(v1, Command.APP_SPOT, cloud=cloud)
        return {}
    if name in ("APP_START_BUILD_MAP", "APP_RESUME_BUILD_MAP"):
        return await _build_map(driver, v1, name, cloud)
    if name in _STOP:
        job, states, command = _STOP[name]
        status = await driver.read_status(v1)
        _check(status["state"] in (*states, 10) and _int(status.get("in_cleaning"), job, job)
               and status["error_code"] == 0, "Сейчас нет соответствующего задания.")
        await driver.one_command(v1, command, cloud=cloud)
        return {}
    if name == "GET_CUSTOM_MODE":
        return {"Мощность": _mode(_FAN_READ, _one(await _read(driver, v1, Command.GET_CUSTOM_MODE)))}
    if name == "GET_WATER_BOX_CUSTOM_MODE":
        return {"Подача воды": _mode(_WATER_READ, _one(await _read(driver, v1, Command.GET_WATER_BOX_CUSTOM_MODE)))}
    if name == "GET_CLEAN_MOTOR_MODE":
        row = _one(await _read(driver, v1, Command.GET_CLEAN_MOTOR_MODE))
        _check(isinstance(row, dict))
        _check_motors(row)
        return {"Мощность": _mode(_FAN_READ, row["fan_power"]), "Подача воды": _mode(_WATER_READ, row["water_box_mode"]),
                "Маршрут": _mode(_ROUTE_READ, row["mop_mode"])}
    if name in ("SET_MOP_MODE", "SET_CLEAN_MOTOR_MODE"):
        return await _set_mode(driver, v1, name, args, cloud)
    if name == "GET_CUSTOMIZE_CLEAN_MODE":
        modes = await _room_modes(driver, v1)
        return {f"Комната {k}": _describe_room(v) for k, v in modes.items()} or {"Комнат с настройками": 0}
    if name == "SET_CUSTOMIZE_CLEAN_MODE":
        return await _set_room(driver, v1, args, cloud)
    if name in ("GET_CLEAN_SEQUENCE", "SET_CLEAN_SEQUENCE"):
        return await _sequence(driver, v1, args, cloud)
    if name == "SET_CLEAN_REPEAT_TIMES":
        return await _repeat(driver, v1, args["repeat"], cloud)
    if name == "GET_MAP_STATUS":
        raw = _one(await _read(driver, v1, Command.GET_MAP_STATUS))
        value = raw.get("map_status") if isinstance(raw, dict) else raw
        _check(_int(value, 0, 251) and value == (await driver.read_status(v1)).get("map_status"))
        return {"Номер активной карты": value >> 2}
    if name in ("GET_MULTI_MAPS_LIST", "GET_MULTI_MAP", "LOAD_MULTI_MAP"):
        return await _map_command(driver, v1, name, args, cloud)
    if name in _MAP_READS:
        # The V1 map channel accepts only binary MQTT responses. Never follow URLs,
        # use the map_content cache or retry with a different method.
        return _map_stats(await _map_blocks(v1, _MAP_READS[name][0]))
    if name in ("GET_CLEAN_RECORD_MAP", "GET_CLEAN_DETAIL"):
        return await _record(driver, v1, name, args["record"])
    if name in ("GET_DYNAMIC_MAP_DIFF", "GET_DYNAMIC_DATA"):
        return await _dynamic(driver, v1, name)
    raise PublicError("Команда не поддерживается.")


async def execute(driver, v1, name, args, *, cloud=False):
    spec = SPECS.get(name) if type(name) is str else None
    _check(spec and type(args) is dict and type(cloud) is bool
           and models.canonical(driver.device.product.model) in models.MODELS,
           "Эта команда недоступна.")
    fields = spec.get("fields", {})
    _check(args.keys() == fields.keys(), "Проверьте параметры команды.")
    for key, value in args.items():
        field = fields[key]
        _check(type(value) is int and (str(value) in field[1] if len(field) == 2 else field[1] <= value <= field[2]),
               "Проверьте параметры команды.")
    if spec.get("cloud"):
        _check(not driver.device.direct, "Для этой команды требуется подключение через Roborock.")
    if spec.get("cloud") == "write":
        _check(cloud, "Для смены карты разрешите управление вне дома.")
    if spec["write"]:
        _check(not driver.status_stale, "Обновите состояние робота перед командой.")
    try:
        return await _execute(driver, v1, name, args, cloud)
    except PublicError:
        raise
    except Exception:
        raise PublicError(_NOT_CONFIRMED if spec["write"] else _INVALID) from None
