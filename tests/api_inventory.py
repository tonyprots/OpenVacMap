"""Compare OpenVacMap commands with the SDK offline, without launching the remote.

Run .venv/bin/python -I -B tests/api_inventory.py from the project directory.
"""

import ast
import json
import sys
from collections import Counter
from hashlib import sha1
from importlib.metadata import distribution
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from driver.catalog import MODULES, SPECS
from driver.models import model_catalog
PACKAGE = distribution("python-roborock")
SDK = PACKAGE.locate_file("roborock")
VERSION = "7.40.1"
# On December 13, 2026, main and v7.40.1 pointed to the same commit.
# Both file hashes came from GitHub's response for that commit.
COMMIT = "5c23f245b8492df0a6bf762696acbd0dd7f3077f"
BLOBS = {
    "roborock_typing.py": "55d9d49c2e7bfd177731555d8d11af19af793518",
    "devices/traits/v1/__init__.py": "d53db961ccba1cdc010deec6fa210849a07de889",
}

# Group entries by purpose manually. Check completeness and uniqueness before
# writing the report. Source code alone cannot establish S8 command support.
USED = {
    "Состояние и связь": "GET_STATUS GET_NETWORK_INFO",
    "Возможности робота по запросу": "APP_GET_INIT_STATUS",
    "Уборка, пауза, продолжение": """
        APP_GOTO_TARGET
        APP_START APP_PAUSE APP_STOP APP_ZONED_CLEAN APP_SEGMENT_CLEAN
        RESUME_ZONED_CLEAN RESUME_SEGMENT_CLEAN""",
    "База и поиск робота": "APP_CHARGE FIND_ME",
    "Мощность и вода": "SET_CUSTOM_MODE SET_WATER_BOX_CUSTOM_MODE",
    "Карта и комнаты": "GET_MAP_V1 GET_ROOM_MAPPING",
    "История и расходники": "GET_CLEAN_RECORD GET_CLEAN_SUMMARY GET_CONSUMABLE RESET_CONSUMABLE",
}
CANDIDATES = {
    "Сведения о прошивке и тип базы": "GET_FW_FEATURES GET_DOCK_INFO",
    "Уборка точки и переход к цели": "APP_SPOT STOP_GOTO_TARGET",
    "Этапы задания": "APP_SKIP_CURRENT_CLEANING_AREA STOP_SEGMENT_CLEAN STOP_ZONED_CLEAN",
    "Режимы и тип прохода": """
        GET_CLEAN_MOTOR_MODE SET_CLEAN_MOTOR_MODE GET_CUSTOM_MODE GET_WATER_BOX_CUSTOM_MODE
        SET_MOP_MODE GET_MOP_MOTOR_STATUS""",
    "Настройки и порядок комнат": """
        GET_CUSTOMIZE_CLEAN_MODE SET_CUSTOMIZE_CLEAN_MODE GET_CLEAN_SEQUENCE SET_CLEAN_SEQUENCE
        SET_CLEAN_REPEAT_TIMES GET_SEGMENT_STATUS""",
    "Ковры": """
        GET_CARPET_MODE SET_CARPET_MODE GET_CARPET_CLEAN_MODE SET_CARPET_CLEAN_MODE
        APP_GET_CARPET_DEEP_CLEAN_STATUS APP_SET_CARPET_DEEP_CLEAN_STATUS""",
    "Этажи и карты": "GET_MULTI_MAPS_LIST LOAD_MULTI_MAP GET_MULTI_MAP GET_MAP_STATUS",
    "Прогресс, история и след": """
        APP_GET_CLEAN_ESTIMATE_INFO GET_CLEAN_DETAIL GET_RT_CLEAN_DETAIL GET_CLEAN_RECORD_MAP
        GET_DYNAMIC_MAP_DIFF GET_DYNAMIC_DATA""",
    "Тихие часы и отложенная зарядка": """
        GET_DND_TIMER SET_DND_TIMER CLOSE_DND_TIMER SET_DND_TIMER_ACTIONS
        GET_VALLEY_ELECTRICITY_TIMER SET_VALLEY_ELECTRICITY_TIMER CLOSE_VALLEY_ELECTRICITY_TIMER""",
    "Расписания и время, только чтение": """
        GET_TIMER GET_TIMER_DETAIL GET_TIMER_SUMMARY GET_SERVER_TIMER GET_TIMEZONE GET_SCENES_VALID_TIDS""",
    "Кнопки, свет и объезд препятствий": """
        GET_CHILD_LOCK_STATUS SET_CHILD_LOCK_STATUS GET_LED_STATUS SET_LED_STATUS
        GET_COLLISION_AVOID_STATUS SET_COLLISION_AVOID_STATUS""",
    "Голос и громкость": "GET_CURRENT_SOUND GET_SOUND_VOLUME CHANGE_SOUND_VOLUME TEST_SOUND_VOLUME",
}
OTHER = {
    "Варианты карт и адресация этажей": """
        GET_MAP GET_MAP_V2 GET_MAP_CALIBRATION GET_FRESH_MAP GET_OFFLINE_MAP_STATUS
        GET_PERSIST GET_RECOVER_MAP GET_RECOVER_MAPS""",
    "Распознавание покрытий и мебели": """
        GET_CLEAN_FOLLOW_GROUND_MATERIAL_STATUS GET_IDENTIFY_FURNITURE_STATUS
        GET_IDENTIFY_GROUND_MATERIAL_STATUS GET_MAP_BEAUTIFICATION_STATUS
        SET_CLEAN_FOLLOW_GROUND_MATERIAL_STATUS SET_IDENTIFY_FURNITURE_STATUS
        SET_IDENTIFY_GROUND_MATERIAL_STATUS SET_MAP_BEAUTIFICATION_STATUS APP_SET_CROSS_CARPET_CLEANING_STATUS""",
    "Шаблоны и параметры мойки": """
        ADD_MOP_TEMPLATE_PARAMS DEL_MOP_TEMPLATE_PARAMS GET_MOP_TEMPLATE_PARAMS_BY_ID
        GET_MOP_TEMPLATE_PARAMS_SUMMARY MOP_MODE MOP_TEMPLATE_ID SET_MOP_TEMPLATE_ID
        SET_WATER_BOX_DISTANCE_OFF SORT_MOP_TEMPLATE_PARAMS UPDATE_MOP_TEMPLATE_PARAMS""",
    "Другие варианты запуска и индикации": """
        START_CLEAN APP_WAKEUP_ROBOT APP_GET_LOCALE APP_GET_ROBOT_SETTING
        GET_FLOW_LED_STATUS SET_FLOW_LED_STATUS MATTER_GET_STATUS""",
    "Служебные и прочие имена": """
        APP_AMETHYST_SELF_CHECK APP_GET_AMETHYST_STATUS APP_SET_AMETHYST_STATUS APP_STAT
        APP_KEEP_EASTER_EGG APP_START_EASTER_EGG GET_PROP GET_SOUND_PROGRESS GET_FAN_MOTOR_WORK_TIMEOUT""",
}
HARDWARE = {
    "Станция с автовыгрузкой": """
        APP_START_COLLECT_DUST APP_STOP_COLLECT_DUST GET_DUST_COLLECTION_MODE
        GET_DUST_COLLECTION_SWITCH_STATUS SET_DUST_COLLECTION_MODE SET_DUST_COLLECTION_SWITCH_STATUS""",
    "Мойка, сушка, вода и моющее средство на базе": """
        APP_GET_DRYER_SETTING APP_SET_DRYER_SETTING APP_SET_DRYER_STATUS SET_AIRDRY_HOURS
        APP_START_WASH APP_STOP_WASH START_WASH_THEN_CHARGE GET_SMART_WASH_PARAMS SET_SMART_WASH_PARAMS
        GET_WASH_TOWEL_MODE SET_WASH_TOWEL_MODE GET_WASH_TOWEL_PARAMS SET_WASH_TOWEL_PARAMS
        GET_WASH_WATER_TEMPERATURE SET_WASH_WATER_TEMPERATURE APP_EMPTY_RINSE_TANK_WATER
        GET_AUTO_DELIVERY_CLEANING_FLUID SET_AUTO_DELIVERY_CLEANING_FLUID
        GET_HANDLE_LEAK_WATER_STATUS SET_HANDLE_LEAK_WATER_STATUS""",
    "Выдвижные механизмы и специальные режимы": """
        SET_STRETCH_TAG_STATUS GET_STRETCH_TAG_STATUS SET_RIGHT_BRUSH_STRETCH_STATUS GET_RIGHT_BRUSH_STRETCH_STATUS
        SET_DIRTY_OBJECT_DETECT_STATUS GET_DIRTY_OBJECT_DETECT_STATUS APP_IGNORE_DIRTY_OBJECTS
        APP_SET_DIRTY_REPLENISH_CLEAN_STATUS SET_GAP_DEEP_CLEAN_STATUS GET_GAP_DEEP_CLEAN_STATUS
        SET_PET_SUPPLIES_DEEP_CLEAN_STATUS GET_PET_SUPPLIES_DEEP_CLEAN_STATUS""",
    "Патруль и индикатор микрофона": """
        APP_RESUME_PATROL APP_START_PATROL APP_START_PET_PATROL SET_AP_MIC_LED_STATUS GET_AP_MIC_LED_STATUS""",
}
SENSITIVE = {
    "Перестроение и замена плана": """
        APP_START_BUILD_MAP APP_RESUME_BUILD_MAP APP_UPDATE_UNSAVE_MAP DEL_MAP END_EDIT_MAP
        MANUAL_BAK_MAP NAME_MULTI_MAP RECOVER_MAP RECOVER_MULTI_MAP RESET_MAP SAVE_MAP
        SET_OFFLINE_MAP_STATUS SET_SWITCH_MOP_MODE START_EDIT_MAP USE_NEW_MAP USE_OLD_MAP""",
    "Правки комнат, ковров, препятствий и мебели": """
        MANUAL_SEGMENT_MAP MERGE_SEGMENT NAME_SEGMENT SPLIT_SEGMENT SET_CARPET_AREA SET_IGNORE_CARPET_ZONE
        SET_IGNORE_IDENTIFY_AREA SET_SEGMENT_GROUND_MATERIAL SAVE_FURNITURES APP_SET_DOOR_SILL_BLOCKS
        APP_SET_IGNORE_STUCK_POINT APP_SET_SMART_CLIFF_FORBIDDEN APP_SET_SMART_DOOR_SILL""",
    "Удаление истории, изменение расписаний и сценариев": """
        DEL_CLEAN_RECORD DEL_CLEAN_RECORD_MAP_V2 DEL_SERVER_TIMER DEL_TIMER SET_SERVER_TIMER SET_TIMER
        UPD_SERVER_TIMER UPD_TIMER SET_APP_TIMEZONE SET_TIMEZONE REUNION_SCENES SET_SCENES_SEGMENTS SET_SCENES_ZONES""",
    "Прямое управление и сервисные операции": """
        APP_RC_END APP_RC_MOVE APP_RC_START APP_RC_STOP APP_SET_DYNAMIC_CONFIG APP_SET_ROBOT_SETTING
        RESOLVE_ERROR RETRY_REQUEST SET_FAN_MOTOR_WORK_TIMEOUT SET_LAB_STATUS SET_MOP_MOTOR_STATUS
        STOP_FAN_MOTOR_WORK UPDATE_DOCK GET_WASH_DEBUG_PARAMS SET_WASH_DEBUG_PARAMS""",
    "Сеть, привязка и диагностика": """
        APP_DELETE_WIFI APP_GET_WIFI_LIST MATTER_DNLD_KEY MATTER_RESET GET_SERIAL_NUMBER GET_TESTID
        GET_RANDOM_PKEY SET_FDS_ENDPOINT ENABLE_LOG_UPLOAD GET_LOG_UPLOAD_STATUS UPLOAD_DATA_FOR_DEBUG_MODE
        USER_UPLOAD_LOG DNLD_INSTALL_SOUND""",
    "Камера, фото и голосовая связь": """
        CHECK_HOMESEC_PASSWORD ENABLE_HOMESEC_VOICE GET_CAMERA_STATUS GET_DEVICE_ICE GET_DEVICE_SDP
        GET_HOMESEC_CONNECT_STATUS GET_PHOTO GET_TURN_SERVER PLAY_AUDIO RESET_HOMESEC_PASSWORD
        SEND_ICE_TO_ROBOT SEND_SDP_TO_ROBOT SET_CAMERA_STATUS SET_HOMESEC_PASSWORD SET_VOICE_CHAT_VOLUME
        START_CAMERA_PREVIEW START_VOICE_CHAT STOP_CAMERA_PREVIEW STOP_VOICE_CHAT SWITCH_VIDEO_QUALITY
        SWITCH_WATER_MARK UPLOAD_PHOTO""",
}
SECTIONS = (
    ("Используются в «OpenVacMap»", USED),
    ("Стоит проверить на обычном S8", CANDIDATES),
    ("Совместимость с S8 неизвестна", OTHER),
    ("Зависят от оснащения робота или станции", HARDWARE),
    ("Привязка, приватность, изменение карт и сервисные операции", SENSITIVE),
)

TRAITS = {
    "status": "Канал команд. Состояние читается напрямую",
    "command": "Чтение через общий интерфейс",
    "rooms": "Сопоставление комнат и названий",
    "map_content": "Полный снимок плана",
    "clean_summary": "Разбор сводки и чтение записей",
    "consumables": "Счётчики и сброс напрямую, без методов модуля",
    "network_info": "Получение адреса напрямую, без методов модуля",
    "dnd": "Тихие часы",
    "sound_volume": "Громкость",
    "maps": "Переключение этажей",
    "home": "Планы и комнаты всех этажей",
    "device_features": "«OpenVacMap» запрашивает возможности напрямую",
    "routines": "Сценарии Roborock",
    "customize_clean_mode": "Настройки по комнатам",
    "child_lock": "Блокировка кнопок",
    "collision_avoidance": "Объезд препятствий",
    "collision_avoidance_mode": "Зависит от числа уровней объезда",
    "led_status": "Подсветка",
    "flow_led_status": "Зависит от типа подсветки",
    "valley_electricity_timer": "Часы зарядки",
    "dust_collection_mode": "Режим выгрузки пыли на станции",
    "dust_collection": "Выгрузка пыли на станции",
    "wash_towel_mode": "Мойка салфетки на станции",
    "smart_wash_params": "Настройка мойки на станции",
    "mop_dryer": "Сушка на станции",
    "camera": "Видеосвязь на моделях с камерой",
    "obstacle_photos": "Фотографии препятствий",
}
# One row per RoborockApiClient group. Count the base class's internal
# async properties and the UserWebApiClient wrapper separately.
WEB = {
    "AuthApi": ("Вход по коду", "request_code_v4 code_login_v4", "request_code code_login", "pass_login pass_login_v3"),
    "HomesApi": ("Дом и комнаты", "get_home_data_v3", "get_rooms get_shared_device_rooms",
                 "get_home_data get_home_data_v2"),
    "ScenesApi": ("Сценарии Roborock", "get_scenes execute_scene", "", ""),
    "JobsApi": ("Задания и расписания", "get_schedules", "", "create_job update_job"),
    "OtaApi": ("Прошивка", "get_firmware_info set_silent_ota", "", "start_firmware_update"),
    "DevicesApi": ("Привязка", "", "", "nc_prepare add_device"),
    "ProductsApi": ("Каталог", "", "", "get_products download_code download_category_code"),
}


def read(path):
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def check_sources():
    if PACKAGE.version != VERSION:
        raise ValueError(f"Found SDK version {PACKAGE.version}. Review the command classification for this version.")
    for path, digest in BLOBS.items():
        data = (SDK / path).read_bytes()
        header = f"blob {len(data)}\0".encode()
        if sha1(header + data, usedforsecurity=False).hexdigest() != digest:
            raise ValueError(f"Local file {path} differs from the GitHub version. Review the changes.")


def classes(folder):
    return {node.name: node for path in sorted(folder.glob("*.py"))
            for node in read(path).body if isinstance(node, ast.ClassDef)}


def public_async(node):
    return [fn.name for fn in node.body if isinstance(fn, ast.AsyncFunctionDef) and not fn.name.startswith("_")]


def names(groups):
    return " ".join(groups.values()).split()


def exact(label, expected, actual):
    expected = set(expected)
    count = Counter(iter(actual))
    missing = sorted(expected - count.keys())
    extra = sorted(count.keys() - expected)
    repeated = sorted(name for name, n in count.items() if n > 1)
    if missing or extra or repeated:
        raise ValueError(f"{label}. Missing {missing}, extra {extra}, repeated {repeated}")


def refs(node, object_name):
    return {field.attr for field in ast.walk(node) if isinstance(field, ast.Attribute)
            and isinstance(field.value, ast.Name) and field.value.id == object_name}


def commands():
    tree = read(SDK / "roborock_typing.py")
    enum = next(c for c in tree.body if isinstance(c, ast.ClassDef) and c.name == "RoborockCommand")
    members = {s.targets[0].id: ast.literal_eval(s.value) for s in enum.body if isinstance(s, ast.Assign)}
    exact("Команды V1", members, [name for _, groups in SECTIONS for name in names(groups)])
    if len(set(members.values())) != len(members):
        raise ValueError("The SDK now has command aliases. Review them manually.")
    return members


def check_driver(traits):
    # Creating an object does not mean every command it supports is in use.
    direct, through_sdk = set(), set()
    for path in [PROJECT / "driver/driver.py", PROJECT / "driver/connection.py", PROJECT / "driver/archive.py"]:
        module = read(path)
        for node in module.body:
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if alias.name == "RoborockCommand":
                        direct.update(refs(module, alias.asname or alias.name))
    driver = read(PROJECT / "driver/driver.py")
    exact("Обращения к v1", refs(driver, "v1"), "command status rooms maps map_content clean_summary".split())
    calls = {ast.unparse(c.func) for c in ast.walk(driver) if isinstance(c, ast.Call)}
    for call, trait, command in (
        ("v1.rooms.refresh", "RoomsTrait", "GET_ROOM_MAPPING"),
        ("content.refresh", "MapContentTrait", "GET_MAP_V1"),
    ):
        if call not in calls or command not in refs(traits[trait], "RoborockCommand"):
            raise ValueError(f"The mapping between {call} and {command} has changed")
        through_sdk.add(command)
    exact("Основные команды драйвера", (direct - SPECS.keys()) | through_sdk, names(USED))
    for call in ("api.request_code_v4", "self.api.code_login_v4", "web.get_home_data"):
        if call not in calls:
            raise ValueError(f"Missing {call}. Review sign-in and home retrieval.")
    flags = next(ast.literal_eval(s.value) for s in driver.body
                 if isinstance(s, ast.Assign) and ast.unparse(s.targets[0]) == "CAPABILITIES")
    exact("Признаки прошивки", flags, flags)
    return len(direct), len(through_sdk - direct), len(flags)


def code_list(items):
    return " ".join(f"`{name}`" for name in items) or "—"


def trait_table(traits):
    fields = {f.target.id: f.annotation for f in traits["PropertiesApi"].body if isinstance(f, ast.AnnAssign)}
    exact("Модули V1", fields, TRAITS)
    rows = ["## Модули V1", "",
            f"В `PropertiesApi` объявлено {len(fields)} модулей. Наличие базового модуля не гарантирует "
            "работу каждой функции. Для дополнительных модулей SDK сверяет возможности робота или базы "
            "через `discover_features`. В таблице приведены открытые асинхронные методы. "
            "Общий метод чтения `refresh` обозначен словом «обновление». "
            "Эти методы могут обращаться к уже учтённым командам.", "",
            "| Поле | Тип | Назначение в «OpenVacMap» или возможное применение | Методы SDK |",
            "|---|---|---|---|"]
    for field, info in TRAITS.items():
        annotation = fields[field]
        optional = isinstance(annotation, ast.BinOp)
        cls = traits[(annotation.left if optional else annotation).id]
        methods = public_async(cls)
        refresh = "refresh" in methods or any(ast.unparse(b).endswith("V1TraitMixin") for b in cls.bases)
        details = code_list([name for name in methods if name != "refresh"])
        if refresh:
            details = "обновление" if details == "—" else "обновление, " + details
        kind = "доп." if optional else "базовый"
        rows.append(f"| `{field}` | {kind} | {info} | {details} |")
    return rows


def web_table():
    classes_api = classes(SDK / "web_api")
    client = classes_api["RoborockApiClient"]
    exact("Группы облачного API", [b.id for b in client.bases], WEB)
    count = sum(len(public_async(classes_api[c])) for c in WEB)
    rows = ["## Облачные функции", "",
            f"Семь групп `RoborockApiClient` содержат {count} открытых асинхронных метода. "
            "Это отдельный уровень API. Его методы не прибавляются к командам V1.", "",
            "| Назначение | Используются | SDK вызывает по ситуации | Остальные |",
            "|---|---|---|---|"]
    for cls, (title, *groups) in WEB.items():
        exact(cls, public_async(classes_api[cls]), " ".join(groups).split())
        rows.append(f"| {title} | " + " | ".join(code_list(g.split()) for g in groups) + " |")
    rows += ["", "При входе SDK также использует свойства "
             + code_list(public_async(classes_api["RoborockApiBase"])) + " для выбора региона и сервера. "
             "Вспомогательный клиент `UserWebApiClient` обращается к тем же методам. "
             "Для получения данных дома он использует третью версию API."]
    return rows


BUILTIN = {
    "GET_STATUS":"Состояние и заряд", "GET_NETWORK_INFO":"Подключение по Wi-Fi",
    "APP_GET_INIT_STATUS":"Возможности робота", "APP_START":"Начать уборку", "APP_PAUSE":"Пауза",
    "APP_STOP":"Остановить уборку", "APP_ZONED_CLEAN":"Убрать от одной до четырёх зон", "APP_SEGMENT_CLEAN":"Убрать комнаты",
    "RESUME_ZONED_CLEAN":"Продолжить уборку зоны", "RESUME_SEGMENT_CLEAN":"Продолжить уборку комнат",
    "APP_CHARGE":"Вернуться на базу", "FIND_ME":"Найти пылесос", "SET_CUSTOM_MODE":"Выбрать мощность",
    "SET_WATER_BOX_CUSTOM_MODE":"Настроить влажную уборку", "GET_MAP_V1":"Загрузить план",
    "GET_ROOM_MAPPING":"Выбрать комнаты", "GET_CLEAN_RECORD":"Последние уборки",
    "GET_CLEAN_SUMMARY":"Итоги уборок", "GET_CONSUMABLE":"Остаток ресурса", "RESET_CONSUMABLE":"Сбросить счётчик",
    "APP_GOTO_TARGET":"Поехать в центр выделенной зоны",
}


# Reference titles also support Russian catalog searches.
REFERENCE = {
    "APP_SKIP_CURRENT_CLEANING_AREA":"Пропустить текущую зону",
    "GET_RECOVER_MAP":"Получить карту для восстановления",
    "APP_SET_CROSS_CARPET_CLEANING_STATUS":"Перекрёстная уборка ковров",
    "ADD_MOP_TEMPLATE_PARAMS":"Добавить шаблон мытья", "DEL_MOP_TEMPLATE_PARAMS":"Удалить шаблон мытья",
    "GET_MOP_TEMPLATE_PARAMS_BY_ID":"Посмотреть параметры шаблона мытья", "MOP_MODE":"Тип прохода салфетки",
    "MOP_TEMPLATE_ID":"Номер шаблона мытья", "SET_MOP_TEMPLATE_ID":"Выбрать шаблон мытья",
    "SET_WATER_BOX_DISTANCE_OFF":"Шаг подачи воды", "SORT_MOP_TEMPLATE_PARAMS":"Порядок шаблонов мытья",
    "UPDATE_MOP_TEMPLATE_PARAMS":"Изменить шаблон мытья", "START_CLEAN":"Запуск по заданию",
    "APP_WAKEUP_ROBOT":"Разбудить робота", "APP_AMETHYST_SELF_CHECK":"Самопроверка Amethyst",
    "APP_SET_AMETHYST_STATUS":"Изменить состояние Amethyst", "APP_KEEP_EASTER_EGG":"Продолжить скрытый режим",
    "APP_START_EASTER_EGG":"Запустить скрытый режим", "SET_AIRDRY_HOURS":"Длительность сушки",
    "START_WASH_THEN_CHARGE":"Мытьё салфетки перед зарядкой", "SET_WASH_TOWEL_PARAMS":"Изменить настройки мойки",
    "SET_WASH_WATER_TEMPERATURE":"Температура воды для мойки", "APP_EMPTY_RINSE_TANK_WATER":"Слить воду из бака",
    "SET_HANDLE_LEAK_WATER_STATUS":"Защита от протечек", "APP_IGNORE_DIRTY_OBJECTS":"Игнорировать загрязнения",
    "APP_SET_DIRTY_REPLENISH_CLEAN_STATUS":"Повторная уборка грязных участков",
    "APP_RESUME_PATROL":"Продолжить патруль", "APP_START_PATROL":"Начать патруль",
    "APP_START_PET_PATROL":"Поиск питомца", "SET_AP_MIC_LED_STATUS":"Индикатор микрофона",
    "APP_UPDATE_UNSAVE_MAP":"Обновить несохранённый план", "DEL_MAP":"Удалить карту",
    "END_EDIT_MAP":"Завершить изменение карты", "NAME_MULTI_MAP":"Переименовать карту",
    "RECOVER_MAP":"Восстановить карту", "RECOVER_MULTI_MAP":"Восстановить карту этажа",
    "RESET_MAP":"Сбросить карту", "SAVE_MAP":"Записать стены и запретные зоны",
    "SET_SWITCH_MOP_MODE":"Режим переключения карт", "START_EDIT_MAP":"Начать изменение карты",
    "USE_NEW_MAP":"Выбрать новую карту", "USE_OLD_MAP":"Вернуть предыдущую карту",
    "MANUAL_SEGMENT_MAP":"Повторно разделить карту на комнаты", "MERGE_SEGMENT":"Объединить комнаты",
    "NAME_SEGMENT":"Переименовать комнату", "SPLIT_SEGMENT":"Разделить комнату",
    "SET_CARPET_AREA":"Разметить ковёр", "SET_IGNORE_CARPET_ZONE":"Исключить участок ковра",
    "SET_IGNORE_IDENTIFY_AREA":"Исключить зону из распознавания", "SAVE_FURNITURES":"Сохранить мебель на роботе",
    "APP_SET_DOOR_SILL_BLOCKS":"Разметить пороги", "APP_SET_IGNORE_STUCK_POINT":"Игнорировать место застревания",
    "APP_SET_SMART_CLIFF_FORBIDDEN":"Ограничения у перепада высоты", "APP_SET_SMART_DOOR_SILL":"Проезд через пороги",
    "DEL_CLEAN_RECORD":"Удалить уборку из истории", "DEL_CLEAN_RECORD_MAP_V2":"Удалить карту прошлой уборки",
    "DEL_SERVER_TIMER":"Удалить серверное расписание", "SET_SERVER_TIMER":"Создать серверное расписание",
    "UPD_SERVER_TIMER":"Изменить серверное расписание", "SET_APP_TIMEZONE":"Часовой пояс приложения",
    "REUNION_SCENES":"Синхронизация сценариев", "SET_SCENES_SEGMENTS":"Комнаты для сценариев",
    "SET_SCENES_ZONES":"Зоны для сценариев", "APP_SET_DYNAMIC_CONFIG":"Изменить динамическую конфигурацию",
    "APP_SET_ROBOT_SETTING":"Изменить системный параметр", "RESOLVE_ERROR":"Сбросить ошибку",
    "RETRY_REQUEST":"Повторить запрос", "SET_FAN_MOTOR_WORK_TIMEOUT":"Время работы мотора",
    "SET_MOP_MOTOR_STATUS":"Управление мотором салфетки", "STOP_FAN_MOTOR_WORK":"Остановить мотор всасывания",
    "UPDATE_DOCK":"Обновить станцию", "GET_WASH_DEBUG_PARAMS":"Диагностика мойки",
    "SET_WASH_DEBUG_PARAMS":"Изменить параметры диагностики мойки", "APP_DELETE_WIFI":"Удалить подключение Wi-Fi",
    "APP_GET_WIFI_LIST":"Список сетей Wi-Fi", "MATTER_DNLD_KEY":"Получить ключ Matter",
    "MATTER_RESET":"Сбросить Matter", "GET_SERIAL_NUMBER":"Серийный номер", "GET_TESTID":"Тестовый идентификатор",
    "GET_RANDOM_PKEY":"Случайный ключ", "SET_FDS_ENDPOINT":"Изменить адрес хранилища",
    "ENABLE_LOG_UPLOAD":"Разрешить отправку журналов", "UPLOAD_DATA_FOR_DEBUG_MODE":"Отправить диагностические данные",
    "USER_UPLOAD_LOG":"Отправить журнал", "DNLD_INSTALL_SOUND":"Загрузить голосовой пакет",
    "CHECK_HOMESEC_PASSWORD":"Проверить пароль видеосвязи", "ENABLE_HOMESEC_VOICE":"Включить звук видеосвязи",
    "GET_DEVICE_ICE":"Параметры подключения камеры", "GET_DEVICE_SDP":"Параметры медиапотока",
    "GET_HOMESEC_CONNECT_STATUS":"Состояние видеосвязи", "GET_PHOTO":"Фото препятствия",
    "GET_TURN_SERVER":"Сервер передачи видео", "PLAY_AUDIO":"Воспроизвести аудио",
    "RESET_HOMESEC_PASSWORD":"Сбросить пароль видеосвязи", "SEND_ICE_TO_ROBOT":"Передать параметры подключения камеры",
    "SEND_SDP_TO_ROBOT":"Передать параметры медиапотока", "SET_CAMERA_STATUS":"Настроить камеру",
    "SET_HOMESEC_PASSWORD":"Установить пароль видеосвязи", "SET_VOICE_CHAT_VOLUME":"Громкость разговора",
    "START_CAMERA_PREVIEW":"Включить трансляцию", "START_VOICE_CHAT":"Начать голосовой разговор",
    "STOP_CAMERA_PREVIEW":"Завершить трансляцию", "STOP_VOICE_CHAT":"Завершить разговор",
    "SWITCH_VIDEO_QUALITY":"Качество видео", "SWITCH_WATER_MARK":"Водяной знак видео", "UPLOAD_PHOTO":"Отправить фото",
}


def catalog():
    check_sources()
    members = commands()
    exact("Основной пульт", BUILTIN, names(USED))
    exact("Облако", [name for key in ("ScenesApi", "JobsApi", "OtaApi") for name in WEB[key][1].split()],
          [k for k in SPECS if k.islower()])
    reasons = {k:v for m in MODULES for k,v in getattr(m, "REASONS", {}).items()}
    fallback = ["", "Для S7 и S8 пока нет проверенного формата запроса или ответа.",
                "В библиотеке есть имя команды, но её параметры для S7 и S8 не подтверждены.",
                "Требуется совместимое оборудование и подтверждённый формат команды.",
                "Это служебное действие. Без проверенного способа выполнить его безопасно оно доступно только в справочнике."]
    rows = {}
    for i, (_, groups) in enumerate(SECTIONS):
        for group, items in groups.items():
            for name in items.split():
                entry = {"group":group, "method":members[name]}
                if name in BUILTIN:
                    entry.update(title=BUILTIN[name], page=(
                        "care" if name in ("GET_CONSUMABLE", "RESET_CONSUMABLE", "GET_CLEAN_SUMMARY") else
                        "history" if name == "GET_CLEAN_RECORD" else
                        "shield" if name in ("APP_GET_INIT_STATUS", "GET_NETWORK_INFO") else "map"))
                elif name in SPECS:
                    entry.update(SPECS[name])
                else:
                    reason = fallback[i]
                    if "Камера" in group:
                        reason = "На обычном S8 нет режима видеосвязи. Доступ к изображению и звуку закрыт."
                    elif "Сеть," in group:
                        reason = "«OpenVacMap» не меняет привязку и сетевые адреса, не извлекает ключи и не выгружает журналы."
                    elif i == 4 and ("плана" in group or "Правки" in group):
                        reason = "Нет проверенного способа сохранить все остальные данные и ограничения карты S8."
                    entry.update(title=REFERENCE.get(name, group), reason=reasons.get(name, reason))
                rows[name] = entry
    for name in SPECS:
        if name.islower():
            rows[name] = dict(group="Сценарии и сервисы Roborock", method=name, **SPECS[name])
        elif name not in members or name in BUILTIN:
            raise ValueError(f"Unknown or duplicate command {name}")
    for name, spec in SPECS.items():
        if type(spec["write"]) is not bool or not spec["title"] or (spec.get("source") and SPECS[spec["source"]]["write"]):
            raise ValueError(name)
        for key, field in spec.get("fields", {}).items():
            if not ((len(field)==2 and field[1] and all(str(int(k)) == k for k in field[1]))
                    or (len(field)==3 and key=="title" and field[1]=="text" and field[2] in (23,24))
                    or (len(field)==3 and type(field[1]) is type(field[2]) is int and field[1] <= field[2])):
                raise ValueError((name, key))
    return rows


# Include only user-facing forms in the app. Keep diagnostic probes
# in the offline inventory and out of the WebKit bridge.
SURFACES = {
    "Режим уборки": """
        SET_CLEAN_MOTOR_MODE SET_MOP_MODE SET_CLEAN_REPEAT_TIMES APP_SPOT
        GET_CARPET_MODE SET_CARPET_MODE GET_CARPET_CLEAN_MODE SET_CARPET_CLEAN_MODE
        APP_GET_CARPET_DEEP_CLEAN_STATUS APP_SET_CARPET_DEEP_CLEAN_STATUS
        GET_CLEAN_FOLLOW_GROUND_MATERIAL_STATUS SET_CLEAN_FOLLOW_GROUND_MATERIAL_STATUS""",
    "Комнаты": """GET_CUSTOMIZE_CLEAN_MODE SET_CUSTOMIZE_CLEAN_MODE GET_CLEAN_SEQUENCE SET_CLEAN_SEQUENCE
        SET_SEGMENT_GROUND_MATERIAL NAME_SEGMENT""",
    "Слои карты": """GET_MULTI_MAPS_LIST LOAD_MULTI_MAP NAME_MULTI_MAP MANUAL_BAK_MAP APP_START_BUILD_MAP
        GET_IDENTIFY_GROUND_MATERIAL_STATUS SET_IDENTIFY_GROUND_MATERIAL_STATUS
        GET_IDENTIFY_FURNITURE_STATUS SET_IDENTIFY_FURNITURE_STATUS""",
    "Ручное управление": "APP_RC_END APP_RC_MOVE APP_RC_START APP_RC_STOP",
    "Расписание": "GET_TIMER SET_TIMER UPD_TIMER DEL_TIMER GET_TIMEZONE SET_TIMEZONE get_schedules",
    "Пресеты": "get_scenes execute_scene",
    "Настройки робота": """GET_DND_TIMER SET_DND_TIMER CLOSE_DND_TIMER SET_DND_TIMER_ACTIONS
        GET_VALLEY_ELECTRICITY_TIMER SET_VALLEY_ELECTRICITY_TIMER CLOSE_VALLEY_ELECTRICITY_TIMER
        GET_SOUND_VOLUME CHANGE_SOUND_VOLUME TEST_SOUND_VOLUME GET_CHILD_LOCK_STATUS SET_CHILD_LOCK_STATUS
        GET_LED_STATUS SET_LED_STATUS GET_COLLISION_AVOID_STATUS SET_COLLISION_AVOID_STATUS
        get_firmware_info set_silent_ota""",
    "Станция": """GET_DUST_COLLECTION_MODE SET_DUST_COLLECTION_MODE
        GET_DUST_COLLECTION_SWITCH_STATUS SET_DUST_COLLECTION_SWITCH_STATUS
        APP_START_COLLECT_DUST APP_STOP_COLLECT_DUST APP_START_WASH APP_STOP_WASH
        GET_SMART_WASH_PARAMS SET_SMART_WASH_PARAMS GET_WASH_TOWEL_MODE SET_WASH_TOWEL_MODE
        APP_GET_DRYER_SETTING APP_SET_DRYER_SETTING APP_SET_DRYER_STATUS""",
}
PAGES = {key: title for title, methods in SURFACES.items() for key in methods.split()}


def ui_schemas():
    if not PAGES.keys() <= SPECS.keys() or len(PAGES) != sum(len(m.split()) for m in SURFACES.values()):
        raise ValueError("Check the mapping between settings and handlers")
    for key in PAGES:
        if SPECS[key].get("source", key) not in PAGES:
            raise ValueError("Missing source for " + key)
    return {key: SPECS[key] for key in PAGES}


def report():
    entries = catalog()
    members = commands()
    traits = classes(SDK / "devices/traits/v1")
    _, _, flags = check_driver(traits)
    used = [k for k in members if k in SPECS or k in BUILTIN]
    direct = {"STOP_GOTO_TARGET": "Карта · кнопка остановки при движении к точке",
              "GET_CLEAN_RECORD_MAP": "История · карта выбранной уборки"}
    available = len(BUILTIN) + len((PAGES.keys() | direct.keys()) & members.keys())
    rows = [
        "# Техническая сверка Roborock и «OpenVacMap» 1.9.1", "",
        f"Роботы Roborock · V1 · [python-roborock {VERSION}](https://github.com/Python-roborock/python-roborock/tree/{COMMIT})", "",
        f"В библиотеке {len(members)} имён V1. У {len(used)} есть обработчики в коде. Из них {available} "
        f"связаны с действиями на экранах приложения. Ещё {len(entries)-len(members)} облачных операций учтены отдельно.", "",
        "Функции зависят от прошивки, состояния, типа станции и способа подключения. Строки «Вне интерфейса» "
        "не имеют формы или вызова из WebKit. Для строк «Справка» нет обработчика. Проверка проводилась без физического пылесоса.", "",
        "## Семейства роботов", "",
        "Устройства V1 и B01 обмениваются разными сообщениями. Для B01 (Q7 и Q10) нужен интернет. "
        "Список ниже относится к V1. Функции в приложении зависят от ответов робота, типа базы и разрешений пользователя.", "",
        "## Справочник", "",
        "| Метод | Где искать | Назначение или ограничение |", "|---|---|---|",
    ]
    for name, item in entries.items():
        mode = {"map":"Карта", "shield":"Доступ", "care":"Уход", "history":"История"}.get(item.get("page"))
        mode = mode or direct.get(name) or PAGES.get(name) or ("Справка" if "reason" in item else "Вне интерфейса")
        text = item["title"] + ". " + item.get("reason", item.get("note", ""))
        if name == "GET_CLEAN_RECORD_MAP":
            text = "Показать маршрут выбранной уборки через Roborock. Текущая карта робота не изменится."
        rows.append(f"| `{name}` | {mode} | {text.strip()} |")
    rows.append("")
    rows.extend(trait_table(traits))
    rows.append("")
    rows.extend(web_table())
    rows += [
        "", "## Как проверить", "",
        "Из папки проекта запустите `.venv/bin/python -I -B tests/api_inventory.py`. "
        "Скрипт работает без сети. Он сравнивает два локальных файла с сохранёнными контрольными суммами "
        "из GitHub и сверяет имена с ручной классификацией. Проверка остановится при несовпадении версии "
        "или содержимого файлов, пропуске команды или повторе. Отдельный протокол B01 в список V1 не входит.", "",
        "Форматы сверены с [таблицей V1](https://github.com/Python-roborock/python-roborock/blob/"
        f"{COMMIT}/docs/V1_API_COMMANDS.md), [python-miio](https://github.com/rytilahti/python-miio/blob/"
        "9a00e0888ef85f8d8d84888cabd9e46d1b0a18df/miio/integrations/roborock/vacuum/vacuum.py), "
        "[LocalRock](https://github.com/DonSidro/LocalRock) и [примерами P20](https://github.com/mark-schultz-wu/roborock-p20-offline/blob/eb6d100/COMMANDS.md). "
        "Примеры с других моделей не подтверждают работу на S8.", "",
        "В проекте за команды отвечают `driver/driver.py`, `driver/archive.py`, `driver/catalog.py`, `driver/advanced.py`, "
        "`driver/cleaning.py`, `driver/equipment.py` и `driver/map_settings.py`. "
        "Пути ниже указаны от каталога `roborock` установленного пакета.", "",
        "- `const.py`, `roborock_typing.py` — модель S8 и перечисление V1.",
        "- `devices/traits/v1/__init__.py`, `device_features.py` — набор модулей и проверка возможностей.",
        "- `devices/traits/v1/rooms.py`, `devices/traits/v1/map_content.py`, "
        "`devices/traits/v1/clean_summary.py` — косвенные обращения к командам.",
        "- `devices/traits/v1/customize_clean_mode.py`, `data/v1/v1_clean_modes.py` — настройки по комнатам и маршруты.",
        "- `data/v1/dynamic_map.py`, `map/dynamic_state.py` — частичные обновления плана.",
        "- `devices/traits/v1/routines.py`, `data/containers.py`, `web_api/client.py`, "
        "`web_api/scenes.py`, `web_api/jobs.py` — облачные сценарии, задания и расписания.", "",
    ]
    return "\n".join(rows)


if __name__ == "__main__":
    result = report()
    destination = PROJECT / "drafts/api-inventory.md"
    script = PROJECT / "ui/catalog.js"
    content = "const commandCatalog = " + json.dumps(ui_schemas(), ensure_ascii=False, indent=2) + "\n"
    models = PROJECT / "ui/models.js"
    table = "const modelCatalog = " + json.dumps(model_catalog(), ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if "--check" in sys.argv:
        if models.read_text(encoding="utf-8") != table or script.read_text(encoding="utf-8") != content:
            raise ValueError("The catalog has changed. Run tests/api_inventory.py to update it.")
    else:
        models.write_text(table, encoding="utf-8")
        script.write_text(content, encoding="utf-8")
        destination.parent.mkdir(exist_ok=True)
        destination.write_text(result, encoding="utf-8")
    print("Catalogs match the SDK" if "--check" in sys.argv else f"Updated catalogs and {destination.relative_to(PROJECT)}")
