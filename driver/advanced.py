"""V1 settings. Only RPC methods and fields explicitly listed here are allowed.

The main schemas come from python-roborock v7.40.1, devices/traits/v1 and
docs/V1_API_COMMANDS.md. Additional V1 examples come from these sources.
  rytilahti/python-miio@9a00e08, miio/integrations/roborock/vacuum/vacuum.py
  Hypfer/Valetudo@08162e5, backend/lib/robots/roborock/RoborockS{7,8}ValetudoRobot.js
  DonSidro/LocalRock@1435535, RobotSettings.kt and SmartWashSettingsTest.kt
  mark-schultz-wu/roborock-p20-offline@eb6d100, COMMANDS.md
  copystring/ioBroker.roborock@79df16e, src/lib/features/vacuum/a179_features.ts

An example from another model cannot establish support on this robot.
Read the setting before changing it, then verify the result without retrying the write.
"""

import re
from dataclasses import dataclass

from roborock import RoborockCommand as Command
from roborock.data import RoborockDockTypeCode, RoborockStateCode
from roborock.device_features import RoborockDockFeatures

if __package__:
    from . import map_settings
    from .models import CARPET_LIFT
    from .connection import PublicError
else:
    import map_settings
    from models import CARPET_LIFT
    from connection import PublicError


UNKNOWN = "Робот не подтвердил формат этой настройки. Изменения не отправлены."
UNSUPPORTED = "Прошивка не подтвердила поддержку этой функции."
NO_DOCK = "Робот не подтвердил наличие станции с этой функцией."
UNCERTAIN = "Не удалось подтвердить результат. Проверьте состояние робота перед повторной командой."
INVALID = "Проверьте параметры команды."
SWITCH = {"0": "Выкл.", "1": "Вкл."}
CLOCK = {
    "start_hour": ["Час начала", 0, 23], "start_minute": ["Минута начала", 0, 59],
    "end_hour": ["Час окончания", 0, 23], "end_minute": ["Минута окончания", 0, 59],
}
DND_ACTIONS = {
    "resume": "Не продолжать уборку после зарядки", "vol": "Убавить громкость",
    "led": "Приглушить свет", "dust": "Отложить выгрузку пыли", "dry": "Отложить сушку",
}
BASE_TIMERS = {
    Command.GET_DND_TIMER: ("тихие часы", Command.SET_DND_TIMER, Command.CLOSE_DND_TIMER),
    Command.GET_VALLEY_ELECTRICITY_TIMER: (
        "часы зарядки", Command.SET_VALLEY_ELECTRICITY_TIMER, Command.CLOSE_VALLEY_ELECTRICITY_TIMER),
}
CARPET_PARAMS = ("stall_time", "current_low", "current_high", "current_integral")
COLLECT, WASH, DRY = "is_collectable", "is_washable", "is_dryable"
TWO_LEVELS = "is_two_gears_no_collision_supported"


@dataclass(frozen=True)
class Setting:
    label: str
    change: Command | None
    key: str | None = "status"
    choices: dict | None = None
    feature: str | None = None
    dock: str | None = None
    note: str = ""


SETTINGS = {
    Command.GET_SOUND_VOLUME: Setting("Громкость", Command.CHANGE_SOUND_VOLUME, None),
    Command.GET_CHILD_LOCK_STATUS: Setting(
        "Блокировка кнопок", Command.SET_CHILD_LOCK_STATUS, "lock_status", feature="is_set_child_supported",
        note="Если включить блокировку, робот перестанет реагировать на обычные нажатия кнопок."),
    Command.GET_LED_STATUS: Setting(
        "Подсветка кнопок", Command.SET_LED_STATUS, None, feature="is_led_status_switch_supported"),
    Command.GET_FLOW_LED_STATUS: Setting(
        "Динамическая подсветка", Command.SET_FLOW_LED_STATUS, feature="is_flow_led_setting_supported"),
    Command.GET_COLLISION_AVOID_STATUS: Setting(
        "Объезд препятствий", Command.SET_COLLISION_AVOID_STATUS, feature="is_avoid_collision_supported",
        choices={**SWITCH, "2": "Убрать больше площади", "3": "Меньше касаний"},
        note="Первые два варианта подходят роботам с переключателем. Последние два — моделям с двумя уровнями."),
    Command.GET_CARPET_MODE: Setting(
        "Усиление всасывания на ковре", Command.SET_CARPET_MODE, "enable", feature="is_carpet_supported"),
    Command.GET_CARPET_CLEAN_MODE: Setting(
        "Ковры при влажной уборке", Command.SET_CARPET_CLEAN_MODE, "carpet_clean_mode",
        {"0": "Объезжать", "1": "Поднимать салфетку", "2": "Игнорировать ковры"}, "is_carpet_supported",
        note="Если игнорировать ковры, робот может их намочить."),
    Command.APP_GET_CARPET_DEEP_CLEAN_STATUS: Setting(
        "Тщательная уборка ковров", Command.APP_SET_CARPET_DEEP_CLEAN_STATUS,
        feature="is_carpet_deep_clean_supported"),
    Command.GET_IDENTIFY_FURNITURE_STATUS: Setting(
        "Распознавание мебели", Command.SET_IDENTIFY_FURNITURE_STATUS, feature="is_support_furniture"),
    Command.GET_IDENTIFY_GROUND_MATERIAL_STATUS: Setting(
        "Распознавание покрытия", Command.SET_IDENTIFY_GROUND_MATERIAL_STATUS, feature="is_support_floor_edit"),
    Command.GET_CLEAN_FOLLOW_GROUND_MATERIAL_STATUS: Setting(
        "Уборка вдоль покрытия", Command.SET_CLEAN_FOLLOW_GROUND_MATERIAL_STATUS, feature="is_support_floor_direction"),
    Command.GET_MAP_BEAUTIFICATION_STATUS: Setting("Сглаживание карты", Command.SET_MAP_BEAUTIFICATION_STATUS),
    Command.GET_DUST_COLLECTION_SWITCH_STATUS: Setting(
        "Автовыгрузка пыли", Command.SET_DUST_COLLECTION_SWITCH_STATUS, dock=COLLECT,
        choices={"0": "Выкл.", "1": "После уборки", "2": "Чаще, в том числе во время уборки"}),
    Command.GET_DUST_COLLECTION_MODE: Setting(
        "Мощность выгрузки пыли", Command.SET_DUST_COLLECTION_MODE, "mode",
        {"0": "Автоматическая", "1": "Быстрая", "2": "Обычная", "4": "Максимальная"},
        "is_dust_collection_setting_supported", COLLECT),
    Command.GET_WASH_TOWEL_MODE: Setting(
        "Мойка салфетки", Command.SET_WASH_TOWEL_MODE, "wash_mode",
        {"0": "Лёгкая", "1": "Обычная", "2": "Тщательная", "8": "Очень тщательная", "10": "Умная"},
        dock=WASH),
    Command.APP_GET_DRYER_SETTING: Setting("Автосушка салфетки", Command.APP_SET_DRYER_SETTING, dock=DRY),
    Command.GET_AUTO_DELIVERY_CLEANING_FLUID: Setting(
        "Автоподача моющего средства", Command.SET_AUTO_DELIVERY_CLEANING_FLUID,
        feature="is_clean_fluid_delivery_supported", dock="is_clean_fluid_auto_delivery_supported"),
    Command.GET_WASH_WATER_TEMPERATURE: Setting(
        "Уровень нагрева воды", None, "wash_water_temperature", dock="is_high_tmp_water_supported"),
    Command.GET_HANDLE_LEAK_WATER_STATUS: Setting(
        "Обнаружение протечек", None, feature="is_water_leak_check_supported"),
    Command.GET_STRETCH_TAG_STATUS: Setting(
        "Выдвижение салфетки", Command.SET_STRETCH_TAG_STATUS, feature="is_corner_mop_stretch_supported"),
    Command.GET_RIGHT_BRUSH_STRETCH_STATUS: Setting(
        "Выдвижение боковой щётки", Command.SET_RIGHT_BRUSH_STRETCH_STATUS, feature="is_right_brush_stretch_supported"),
    Command.GET_DIRTY_OBJECT_DETECT_STATUS: Setting(
        "Распознавание загрязнений", Command.SET_DIRTY_OBJECT_DETECT_STATUS, feature="is_dirty_object_detect_supported"),
    Command.GET_GAP_DEEP_CLEAN_STATUS: Setting(
        "Уборка в щелях", Command.SET_GAP_DEEP_CLEAN_STATUS, feature="is_gap_deep_clean_supported"),
    Command.GET_PET_SUPPLIES_DEEP_CLEAN_STATUS: Setting(
        "Уборка вокруг мисок", Command.SET_PET_SUPPLIES_DEEP_CLEAN_STATUS, feature="is_pet_supplies_deep_clean_supported"),
    Command.GET_AP_MIC_LED_STATUS: Setting(
        "Индикатор голосового управления", None, feature="is_voice_control_led_supported"),
}
DOCK_ACTIONS = {
    Command.APP_START_COLLECT_DUST: ("Выгрузить пыль", COLLECT, (22,)),
    Command.APP_STOP_COLLECT_DUST: ("Остановить выгрузку пыли", COLLECT, (22,)),
    Command.APP_START_WASH: ("Вымыть салфетку", WASH, (23, 25)),
    Command.APP_STOP_WASH: ("Остановить мойку салфетки", WASH, (23, 25)),
    Command.APP_SET_DRYER_STATUS: ("Запустить или остановить сушку", DRY, ()),
}
REASONS = {
    "SET_WASH_WATER_TEMPERATURE": "Для этих станций нет проверенной шкалы нагрева воды.",
    "SET_HANDLE_LEAK_WATER_STATUS": "Настройки защиты от протечек оставлены в приложении Roborock.",
    "SET_AP_MIC_LED_STATUS": "Индикатор работы микрофона можно только проверить.",
    "APP_IGNORE_DIRTY_OBJECTS": "Нет способа проверить, какие препятствия робот перестанет объезжать.",
    "APP_SET_DIRTY_REPLENISH_CLEAN_STATUS": "Нет проверенного способа узнать, включена ли повторная уборка.",
    "APP_SET_CROSS_CARPET_CLEANING_STATUS": "Нет проверенного способа узнать, включена ли перекрёстная уборка ковров.",
    "START_WASH_THEN_CHARGE": "В справочнике SDK описан ответ об успехе без фактического запуска мойки.",
    "SET_AIRDRY_HOURS": "Нет проверенного формата длительности сушки для этой команды.",
    "APP_EMPTY_RINSE_TANK_WATER": "Слив воды требует совместимой станции и проверки её подключения.",
    "SET_WASH_TOWEL_PARAMS": "В SDK нет схемы дополнительных параметров мойки салфетки.",
    **dict.fromkeys(("APP_RESUME_PATROL", "APP_START_PATROL", "APP_START_PET_PATROL"),
                    "Для патрулирования с камерой не подтверждён формат команды."),
}


def _catalog():
    specs, commands, readers = {}, {}, {}

    def add(command, title, *, read=None, fields=None, note=""):
        specs[command.name] = {"title": title, "write": read is not None}
        if fields:
            specs[command.name]["fields"] = fields
        if note:
            specs[command.name]["note"] = note
        commands[command.name] = command
        readers[command] = read or command

    for query, setting in SETTINGS.items():
        add(query, setting.label)
        if setting.change:
            field = (["Громкость, %", 0, 100] if query == Command.GET_SOUND_VOLUME
                     else [setting.label, setting.choices or SWITCH])
            add(setting.change, f"{setting.label} · изменить", read=query, fields={"value": field}, note=setting.note)
    for query, (label, change, close) in BASE_TIMERS.items():
        add(query, f"Посмотреть {label}")
        add(change, f"Задать {label}", read=query, fields=CLOCK, note="По часам робота. Интервал может пересекать полночь.")
        add(close, f"Отключить {label}", read=query)
    add(Command.SET_DND_TIMER_ACTIONS, "Ограничения в тихие часы", read=Command.GET_DND_TIMER,
        fields={key: [label, SWITCH] for key, label in DND_ACTIONS.items()},
        note="Заменяет все пять ограничений. Часы не изменятся.")
    add(Command.GET_CURRENT_SOUND, "Голосовой пакет")
    add(Command.GET_SOUND_PROGRESS, "Установка голосового пакета")
    add(Command.TEST_SOUND_VOLUME, "Воспроизвести пробный звук", read=Command.GET_SOUND_VOLUME,
        note="Робот подаст сигнал на текущей громкости.")
    add(Command.GET_SMART_WASH_PARAMS, "Частота мойки салфетки")
    add(Command.SET_SMART_WASH_PARAMS, "Задать частоту мойки салфетки", read=Command.GET_SMART_WASH_PARAMS,
        fields={"minutes": ["Интервал", {"0": "После каждой комнаты",
                                         **{str(i): f"{i} мин" for i in range(10, 51, 5)}}]})
    for command, (title, _, _) in DOCK_ACTIONS.items():
        fields = {"value": ["Сушка", {"0": "Остановить", "1": "Запустить"}]} if command == Command.APP_SET_DRYER_STATUS else None
        add(command, title, read=command, fields=fields,
            note="Только на совместимой станции. Действие начнётся сразу.")
    return specs, commands, readers


SPECS, _COMMANDS, _READERS = _catalog()


def _require(ok, message=UNKNOWN):
    if not ok:
        raise PublicError(message)


def _number(value, low=0, high=1):
    _require(type(value) is int and low <= value <= high)
    return value


def _field(obj, key):
    parts = key.split("_")
    alias = parts[0] + "".join(part.title() for part in parts[1:])
    _require(isinstance(obj, dict) and (alias == key or alias not in obj or key not in obj))
    return obj.get(key, obj.get(alias))


def _dock_features(current):
    code = current.get("dock_type")
    _require(type(code) is int and code >= 0 and code in RoborockDockTypeCode._value2member_map_, NO_DOCK)
    dss = current.get("dss")
    has_am = None if dss is None else (_number(dss, 0, 2**32 - 1) & 3) == 2
    return RoborockDockFeatures.from_dock_type(RoborockDockTypeCode(code), has_am)


def require_dock(current, capability):
    dock = _dock_features(current)
    _require(getattr(dock, capability) is True, NO_DOCK)
    return current["dock_type"]


def _text_rooms(current, rooms):
    # The SDK reduces get_room_mapping to segment and ID pairs. Numeric
    # cloud IDs and empty values cannot serve as room names. Before writing,
    # map_settings also checks the firmware flag and the complete table.
    code = current.get("map_status")
    if not (type(code) is int and 0 <= code <= 251 and code & 3 == 3
            and type(current.get("map_present", 1)) is int and current.get("map_present", 1) == 1
            and type(current.get("lab_status")) is int and current["lab_status"] in (1, 3)
            and type(rooms) is dict and 1 <= len(rooms) <= 63):
        return False
    names = set()
    for number, pair in rooms.items():
        if not (type(number) is int and 1 <= number <= 63 and type(pair) is tuple and len(pair) == 2):
            return False
        value = pair[0]
        if not (map_settings._title(value, 23) and re.search("[a-zA-Z]", value)):
            return False
        key = value.casefold()
        if key in names or key in ("none", "null"):
            return False
        names.add(key)
    return True


def hardware_hints(current, rooms):
    """Use existing data only. These hints do not replace pre-write checks."""
    result = dict(collect=False, wash=False, dry=False, docked=False, collecting=False,
                  washing=False, drying=False, roomNames=False, mopRoute=None)
    if type(current) is not dict:
        return result
    state = current.get("state")
    if (type(state) is not int or state not in RoborockStateCode._value2member_map_
            or state in (0, 9, 12, 101) or type(current.get("error_code")) is not int or current["error_code"]):
        return result
    route = current.get("mop_mode")
    if type(route) is int and route in (300, 301, 303, 304, 305):
        result["mopRoute"] = route
    result["roomNames"] = _text_rooms(current, rooms)
    try:
        dock = _dock_features(current)
        _number(current.get("dock_error_status", 0), 0, 0)
    except PublicError:
        return result
    collecting = dock.is_collectable and state == 22
    washing = dock.is_washable and state in (23, 25)
    charging = state in (8, 100)
    dry = current.get("dry_status")
    result.update(collect=dock.is_collectable, wash=dock.is_washable, dry=dock.is_dryable,
                  docked=charging or collecting or washing, collecting=collecting, washing=washing,
                  drying=dock.is_dryable and charging and type(dry) is int and dry == 1)
    return result


def _variants(query, setting, flags, model):
    """Keep the UI option codes separate from the values sent over the wire."""
    if query == Command.GET_SOUND_VOLUME:
        return {i: i for i in range(101)}
    if query == Command.GET_WASH_WATER_TEMPERATURE:
        return {i: i for i in range(4)}
    if query == Command.GET_COLLISION_AVOID_STATUS:
        return {2: 1, 3: 2} if TWO_LEVELS in flags else {0: 0, 1: 1}
    if query == Command.GET_CARPET_CLEAN_MODE:
        _require(model in CARPET_LIFT, UNSUPPORTED)
        return {0: 0, 1: CARPET_LIFT[model], 2: 2}
    result = {int(key): int(key) for key in (setting.choices or SWITCH)}
    if query == Command.GET_DUST_COLLECTION_SWITCH_STATUS and "is_auto_collection_2_supported" not in flags:
        del result[2]
    if query == Command.GET_WASH_TOWEL_MODE:
        if "is_dirty_replenish_clean_supported" in flags:
            del result[8]
        else:
            del result[10]
            if "is_super_deep_wash_supported" not in flags:
                del result[8]
    return result


def _setting_value(query, obj, variants):
    setting = SETTINGS[query]
    # Some switches in the P20 examples return a bare number.
    scalar = type(obj) is int and query in (
        Command.GET_CLEAN_FOLLOW_GROUND_MATERIAL_STATUS, Command.GET_IDENTIFY_GROUND_MATERIAL_STATUS,
        Command.GET_IDENTIFY_FURNITURE_STATUS, Command.GET_HANDLE_LEAK_WATER_STATUS,
        Command.GET_PET_SUPPLIES_DEEP_CLEAN_STATUS, Command.GET_GAP_DEEP_CLEAN_STATUS,
        Command.GET_RIGHT_BRUSH_STRETCH_STATUS, Command.GET_STRETCH_TAG_STATUS,
        Command.GET_DIRTY_OBJECT_DETECT_STATUS,
    )
    value = obj if setting.key is None or scalar else _field(obj, setting.key)
    _require(type(value) is int)
    if query == Command.GET_DUST_COLLECTION_MODE and value == 3:
        # The SDK recognizes this code, but the app never offers it for writing.
        return 3, {setting.label: "Сильная"}
    _require(value in variants.values())
    choice = next(key for key, raw in variants.items() if raw == value)
    if query == Command.GET_SOUND_VOLUME:
        label = f"{value} %"
    elif query == Command.GET_WASH_WATER_TEMPERATURE:
        label = value
    else:
        label = (setting.choices or SWITCH)[str(choice)]
    return value, {setting.label: label}


def _timer(obj, with_actions):
    enabled = _number(_field(obj, "enabled"))
    times = [_field(obj, key) for key in CLOCK]
    result = {"Режим": SWITCH[str(enabled)]}
    if enabled or any(t is not None for t in times):
        for value, (_, lo, hi) in zip(times, CLOCK.values()):
            _number(value, lo, hi)
        result.update({"Начало": "%02d:%02d" % tuple(times[:2]), "Конец": "%02d:%02d" % tuple(times[2:])})
    actions = obj.get("actions") if with_actions else None
    if actions is not None:
        _require(isinstance(actions, dict))
        for key, label in DND_ACTIONS.items():
            if key in actions:
                value = actions[key]
                result[label] = SWITCH[str(int(value) if type(value) is bool else _number(value))]
    return (enabled, times, actions), result


def _sound(query, obj):
    if query == Command.GET_CURRENT_SOUND:
        result = {"Номер пакета": _number(_field(obj, "sid_in_use"), 0, 2**31 - 1)}
        language = obj.get("language")
        if isinstance(language, str) and re.fullmatch(r"[a-z]{2}(?:[-_][a-zA-Z]{2})?", language):
            result["Язык"] = language
        return result
    return {"Установлено": f"{_number(_field(obj, 'progress'), 0, 100)} %",
            "Код состояния": _number(_field(obj, "state"), 0, 65535),
            "Код ошибки": _number(_field(obj, "error"), 0, 65535)}


async def _read(channel, query, variants):
    raw = await channel.send_command(query)
    if query == Command.GET_LED_STATUS:
        _require(isinstance(raw, list))
    if isinstance(raw, list):
        _require(len(raw) == 1)
        raw = raw[0]
    if query in SETTINGS:
        value, result = _setting_value(query, raw, variants)
    elif query in BASE_TIMERS:
        value, result = _timer(raw, query == Command.GET_DND_TIMER)
    elif query == Command.GET_SMART_WASH_PARAMS:
        mode = _number(_field(raw, "smart_wash"), 0, 2)
        seconds = _number(_field(raw, "wash_interval"), 1, 86400)
        value = (mode, seconds)
        result = {"Режим": ("По времени", "После каждой комнаты", "Умная мойка")[mode], "Интервал, с": seconds}
    else:
        value, result = None, _sound(query, raw)
    return raw, value, result


def _parameters(command, query, args, variants, raw, previous):
    """Prepare a single write and the expected value for the verification read."""
    if command == Command.SET_DND_TIMER_ACTIONS:
        actions = previous[2]
        _require(isinstance(actions, dict) and set(actions) == DND_ACTIONS.keys(),
                 "Прошивка не подтвердила полный набор ограничений для тихих часов.")
        return {key: args[key] for key in DND_ACTIONS}, (previous[0], previous[1], args)
    if query in BASE_TIMERS:
        if command == BASE_TIMERS[query][2]:
            return None, (0,)
        times = [args[key] for key in CLOCK]
        _require(times[:2] != times[2:], "Выберите разное время начала и окончания.")
        return times, (1, times)
    if query == Command.GET_SMART_WASH_PARAMS:
        minutes = args["minutes"]
        mode, seconds = (0, minutes * 60) if minutes else (1, previous[1])
        return {"smart_wash": mode, "wash_interval": seconds}, (mode, seconds)
    _require(args["value"] in variants, "Эта настройка недоступна на выбранном роботе.")
    value = variants[args["value"]]
    if query == Command.GET_CARPET_MODE:
        # The firmware sets these thresholds. Preserve them instead of using global defaults.
        _require(set(raw) == {"enable", *CARPET_PARAMS})
        params = {name: _number(raw[name], 0, 65535) for name in CARPET_PARAMS}
        return [dict(params, enable=value)], value
    key = SETTINGS[query].key
    return ([value] if key is None else {key: value}), value


async def _write(driver, v1, command, params, cloud):
    try:
        await driver.one_command(v1, command, params, cloud=cloud)
    except PublicError:
        raise
    except Exception:
        raise PublicError(UNCERTAIN) from None


async def _dock_action(driver, v1, command, args, current, cloud):
    _, capability, active = DOCK_ACTIONS[command]
    code = require_dock(current, capability)
    drying = command == Command.APP_SET_DRYER_STATUS
    start = args["value"] == 1 if drying else command in (Command.APP_START_WASH, Command.APP_START_COLLECT_DUST)
    if start:
        _require(current["state"] in (8, 100) and current["error_code"] == 0
                 and _number(current.get("dock_error_status"), 0, 65535) == 0
                 and _number(current.get("dry_status", 0)) == 0,
                 "Робот должен быть на станции. Проверьте, что станция свободна и ошибок нет.")
    if drying:
        _require(_number(current.get("dry_status")) != args["value"], "Выбранный режим сушки уже действует.")
    elif not start:
        _require(current["state"] in active, "Станция не выполняет выбранное действие.")
    await _write(driver, v1, command, {"status": args["value"]} if drying else None, cloud)
    try:
        after = await driver.read_status(v1)
        _require(require_dock(after, capability) == code and after["error_code"] == 0
                 and _number(after.get("dock_error_status"), 0, 65535) == 0)
        if drying:
            _require(after["state"] in (8, 100) and _number(after.get("dry_status")) == args["value"])
        else:
            _require(after["state"] in active if start else after["state"] in (8, 100))
    except Exception:
        raise PublicError(UNCERTAIN) from None
    return {"Станция": "Действие началось" if start else "Действие остановлено"}


async def _execute(driver, v1, command, args, cloud):
    query = _READERS[command]
    write = SPECS[command.name]["write"]
    setting = SETTINGS.get(query)
    dock = WASH if query == Command.GET_SMART_WASH_PARAMS else setting and setting.dock
    if write or dock:
        current = await driver.read_status(v1)
        if command in DOCK_ACTIONS:
            return await _dock_action(driver, v1, command, args, current, cloud)
        if write:
            _require(current["state"] in (3, 8, 100) and current["error_code"] == 0,
                     "Дождитесь окончания уборки и проверьте, что у робота нет ошибки.")
        if dock:
            require_dock(current, dock)

    channel = driver.single_channel(v1, cloud=cloud if write else not driver.device.direct)
    required = setting and setting.feature
    if query == Command.GET_VALLEY_ELECTRICITY_TIMER:
        required = "is_supported_valley_electricity"
    if command == Command.SET_DND_TIMER_ACTIONS:
        required = "is_support_custom_dnd"
    flags = set()
    if required or query in (Command.GET_DUST_COLLECTION_SWITCH_STATUS, Command.GET_WASH_TOWEL_MODE):
        flags = set(driver.firmware_features(await channel.send_command(Command.APP_GET_INIT_STATUS)))
        if required:
            _require(required in flags or query == Command.GET_COLLISION_AVOID_STATUS and TWO_LEVELS in flags, UNSUPPORTED)
    variants = _variants(query, setting, flags, driver.device.product.model) if setting else None
    raw, value, result = await _read(channel, query, variants)
    if not write:
        return result
    if command == Command.TEST_SOUND_VOLUME:
        await _write(driver, v1, command, None, cloud)
        return {"Пробный звук": "Команда принята", **result}

    params, expected = _parameters(command, query, args, variants, raw, value)
    await _write(driver, v1, command, params, cloud)
    try:
        updated, confirmed, result = await _read(channel, query, variants)
        if query in BASE_TIMERS:
            confirmed = confirmed[:len(expected)]
        if query == Command.GET_CARPET_MODE:
            _require(all(_number(updated.get(key), 0, 65535) == raw[key] for key in CARPET_PARAMS))
        _require(confirmed == expected)
    except Exception:
        raise PublicError(UNCERTAIN) from None
    return result


async def execute(driver, v1, name, args, *, cloud=False):
    """Dispatch validated requests. Never pass a UI command name or dictionary directly to the SDK."""
    _require(isinstance(name, str) and name in _COMMANDS and isinstance(args, dict), INVALID)
    fields = SPECS[name].get("fields", {})
    _require(args.keys() == fields.keys(), INVALID)
    for key, value in args.items():
        _, *options = fields[key]
        _require(type(value) is int and (str(value) in options[0] if len(options) == 1
                                       else options[0] <= value <= options[1]), INVALID)
    try:
        return await _execute(driver, v1, _COMMANDS[name], args, cloud)
    except PublicError:
        raise
    except Exception:
        raise PublicError("Не удалось получить от робота данные об этой функции.") from None
