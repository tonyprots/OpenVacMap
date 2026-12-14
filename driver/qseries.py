"""Roborock B01 cloud vacuums. The SC and SS series use different commands and responses."""

import asyncio
import re

from roborock import const
from roborock.data.b01_q7.b01_q7_code_mappings import CleanTaskTypeMapping, SCDeviceCleanParam
from roborock.data.b01_q10.b01_q10_code_mappings import B01_Q10_DP as DP, YXCleaningResult
from roborock.data.code_mappings import RoborockCategory
from roborock.devices.rpc.b01_q7_channel import create_b01_q7_channel
from roborock.devices.rpc.b01_q10_channel import create_b01_q10_channel
from roborock.devices.traits.b01.q10.clean_history import CleanRecordConverter
from roborock.devices.transport.mqtt_channel import create_mqtt_channel
from roborock.exceptions import RoborockException
from roborock.protocols.b01_q10_protocol import decode_rpc_response
from roborock.roborock_message import RoborockB01Props as Prop, RoborockMessageProtocol
from roborock.roborock_typing import RoborockB01Q7Methods as Q7

if __package__:
    from .connection import PublicError, start_broker
else:
    from connection import PublicError, start_broker


MODEL = re.compile(r"roborock\.vacuum\.(sc|ss)[0-9]{2,3}")
TITLES = {const.ROBOROCK_Q7_TF_PLUS: "Roborock Q7 TF+", const.ROBOROCK_Q10: "Roborock Q10"}
FANS = {"q7": {1: 101, 2: 102, 3: 103, 4: 104, 5: 108},
        "q10": {1: 101, 2: 102, 3: 103, 4: 104, 8: 108}}
WATERS = {1: 201, 2: 202, 3: 203}
STATES = {
    "q7": {1: "idle", 2: "paused", 3: "returning", 4: "charging",
           5: "cleaning", 6: "cleaning", 7: "cleaning"},
    "q10": {3: "idle", 5: "cleaning", 6: "returning", 7: "manual", 8: "charging", 10: "paused",
            12: "error", 102: "cleaning", 103: "cleaning", 104: "cleaning"},
}
Q7_CONTROLS = {"start": SCDeviceCleanParam.START, "pause": SCDeviceCleanParam.PAUSE,
               "stop": SCDeviceCleanParam.STOP}
Q10_COMMANDS = {"start": (DP.START_CLEAN, 1), "pause": (DP.PAUSE, 0), "resume": (DP.RESUME, 0),
                "stop": (DP.STOP, 0), "dock": (DP.START_BACK, 5)}
PARTS = {"brush": (Prop.MAIN_BRUSH, 18000), "side": (Prop.SIDE_BRUSH, 12000),
         "filter": (Prop.HYPA, 9000), "sensor": (Prop.MAIN_SENSOR, 1800)}
UNSUPPORTED = "Эта команда недоступна на выбранном роботе."
STALE = "Обновите состояние робота перед командой."
UNKNOWN = "Робот не подтвердил результат. Проверьте его состояние перед повтором."
READ_FAILED = "Не удалось получить состояние пылесоса через Roborock."
SETTLE = 0.4


def _family(model):
    match = MODEL.fullmatch(model) if isinstance(model, str) else None
    if match:
        return "q7" if match[1] == "sc" else "q10"
    return None


def protocol(info, product):
    if getattr(info, "pv", None) != "B01" or getattr(product, "category", None) != RoborockCategory.VACUUM:
        return None
    family = _family(getattr(product, "model", None))
    # The SDK's SC channel derives a key from the model and serial number even for prop.get.
    serial = getattr(info, "sn", None)
    if family == "q7" and not (isinstance(serial, str) and serial.strip()):
        return None
    return family


def title(model):
    family = _family(model)
    if not family:
        return "Roborock"
    return TITLES.get(model, f"Roborock {family.upper()} ({model.split('.')[-1].upper()})")


def model_spec(model):
    family = _family(model)
    if not family:
        return None
    known = model in TITLES
    return dict(title=title(model), protocol=family, fans=list(FANS[family].values()) if known else [],
                waters=list(WATERS.values()) if known else [], routes=[], modes=[], carpetLift=None)


class Connection:
    direct = is_local_connected = False

    def __init__(self, info, product):
        self.family = protocol(info, product)
        if not self.family:
            raise PublicError(UNSUPPORTED)
        self.device_info, self.product = info, product
        self.mqtt = self.channel = None

    async def open(self, user, home, web, ip=None):
        if ip is not None:
            raise PublicError("Эта модель подключается только через Roborock.")
        if self.mqtt is not None:
            raise PublicError("Соединение с роботом уже открыто.")
        data = user.user_data
        params, self.mqtt = await start_broker(data)
        try:
            mqtt = create_mqtt_channel(data, params, self.mqtt, self.device_info)
            self.channel = (create_b01_q7_channel(self.device_info, self.product, mqtt)
                            if self.family == "q7" else create_b01_q10_channel(mqtt))
        except BaseException as exc:
            await self.close()
            if not isinstance(exc, Exception):
                raise
            raise PublicError(READ_FAILED) from None

    async def close(self):
        mqtt, self.mqtt, self.channel = self.mqtt, None, None
        if mqtt is not None:
            await mqtt.close()


async def _q10_read(channel, *, history=False):
    # Publishing a Q10 command does not confirm it. Read a complete snapshot
    # after the request instead of merging individual events with old state.
    future = asyncio.get_running_loop().create_future()
    armed = False

    def receive(message):
        if (not armed or future.done() or message.version != b"B01"
                or message.protocol != RoborockMessageProtocol.RPC_RESPONSE):
            return
        try:
            data = decode_rpc_response(message)
        except (RoborockException, ValueError, TypeError, AttributeError):
            return
        if history:
            envelope = data.get(DP.CLEAN_RECORD)
            if isinstance(envelope, dict) and envelope.get("op") == "list":
                future.set_result(envelope)
        elif {DP.STATUS, DP.BATTERY, DP.FAULT} <= data.keys():
            future.set_result(data)

    unsubscribe = await channel.subscribe(receive)
    try:
        armed = True
        if history:
            await channel.send_command(DP.COMMON, {str(DP.CLEAN_RECORD.code): {"op": "list"}})
        else:
            await channel.send_command(DP.REQUEST_DPS, {})
        return await future
    finally:
        armed = False
        unsubscribe()


def _valid(value, maximum):
    return type(value) is int and 0 <= value <= maximum


def _snapshot(device, raw):
    family, model = device.family, device.product.model
    if family == "q7":
        code, battery, fault = raw[Prop.STATUS], raw[Prop.QUANTITY], raw[Prop.FAULT]
        wind, water = raw.get(Prop.WIND), raw.get(Prop.WATER)
    else:
        code, battery, fault = raw[DP.STATUS], raw[DP.BATTERY], raw[DP.FAULT]
        wind, water = raw.get(DP.FAN_LEVEL), raw.get(DP.WATER_LEVEL)
        if raw.get(DP.OFFLINE):
            raise PublicError(READ_FAILED)
    if not (_valid(code, 65535) and _valid(battery, 100) and _valid(fault, 65535)):
        raise PublicError(READ_FAILED)
    # SS also uses the fault field for schedule and charging events.
    if ((family == "q10" and fault in (400, 407, 501, 502) and code != 12)
            or (family == "q7" and fault == 407 and code in (5, 6, 7))):
        fault = 0
    state = "error" if fault else STATES[family].get(code, "other")
    fan = FANS[family].get(wind) if type(wind) is int else None
    level = WATERS.get(water) if type(water) is int else None
    hardware = model_spec(model)
    known = model in TITLES
    ops = []
    if known:
        ops = ["start", "pause", "stop", "dock", "locate" if family == "q7" else "resume"]
    for key, op, value in (("fans", "setFan", fan), ("waters", "setWater", level)):
        if value is None:
            hardware[key] = []
        elif known:
            ops.append(op)
    hardware.update(knownModel=known, ops=ops, map=False, roomCleaning=False, settings=False,
                    presets=False, history=known and family == "q10", maintenance=known and family == "q7")
    firmware = getattr(device.device_info, "fv", None)
    result = dict(model=model, title=hardware["title"], hardware=hardware, state=state,
                  profileAllowed=False, customRoute=False, battery=battery, area=None, seconds=None,
                  local=False, direct=False, floor=None, rooms=[], roomRefs={}, fan=fan, water=level,
                  errorCode=fault, firmware=firmware if isinstance(firmware, str)
                  and re.fullmatch(r"[0-9][0-9a-zA-Z_.-]{0,31}", firmware) else "")
    if family == "q10" and state == "cleaning" and _valid(raw.get(DP.CLEAN_PROGRESS), 100):
        result["progressPercent"] = raw[DP.CLEAN_PROGRESS]
    return result


async def status(driver):
    driver.status_stale = True
    device = driver.device
    try:
        async with asyncio.timeout(6):
            if device.family == "q7":
                raw = await device.channel.send_command(
                    Q7.GET_PROP, {"property": [Prop.STATUS, Prop.QUANTITY, Prop.FAULT, Prop.WIND, Prop.WATER]})
            else:
                raw = await _q10_read(device.channel)
        result = _snapshot(device, raw)
    except Exception:
        raise PublicError(READ_FAILED) from None
    driver.status_stale = False
    return result


async def _maintenance(channel):
    try:
        raw = await channel.send_command(Q7.GET_PROP, {"property": [prop for prop, _ in PARTS.values()]})
        # SC reports elapsed minutes. The UI shows remaining hours.
        hours = {key: round(max(0, lifetime - raw[prop]) / 60, 1) if _valid(raw.get(prop), 2**32) else None
                 for key, (prop, lifetime) in PARTS.items()}
    except Exception:
        raise PublicError("Робот не передал данные о расходниках.") from None
    if all(value is None for value in hours.values()):
        raise PublicError("Робот не передал данные о расходниках.")
    result = dict(**hours, resettable=[], count=None, area=None, seconds=None)
    # The summary is optional. Never open map URLs embedded in nested records.
    try:
        async with asyncio.timeout(4):
            summary = await channel.send_command(Q7.GET_RECORD_LIST, {})
        for key, name in (("count", "total_count"), ("seconds", "total_time"), ("area", "total_area")):
            if _valid(summary.get(name), 2**40):
                result[key] = summary[name] / 100 if key == "area" else summary[name]
    except Exception:
        pass
    return result


async def _history(channel):
    try:
        async with asyncio.timeout(8):
            envelope = await _q10_read(channel, history=True)
        records = CleanRecordConverter().parse(envelope)
    except Exception:
        raise PublicError("Не удалось прочитать историю уборок.") from None
    if not records or not records.replace:
        raise PublicError("Не удалось прочитать историю уборок.")
    runs = []
    for r in records.records:
        if (not _valid(r.start_time, 2**32) or not r.start_time or not _valid(r.clean_time, 2**32)
                or not _valid(r.clean_area, 2**32) or r.cleaning_result in (None, YXCleaningResult.UNKNOWN)):
            continue
        runs.append(dict(start=r.start_time, seconds=r.clean_time * 60, area=r.clean_area,
                         complete=r.cleaning_result == YXCleaningResult.COMPLETED))
    if not runs and envelope["data"]:
        raise PublicError("Не удалось разобрать историю уборок.")
    return {"runs": sorted(runs, key=lambda run: run["start"], reverse=True)[:10]}


def _encode(family, op, args):
    if op in ("setFan", "setWater"):
        levels = FANS[family] if op == "setFan" else WATERS
        if set(args) != {"value"} or type(args["value"]) is not int or args["value"] not in levels.values():
            raise PublicError(UNSUPPORTED)
        level = next(key for key, value in levels.items() if value == args["value"])
        if family == "q7":
            return Q7.SET_PROP, {Prop.WIND if op == "setFan" else Prop.WATER: level}
        return (DP.FAN_LEVEL if op == "setFan" else DP.WATER_LEVEL), level
    if op == "start":
        if args != dict(scope="all", rooms=[], passes=1, floor=None) or type(args["passes"]) is not int:
            raise PublicError(UNSUPPORTED)
    elif args:
        raise PublicError(UNSUPPORTED)
    if family == "q10" and op in Q10_COMMANDS:
        return Q10_COMMANDS[op]
    if family == "q7":
        if op in Q7_CONTROLS:
            return Q7.SET_ROOM_CLEAN, {"clean_type": CleanTaskTypeMapping.ALL.code,
                                       "ctrl_value": Q7_CONTROLS[op].code, "room_ids": []}
        if op in ("dock", "locate"):
            return (Q7.START_RECHARGE if op == "dock" else Q7.FIND_DEVICE), {}
    raise PublicError(UNSUPPORTED)


def _confirmed(result, op, args):
    if op in ("setFan", "setWater"):
        return result["fan" if op == "setFan" else "water"] == args["value"]
    expected = {"start": ("cleaning",), "resume": ("cleaning", "returning"), "pause": ("paused",),
                "stop": ("idle", "charging"), "dock": ("returning", "charging")}
    return result["state"] in expected[op]


async def command(driver, op, args, *, cloud=False):
    device = driver.device
    if not isinstance(args, dict) or not isinstance(op, str):
        raise PublicError(UNSUPPORTED)
    if op == "status" and not args:
        return await status(driver)
    if device.product.model not in TITLES:
        raise PublicError(UNSUPPORTED)
    if op == "maintenance" and device.family == "q7" and not args:
        return await _maintenance(device.channel)
    if op == "history" and device.family == "q10" and not args:
        return await _history(device.channel)
    method, params = _encode(device.family, op, args)
    if cloud is not True or driver.control_check is None:
        raise PublicError("Разрешите управление через Roborock в разделе «Доступ».")
    # A missing status must not delay stop or pause. Both series provide
    # separate commands, so pressing either twice cannot resume movement.
    if op not in ("pause", "stop"):
        if driver.status_stale:
            raise PublicError(STALE)
        current = await status(driver)
        allowed = {"start": ("idle", "charging"), "resume": ("paused",),
                   "dock": ("idle", "paused", "cleaning")}
        if op not in current["hardware"]["ops"] or (op in allowed and current["state"] not in allowed[op]):
            raise PublicError("Команда недоступна в текущем состоянии робота.")
    # The standard handler returns None on ALLOW and raises an exception on DENY.
    # An explicit rejection must also prevent the command from being published.
    if await driver.control_check() is False or device is not driver.device:
        raise PublicError("Управление заблокировано. Команда не отправлена.")
    driver.status_stale = True
    try:
        # Send once. For SC locate, a standard reply with the same msgId is sufficient.
        reply = await device.channel.send_command(method, params)
        if op == "locate":
            if reply not in ({}, "ok"):
                raise PublicError(UNKNOWN)
            driver.status_stale = False
            return {}
        await asyncio.sleep(SETTLE)
        if _confirmed(await status(driver), op, args):
            return {}
    except Exception:
        pass
    driver.status_stale = True
    raise PublicError(UNKNOWN)
