"""Roborock remote control. Requests and responses use one JSON object per line.

The user must select a device before accessing it. The driver writes nothing to disk.
Only if the user opts to save a session does the native process receive the
minimum session data for encrypted storage on this Mac.
"""

import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import secrets
import sys
import time
from dataclasses import replace
from urllib.parse import urlsplit


if __name__ == "__main__":
    # Prevent even third-party libraries from logging addresses, network payloads
    # or exception details, or writing them to the response stream.
    logging.disable(logging.CRITICAL)
    output = os.fdopen(os.dup(1), "wb")
    with open(os.devnull, "wb") as sink:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)

import aiohttp
from roborock import RoborockCommand as Command
from roborock.const import FILTER_REPLACE_TIME, MAIN_BRUSH_REPLACE_TIME, SENSOR_DIRTY_REPLACE_TIME, SIDE_BRUSH_REPLACE_TIME
from roborock.data.code_mappings import RoborockCategory
from roborock.data.containers import Reference, RRiot, UserData
from roborock.device_features import DeviceFeatures
from roborock.devices.device_manager import UserParams, create_web_api_wrapper
from roborock.devices.rpc.v1_channel import RpcChannel
from roborock.devices.traits.v1.consumeable import ConsumableAttribute
from roborock.exceptions import RoborockInvalidCredentials, RoborockRateLimit
from roborock.mqtt.session import MqttSessionException
from roborock.web_api import RoborockApiClient

if __package__:
    from . import archive, catalog, models, qseries
    from .advanced import hardware_hints
    from .connection import Connection, PublicError, configure_mqtt, local_ip
    from .geometry import Grid, has_floor, scene, valid_target
else:
    import archive, catalog, models, qseries
    from advanced import hardware_hints
    from connection import Connection, PublicError, configure_mqtt, local_ip
    from geometry import Grid, has_floor, scene, valid_target


S7, S8, MODELS = models.S7, models.S8, models.MODELS
FIELDS = {
    "readCommand": {"name", "args"}, "writeCommand": {"name", "args"},
    "login": {"email"}, "verify": {"code"}, "select": {"index"},
    "restore": {"session"}, "devices": set(), "selectLocal": {"index", "ip"},
    "status": set(), "map": set(), "maintenance": set(), "history": set(), "capabilities": set(),
    "recordMap": {"start"},
    "start": {"scope", "rooms", "floor", "passes"},
    "goTo": {"scope", "rooms", "floor", "passes", "mapId", "zone"},
    "pause": set(), "resume": set(), "dock": set(), "stop": set(), "locate": set(),
    "setFan": {"value"}, "setWater": {"value"}, "setProfile": {"fan", "water"},
    "resetPart": {"part"},
}
DIRECT = {
    "pause": Command.APP_PAUSE, "dock": Command.APP_CHARGE,
    "stop": Command.APP_STOP, "locate": Command.FIND_ME,
}
CONTROL = {*DIRECT, "start", "goTo", "resume", "setFan", "setWater", "setProfile", "resetPart", "writeCommand"}
PARTS = {
    "brush": (ConsumableAttribute.MAIN_BRUSH_WORK_TIME, MAIN_BRUSH_REPLACE_TIME),
    "side": (ConsumableAttribute.SIDE_BRUSH_WORK_TIME, SIDE_BRUSH_REPLACE_TIME),
    "filter": (ConsumableAttribute.FILTER_WORK_TIME, FILTER_REPLACE_TIME),
    "sensor": (ConsumableAttribute.SENSOR_DIRTY_TIME, SENSOR_DIRTY_REPLACE_TIME),
}
# Use only flags directly reported in the three firmware fields in python-roborock 7.40.1.
# For example, the SDK can set is_map_segment_supported without a reply from the robot.
CAPABILITIES = (
    "is_support_furniture", "is_support_floor_edit", "is_support_floor_direction",
    "is_support_quick_map_builder", "is_support_backup_map", "is_support_incremental_map",
    "is_multi_floor_supported", "is_auto_split_segments_supported", "is_room_name_supported",
    "is_order_segment_clean_supported", "is_multi_map_segment_timer_supported",
    "is_carpet_supported", "is_carpet_show_on_map", "is_map_carpet_add_support",
    "is_carpet_deep_clean_supported", "is_setting_carpet_first_supported",
    "is_shake_mop_set_supported", "is_mop_path_supported", "is_clean_route_fast_mode_supported",
    "is_support_clean_estimate", "is_support_custom_dnd", "is_set_child_supported",
    "is_supported_valley_electricity", "is_remote_supported", "is_video_monitor_supported",
    "is_dust_collection_setting_supported", "is_back_charge_auto_wash_supported",
    "is_careful_slow_mop_supported", "is_clean_efficiency_supported", "is_clean_count_setting_supported",
    "is_water_slide_mode_supported", "is_led_status_switch_supported", "is_flow_led_setting_supported",
    "is_avoid_collision_supported", "is_two_gears_no_collision_supported", "is_offline_map_supported",
    "is_auto_collection_2_supported", "is_super_deep_wash_supported", "is_dirty_replenish_clean_supported",
)
RESUME = {1: Command.APP_START, 2: Command.RESUME_ZONED_CLEAN, 3: Command.RESUME_SEGMENT_CLEAN}
STATES = {
    16: "target", 4: "manual", 7: "manual",
    3: "idle", 6: "returning", 8: "charging", 9: "error", 10: "paused", 12: "error",
    15: "returning", 100: "charging", 101: "offline",
    **dict.fromkeys((5, 11, 17, 18, *range(6301, 6310)), "cleaning"),
}
LIMITS = {"login": 60, "verify": 2, "status": 1, "map": 8, "maintenance": 5, "history": 2, "recordMap": 2,
          "capabilities": 15}
REQUEST_TIMEOUT = 20
ROOM_TTL = 45
READY_STATES = (3, 8, 100)
PROFILE_SETTLE = 1  # Firmware updates the status after a short delay when the mode changes.
INVALID = "Проверьте параметры запроса."
CHANGED = "Карта или комнаты изменились. Обновите список и выберите комнаты заново."
ZONE_CHANGED = "Не удалось подтвердить выбранный участок. Загрузите карту и выделите зону заново."
STALE = "Состояние робота не подтверждено. Обновите его перед запуском."
UNCERTAIN = "Нет подтверждения от робота. Проверьте его состояние перед следующей командой."
PROFILE_UNKNOWN = "Не удалось подтвердить настройки. Они могли измениться. Обновите состояние перед запуском."
PROFILE_PARTIAL = "Мощность изменилась. Влажную уборку подтвердить не удалось. Обновите состояние перед запуском."
PART_UNKNOWN = "Не удалось подтвердить сброс. Обновите вкладку «Уход» и проверьте счётчик."
FEATURES_UNKNOWN = "Не удалось получить список функций от робота. Повторите проверку позже."
CHOOSE = "Выберите пылесос Roborock."
BAD_SESSION = "Сохранённые данные повреждены. Войдите в Roborock заново."
EXPIRED = "RR-SESSION-EXPIRED · Roborock отклонил сеанс. Войдите заново по коду из письма."
LIST_ERROR = "Не удалось получить список устройств. Проверьте интернет и обновите список без нового кода."


def require(condition, message=INVALID):
    if not condition:
        raise PublicError(message)


def checked_endpoint(url, service):
    """Return only an endpoint for which the SDK will verify TLS."""
    def reject(reason):
        if service == "MQTT" and reason == "PORT":
            raise PublicError("RR-MQTT-PORT · Roborock вернул некорректный номер порта. Подключение отменено.")
        names = {"AUTH": "входа", "API": "данных дома", "MQTT": "связи с роботом", "WEB": "запроса"}
        raise PublicError(f"RR-{service}-{reason} · Не удалось проверить адрес {names[service]}. Связь прервана.")

    if not isinstance(url, str) or not url:
        reject("EMPTY")
    if not url.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in url) or any(c in url for c in "\\?#@"):
        reject("URL")
    try:
        parsed = urlsplit(url)
    except ValueError:
        reject("URL")
    broker = service == "MQTT"
    if parsed.scheme not in (("ssl", "tls", "mqtts", "tcp") if broker else ("https",)):
        reject("SCHEME")
    if parsed.path not in ("", "/") or parsed.username is not None or parsed.password is not None:
        reject("URL")
    host = parsed.hostname or ""
    if not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+roborock\.(?:com|cn)", host):
        reject("HOST")
    try:
        port = parsed.port
    except ValueError:
        reject("PORT")
    if parsed.netloc.endswith(":") or (port is not None and not 1 <= port <= 65535):
        reject("PORT")
    if broker:
        # A secure sign-in request supplies the port number.
        # The SDK enables TLS based on the ssl scheme alone, regardless of port.
        return f"ssl://{host}:{8883 if port is None else port}"
    if port not in (None, 443):
        reject("PORT")
    return f"https://{host}"


def cloud_session():
    """Validate the actual destination of every SDK request before connecting."""
    async def check_origin(_session, _context, params):
        url = params.url
        require(url.user is None and url.password is None and url.scheme == "https",
                "RR-WEB-URL · Запрос к Roborock заблокирован.")
        checked_endpoint(str(url.origin()), "WEB")

    async def reject_redirect(*_):
        raise PublicError("Roborock перенаправил запрос. Для защиты данных связь прервана.")

    trace = aiohttp.TraceConfig()
    trace.on_request_start.append(check_origin)
    trace.on_request_redirect.append(reject_redirect)
    session = aiohttp.ClientSession(trace_configs=[trace], cookie_jar=aiohttp.DummyCookieJar(), trust_env=False)
    # The pinned aiohttp version retries PUT after a connection loss.
    # Disable transport retries before sign-in, including those for OTA settings.
    session._retry_connection = False
    return session


class LoginClient(RoborockApiClient):
    """Verify the regional endpoint before sending the email address or one-time code."""

    @property
    async def base_url(self):
        return checked_endpoint(await super().base_url, "AUTH")


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def protocol(info, product):
    if not product or not isinstance(product.model, str):
        return ""
    if models.valid_model(info, product):
        return "v1"
    return qseries.protocol(info, product) or ""


def session_fields(base, data):
    """Allow only these fields. Fetch the home and device keys again from the server."""
    rr = data.rriot
    return {"version": 1, "base": base, "api": rr.r.a, "mqtt": rr.r.m,
            "token": data.token, "region": data.region, "u": rr.u, "s": rr.s, "h": rr.h, "k": rr.k}


def read_session(value):
    """Validate saved session data before making any network request."""
    require(isinstance(value, dict) and set(value) == {
        "version", "base", "api", "mqtt", "token", "region", "u", "s", "h", "k"
    } and integer(value["version"], 1, 1), BAD_SESSION)
    for key in ("u", "s", "h", "k", "token"):
        text = value[key]
        require(isinstance(text, str) and 0 < len(text) <= (8192 if key == "token" else 1024)
                and text.isascii() and text.isprintable() and text.strip() == text, BAD_SESSION)
        if key in ("u", "s"):
            require(not any(ch in text for ch in '"\\, '), BAD_SESSION)
    require(not any(ch in value["u"] for ch in "/+#"), BAD_SESSION)
    region = value["region"]
    require(region is None or isinstance(region, str) and re.fullmatch("[a-zA-Z0-9_-]{1,32}", region), BAD_SESSION)
    base = checked_endpoint(value["base"], "AUTH")
    api = checked_endpoint(value["api"], "API")
    broker = checked_endpoint(value["mqtt"], "MQTT") if value["mqtt"] is not None else None
    rr = RRiot(u=value["u"], s=value["s"], h=value["h"], k=value["k"], r=Reference(a=api, m=broker))
    data = UserData(rriot=rr, token=value["token"], region=region)
    # Once the regional endpoint is known, the SDK uses username only to generate
    # a random client ID. Refreshing home data no longer needs the email address.
    return UserParams(username=rr.u, user_data=data, base_url=base)


class GeneratedRoomName(str):
    """Mark a label for localization while preserving the original string in the preset fingerprint."""


def label(value, fallback):
    if not isinstance(value, str):
        return fallback
    return "".join(ch for ch in value if ch.isprintable()).strip()[:80] or fallback


def floor_id(status):
    # The two low bits are flags. A floor number of 63 means there is no map.
    raw = status.get("map_status")
    return raw >> 2 if integer(raw, 0, 251) else None


def check_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result)
        result[key] = value
    return result


def ready_for_cleaning(current):
    return (current["state"] in READY_STATES and current["error_code"] == 0
            and integer(current.get("in_cleaning"), 0, 0))


def standard_route(route):
    return route is None or type(route) is int and route in (300, 301, 303, 304, 305)


def attachment_status(current, model, features, state):
    """Detect the removable tank and mop mount. The sensors cannot detect water level or cloth presence."""
    # The SDK also sets is_support_water_mode for robots with fixed tanks or rollers.
    # Readings can fluctuate while attaching or detaching the mop (states 33 and 34).
    if (model not in (S7, S8) or state not in ("idle", "charging", "paused", "cleaning")
            or not features or not features.is_support_water_mode or not features.is_mop_shake_module_supported
            or features.is_roller_mop_supported or features.is_auto_tear_down_mop_supported
            or features.is_change_mop_supported):
        return {}
    sensors = (("water_box_status", "tankAttached"), ("water_box_carriage_status", "mopAttached"))
    return {name: current[key] == 1 for key, name in sensors if integer(current.get(key), 0, 1)}


def profile_block(current, model, features=None):
    """Share the same check between write validation and the explanation shown in the UI."""
    if not ready_for_cleaning(current):
        if current["error_code"] or current["state"] in (9, 12, 101):
            return "error"
        task = current.get("in_cleaning")
        if current["state"] not in READY_STATES or type(task) is int and task in (1, 2, 3, 4, 11):
            return "busy"
        return "unconfirmed"
    fan, water, route = current.get("fan_power"), current.get("water_box_mode"), current.get("mop_mode")
    if integer(route, 302, 302) or integer(fan, 106, 106) or integer(water, 204, 204):
        return "rooms"
    if integer(route, 306, 306) or integer(fan, 110, 110) or integer(water, 209, 209):
        return "auto"
    fans, waters = models.controls(model, current, features or models.baseline(model))
    if not (fan in fans and 202 in waters and water in waters and standard_route(route)):
        return "settings"
    return None


def preset_digest(*parts):
    """Generate a local fingerprint without the robot key or session data."""
    payload = json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.blake2s(payload, digest_size=16).hexdigest()


def firmware_fields(response):
    """APP_GET_INIT_STATUS includes internal data. Extract only feature flags."""
    require(isinstance(response, list) and len(response) == 1 and isinstance(response[0], dict), FEATURES_UNKNOWN)
    raw = response[0]

    def field(name, alias, default):
        require(name not in raw or alias not in raw, FEATURES_UNKNOWN)
        return raw.get(name, raw.get(alias, default))

    flags = field("new_feature_info", "newFeatureInfo", 0)
    extra = field("new_feature_info_str", "newFeatureInfoStr", "")
    ids = field("feature_info", "featureInfo", [])
    require(integer(flags, 0, 2**64 - 1) and isinstance(extra, str)
            and (not extra or re.fullmatch(r"[a-fA-F0-9]{8,256}", extra))
            and isinstance(ids, list) and len(ids) <= 512 and all(integer(i, 1, 65535) for i in ids)
            and (flags or ids or int(extra or "0", 16)), FEATURES_UNKNOWN)
    return flags, extra, ids


def firmware_features(response, keys=CAPABILITIES):
    # Follow DeviceTraitsConverter without inferring the model or coercing strings to numbers.
    reported = DeviceFeatures.from_feature_flags(*firmware_fields(response), product_nickname=None)
    return [name for name in keys if getattr(reported, name) is True]


class Driver:
    firmware_fields = staticmethod(firmware_fields)

    @staticmethod
    def firmware_features(raw):
        return firmware_features(raw, CAPABILITIES + (
            "is_corner_mop_stretch_supported", "is_right_brush_stretch_supported",
            "is_dirty_object_detect_supported", "is_gap_deep_clean_supported",
            "is_pet_supplies_deep_clean_supported", "is_clean_fluid_delivery_supported", "is_water_leak_check_supported",
            "is_voice_control_led_supported",
        ))

    def __init__(self):
        self.choices = {}
        self.control_check = None
        self.last = {}
        self.session = None
        self.api = self.email = self.user = self.home = None
        self.devices = []
        self.broker_warning = ""
        self.device = None
        self.reported = self.verified = self.activity = None
        self.snapshot = None
        self.room_time = 0
        self.rooms_stale = self.status_stale = False
        self.map_selection = None
        self.layout_salt = secrets.token_bytes(16)
        self.archive = archive.Archive()

    @staticmethod
    def single_channel(v1, *, cloud):
        """Send once. In python-roborock 7.40.1, the standard send method retries
        through the cloud if a local reply is lost. Pick the first SDK transport
        and fail closed if this internal API changes.
        """
        rpc = v1.status.rpc_channel
        options = rpc._rpc_strategies_cb()
        require(options and options[0].name in {"local", "mqtt"}, "Нет связи с пылесосом.")
        require(options[0].name == "local" or cloud is True,
                "Команда не отправлена. Проверьте, что Mac и робот в одной сети Wi-Fi, или откройте «Доступ».")
        return RpcChannel(lambda: options[:1], rpc._logger)

    async def one_command(self, v1, command, params=None, *, cloud=False):
        if command == Command.LOAD_MULTI_MAP:
            require(cloud is True and not self.device.direct, "Для смены этажа разрешите управление вне дома.")
            rpc = v1.maps.rpc_channel
            options = rpc._rpc_strategies_cb()
            require(options and options[0].name == "mqtt", "Для смены этажа нужна связь с Roborock.")
            once = RpcChannel(lambda: options[:1], rpc._logger)
        else:
            once = self.single_channel(v1, cloud=cloud)
        if self.control_check is not None:
            await self.control_check()
        if command == Command.RESET_CONSUMABLE:
            # Allow one immediate counter refresh even if the response is lost.
            self.last.pop("maintenance", None)
        reply = await once.send_command(command, params=params)
        # The SDK decoder turns the string "ok" into an empty dictionary.
        require(reply == {} or reply == ["ok"] or reply == "ok",
                PART_UNKNOWN if command == Command.RESET_CONSUMABLE else UNCERTAIN)

    async def disconnect(self):
        self.choices.clear()
        self.archive = archive.Archive()
        self.last.pop("history", None)
        self.last.pop("recordMap", None)
        self.layout_salt = secrets.token_bytes(16)
        device = self.device
        self.device = self.snapshot = self.map_selection = None
        self.reported = self.verified = self.activity = None
        self.last.pop("capabilities", None)
        self.rooms_stale = self.status_stale = False
        if device is not None:
            async with asyncio.timeout(3):
                await device.close()

    async def close(self):
        self.api = self.email = self.user = self.home = None
        self.devices = []
        self.broker_warning = ""
        try:
            await self.disconnect()
        finally:
            if self.session is not None:
                await self.session.close()
                self.session = None

    async def login(self, email):
        require(self.user is None, "Сначала завершите текущий сеанс.")
        require(isinstance(email, str) and len(email) <= 254
                and re.fullmatch(r"[^@\s\x00-\x1f]+@[^@\s\x00-\x1f]+\.[^@\s\x00-\x1f]+", email),
                "Проверьте адрес почты.")
        await self.close()
        self.session = cloud_session()
        api = LoginClient(username=email, session=self.session)
        await api.request_code_v4()
        self.api, self.email = api, email

    async def verify(self, code, remember=False):
        require(self.api is not None, "Сначала запросите код входа.")
        require(type(remember) is bool)
        require(isinstance(code, str) and re.fullmatch("[0-9]{6}", code), "Введите шесть цифр из письма.")
        async with asyncio.timeout(24):
            data = await self.api.code_login_v4(code)
            base = checked_endpoint(await self.api.base_url, "AUTH")
        endpoints = getattr(getattr(data, "rriot", None), "r", None)
        endpoints.a = checked_endpoint(getattr(endpoints, "a", None), "API")
        try:
            endpoints.m = checked_endpoint(endpoints.m, "MQTT")
        except PublicError as error:
            endpoints.m = None
            self.broker_warning = str(error)
        self.user = UserParams(username=self.email, user_data=data, base_url=base)
        self.api = self.email = None
        result = await self.refresh_devices()
        if remember:
            try:
                saved = session_fields(base, data)
                read_session(saved)
                require(len(json.dumps(saved)) < 15000)
                result["session"] = saved
            except PublicError:
                result["warning"] = (result.get("warning", "") + " Сеанс доступен только до выхода.").strip()
        return result

    async def restore(self, session):
        require(self.user is None and self.api is None, "Сначала завершите текущий сеанс.")
        user = read_session(session)
        await self.close()
        self.session = cloud_session()
        self.user = user
        if user.user_data.rriot.r.m is None:
            self.broker_warning = "RR-MQTT-EMPTY · Нет проверенного адреса сервера связи. Доступно подключение по IP."
        return await self.refresh_devices()

    def device_row(self, index):
        info = self.devices[index]
        products = [p for p in self.home.products or [] if p.id and p.id == info.product_id]
        product = products[0] if len(products) == 1 else None
        model = models.canonical(product.model) if product and isinstance(product.model, str) else ""
        if not re.fullmatch(r"[a-z0-9_-]{1,24}(?:\.[a-z0-9_-]{1,24}){1,3}", model):
            model = ""
        kind = protocol(info, product) if model else ""
        vacuum = product is not None and product.category == RoborockCategory.VACUUM
        title = (models.title(model) if kind == "v1" else qseries.title(model) if kind
                 else "Устройство Roborock")
        if not model:
            reason = "Не удалось определить модель."
        elif not vacuum:
            reason = "Это устройство не относится к роботам-пылесосам."
        elif not kind:
            reason = "Не удалось подтвердить совместимый протокол пылесоса."
        elif (not all(isinstance(value, str) and value.strip() for value in (info.duid, info.local_key))
              or sum(d.duid == info.duid for d in self.devices) != 1):
            reason = "Не удалось однозначно определить подключение."
        else:
            reason = ""
        return {"index": index, "name": label(info.name, title), "model": model,
                "title": title, "supported": not reason, "reason": reason, "protocol": kind, "vacuum": vacuum}

    async def refresh_devices(self):
        require(self.user is not None, "Войдите в Roborock.")
        # After a failure, avoid presenting stale indices as a fresh list or
        # allowing selection of a device that may have left the account.
        self.home, self.devices = None, []
        try:
            await self.disconnect()
            async with asyncio.timeout(12):
                web = create_web_api_wrapper(self.user, session=self.session)
                self.home = await web.get_home_data()
                self.devices = self.home.get_all_devices()
                rows = [self.device_row(i) for i in range(len(self.devices))]
        except RoborockInvalidCredentials:
            await self.close()
            raise PublicError(EXPIRED) from None
        except RoborockRateLimit:
            return {"devices": [], "warning": "Достигнут лимит запросов Roborock. Обновите список позже без нового кода."}
        except Exception:
            self.home, self.devices = None, []
            return {"devices": [], "warning": LIST_ERROR}
        result = {"devices": rows}
        if self.broker_warning:
            result["warning"] = self.broker_warning
        elif not rows:
            result["warning"] = "В этом доме нет устройств. Проверьте привязку в приложении Roborock."
        return result

    async def select(self, index, ip=None):
        require(integer(index, 0, len(self.devices) - 1), CHOOSE)
        row = self.device_row(index)
        require(row["supported"], row["reason"])
        is_v1 = row["protocol"] == "v1"
        require(ip is None or is_v1, "Эта модель подключается только через Roborock.")
        await self.disconnect()
        if ip is None and self.broker_warning:
            raise PublicError(self.broker_warning)
        info = self.devices[index]
        product = next(p for p in self.home.products if p.id == info.product_id)
        # Keep all other devices and their keys out of the SDK.
        home = replace(self.home,
                       devices=[d for d in self.home.devices or [] if d.duid == info.duid],
                       received_devices=[d for d in self.home.received_devices or [] if d.duid == info.duid])
        self.device = Connection(info, product) if is_v1 else qseries.Connection(info, product)
        try:
            web = create_web_api_wrapper(self.user, session=self.session) if ip is None else None
            await self.device.open(self.user, home, web, ip)
            require(self.device.device_info.duid == info.duid
                    and models.canonical(self.device.product.model) == row["model"]
                    and protocol(self.device.device_info, self.device.product) == row["protocol"], CHOOSE)
            if not is_v1:
                return await qseries.status(self)
            v1 = self.selected()
            # Read status first. Feature discovery, dock detection and local networking
            # must not delay access to a robot that has already responded.
            try:
                async with asyncio.timeout(13):
                    current = await self.read_status(v1)
            except PublicError:
                raise
            except MqttSessionException:
                raise PublicError("RR-MQTT-IO · Не удалось получить сообщения от Roborock. Повторите выбор робота.") from None
            except Exception:
                if ip is not None:
                    raise PublicError("RR-LOCAL-STATUS · Выбранный робот не подтвердил состояние по этому адресу. Проверьте его IP-адрес.") from None
                if info.online is False:
                    raise PublicError("RR-STATUS-OFFLINE · В списке Roborock робот был не в сети. Проверьте его и обновите список.") from None
                raise PublicError("RR-STATUS-WAIT · Связь с сервером есть, но получить состояние робота не удалось. Повторите выбор или подключитесь по IP.") from None
            return await self.status(v1, current)
        except BaseException:
            await self.disconnect()
            raise

    def selected(self):
        device = self.device
        require(device is not None and models.valid_model(device.device_info, device.product)
                and device.v1_properties is not None, CHOOSE)
        return device.v1_properties

    def features(self):
        model = models.canonical(self.device.product.model)
        if self.reported and self.reported[:2] == (self.device.device_info.duid, model):
            return self.reported[2]
        return models.baseline(model)

    @staticmethod
    def checked_status(value):
        if isinstance(value, list) and len(value) == 1:
            value = value[0]
        require(isinstance(value, dict) and integer(value.get("state"), 0, 65535)
                and integer(value.get("error_code"), 0, 65535) and integer(value.get("battery"), 0, 100),
                "RR-STATUS-DATA · Робот вернул неполные данные о состоянии или заряде.")
        return value

    async def read_status(self, v1):
        try:
            current = self.checked_status(await v1.command.send(Command.GET_STATUS))
        except (Exception, asyncio.CancelledError):
            self.status_stale = True
            raise
        return self.observe_status(current)

    def observe_status(self, current):
        floor = floor_id(current)
        if self.snapshot and self.snapshot[0] != floor:
            self.snapshot = None
        if self.map_selection and self.map_selection[1] != floor:
            self.map_selection = None
        return current

    @classmethod
    async def check_local(cls, rpc):
        return cls.checked_status(await rpc.send_command(Command.GET_STATUS))

    @staticmethod
    async def read_rooms(v1):
        await v1.rooms.refresh()
        result = {}
        for room in v1.rooms.rooms or ():
            number = room.segment_id
            require(integer(number, 1, 63) and number not in result, CHANGED)
            # Only the room name needs a cloud ID. The robot uses the segment number
            # from get_room_mapping for cleaning, even when iot_id is zero.
            iot = room.iot_id
            require(type(iot) in (str, int), CHANGED)
            name = room.raw_name if iot not in (0, "0", "", "None") else None
            result[number] = (str(iot), label(name, GeneratedRoomName(f"Комната {number}")))
        return result

    async def update_rooms(self, v1, floor, *, offline, deadline):
        """On failure, keep only confirmed rooms on this floor for display."""
        same_floor = self.snapshot is not None and self.snapshot[0] == floor
        if not same_floor or floor is None:
            self.snapshot, self.rooms_stale = (floor, {}), False
        if floor is None:
            return
        if offline:
            self.rooms_stale = True
            return
        now = time.monotonic()
        if same_floor and not self.rooms_stale and now - self.room_time < ROOM_TTL:
            return
        self.rooms_stale = True
        if now >= deadline:
            return
        try:
            async with asyncio.timeout(min(6, deadline - now)):
                rooms = await self.read_rooms(v1)
        except Exception:
            return
        if rooms or not self.snapshot[1]:
            self.snapshot, self.rooms_stale = (floor, rooms), False
            self.room_time = time.monotonic()

    async def status(self, v1, current=None):
        # Switching from Wi-Fi to MQTT may consume most of the timeout.
        # Reserve time for a local probe and the response.
        deadline = time.monotonic() + REQUEST_TIMEOUT - 2
        self.status_stale = True
        # On disconnect, probe the known address. No second GET_STATUS is needed.
        if current is None and hasattr(self.device, "recover_local"):
            recovered = await self.device.recover_local(self.check_local)
            if recovered is not None:
                current = self.observe_status(self.checked_status(recovered))
        s = current if current is not None else await self.read_status(v1)
        floor = floor_id(s)
        model = models.canonical(self.device.product.model)
        known = model in MODELS
        features = self.features()
        require(integer(s.get("clean_time", 0), 0, 2**32) and integer(s.get("clean_area", 0), 0, 2**40),
                "Робот не передал данные об уборке.")
        if known and (features is None or features.is_map_segment_supported):
            await self.update_rooms(v1, floor, offline=s["state"] == 101, deadline=deadline)
        else:
            self.snapshot, self.rooms_stale = (floor, {}), False
        if time.monotonic() < deadline:
            await self.device.prepare_local(self.check_local)
        self.status_stale = s["state"] == 101
        probe = getattr(self.device, "probe", None)
        pending = not self.device.is_local_connected and probe is not None and not probe.done()
        fan, water = s.get("fan_power"), s.get("water_box_mode")
        state = "error" if s["error_code"] else STATES.get(s["state"], "other")
        percent, shortage = s.get("clean_percent"), s.get("water_shortage_status")
        block = profile_block(s, model, features)
        duid = self.device.device_info.duid
        require(isinstance(duid, str) and duid, CHOOSE)
        self.verified = (duid, model) if not self.status_stale else None
        self.activity = (duid, model, s["state"])
        room_refs = {}
        if (floor is not None and self.snapshot[0] == floor and not self.rooms_stale
                and not self.status_stale and time.monotonic() - self.room_time < ROOM_TTL):
            room_refs = {str(number): preset_digest("openvacmap:presets:room:v1", duid, floor, number, room)
                         for number, room in self.snapshot[1].items()}
        fans, waters = models.controls(model, s, features)
        hardware = hardware_hints(s if known else {}, self.snapshot[1] if room_refs else {})
        hardware.update(protocol="v1", knownModel=known, fans=fans, waters=waters,
                        generatedRooms=sorted(k for k, (_, name) in self.snapshot[1].items()
                                              if isinstance(name, GeneratedRoomName)),
                        carpetLift=models.CARPET_LIFT.get(model), map=known and floor is not None and not self.device.direct,
                        roomCleaning=bool(room_refs), presets=bool(fans and 202 in waters),
                        settings=known, history=known, maintenance=known)
        if not known:
            hardware["ops"] = ["start", "pause", "stop", "dock", "locate"] if self.verified else []
        return {
            "model": model, "title": models.title(model),
            "state": state,
            "hardware": hardware,
            "presetScope": preset_digest("openvacmap:presets:v1", duid), "roomRefs": room_refs,
            "profileAllowed": block is None,
            **({"profileBlock": block} if block is not None else {}),
            "customRoute": not standard_route(s.get("mop_mode")),
            **({"progressPercent": percent} if state == "cleaning" and integer(percent, 0, 100) else {}),
            **({"waterShortage": shortage == 1} if s["state"] != 101 and integer(shortage, 0, 1) else {}),
            **attachment_status(s, model, features, state),
            "battery": s["battery"], "area": round(s.get("clean_area", 0) / 1e6, 1),
            "seconds": s.get("clean_time", 0), "local": self.device.is_local_connected,
            "direct": self.device.direct,
            **({"localPending": True} if pending else {}),
            **({"roomsStale": True} if self.rooms_stale else {}),
            "floor": floor, "rooms": [{"id": k, "name": v[1]} for k, v in self.snapshot[1].items()],
            "fan": fan if fans and (fan in fans or fan in (105, 106, 110)) else None,
            "water": water if waters else None,
            "errorCode": s["error_code"], "firmware": label(self.device.device_info.fv, ""),
        }

    async def start(self, v1, scope, rooms, floor, passes, *, zone=None, zones=None, mapId=None, cloud=False):
        require(not self.status_stale, STALE)
        require(scope in ("all", "rooms", "zone") and isinstance(rooms, list) and len(rooms) <= 63
                and all(integer(i, 1, 63) for i in rooms) and len(set(rooms)) == len(rooms)
                and integer(passes, 1, 3))
        if scope == "zone":
            require(not rooms and integer(floor, 0, 62) and not self.device.direct)
            if zones is None:
                zones = [zone]
            else:
                require(zone is None and isinstance(zones, list) and 2 <= len(zones) <= 4)
        else:
            require(zone is None and zones is None and mapId is None)
            require((scope == "all" and not rooms and passes == 1) or (scope == "rooms" and rooms))
        require(self.snapshot is not None and (floor is None or integer(floor, 0, 62))
                and self.snapshot[0] == floor, CHANGED)
        if scope == "zone":
            coords, current = await self.verify_zones(v1, floor, mapId, zones)
            command, params = Command.APP_ZONED_CLEAN, [[*rect, passes] for rect in coords]
        elif scope == "rooms":
            require(not self.rooms_stale and floor is not None and set(rooms) <= self.snapshot[1].keys(), CHANGED)
            self.rooms_stale = True
            try:
                updated = await self.read_rooms(v1)
            except Exception:
                raise PublicError("Не удалось проверить комнаты. Обновите список перед запуском.") from None
            require(updated == self.snapshot[1], CHANGED)
            self.rooms_stale = False
            current = await self.read_status(v1)
            command, params = Command.APP_SEGMENT_CLEAN, [{"segments": rooms, "repeat": passes}]
        else:
            current = await self.read_status(v1)
            command, params = Command.APP_START, None
        require(floor_id(current) == floor, CHANGED)
        require(ready_for_cleaning(current),
                "Новую уборку можно начать, когда робот ждёт или заряжается и все предыдущие задания завершены.")
        await self.one_command(v1, command, params, cloud=cloud)

    async def set_profile(self, v1, fan, water, *, cloud=False):
        """Configure without starting a run. Every write needs permission and fresh confirmation."""
        model = models.canonical(self.device.product.model)
        features = self.features()
        require(type(fan) is int and fan in models.fan_codes(model, features=features)
                and integer(water, 200, 203) and water in models.water_codes(features))
        try:
            current = await self.read_status(v1)
        except Exception:
            raise PublicError("Не удалось проверить режим робота. Настройки не отправлены.") from None
        require(profile_block(current, model, features) is None,
                "Проверьте, что робот в обычном режиме и все задания завершены. Настройки можно применить, когда робот ждёт или заряжается.")
        if current["fan_power"] == fan and current["water_box_mode"] == water:
            return {"unchanged": True}

        # After a timeout or disconnect, block starts until an explicit refresh.
        # Verify the fan speed before turning off water flow.
        self.status_stale = True
        fan_changed = False
        for field, command, value in (("fan_power", Command.SET_CUSTOM_MODE, fan),
                                      ("water_box_mode", Command.SET_WATER_BOX_CUSTOM_MODE, water)):
            if current[field] == value:
                continue
            failure = PROFILE_PARTIAL if fan_changed else PROFILE_UNKNOWN
            try:
                await self.one_command(v1, command, [value], cloud=cloud)
            except PublicError:
                if not fan_changed:
                    raise
                raise PublicError(failure) from None
            except Exception:
                raise PublicError(failure) from None
            await asyncio.sleep(PROFILE_SETTLE)
            try:
                confirmed = await self.read_status(v1)
            except Exception:
                raise PublicError(failure) from None
            require(profile_block(confirmed, model, features) is None and confirmed["fan_power"] == fan, failure)
            if field == "fan_power":
                require(confirmed["water_box_mode"] in (current["water_box_mode"], water), PROFILE_PARTIAL)
                fan_changed = True
            else:
                require(confirmed["water_box_mode"] == water, failure)
            current = confirmed
        self.status_stale = False

    async def resume(self, v1, *, cloud=False):
        require(not self.status_stale, STALE)
        current = await self.read_status(v1)
        mode = current.get("in_cleaning")
        require(current["state"] == 10 and current["error_code"] == 0 and integer(mode, 1, 3),
                "Робот не подтвердил паузу и тип уборки. Проверьте задание в Roborock.")
        require(self.snapshot is not None and self.snapshot[0] == floor_id(current)
                and (mode == 1 or self.snapshot[0] is not None), CHANGED)
        await self.one_command(v1, RESUME[mode], cloud=cloud)

    async def map_snapshot(self, v1, expected_floor=None):
        floor = floor_id(await self.read_status(v1))
        require(floor is not None, "У робота пока нет сохранённой карты.")
        require(expected_floor is None or floor == expected_floor, ZONE_CHANGED)
        content = v1.map_content
        try:
            await content.refresh()
            image = content.image_content
            require(image and len(image) <= 8_000_000 and image.startswith(b"\x89PNG\r\n\x1a\n"),
                    "Не удалось прочитать карту.")
            frame = scene(content)
            grid = Grid.from_scene(content, frame) if frame else None
            current = await self.read_status(v1)
            require(floor == floor_id(current), ZONE_CHANGED if expected_floor is not None else CHANGED)
            return image, frame, grid, current
        finally:
            content.raw_api_response = content.map_data = content.image_content = None

    async def read_map(self, v1):
        self.map_selection = None
        image, frame, grid, current = await self.map_snapshot(v1)
        floor = floor_id(current)
        result = {"floor": floor, "png": base64.b64encode(image).decode("ascii"), "scene": frame}
        if grid:
            token = secrets.token_hex(16)
            self.map_selection = (token, floor, grid)
            result["mapId"] = token
            # Markers apply only to this grid in this session. The fingerprint
            # contains no device address and cannot substitute for mapId.
            bounds = [floor, grid.index, grid.width, grid.height, grid.left, grid.bottom]
            result["layoutId"] = hashlib.blake2s(json.dumps(bounds).encode(), key=self.layout_salt,
                                                   digest_size=16).hexdigest()
            # These two fingerprints persist across sessions. The layoutId expires.
            # Omit the packet number, robot and dock markers, and changing walls.
            if any(len(part) > 1 for part in frame.get("paths", ())):
                duid = self.device.device_info.duid
                if isinstance(duid, str) and duid:
                    result["routeScope"] = preset_digest("openvacmap:route:floor:v1", duid, floor)
                    result["routeRef"] = preset_digest("openvacmap:route:path:v1", duid, bounds, frame["paths"])
        return result

    async def verify_zones(self, v1, floor, token, zones, *, target=False):
        require(isinstance(token, str) and re.fullmatch("[0-9a-f]{32}", token)
                and self.map_selection is not None and self.map_selection[:2] == (token, floor), ZONE_CHANGED)
        grid = self.map_selection[2]
        self.map_selection = None
        coords = [grid.millimeters(zone) for zone in zones]
        require(None not in coords, "Выделите на плане прямоугольник со сторонами от 50 см.")
        require(len(set(map(tuple, coords))) == len(coords), "Две зоны совпадают. Измените выделение.")
        try:
            async with asyncio.timeout(28):
                _, frame, fresh, current = await self.map_snapshot(v1, expected_floor=floor)
        except Exception:
            raise PublicError(ZONE_CHANGED) from None
        require(fresh == grid, ZONE_CHANGED)
        require(all(has_floor(frame, zone) for zone in zones),
                "В выделенной зоне нет пола. Загрузите карту и выберите другой участок.")
        if target:
            require(len(zones) == 1 and valid_target(frame, zones[0]),
                    "Выделите участок с открытым полом в центре, вдали от стен и запретных зон.")
        return coords, current

    async def go_to(self, v1, scope, rooms, floor, passes, mapId, zone, *, cloud):
        require(not self.status_stale and self.control_check and not self.device.direct and scope == "zone"
                and rooms == [] and integer(passes, 1, 1) and integer(floor, 0, 62))
        coords, current = await self.verify_zones(v1, floor, mapId, [zone], target=True)
        require(floor_id(current) == floor and ready_for_cleaning(current),
                "Робот должен завершить уборку. Проверьте этаж.")
        x0, y0, x1, y1 = coords[0]
        await self.one_command(v1, Command.APP_GOTO_TARGET, [(x0+x1)//2, (y0+y1)//2], cloud=cloud)

    @staticmethod
    async def read_parts(v1):
        """A write requires raw seconds from a fresh response before SDK type conversion."""
        raw = await v1.command.send(Command.GET_CONSUMABLE)
        if isinstance(raw, list) and len(raw) == 1:
            raw = raw[0]
        if not isinstance(raw, dict):
            raise ValueError
        counters = {}
        for key, (attribute, _) in PARTS.items():
            seconds = raw.get(attribute.value)
            if integer(seconds, 0, 2**31 - 1):
                counters[key] = seconds
        return counters

    async def reset_part(self, v1, part, *, cloud=False):
        require(isinstance(part, str) and part in PARTS)
        require(self.control_check is not None, "Сброс требует подтверждения в «OpenVacMap».")
        try:
            counters = await self.read_parts(v1)
            current = await self.read_status(v1)
        except Exception:
            raise PublicError("Не удалось проверить счётчик и состояние робота. Сброс не отправлен.") from None
        require(part in counters, "Робот не передал данные этого счётчика. Сброс не отправлен.")
        require(counters[part] > 0, "Счётчик уже на нуле. Сброс не требуется.")
        require(ready_for_cleaning(current),
                "Сбросить счётчик можно, когда робот ждёт или заряжается. Убедитесь, что нет ошибок и незавершённых уборок.")
        # The SDK's reset_consumable may retry the write over a different transport.
        attribute, _ = PARTS[part]
        await self.one_command(v1, Command.RESET_CONSUMABLE, [attribute.value], cloud=cloud)
        require((await self.read_parts(v1)).get(part) == 0, PART_UNKNOWN)

    @classmethod
    async def statistics(cls, v1):
        # History and counters use separate requests. A failed summary must not hide consumables.
        try:
            summary = v1.clean_summary.converter.convert(await v1.command.send(Command.GET_CLEAN_SUMMARY))
        except (ValueError, TypeError, KeyError, IndexError, TimeoutError):
            summary = None
        counters = await cls.read_parts(v1)
        hours = {key: round(max(0, lifetime - counters[key]) / 3600, 1) if key in counters else None
                 for key, (_, lifetime) in PARTS.items()}
        return {**hours, "resettable": [key for key, seconds in counters.items() if seconds > 0],
                "count": summary.clean_count if summary else None,
                "area": summary.square_meter_clean_area if summary else None,
                "seconds": summary.clean_time if summary else None}

    async def dispatch(self, op, args, *, cloud=False):
        if op == "login":
            return await self.login(**args)
        if op == "verify":
            return await self.verify(**args)
        if op == "restore":
            return await self.restore(**args)
        if op == "devices":
            return await self.refresh_devices()
        if op == "select":
            return await self.select(**args)
        if op == "selectLocal":
            return await self.select(args["index"], ip=local_ip(args["ip"]))
        if self.device and protocol(self.device.device_info, self.device.product) in ("q7", "q10"):
            require(op != "recordMap" and not (op == "history" and args), archive.UNAVAILABLE)
            return await qseries.command(self, op, args, cloud=cloud)
        v1 = self.selected()
        if self.device.direct:
            require(op != "map" and not cloud, "Подключение по IP работает только в домашней сети.")
        if op == "status":
            return await self.status(v1)
        model = models.canonical(self.device.product.model)
        if model not in MODELS:
            require(self.verified == (self.device.device_info.duid, model)
                    and (op in DIRECT or op == "start" and args.get("scope") == "all"),
                    "Для этой модели после проверки состояния доступны только основные команды.")
        if op in ("readCommand", "writeCommand"):
            writing = op == "writeCommand"
            if writing:
                require(self.control_check is not None, "Требуется подтверждение команды в «OpenVacMap».")
                require(not self.status_stale, STALE)
            return await catalog.run(self, v1, writing, cloud=cloud, **args)
        if op == "capabilities":
            # Keep only parsed feature flags for the selected model. The full response
            # contains personal data and must never be forwarded or stored.
            device = self.device
            duid = device.device_info.duid
            once = self.single_channel(v1, cloud=not device.direct)
            raw = await once.send_command(Command.APP_GET_INIT_STATUS)
            require(self.device is device and device.device_info.duid == duid
                    and models.canonical(device.product.model) == model, CHOOSE)
            features = firmware_features(raw)
            flags, extra, ids = firmware_fields(raw)
            reported = models.decode(model, flags, extra, ids)
            routes = models.routes(reported) if flags else []
            modes = models.modes(reported) if flags else []
            # Both water scales use code 200. Preserve the confirmed scale if a refresh fails.
            self.reported = (duid, model, reported)
            return {"features": features, "classicModes": bool(modes), "mopRoutes": routes, "modes": modes}
        if op == "map":
            return await self.read_map(v1)
        if op in ("history", "recordMap"):
            if op == "history" and not args:
                # Discard late responses associated with the previous summary.
                self.archive = archive.Archive()
            owner = self.archive
            try:
                if op == "history":
                    return await owner.page(self, v1, **args)
                return await owner.record_map(self, v1, **args)
            finally:
                if owner is self.archive:
                    self.last[op] = time.monotonic()
        if op == "maintenance":
            return await self.statistics(v1)
        if op == "start":
            return await self.start(v1, **args, cloud=cloud)
        if op == "goTo":
            return await self.go_to(v1, **args, cloud=cloud)
        if op == "resume":
            return await self.resume(v1, cloud=cloud)
        if op not in ("stop", "pause"):
            require(not self.status_stale, STALE)
        if op == "resetPart":
            return await self.reset_part(v1, **args, cloud=cloud)
        if op == "setProfile":
            return await self.set_profile(v1, **args, cloud=cloud)
        if op in ("setFan", "setWater"):
            value = args["value"]
            require(type(value) is int)
            features = self.features()
            if op == "setWater":
                require(value in models.water_codes(features))
            else:
                require(value in (*models.OLD_FANS, 101, 102, 103, 104, 108))
            try:
                current = await self.read_status(v1)
            except Exception:
                raise PublicError("Не удалось проверить мощность всасывания. Настройки не изменены.") from None
            fans, waters = models.controls(model, current, features)
            require(not current["error_code"] and current["state"] not in (9, 12, 101), STALE)
            if op == "setFan":
                require(value in fans)
                return await self.one_command(v1, Command.SET_CUSTOM_MODE, [value], cloud=cloud)
            require(value in waters)
            if value == 200:
                require(current.get("fan_power") in fans and current.get("water_box_mode") not in (200, 204, 209),
                        "Для отключения влажной уборки выберите обычную мощность всасывания и проверьте состояние робота.")
            return await self.one_command(v1, Command.SET_WATER_BOX_CUSTOM_MODE, [value], cloud=cloud)
        require(op in DIRECT)
        # An emergency stop targets the movement the user saw.
        # Avoid delaying it with another query or sending a second stop method.
        method = DIRECT[op]
        if (op == "stop" and model in MODELS and self.activity
                and self.activity[:2] == (self.device.device_info.duid, model)):
            if self.activity[2] == 16:
                method = Command.STOP_GOTO_TARGET
            elif self.activity[2] in (4, 7):
                method, cloud = Command.APP_RC_STOP, False
        return await self.one_command(v1, method, cloud=cloud)

    async def process(self, line):
        op = None
        try:
            require(len(line) <= 16384)
            args = json.loads(line, object_pairs_hook=check_keys)
            require(isinstance(args, dict))
            name = args.pop("op", None)
            require(isinstance(name, str) and name in FIELDS)
            require(name == "restore" or len(line) <= 4096)
            cloud = args.pop("cloud", False) if name in CONTROL else False
            fields = FIELDS[name]
            if name == "history" and "offset" in args:
                require(integer(args["offset"], archive.PAGE, archive.LIMIT - archive.PAGE))
                fields = {"offset"}
            zone = name == "start" and args.get("scope") == "zone"
            if zone:
                fields = fields | {"zones" if "zones" in args else "zone", "mapId"}
            if name == "verify" and "remember" in args:
                require(args["remember"] is True)
                fields = fields | {"remember"}
            require(type(cloud) is bool and set(args) == fields)
            op = name
            now = time.monotonic()
            require(now - self.last.get(op, -1000) >= LIMITS.get(op, 1),
                    "Слишком частые запросы. Подождите перед повтором.")
            self.last[op] = now
            timeout = {"verify": 40, "select": 40, "selectLocal": 38, "setProfile": 40, "resetPart": 40,
                       "login": 36, "history": 8, "recordMap": 8, "capabilities": 12}.get(op, REQUEST_TIMEOUT)
            if name in ("readCommand", "writeCommand", "goTo"):
                timeout = 40
            if zone:
                timeout = 40
            async with asyncio.timeout(timeout):
                result = await self.dispatch(op, args, cloud=cloud)
            return {"ok": True, **(result or {})}
        except PublicError as error:
            return {"ok": False, "error": str(error)}
        except Exception:
            if op is None:
                error = INVALID
            elif op == "login":
                error = "Не удалось запросить код. Проверьте почту и связь с Roborock."
            elif op == "verify":
                error = "Войти не удалось. Проверьте код и доступ к Roborock."
            elif op in ("select", "selectLocal"):
                error = "RR-STATUS-OPEN · Не удалось завершить подключение. Повторите выбор без нового кода."
            elif op == "setProfile":
                error = PROFILE_UNKNOWN
            elif op == "resetPart":
                error = PART_UNKNOWN
            elif op == "capabilities":
                error = FEATURES_UNKNOWN
            elif op == "readCommand":
                error = "Не удалось получить данные. Проверьте связь и поддержку функции на этой модели."
            elif op in CONTROL:
                error = UNCERTAIN
            else:
                error = "Нет ответа от Roborock. Проверьте соединение и состояние робота."
            return {"ok": False, "error": error}


async def serve(stream, output):
    def respond(value):
        output.write((json.dumps(value, allow_nan=False, ensure_ascii=False) + "\n").encode())
        output.flush()

    # Read the Swift reply before returning to the main loop. If the read is
    # interrupted, close the channel so the next request cannot consume that reply.
    broken = False

    async def control_check():
        nonlocal broken
        broken = True
        respond({"ok": True, "controlReady": True})
        async with asyncio.timeout(3):
            decision = await asyncio.to_thread(stream.readline, 7)
        require(decision in (b"ALLOW\n", b"DENY\n"))
        broken = False
        require(decision == b"ALLOW\n", "Управление заблокировано. Команда не отправлена.")

    driver = Driver()
    driver.control_check = control_check
    try:
        while line := await asyncio.to_thread(stream.readline, 16385):
            if len(line) > 16384:
                while line and not line.endswith(b"\n"):
                    line = await asyncio.to_thread(stream.readline, 16385)
                line = b""
            reply = await driver.process(line)
            line = None
            if broken:
                respond({"ok": False, "disconnected": True,
                         "error": "Не удалось проверить разрешение. Проверьте состояние в Roborock и войдите заново."})
                return
            respond(reply)
            reply = None
    finally:
        await driver.close()


if __name__ == "__main__":
    configure_mqtt()
    asyncio.run(serve(sys.stdin.buffer, output))
