"""Test B01 offline. Both ends exchange packets with the standard Roborock codec."""

import asyncio
import json
import socket
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from roborock.data.containers import HomeData, HomeDataDevice, HomeDataProduct
from roborock.protocol import create_mqtt_decoder, create_mqtt_encoder
from roborock.protocols.b01_q7_protocol import decode_rpc_response
from roborock.roborock_message import RoborockMessage, RoborockMessageProtocol

from driver import qseries as q
from driver.driver import Driver, read_session


SC, SS = "roborock.vacuum.sc05", "roborock.vacuum.ss07"
ALL = {"scope": "all", "floor": None, "passes": 1, "rooms": []}


class Broker:
    def __init__(self, info):
        self.decode = create_mqtt_decoder(info.local_key)
        self.encode = create_mqtt_encoder(info.local_key)
        self.listeners, self.calls = [], []
        self.close = AsyncMock()
        self.sc = dict(status=4, quantity=76, fault=0, wind=2, water=1, main_brush=60, side_brush=30,
                       hypa=10000, main_sensor=None, private="private-data")
        self.ss = {121: 8, 122: 75, 123: 2, 124: 1, 101: {90: 0, 81: "private-data", 87: 37}}
        self.summary = dict(total_count=21, total_time=789, total_area=4589, record_list=[{"url": "private"}])
        self.records = ["private-id_1770000000_14_8_0_0_0_1_2_1_1_0", "bad-record",
                        "another-id_1770000500_20_15_0_0_0_1_2_2_0_0"]
        self.drop = self.ignore = False
        self.notify = asyncio.Event()

    def push(self, data, version=b"B01", protocol=RoborockMessageProtocol.RPC_RESPONSE):
        payload = json.dumps({"dps": data}).encode()
        response = self.encode(RoborockMessage(protocol, payload=payload, version=version))
        for listener in list(self.listeners):
            listener(response)

    async def subscribe(self, topic, listener):
        self.listeners.append(listener)
        # The subscriber can receive a stale full snapshot before the request.
        self.push({121: 3, 122: 0, 90: 0})
        return lambda: self.listeners.remove(listener)

    async def publish(self, topic, payload, qos):
        request, = self.decode(payload)
        assert request.version == b"B01"
        assert request.protocol == RoborockMessageProtocol.RPC_REQUEST
        assert topic.endswith("/fake-duid") and qos == 0
        dps = decode_rpc_response(request)
        if 10000 in dps:
            action = dps[10000]
            method, params = action["method"], action["params"]
            self.calls.append((method, params))
            if not self.ignore:
                if method == "service.set_room_clean":
                    self.sc["status"] = {1: 5, 2: 2, 0: 1}[params["ctrl_value"]]
                elif method == "service.start_recharge":
                    self.sc["status"] = 3
                elif method == "prop.set":
                    self.sc.update(params)
            self.push({10000: json.dumps({"msgId": "unrelated", "code": 1})})
            reply = self.sc if method == "prop.get" else {}
            if method == "service.get_record_list":
                reply = self.summary
            self.push({10000: json.dumps({"msgId": action["msgId"], "code": 0, "data": reply})})
            return
        (method, params), = dps.items()
        self.calls.append((method, params))
        if method == 102:
            self.push({121: 5, 122: 0, 90: 0}, version=b"1.0")
            self.push({121: 5, 122: 0, 90: 0}, protocol=RoborockMessageProtocol.RPC_REQUEST)
            self.push({121: 5})
            self.push({122: 5, 90: 0})
            if not self.drop:
                self.push(self.ss)
            else:
                self.notify.set()
        elif method == 101 and params == {"52": {"op": "list"}}:
            self.push({101: {52: {"op": "notify", "id": "private"}}})
            self.push({101: {52: {"op": "list", "data": self.records}}})
        elif not self.ignore:
            if method in (123, 124):
                self.ss[method] = params
            else:
                self.ss[121] = {201: 5, 202: 6, 204: 10, 205: 5, 206: 3}[method]

    def writes(self):
        return [(key, value) for key, value in self.calls if key not in (102, "prop.get", "service.get_record_list")
                and (key, value) != (101, {"52": {"op": "list"}})]


class B01Test(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(socket.socket, "connect", side_effect=AssertionError("Network access is disabled")))
        self.enterContext(patch.object(q, "SETTLE", 0))
        self.driver = Driver()
        self.addAsyncCleanup(self.driver.close)
        self.driver.control_check = AsyncMock()
        self.driver.user = read_session({
            "version": 1, "base": "https://ruiot.roborock.com", "api": "https://api-ru.roborock.com",
            "mqtt": "ssl://mqtt-ru.roborock.com:1883", "region": "ru", "token": "fake-token",
            "u": "test", "s": "test", "h": "test", "k": "test",
        })
        self.info = HomeDataDevice("fake-duid", "Q", "0123456789abcdef", "p", pv="B01",
                                   sn="private-serial", fv="1.2.3")
        self.broker = Broker(self.info)
        self.open = self.enterContext(patch.object(q, "start_broker", new_callable=AsyncMock))
        self.open.return_value = (NS(username="test"), self.broker)
        self.device(SC)

    def device(self, model):
        self.product = HomeDataProduct("p", "Q", model, q.RoborockCategory.VACUUM)
        self.driver.home = HomeData(1, "Дом", [self.product], [self.info], [])
        self.driver.devices = [self.info]

    async def select(self, model):
        self.device(model)
        reply = await self.driver.select(0)
        self.assertEqual(self.broker.listeners, [])
        self.assertFalse(reply["direct"] or reply["local"] or reply["profileAllowed"])
        self.assertNotIn("private", json.dumps(reply))
        self.assertNotIn("fake-duid", json.dumps(reply))
        return reply

    async def send(self, op, args=None, cloud=True):
        return await self.driver.dispatch(op, args or {}, cloud=cloud)

    def test_exact_protocol_and_catalog(self):
        for model, family in ((SC, "q7"), (SS, "q10")):
            self.device(model)
            self.assertEqual(q.protocol(self.info, self.product), family)
            self.assertEqual(q.model_spec(model)["protocol"], family)
            self.assertEqual(q.model_spec(model)["fans"], [101, 102, 103, 104, 108])
            self.assertEqual(q.model_spec(model)["waters"], [201, 202, 203])
        for name in ("a40", "a38", "ss", "ss07x", "xsc05", "sc05\n", "SC05", "sc１２", "sc1000"):
            self.device("roborock.vacuum." + name)
            self.assertIsNone(q.protocol(self.info, self.product))
        self.device(SC)
        for pv in (None, "A01", "1.0"):
            self.assertIsNone(q.protocol(NS(pv=pv, sn="x"), self.product))
        self.assertIsNone(q.protocol(NS(pv="B01", sn=" "), self.product))
        self.assertIsNone(q.protocol(self.info, NS(model=SC, category="other")))

    async def test_no_ip_or_local_fallback(self):
        with self.assertRaises(q.PublicError):
            await self.driver.select(0, ip="192.168.10.5")
        with self.assertRaises(q.PublicError):
            await q.Connection(self.info, self.product).open(None, None, None, "192.168.10.5")
        self.open.assert_not_awaited()
        with patch.object(q, "create_mqtt_channel", side_effect=ValueError("private-data")):
            with self.assertRaisesRegex(q.PublicError, "состояние") as raised:
                await self.driver.select(0)
        self.assertNotIn("private", str(raised.exception))
        self.broker.close.assert_awaited_once()
        self.assertIsNone(self.driver.device)

    async def test_status_and_hardware(self):
        for model, family, battery in ((SC, "q7", 76), (SS, "q10", 75)):
            result = await self.select(model)
            self.assertEqual((result["battery"], result["state"], result["fan"], result["water"]),
                             (battery, "charging", 102, 201))
            self.assertNotIn("progressPercent", result)
            self.assertIsNone(result["seconds"])
            hw = result["hardware"]
            self.assertEqual(hw["protocol"], family)
            self.assertTrue(hw["knownModel"])
            self.assertEqual(hw["maintenance"], family == "q7")
            self.assertEqual(hw["history"], family == "q10")
            self.assertFalse(any(hw[k] for k in ("map", "roomCleaning", "settings", "presets")))
            self.assertEqual(set(hw["ops"]), {"start", "pause", "dock", "stop", "setFan", "setWater",
                                              "locate" if family == "q7" else "resume"})

    async def test_q7_packets_and_parts(self):
        await self.select(SC)
        parts = await self.send("maintenance", cloud=False)
        self.assertEqual(parts, dict(brush=299, side=199.5, filter=0, sensor=None, resettable=[],
                                     area=45.89, count=21, seconds=789))
        self.broker.summary = {}
        self.assertIsNone((await self.send("maintenance", cloud=False))["area"])
        for op, args in (("start", ALL), ("pause", {}), ("stop", {}), ("dock", {}), ("locate", {}),
                         ("setFan", {"value": 108}), ("setWater", {"value": 203})):
            await self.send(op, args)
        self.assertEqual(self.broker.writes(), [
            *(("service.set_room_clean", {"clean_type": 0, "ctrl_value": action, "room_ids": []})
              for action in (1, 2, 0)),
            ("service.start_recharge", {}), ("service.find_device", {}),
            ("prop.set", {"wind": 5}), ("prop.set", {"water": 3})])
        self.assertEqual(self.driver.control_check.await_count, 7)
        self.assertEqual(self.broker.listeners, [])

    async def test_q10_packets_and_cleaning_progress(self):
        await self.select(SS)
        await self.send("start", ALL)
        self.assertEqual((await self.send("status"))["progressPercent"], 37)
        for op in ("pause", "resume", "stop", "dock"):
            await self.send(op)
        await self.send("setFan", {"value": 108})
        await self.send("setWater", {"value": 203})
        self.assertEqual(self.broker.writes(), [(201, 1), (204, 0), (205, 0), (206, 0),
                                                (202, 5), (123, 8), (124, 3)])
        self.assertEqual(self.driver.control_check.await_count, 7)
        self.assertEqual(self.broker.listeners, [])

    async def test_q10_history_filters_unknown_results_and_drops_private_fields(self):
        await self.select(SS)
        history = await self.send("history", cloud=False)
        self.assertEqual(history, {"runs": [
            dict(start=1770000500, seconds=1200, area=15, complete=False),
            dict(start=1770000000, seconds=840, area=8, complete=True)]})
        self.broker.records = []
        self.assertEqual(await self.send("history", cloud=False), {"runs": []})
        self.broker.records = ["private-id_1770000000_14_8_0_0_0_1_2_77_1_0"]
        with self.assertRaisesRegex(q.PublicError, "историю"):
            await self.send("history", cloud=False)
        self.driver.control_check.assert_not_awaited()
        self.assertEqual(self.broker.writes(), [])
        self.assertEqual(self.broker.listeners, [])

    async def test_no_v1_fallback_or_bad_values(self):
        for model in (SC, SS):
            await self.select(model)
            for op, args in (("start", dict(ALL, scope="zone")), ("start", dict(ALL, rooms=[1])),
                             ("start", dict(ALL, passes=True)), ("start", dict(ALL, floor=0)),
                             ("setFan", {"value": True}), ("setFan", {"value": 108.0}),
                             ("setWater", {"value": 200}), ("setWater", {"value": 202, "extra": 1}),
                             ("resetPart", {"part": "brush"}), ("goTo", {}), ("map", {}),
                             ("writeCommand", {"name": "APP_START", "args": {}}),
                             ("resume" if model == SC else "locate", {})):
                with self.subTest(op=op, args=args), self.assertRaises(q.PublicError):
                    await self.send(op, args)
        self.driver.control_check.assert_not_awaited()
        self.assertEqual(self.broker.writes(), [])

    async def test_urgent_stop_and_pause_do_not_wait_for_status(self):
        for model in (SC, SS):
            await self.select(model)
            for operation, sc_code, ss_code in (("pause", 2, 204), ("stop", 0, 206)):
                for stale in (False, True):
                    with self.subTest(model=model, operation=operation, stale=stale):
                        self.driver.status_stale = stale
                        self.broker.sc["status"] = self.broker.ss[121] = 5
                        self.broker.calls.clear()
                        self.driver.control_check.reset_mock()
                        await self.send(operation)
                        self.driver.control_check.assert_awaited_once()
                        expected = (("service.set_room_clean", {"clean_type": 0, "ctrl_value": sc_code,
                                                               "room_ids": []}) if model == SC else (ss_code, 0))
                        self.assertEqual(self.broker.calls[0], expected)
                        self.assertEqual(self.broker.writes(), [expected])
                        self.assertEqual(self.broker.calls[1][0], "prop.get" if model == SC else 102)
                        self.assertFalse(self.driver.status_stale)

    async def test_urgent_actions_still_require_model_cloud_and_swift(self):
        for model in (SC, SS, "roborock.vacuum.ss99", "roborock.vacuum.sc99"):
            await self.select(model)
            self.broker.calls.clear()
            self.driver.status_stale = True
            for op in ("pause", "stop"):
                with self.assertRaises(q.PublicError):
                    await self.send(op, cloud=False)
                self.driver.control_check = None
                with self.assertRaises(q.PublicError):
                    await self.send(op)
                self.driver.control_check = AsyncMock(side_effect=q.PublicError("Запрещено"))
                with self.assertRaises(q.PublicError):
                    await self.send(op)
                self.assertEqual(self.driver.control_check.await_count, int(model in (SC, SS)))
                self.driver.control_check = AsyncMock()
                if model not in (SC, SS):
                    with self.assertRaises(q.PublicError):
                        await self.send(op)
            self.assertEqual(self.broker.calls, [])

    async def test_permission_and_freshness_for_start(self):
        await self.select(SS)
        for flag in (1, False, None):
            with self.assertRaises(q.PublicError):
                await self.send("start", ALL, cloud=flag)
        self.driver.status_stale = True
        with self.assertRaises(q.PublicError):
            await self.send("start", ALL)
        await self.send("status")
        self.driver.control_check.assert_not_awaited()
        self.driver.control_check = None
        with self.assertRaises(q.PublicError):
            await self.send("start", ALL)
        self.driver.control_check = AsyncMock(side_effect=q.PublicError("Запрещено"))
        with self.assertRaisesRegex(q.PublicError, "Запрещено"):
            await self.send("start", ALL)
        self.driver.control_check = AsyncMock(return_value=False)
        with self.assertRaisesRegex(q.PublicError, "заблокировано"):
            await self.send("start", ALL)
        self.assertEqual(self.broker.writes(), [])

    async def test_no_retries_after_unconfirmed_write(self):
        self.broker.ignore = True
        for model in (SC, SS):
            await self.select(model)
            with self.assertRaisesRegex(q.PublicError, "не подтвердил"):
                await self.send("start", ALL)
            self.assertTrue(self.driver.status_stale)
            with self.assertRaisesRegex(q.PublicError, "Обновите"):
                await self.send("start", ALL)
        self.assertEqual(len(self.broker.writes()), 2)

    async def test_q10_partial_pushes_and_cancellation_never_confirm(self):
        await self.select(SS)
        self.driver.control_check = AsyncMock(side_effect=lambda: setattr(self.broker, "drop", True))
        pending = asyncio.create_task(self.send("start", ALL))
        await asyncio.wait_for(self.broker.notify.wait(), 2)
        self.assertFalse(pending.done())
        pending.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await pending
        self.assertEqual(self.broker.writes(), [(201, 1)])
        self.assertTrue(self.driver.status_stale)
        self.assertEqual(self.broker.listeners, [])

    async def test_timeout_after_a_write_masks_details_and_never_resends(self):
        for model in (SC, SS):
            await self.select(model)
            channel = self.driver.device.channel
            send = channel.send_command

            async def fail_after_publish(method, params):
                reply = await send(method, params)
                if method in (q.DP.FAN_LEVEL, q.Q7.SET_PROP):
                    raise TimeoutError("private-data")
                return reply

            with patch.object(channel, "send_command", side_effect=fail_after_publish):
                with self.assertRaises(q.PublicError) as error:
                    await self.send("setFan", {"value": 108})
                self.assertEqual(str(error.exception), q.UNKNOWN)
                self.assertTrue(self.driver.status_stale)
                self.assertEqual(self.broker.listeners, [])
        self.assertEqual(self.broker.writes(), [("prop.set", {"wind": 5}), (123, 8)])

    async def test_read_only_unlisted_model(self):
        result = await self.select("roborock.vacuum.ss99")
        self.assertFalse(result["hardware"]["knownModel"])
        self.assertEqual(result["hardware"]["ops"], [])
        with self.assertRaises(q.PublicError):
            await self.send("start", ALL)
        self.assertEqual(self.broker.writes(), [])

    async def test_unknown_values_and_errors(self):
        self.broker.sc.update(wind=True, water=8, fault=501)
        result = await self.select(SC)
        self.assertEqual(result["state"], "error")
        self.assertEqual(result["hardware"]["fans"], [])
        self.assertEqual(result["hardware"]["waters"], [])
        with self.assertRaises(q.PublicError):
            await self.send("setWater", {"value": 202})
        for code, fault, state in ((12, 0, "error"), (6, 501, "returning"), (101, 0, "other"),
                                   (3, 503, "error"), (999, 0, "other")):
            self.broker.ss[121], self.broker.ss[101][90] = code, fault
            self.assertEqual((await self.select(SS))["state"], state)
        for bad in (None, 101, -1, "76", False):
            self.broker.ss[122] = bad
            with self.assertRaises(q.PublicError):
                await self.send("status")
            self.assertTrue(self.driver.status_stale)
        self.assertEqual(self.broker.listeners, [])
