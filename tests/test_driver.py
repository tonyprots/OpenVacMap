"""Test the protocol and protection against unintended commands offline."""

import asyncio
import base64
import hashlib
import io
import json
import struct
import unittest
from dataclasses import fields
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from roborock.data.containers import HomeData, HomeDataDevice, HomeDataProduct, NamedRoomMapping
from roborock.devices.traits.v1.clean_summary import CleanSummaryTrait
from roborock.devices.traits.v1.map_content import MapContentTrait
from roborock.devices.traits.v1.rooms import RoomsTrait
from roborock.exceptions import RoborockException

from driver import driver as module
from driver.driver import Command, Driver, S7, S8, PublicError, RoborockCategory, RpcChannel


class DriverTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.info = HomeDataDevice("d", "S7", "k", "p", pv="1.0", fv="4.3")
        self.product = HomeDataProduct("p", "S7", S7, RoborockCategory.VACUUM)
        self.data = {"state": 8, "map_status": 3, "error_code": 0, "battery": 62,
                     "in_cleaning": 0, "fan_power": 104, "water_box_mode": 203,
                     "clean_area": 12_500_000, "clean_time": 120}
        self.room = NamedRoomMapping(16, "r", "Кухня")
        self.v1 = NS(
            status=NS(rpc_channel=RpcChannel(lambda: [NS(name="local"), NS(name="mqtt")], None)),
            command=NS(send=AsyncMock(return_value=[self.data])),
            rooms=NS(rooms=[self.room], refresh=AsyncMock()),
        )
        self.driver = Driver()
        self.driver.device = NS(device_info=self.info, product=self.product, direct=False,
                                open=AsyncMock(), close=AsyncMock(), prepare_local=AsyncMock(),
                                is_local_connected=True, v1_properties=self.v1)
        self.driver.snapshot = (0, {16: ("r", "Кухня")})
        self.start = dict(scope="rooms", rooms=[16], floor=0, passes=2)
        self.send = self.enterContext(patch.object(RpcChannel, "_send_rpc", new=AsyncMock(return_value=["ok"])))

    async def request(self, op, **args):
        return await self.driver.process(json.dumps({"op": op, **args}).encode())

    async def test_v4_filter_and_selection(self):
        other = HomeDataDevice("e", "Другой", "k", "q", pv="1.0")
        q = HomeDataProduct("q", "MAX", "roborock.vacuum.a27", RoborockCategory.VACUUM)
        b01 = HomeDataDevice("f", "Другой протокол", "k", "p", pv="B01")
        home = HomeData(1, "Дом", [self.product, q], [other, b01], [self.info])
        endpoints = NS(a="https://api-eu.roborock.com", m="ssl://mqtt-eu.roborock.com:8883")
        data = NS(rriot=NS(r=endpoints))
        api = NS(request_code_v4=AsyncMock(), code_login_v4=AsyncMock(return_value=data),
                 base_url=AsyncMock(return_value="https://euiot.roborock.com")())
        web = NS(get_home_data=AsyncMock(return_value=home))
        device, self.driver.device = self.driver.device, None
        with patch.object(module, "LoginClient", return_value=api), \
                patch.object(module, "create_web_api_wrapper", return_value=web), \
                patch.object(module, "Connection", return_value=device) as create:
            self.assertTrue((await self.request("login", email="test@example.org"))["ok"])
            api.request_code_v4.assert_awaited_once()
            result = await self.request("verify", code="012345")
            api.code_login_v4.assert_awaited_once_with("012345")
            self.assertNotIn("session", result)
            self.assertEqual([x["supported"] for x in result["devices"]], [True,False,True])
            self.assertEqual(result["devices"][0]["title"], "Roborock S7 MaxV")
            self.assertEqual(result["devices"][2], dict(index=2,name="S7",model=S7,title="Roborock S7",
                                                        supported=True,reason="",protocol="v1",vacuum=True))
            create.assert_not_called()
            for bad in (False,-1,1):
                with self.assertRaises(PublicError):
                    await self.driver.select(bad)
            create.assert_not_called()
            opened = await self.request("select", index=2)
            self.assertTrue(opened["ok"])
            self.assertRegex(opened["presetScope"], r"^[0-9a-f]{32}$")
            self.assertRegex(opened["roomRefs"]["16"], r"^[0-9a-f]{32}$")
            selected = device.open.await_args.args[1]
            self.assertEqual([d.duid for d in selected.get_all_devices()], ["d"])
            self.assertEqual(selected.received_devices,[self.info])
            await self.driver.close()
            device.close.assert_awaited_once()
            self.assertIsNone(self.driver.user)
            self.assertIsNone(self.driver.home)

    async def test_select_checks_device_before_status(self):
        device, self.driver.device = self.driver.device, None
        device.device_info = NS(duid="other", pv="1.0")
        self.driver.home = HomeData(1, "Дом", [self.product], [self.info], [])
        self.driver.devices = [self.info]
        with patch.object(module, "Connection", return_value=device), patch.object(module, "create_web_api_wrapper"):
            with self.assertRaises(PublicError):
                await self.driver.select(0)
            self.assertIsNone(self.driver.device)
            self.v1.command.send.assert_not_awaited()
            device.close.assert_awaited_once()

    async def test_retry_selection_after_timeout_does_not_repeat_login(self):
        device, self.driver.device = self.driver.device, None
        self.driver.home = HomeData(1, "Дом", [self.product], [self.info], [])
        self.driver.devices = [self.info]
        self.driver.user = object()
        with patch.object(module, "Connection", return_value=device), patch.object(module, "create_web_api_wrapper"):
            self.v1.command.send.side_effect = [TimeoutError("fake-secret"), [self.data]]
            with self.assertRaisesRegex(PublicError, "RR-STATUS-WAIT"):
                await self.driver.select(0)
            device.close.assert_awaited_once()
            self.assertIsNone(self.driver.device)
            self.assertIsNotNone(self.driver.user)
            self.assertEqual((await self.driver.select(0))["battery"], 62)
            self.send.assert_not_awaited()
            await self.driver.close()

    async def test_http_checks_before_network_and_no_redirects(self):
        async with module.cloud_session() as session:
            for url in ("http://euiot.roborock.com", "https://example.org", "https://euiot.roborock.com:4433"):
                with self.assertRaises(PublicError):
                    await session.get(url)
            with self.assertRaises(PublicError):
                await session.trace_configs[0].on_request_redirect.send(session, None, None)

    async def test_login_rejects_plaintext_before_sending(self):
        for endpoint in ("https://roborock.com.example.org", "https://api.roborock.com@invalid.example",
                         "https://localhost", "https://euiot.roborock.com:8080"):
            with self.assertRaises(PublicError):
                module.checked_endpoint(endpoint, "AUTH")
        client = module.LoginClient(username="test@example.org", base_url="http://example.org")
        with self.assertRaises(PublicError):
            await client.base_url

    async def test_whole_floor_and_settings(self):
        for op, args, expected, params in [
            ("start", dict(scope="all", rooms=[], passes=1, floor=0), Command.APP_START, None),
            ("setFan", {"value": 103}, Command.SET_CUSTOM_MODE, [103]),
            ("setWater", {"value": 201}, Command.SET_WATER_BOX_CUSTOM_MODE, [201]),
            ("pause", {}, Command.APP_PAUSE, None),
            ("stop", {}, Command.APP_STOP, None),
            ("locate", {}, Command.FIND_ME, None),
            ("dock", {}, Command.APP_CHARGE, None),
        ]:
            with self.subTest(op=op):
                self.assertEqual(await self.request(op, **args), {"ok": True})
                msg = self.send.await_args.args[1]
                self.assertEqual((msg.method, msg.params), (expected, params))

    async def test_water_off_requires_fresh_active_fan_and_known_mop_setting(self):
        for model, fan, water in ((S7, 101, 201), (S8, 108, 203), (S8, 104, 202)):
            self.product.model = model
            self.v1.command.send.return_value = [self.data | {"fan_power": fan, "water_box_mode": water}]
            self.v1.command.send.reset_mock()
            self.send.reset_mock()
            await self.driver.dispatch("setWater", {"value": 200})
            self.v1.command.send.assert_awaited_once_with(Command.GET_STATUS)
            self.send.assert_awaited_once()
            msg = self.send.await_args.args[1]
            self.assertEqual((msg.method, msg.params), (Command.SET_WATER_BOX_CUSTOM_MODE, [200]))
        self.send.reset_mock()
        self.product.model = S7
        for change in ([{"fan_power": f} for f in (None, 105, 106, 108, 104.0, False)] +
                       [{"water_box_mode": w} for w in (None, 200, 204, 201.0)] +
                       [{"error_code": 5}, {"state": 9}, {"state": 101}]):
            self.v1.command.send.return_value = [self.data | change]
            with self.subTest(change=change), self.assertRaises(PublicError):
                await self.driver.dispatch("setWater", {"value": 200})
        self.v1.command.send.side_effect = TimeoutError("private-data")
        result = await self.request("setWater", value=200)
        self.assertFalse(result["ok"])
        self.assertNotIn("private-data", result["error"])
        self.send.assert_not_awaited()

    async def test_profile_only_writes_changes_and_confirms_each_before_next(self):
        events = []
        current = self.data.copy()

        async def read(command):
            events.append(command)
            return [current.copy()]

        async def write(route, request, _logger):
            events.append((route.name, request.method, request.params))
            key = {Command.SET_CUSTOM_MODE: "fan_power",
                   Command.SET_WATER_BOX_CUSTOM_MODE: "water_box_mode"}[request.method]
            current[key], = request.params
            return ["ok"]

        self.v1.command.send.side_effect = read
        self.send.side_effect = write
        self.driver.control_check = AsyncMock(side_effect=lambda: events.append("check"))
        with patch.object(module, "PROFILE_SETTLE", 0):
            for model in (S7, S8):
                self.product.model = model
                for fan in ((101, 102, 103, 104, 108) if model == S8 else (101, 102, 103, 104)):
                    for water in range(200, 204):
                        with self.subTest(model=model, fan=fan, water=water):
                            self.driver.last.clear()
                            current.update(fan_power=104, water_box_mode=203)
                            events.clear()
                            result = await self.request("setProfile", fan=fan, water=water)
                            expected = [Command.GET_STATUS]
                            if fan != 104:
                                expected.extend(["check", ("local", Command.SET_CUSTOM_MODE, [fan]), Command.GET_STATUS])
                            if water != 203:
                                expected.extend(["check", ("local", Command.SET_WATER_BOX_CUSTOM_MODE, [water]),
                                                 Command.GET_STATUS])
                            self.assertEqual(events, expected)
                            self.assertEqual(result, {"ok": True, "unchanged": True} if len(expected) == 1 else {"ok": True})
                            self.assertFalse(self.driver.status_stale)

    async def test_profile_rejects_bad_requests_and_unsafe_states(self):
        request = {"fan": 102, "water": 200}
        self.assertFalse((await self.request("setProfile", fan=108, water=200))["ok"])
        self.product.model = S8
        for invalid in ({"fan": 100}, {"fan": 105}, {"fan": 106}, {"fan": 107}, {"fan": 108.0},
                        {"fan": 109}, {"fan": 110}, {"fan": 102.0}, {"fan": True},
                        {"water": 199}, {"water": 204}, {"water": 200.0}, {"water": False},
                        {"passes": 2}, {"scope": "all"}, {"cloud": 1}):
            with self.subTest(invalid=invalid):
                self.driver.last.clear()
                self.assertFalse((await self.request("setProfile", **(request | invalid)))["ok"])
        self.v1.command.send.assert_not_awaited()
        for change in ({"state": 5}, {"state": 10}, {"state": 101}, {"error_code": 6},
                       {"in_cleaning": 1}, {"in_cleaning": None}, {"in_cleaning": False},
                       {"fan_power": 105}, {"fan_power": 106}, {"fan_power": 102.0}, {"fan_power": None},
                       {"water_box_mode": 204}, {"water_box_mode": 202.0}, {"water_box_mode": None},
                       {"mop_mode": 302}, {"mop_mode": 306}):
            with self.subTest(change=change):
                self.driver.last.clear()
                self.v1.command.send.return_value = [self.data | change]
                self.assertFalse((await self.request("setProfile", **request))["ok"])
        self.send.assert_not_awaited()

    async def test_profile_ignores_noop_and_needs_new_permission_for_each_write(self):
        applied = self.data | {"fan_power": 102}
        self.v1.command.send.side_effect = [self.data, applied]
        command = b'{"op":"setProfile","fan":102,"water":200}\n'
        sink = io.BytesIO()
        with patch.object(module, "Driver", return_value=self.driver), patch.object(module, "PROFILE_SETTLE", 0):
            await module.serve(io.BytesIO(command + b"ALLOW\nDENY\n"), sink)
        first, second, result = map(json.loads, sink.getvalue().splitlines())
        self.assertEqual([first, second], [{"ok": True, "controlReady": True}] * 2)
        self.assertFalse(result["ok"])
        self.assertNotIn("disconnected", result)
        self.send.assert_awaited_once()
        self.assertEqual(self.send.await_args.args[1].method, Command.SET_CUSTOM_MODE)

    async def test_profile_no_water_off_after_unconfirmed_fan_or_new_task(self):
        with patch.object(module, "PROFILE_SETTLE", 0):
            for change in ({"fan_power": 105}, {"fan_power": 104}, {"water_box_mode": 204},
                           {"in_cleaning": 2}, {"state": 5}, {"error_code": 6}):
                with self.subTest(change=change):
                    self.driver.last.clear()
                    self.send.reset_mock()
                    self.v1.command.send.side_effect = [self.data, self.data | {"fan_power": 102} | change]
                    result = await self.request("setProfile", fan=102, water=200, cloud=True)
                    self.assertFalse(result["ok"])
                    self.send.assert_awaited_once()
                    self.assertEqual(self.send.await_args.args[1].method, Command.SET_CUSTOM_MODE)
                    self.v1.command.send.side_effect = None
                    with self.assertRaises(PublicError):
                        await self.driver.start(self.v1, **self.start)
                    await self.driver.status(self.v1)

    async def test_profile_partial_and_unknown_result_never_retry_or_start(self):
        applied = self.data | {"fan_power": 102}
        with patch.object(module, "PROFILE_SETTLE", 0):
            for reads, writes, count in (
                ([self.data], [RoborockException("private")], 1),
                ([self.data, TimeoutError("private")], [["ok"]], 1),
                ([self.data, applied], [["ok"], RoborockException("private")], 2),
                ([self.data, applied, applied], [["ok"], ["ok"]], 2),
                ([self.data, applied, self.data | {"water_box_mode": 200}], [["ok"], ["ok"]], 2),
            ):
                with self.subTest(count=count):
                    self.driver.last.clear()
                    self.send.reset_mock()
                    self.send.side_effect = writes
                    self.v1.command.send.side_effect = reads
                    result = await self.request("setProfile", fan=102, water=200, cloud=True)
                    self.assertFalse(result["ok"])
                    self.assertNotIn("private", result["error"])
                    self.v1.command.send.side_effect = None
                    with self.assertRaises(PublicError):
                        await self.driver.start(self.v1, **self.start)
                    self.assertEqual(self.send.await_count, count)
                    self.assertTrue(all(c.args[0].name == "local" for c in self.send.await_args_list))
                    await self.driver.status(self.v1)

    async def test_profile_cloud_is_opt_in(self):
        self.v1.status.rpc_channel = RpcChannel(lambda: [NS(name="mqtt")], None)
        self.assertFalse((await self.request("setProfile", fan=102, water=203))["ok"])
        self.send.assert_not_awaited()
        await self.driver.status(self.v1)
        self.driver.last.clear()
        self.v1.command.send.side_effect = [self.data, self.data | {"fan_power": 102}]
        with patch.object(module, "PROFILE_SETTLE", 0):
            self.assertEqual(await self.request("setProfile", fan=102, water=203, cloud=True), {"ok": True})
        self.send.assert_awaited_once()
        self.assertEqual(self.send.await_args.args[0].name, "mqtt")

    async def test_optional_progress_and_water_flags_are_strict_and_do_not_trigger_requests(self):
        for state, error, percent, shortage, progress, low in (
            (5, 0, 0, 0, 0, False), (17, 0, 37, 1, 37, True), (18, 0, 100, None, 100, None),
            (8, 0, 71, 0, None, False), (5, 2, 80, 1, None, True), (101, 0, 30, 0, None, None),
            (5, 0, 101, 2, None, None), (5, 0, -1, -1, None, None), (5, 0, True, False, None, None),
            (5, 0, 50.0, 1.0, None, None), (5, 0, "35", "1", None, None),
        ):
            with self.subTest(state=state, percent=percent, shortage=shortage):
                self.data.update(state=state, error_code=error, clean_percent=percent, water_shortage_status=shortage)
                self.v1.command.send.reset_mock()
                result = await self.driver.status(self.v1)
                self.v1.command.send.assert_awaited_once_with(Command.GET_STATUS)
                for key, value in (("progressPercent", progress), ("waterShortage", low)):
                    if value is None:
                        self.assertNotIn(key, result)
                    else:
                        self.assertIs(type(result[key]), type(value))
                        self.assertEqual(result[key], value)

    async def test_status_uses_current_map_and_real_room_converter(self):
        rooms = RoomsTrait(HomeData(1, "Дом"), "d", NS(get_rooms=AsyncMock(return_value=[])))
        rooms._rpc_channel = NS(send_command=AsyncMock(return_value=[[16, "r"]]))
        self.v1.rooms = rooms
        self.driver.snapshot = None
        result = await self.request("status")
        scope = hashlib.blake2s(b'["openvacmap:presets:v1","d"]', digest_size=16).hexdigest()
        room = hashlib.blake2s('["openvacmap:presets:room:v1","d",0,16,["r","Комната 16"]]'.encode(),
                               digest_size=16).hexdigest()
        self.assertEqual(result, dict(ok=True, model=S7, title="Roborock S7", state="charging", battery=62, area=12.5, seconds=120,
                                      local=True, direct=False, floor=0, rooms=[{"id": 16, "name": "Комната 16"}],
                                      presetScope=scope, roomRefs={"16": room},
                                      hardware=dict(collect=False, wash=False, dry=False, docked=False, collecting=False,
                                                    washing=False, drying=False, roomNames=False, mopRoute=None,
                                                    protocol="v1", knownModel=True, fans=[101, 102, 103, 104], generatedRooms=[16],
                                                    waters=[200, 201, 202, 203], carpetLift=1, map=True,
                                                    roomCleaning=True, presets=True, settings=True,
                                                    history=True, maintenance=True),
                                      fan=104, water=203, errorCode=0, firmware="4.3", profileAllowed=True, customRoute=False))
        self.data["map_status"] = 255
        result = await self.driver.status(self.v1)
        self.assertIsNone(result["floor"])
        self.assertEqual(result["rooms"], [])
        self.assertEqual(result["roomRefs"], {})
        self.assertEqual(result["presetScope"], scope)

    async def test_preset_references_bind_room_to_robot_floor_number_id_and_name_only(self):
        self.v1.rooms.rooms = [NamedRoomMapping(16, "r", "Комната 16"), NamedRoomMapping(17, "s", None)]
        self.driver.snapshot = None
        names = await self.driver.status(self.v1)
        self.assertEqual(names["hardware"]["generatedRooms"], [17])
        self.assertEqual(names["rooms"], [{"id": 16, "name": "Комната 16"}, {"id": 17, "name": "Комната 17"}])
        self.v1.rooms.rooms = [self.room]
        self.driver.snapshot = None
        baseline = await self.driver.status(self.v1)
        scope = baseline["presetScope"]
        original = baseline["roomRefs"]["16"]
        self.info.local_key = "new-local-key"
        self.driver.user = NS(token="new-token")
        self.driver.layout_salt = b"another salt"
        again = await self.driver.status(self.v1)
        self.assertEqual(again["presetScope"], scope)
        self.assertEqual(again["roomRefs"], {"16": original})
        for duid, floor, number, iot, name in (("x", 0, 16, "r", "Кухня"), ("d", 1, 16, "r", "Кухня"),
                                               ("d", 0, 17, "r", "Кухня"), ("d", 0, 16, "s", "Кухня"),
                                               ("d", 0, 16, "r", "Кухня 2")):
            with self.subTest(duid=duid, floor=floor, number=number, iot=iot, name=name):
                self.info.duid = duid
                self.data["map_status"] = (floor << 2) | 3
                self.v1.rooms.rooms = [NamedRoomMapping(number, iot, name)]
                self.driver.room_time = -100
                status = await self.driver.status(self.v1)
                self.assertEqual(status["presetScope"] == scope, duid == "d")
                self.assertNotEqual(status["roomRefs"][str(number)], original)
        self.data["state"] = 101
        offline = await self.driver.status(self.v1)
        self.assertTrue(offline["rooms"])
        self.assertEqual(offline["roomRefs"], {})

    async def test_capabilities_are_explicit_single_read_without_control_or_private_fields(self):
        self.driver.control_check = AsyncMock()
        await self.driver.status(self.v1)
        self.send.assert_not_awaited()
        self.v1.command.send.reset_mock()
        self.driver.status_stale = self.driver.rooms_stale = True
        snapshot = self.driver.snapshot
        self.send.return_value = [{
            "new_feature_info": (1 << 36) | (1 << 44) | 512 | 16384,
            "new_feature_info_str": "0000000000400004",
            "feature_info": [112, 114, 116, 120, 60000],
            "local_info": {"location": "private", "name": "private"},
            "is_video_monitor_supported": True, "status_info": {"state": 9},
        }]
        expected = ["is_support_furniture", "is_support_incremental_map", "is_multi_floor_supported",
                    "is_auto_split_segments_supported", "is_room_name_supported", "is_order_segment_clean_supported",
                    "is_carpet_supported", "is_carpet_show_on_map", "is_support_custom_dnd"]
        for model in (S7, S8):
            with self.subTest(model=model):
                self.product.model = model
                self.driver.last.clear()
                self.send.reset_mock()
                with patch.object(module.asyncio, "timeout", wraps=asyncio.timeout) as deadline:
                    result = await self.request("capabilities")
                deadline.assert_called_once_with(12)
                self.assertEqual(result, {"ok": True, "features": expected,
                                          "classicModes": True, "mopRoutes": [300, 301], "modes": [1, 2, 3, 4]})
                self.assertFalse((await self.request("capabilities"))["ok"])
                self.send.assert_awaited_once()
                route, message, _ = self.send.await_args.args
                self.assertEqual((route.name, message.method, message.params), ("local", Command.APP_GET_INIT_STATUS, None))
        self.assertIs(self.driver.snapshot, snapshot)
        self.assertTrue(self.driver.status_stale and self.driver.rooms_stale)
        self.driver.control_check.assert_not_awaited()
        self.v1.command.send.assert_not_awaited()

    async def test_capabilities_classic_modes_and_routes_follow_reported_bits(self):
        self.product.model = S8
        extra = (1 << 118) | (1 << 53) | (1 << 34) | 0x4000c100
        self.send.return_value = [{"new_feature_info": (1 << 41) | (1 << 27) | (1 << 24),
                                   "new_feature_info_str": f"{extra:x}", "feature_info": [119]}]
        self.assertEqual(await self.request("capabilities"), {
            "ok": True, "classicModes": True, "mopRoutes": [300, 301, 303, 304], "modes": [1, 2, 3, 4],
            "features": ["is_clean_route_fast_mode_supported", "is_careful_slow_mop_supported",
                         "is_clean_count_setting_supported", "is_led_status_switch_supported",
                         "is_flow_led_setting_supported", "is_avoid_collision_supported",
                         "is_two_gears_no_collision_supported", "is_offline_map_supported",
                         "is_auto_collection_2_supported", "is_super_deep_wash_supported",
                         "is_dirty_replenish_clean_supported"],
        })
        for bit, flag, routes in ((108, "is_clean_efficiency_supported", [300]),
                                  (106, "is_water_slide_mode_supported", [])):
            with self.subTest(flag=flag):
                self.driver.last.clear()
                self.send.return_value = [{"newFeatureInfo": 1, "newFeatureInfoStr": f"{1 << bit:x}"}]
                result = await self.request("capabilities")
                self.assertIn(flag, result["features"])
                self.assertIs(result["classicModes"], bool(routes))
                self.assertEqual(result["mopRoutes"], routes)

    def test_capability_names_come_only_from_firmware_flags(self):
        metadata = {field.name: field.metadata for field in fields(module.DeviceFeatures)}
        self.assertEqual(len(set(module.CAPABILITIES)), len(module.CAPABILITIES))
        for name in module.CAPABILITIES:
            with self.subTest(name=name):
                self.assertTrue(set(metadata[name]) & {"robot_new_features", "upper_32_bits",
                                                       "new_feature_str_mask", "new_feature_str_bit", "robot_features"})
        # The SDK infers segment support from the model even without flag 116.
        self.assertEqual(module.firmware_features([{"feature_info": [111]}]), [])
        self.assertEqual(module.firmware_features([{"newFeatureInfo": 8, "featureInfo": [125],
                                                   "newFeatureInfoStr": "00001000"}]),
                         ["is_remote_supported", "is_video_monitor_supported", "is_back_charge_auto_wash_supported"])

    async def test_capabilities_reject_arguments_empty_or_malformed_flags_without_changing_session(self):
        for args in ({"cloud": False}, {"value": 1}, {"command": "private"}):
            self.assertFalse((await self.request("capabilities", **args))["ok"])
        self.send.assert_not_awaited()
        self.driver.user = object()
        user, device = self.driver.user, self.driver.device
        for response in (None, {}, [], [None], [{}], [{"local_info": {"location": "private"}}],
                         [{"feature_info": [112]}] * 2, [{"feature_info": [], "new_feature_info_str": "00000000"}],
                         [{"feature_info": [125, True]}], [{"feature_info": ["114"]}], [{"feature_info": [0]}],
                         [{"new_feature_info": 8, "newFeatureInfo": 8}], [{"new_feature_info_str": "zzzz0008"}],
                         *([{"new_feature_info": value}] for value in (True, -1, 2**64, "512", 512.0)),
                         TimeoutError("private")):
            with self.subTest(response=response):
                self.driver.last.clear()
                self.send.reset_mock()
                self.send.side_effect = [response]
                result = await self.request("capabilities")
                self.assertEqual(result, {"ok": False, "error": module.FEATURES_UNKNOWN})
                self.send.assert_awaited_once()
                self.assertIs(self.driver.user, user)
                self.assertIs(self.driver.device, device)
                self.assertFalse(self.driver.status_stale or self.driver.rooms_stale)
        self.assertTrue((await self.request("status"))["ok"])

    async def test_capabilities_never_use_cloud_in_direct_mode(self):
        self.v1.status.rpc_channel = RpcChannel(lambda: [NS(name="mqtt")], None)
        self.driver.device.direct = True
        self.assertFalse((await self.request("capabilities"))["ok"])
        self.send.assert_not_awaited()
        self.driver.device.direct = False
        self.driver.last.clear()
        self.send.return_value = [{"feature_info": [120]}]
        self.assertEqual(await self.request("capabilities"), {"ok": True, "features": ["is_multi_floor_supported"],
                                                              "classicModes": False, "mopRoutes": [], "modes": []})
        self.send.assert_awaited_once()
        self.assertEqual(self.send.await_args.args[0].name, "mqtt")

    async def test_profile_block_matches_write_guard_and_is_omitted_when_ready(self):
        for reason, changes in (
            ("error", ({"error_code": 6}, {"state": 9}, {"state": 12}, {"state": 101})),
            ("busy", ({"state": 5}, {"state": 6}, {"state": 10}, {"in_cleaning": 1}, {"in_cleaning": 11})),
            ("unconfirmed", ({"in_cleaning": None}, {"in_cleaning": False}, {"in_cleaning": -1},
                             {"in_cleaning": 9}, {"in_cleaning": 0.0})),
            ("rooms", ({"mop_mode": 302}, {"fan_power": 106}, {"water_box_mode": 204})),
            ("auto", ({"mop_mode": 306}, {"fan_power": 110}, {"water_box_mode": 209})),
            ("settings", ({"fan_power": 108}, {"fan_power": 105}, {"fan_power": 106.0},
                          {"water_box_mode": None}, {"mop_mode": 300.0}, {"mop_mode": 307})),
        ):
            for change in changes:
                with self.subTest(reason=reason, change=change):
                    self.v1.command.send.return_value = [self.data | change]
                    status = await self.driver.status(self.v1)
                    self.assertFalse(status["profileAllowed"])
                    self.assertEqual(status["profileBlock"], reason)
                    with self.assertRaises(PublicError):
                        await self.driver.dispatch("setProfile", {"fan": 103, "water": 201})
        self.send.assert_not_awaited()
        self.product.model = S8
        self.v1.command.send.return_value = [self.data | {"fan_power": 108}]
        status = await self.driver.status(self.v1)
        self.assertTrue(status["profileAllowed"])
        self.assertNotIn("profileBlock", status)
        self.assertEqual(await self.request("setProfile", fan=108, water=203), {"ok": True, "unchanged": True})
        self.send.assert_not_awaited()

    async def test_s8_capabilities_and_read_only_codes(self):
        with self.assertRaises(PublicError):
            await self.driver.dispatch("setFan", {"value":108})
        self.product.model = S8
        for fan in (105,106,108):
            self.data.update(fan_power=fan,water_box_mode=204)
            status = await self.driver.status(self.v1)
            self.assertEqual((status["model"],status["title"],status["fan"],status["water"]),
                             (S8, "Roborock S8", fan, 204))
        for op, value in [("setFan",105),("setFan",106),("setFan",108.0),("setWater",204)]:
            with self.assertRaises(PublicError):
                await self.driver.dispatch(op, {"value":value})
        self.send.assert_not_awaited()
        self.assertTrue((await self.request("setFan", value=108))["ok"])
        self.assertEqual(self.send.await_args.args[1].params,[108])

    async def test_short_room_outage_keeps_visible_names_but_blocks_old_selection(self):
        self.driver.room_time = -100
        self.v1.rooms.refresh.side_effect = TimeoutError()
        self.driver.device.probe = asyncio.get_running_loop().create_future()
        status = await self.driver.status(self.v1)
        self.assertFalse(status.get("localPending"))
        self.assertEqual(status["rooms"], [{"id": 16, "name": "Кухня"}])
        self.assertTrue(status["roomsStale"])
        self.assertEqual(status["roomRefs"], {})
        self.v1.rooms.refresh.side_effect = None
        with self.assertRaises(PublicError):
            await self.driver.start(self.v1, **self.start)
        self.send.assert_not_awaited()
        self.driver.device.is_local_connected = False
        status = await self.driver.status(self.v1)
        self.assertTrue(status["localPending"])
        self.assertFalse(status.get("roomsStale"))
        self.assertIn("16", status["roomRefs"])
        self.driver.device.probe.set_result(None)
        self.driver.room_time = -100
        self.v1.rooms.refresh.side_effect = TimeoutError()
        self.data["map_status"] = 7
        status = await self.driver.status(self.v1)
        self.assertEqual(status["rooms"], [])
        self.assertFalse(status.get("localPending"))

    async def test_empty_room_reply_is_not_permission_to_use_missing_segment(self):
        self.driver.room_time = -100
        self.v1.rooms.rooms = []
        status = await self.driver.status(self.v1)
        self.assertTrue(status["roomsStale"])
        self.assertEqual([r["id"] for r in status["rooms"]], [16])
        self.v1.rooms.rooms = [NamedRoomMapping(20, "s", "Гостиная")]
        fresh = await self.driver.status(self.v1)
        self.assertFalse(fresh.get("roomsStale"))
        self.assertEqual([r["id"] for r in fresh["rooms"]], [20])
        with self.assertRaises(PublicError):
            await self.driver.start(self.v1, **self.start)
        self.send.assert_not_awaited()

    async def test_late_valid_status_takes_priority_over_optional_rooms(self):
        self.driver.room_time = -100
        with patch.object(module, "time") as clock:
            clock.monotonic.side_effect = [100, 119, 119, 119]
            status = await self.driver.status(self.v1)
        self.assertEqual(status["battery"], 62)
        self.assertTrue(status["roomsStale"])
        self.v1.rooms.refresh.assert_not_awaited()

    async def test_no_fake_status_during_outage(self):
        self.v1.command.send.side_effect = TimeoutError()
        failed = await self.request("status")
        self.assertFalse(failed["ok"])
        self.assertNotIn("battery", failed)
        self.v1.command.send.side_effect = None
        with self.assertRaises(PublicError):
            await self.driver.start(self.v1, **self.start)
        self.send.assert_not_awaited()
        await self.driver.status(self.v1)
        await self.driver.start(self.v1, **self.start)
        self.send.assert_awaited_once()

    async def test_zero_iot_id_is_not_a_segment_id(self):
        rooms = RoomsTrait(HomeData(1, "Дом"), "d", NS(get_rooms=AsyncMock(return_value=[])))
        rooms._rpc_channel = NS(send_command=AsyncMock(return_value=[[16, 0], [17, "0"]]))
        self.v1.rooms = rooms
        self.driver.snapshot = None
        status = await self.driver.status(self.v1)
        self.assertEqual(status["rooms"], [{"id": 16, "name": "Комната 16"}, {"id": 17, "name": "Комната 17"}])
        with self.assertRaises(PublicError):
            await self.driver.start(self.v1, **(self.start | {"rooms": [18]}))
        await self.driver.start(self.v1, **self.start)
        self.assertEqual(self.send.await_args.args[1].params, [{"segments": [16], "repeat": 2}])

    async def test_unknown_missing_duplicate_and_s8_variants(self):
        devices = [HomeDataDevice(str(i), "Имя", "k", str(i), pv="1.0") for i in range(6)]
        models = [S8, "roborock.vacuum.a70", "roborock.vacuum.a95", "roborock.vacuum.a97", "плохая\nстрока"]
        products = [HomeDataProduct(str(i),"Имя",m,RoborockCategory.VACUUM) for i,m in enumerate(models)]
        self.driver.home = HomeData(1,"Дом",products,devices)
        self.driver.devices = devices
        for i in range(4):
            self.assertTrue(self.driver.device_row(i)["supported"])
            self.assertEqual(self.driver.device_row(i)["model"], models[i])
        for i in range(4,6):
            row = self.driver.device_row(i)
            self.assertFalse(row["supported"])
            self.assertTrue(row["reason"])
            if i >= 4:
                self.assertEqual(row["model"],"")
        devices[1].duid = devices[0].duid
        self.assertFalse(self.driver.device_row(0)["supported"])

    async def test_rooms_cannot_expand_to_full_cleaning(self):
        for changes in ({"rooms": []}, {"rooms": [True]}, {"rooms": [16.0]}, {"rooms": [16, 16]},
                        {"rooms": [17]}, {"floor": None}, {"floor": False}, {"floor": 1},
                        {"passes": 0}, {"passes": 4}, {"passes": True}, {"scope": "all"},
                        {"scope": "all", "rooms": []}, {"scope": "zone"}):
            with self.subTest(changes=changes), self.assertRaises(PublicError):
                await self.driver.start(self.v1, **(self.start | changes))
        self.data["map_status"] = 7
        with self.assertRaises(PublicError):
            await self.driver.start(self.v1, **self.start)
        self.data["map_status"] = 3
        self.room.iot_id = "другая"
        with self.assertRaises(PublicError):
            await self.driver.start(self.v1, **self.start)
        self.send.assert_not_awaited()

    async def test_cloud_control_requires_explicit_permission(self):
        self.v1.status.rpc_channel = RpcChannel(lambda: [NS(name="mqtt")], None)
        for op, args in [("dock", {}), ("locate", {"cloud":1}), ("start", self.start),
                         ("setFan", {"value":103}), ("status", {"cloud":True})]:
            self.assertFalse((await self.request(op, **args))["ok"])
        self.send.assert_not_awaited()
        self.assertTrue((await self.request("stop", cloud=True))["ok"])
        self.send.assert_awaited_once()
        self.assertEqual(self.send.await_args.args[0].name, "mqtt")

    async def test_segment_payload_and_single_attempt_after_timeout(self):
        self.assertTrue((await self.request("start", **self.start))["ok"])
        channel, message, _ = self.send.await_args.args
        self.assertEqual(channel.name, "local")
        self.assertEqual(message.method, Command.APP_SEGMENT_CLEAN)
        self.assertEqual(message.params, [{"segments": [16], "repeat": 2}])
        self.send.reset_mock()
        self.send.side_effect = RoborockException("private-data")
        result = await self.request("dock", cloud=True)
        self.assertFalse(result["ok"])
        self.assertNotIn("private-data", str(result))
        self.send.assert_awaited_once()

    async def test_resume_is_specific_or_declined(self):
        self.data["state"] = 10
        for mode, command in [(1, Command.APP_START), (2, Command.RESUME_ZONED_CLEAN),
                              (3, Command.RESUME_SEGMENT_CLEAN)]:
            self.data["in_cleaning"] = mode
            await self.driver.resume(self.v1)
            self.assertEqual(self.send.await_args.args[1].method, command)
        self.send.reset_mock()
        for mode in (None, 0, 4, 11, True):
            self.data["in_cleaning"] = mode
            with self.assertRaises(PublicError):
                await self.driver.resume(self.v1)
        self.data.update(state=8, in_cleaning=1)
        with self.assertRaises(PublicError):
            await self.driver.start(self.v1, scope="all", rooms=[], passes=1, floor=0)
        self.send.assert_not_awaited()

    async def test_unknown_commands_ranges_model_and_duplicate_keys(self):
        for raw in (b'{"op":"dock","op":"stop"}', b'{"op":"pause","params":[]}',
                    b'{"op":"app_start"}', b'{"op":"setFan","value":104.0}',
                    b'{"op":"setWater","value":199}', b'{"op":[]}', b'{}', b'null', b"!" * 5000):
            self.assertFalse((await self.driver.process(raw))["ok"])
        self.product.model = "roborock.vacuum.a9999"
        self.assertFalse((await self.request("stop"))["ok"])
        self.send.assert_not_awaited()

    async def test_recovered_status_does_not_repeat_read_or_keep_old_floor(self):
        self.driver.device.recover_local = AsyncMock(return_value=self.data | {"map_status": 7, "mop_mode": 302})
        self.driver.map_selection = ("token", 0, None)
        result = await self.driver.status(self.v1)
        self.v1.command.send.assert_not_awaited()
        self.assertIsNone(self.driver.map_selection)
        self.assertEqual(result["floor"], 1)
        self.assertFalse(result["profileAllowed"])
        self.assertTrue(result["customRoute"])
        self.send.assert_not_awaited()

    async def test_map_rejects_floor_change(self):
        image = b"\x89PNG\r\n\x1a\n"
        self.v1.map_content = NS(refresh=AsyncMock(), image_content=image, map_data=None)
        result = await self.request("map")
        self.assertEqual(base64.b64decode(result["png"]), image)
        self.assertEqual(result["floor"], 0)
        self.assertIsNone(result["scene"])
        self.assertIsNone(self.v1.map_content.image_content)
        self.v1.map_content.image_content = image
        self.v1.command.send.side_effect = [self.data, self.data | {"map_status": 7}]
        with self.assertRaises(PublicError):
            await self.driver.read_map(self.v1)

    def install_map(self, *, index=3, sequence=0, left=150, bottom=110, cell=135, removed=False, wall=False):
        # The only floor cell lies in the top half of the image.
        cells = bytearray([1] * (30 * 20))
        cells[30 * 12 + 4] = cell
        blocks = struct.pack("<HHIIIII", 2, 24, len(cells), bottom, left, 20, 30) + cells
        if sequence:
            # The robot position and route have appeared and the frame number has changed.
            blocks += struct.pack("<HHIII", 8, 8, 8, 7700, 6100)
            blocks += struct.pack("<HHIIIIHHHH", 3, 20, 8, 2, 4, 0, 7600, 6050, 7700, 6100)
        if wall:
            blocks += struct.pack("<HHIHHHHH", 10, 10, 8, 1, 7550, 6100, 7900, 6150)
        if removed:
            submap = bytearray(len(cells))
            submap[30 * 12 + 4] = 16
            blocks += struct.pack("<HHI", 17, 8, len(cells)) + submap
        raw = struct.pack("<2sHIHHII", b"rr", 20, len(blocks), 1, 0, index, sequence) + blocks
        content = MapContentTrait()
        content._rpc_channel = NS(send_command=AsyncMock(return_value=raw))
        self.v1.map_content = content
        return content._rpc_channel.send_command

    async def zone_request(self):
        frame = await self.driver.read_map(self.v1)
        self.assertRegex(frame["mapId"], "^[0-9a-f]{32}$")
        return dict(scope="zone", rooms=[], passes=3, floor=frame["floor"],
                    zone=[1, 2, 12, 12], mapId=frame["mapId"])

    async def test_revoke_after_map_verification_keeps_session_and_does_not_send_zone(self):
        refresh = self.install_map()
        start = await self.zone_request()
        refresh.reset_mock()
        out = io.BytesIO()
        request = json.dumps({"op": "start", **start}).encode()
        stream = io.BytesIO(request + b'\nDENY\n{"op":"status"}\n{"op":"stop"}\nALLOW\n')
        original_read = stream.readline
        checkpoints = []

        def read(size):
            line = original_read(size)
            if line in (b"DENY\n", b"ALLOW\n"):
                checkpoints.append((refresh.await_count, self.send.await_count, json.loads(out.getvalue().splitlines()[-1])))
            return line

        with patch.object(stream, "readline", side_effect=read), patch.object(module, "Driver", return_value=self.driver):
            await module.serve(stream, out)
        ready = {"ok": True, "controlReady": True}
        self.assertEqual(checkpoints, [(1, 0, ready), (1, 0, ready)])
        question, denied, status, next_question, approved = map(json.loads, out.getvalue().splitlines())
        self.assertEqual(question, ready)
        self.assertFalse(denied["ok"])
        self.assertNotIn("disconnected", denied)
        self.assertEqual(status["battery"], 62)
        self.assertEqual(next_question, ready)
        self.assertEqual(approved, {"ok": True})
        self.send.assert_awaited_once()
        self.assertEqual(self.send.await_args.args[1].method, Command.APP_STOP)

    async def test_broken_control_reply_stops_reader_without_a_command(self):
        device = self.driver.device
        for reply in (b"", b"ALLOW", b"ALLOW \n", b"allow\n", b"1\n", b'{"op":"stop"}\nALLOW\n'):
            with self.subTest(reply=reply), patch.object(module, "Driver", return_value=self.driver):
                self.driver.last.clear()
                self.driver.device = device
                sink = io.BytesIO()
                await module.serve(io.BytesIO(b'{"op":"pause"}\n' + reply), sink)
                ready, failure = map(json.loads, sink.getvalue().splitlines())
                self.assertEqual(ready, {"ok": True, "controlReady": True})
                self.assertFalse(failure["ok"])
                self.assertTrue(failure["disconnected"])
        self.send.assert_not_awaited()

    async def test_no_checkpoint_for_rejected_transport_or_status(self):
        self.v1.status.rpc_channel = RpcChannel(lambda: [NS(name="mqtt")], None)
        out = io.BytesIO()
        with patch.object(module, "Driver", return_value=self.driver):
            await module.serve(io.BytesIO(b'{"op":"dock"}\n{"op":"status"}\n'), out)
        denied, status = map(json.loads, out.getvalue().splitlines())
        self.assertFalse(denied["ok"])
        self.assertEqual(status["battery"], 62)
        self.send.assert_not_awaited()

    async def test_exact_zone_uses_fresh_map_and_one_local_command(self):
        for model in (S8, S7):
            self.install_map()
            self.product.model = model
            start = await self.zone_request()
            refresh = self.install_map(sequence=1)
            self.driver.last.clear()
            self.send.reset_mock()
            self.assertEqual(await self.request("start", **start), {"ok": True})
            refresh.assert_awaited_once_with(Command.GET_MAP_V1)
            route, msg, _ = self.send.await_args.args
            self.assertEqual((route.name, msg.method, msg.params),
                             ("local", Command.APP_ZONED_CLEAN, [[7550, 5900, 8100, 6400, 3]]))
            with self.assertRaises(PublicError):
                await self.driver.start(self.v1, **start)
            self.send.assert_awaited_once()

    async def test_four_zones_share_one_fresh_map_and_one_command(self):
        self.install_map()
        start = await self.zone_request()
        start["zones"] = [start.pop("zone"), [0, 0, 10, 10], [3, 1, 16, 16], [0, 6, 20, 20]]
        refresh = self.install_map(sequence=1)
        self.assertEqual(await self.request("start", **start), {"ok": True})
        refresh.assert_awaited_once_with(Command.GET_MAP_V1)
        self.send.assert_awaited_once()
        route, msg, _ = self.send.await_args.args
        self.assertEqual((route.name, msg.method, msg.params), ("local", Command.APP_ZONED_CLEAN, [
            [7550, 5900, 8100, 6400, 3], [7500, 6000, 8000, 6500, 3],
            [7650, 5700, 8300, 6450, 3], [7500, 5500, 8500, 6200, 3]]))
        with self.assertRaises(PublicError):
            await self.driver.start(self.v1, **start)
        self.send.assert_awaited_once()

    async def test_zone_group_fails_as_a_whole(self):
        self.install_map()
        a, b = [1, 2, 12, 12], [0, 0, 10, 10]
        for zones in (None, [], [a], [a, a], [a, [5, 0, 15, 10]], [a, [0, 0, 10, 21]],
                      [a, [False, 0, 10, 11]], [a, b, [0, 0, 15, 15], [2, 0, 15, 15], [3, 0, 15, 15]]):
            with self.subTest(zones=zones):
                start = await self.zone_request()
                start.pop("zone")
                self.driver.last.clear()
                self.assertFalse((await self.request("start", **start, zones=zones))["ok"])
        start = await self.zone_request()
        self.driver.last.clear()
        self.assertFalse((await self.request("start", **start, zones=[a, b]))["ok"])
        start.pop("zone")
        start["passes"] = 1
        self.assertFalse((await self.request("goTo", **start, zones=[a, b]))["ok"])
        self.install_map(wall=True)
        self.driver.last.clear()
        self.assertFalse((await self.request("start", **start, zones=[a, b]))["ok"])
        self.send.assert_not_awaited()

    async def test_group_timeout_does_not_retry_or_send_single_zones(self):
        self.install_map()
        start = await self.zone_request()
        start["zones"] = [start.pop("zone"), [0, 0, 10, 10]]
        self.send.side_effect = TimeoutError()
        self.assertFalse((await self.request("start", **start, cloud=True))["ok"])
        self.send.assert_awaited_once()
        self.assertEqual(self.send.await_args.args[0].name, "local")

    async def test_layout_id_does_not_authorize_zone_or_track_moving_robot(self):
        self.install_map()
        original = await self.driver.read_map(self.v1)
        self.install_map(sequence=2)
        updated = await self.driver.read_map(self.v1)
        self.assertEqual(original["layoutId"], updated["layoutId"])
        self.assertNotEqual(updated["layoutId"], updated["mapId"])
        self.install_map(left=140)
        moved = await self.driver.read_map(self.v1)
        self.assertNotEqual(updated["layoutId"], moved["layoutId"])
        with self.assertRaises(PublicError):
            await self.driver.start(self.v1, "zone", [], 0, 1, zone=[1, 2, 12, 12], mapId=moved["layoutId"])
        self.send.assert_not_awaited()

    async def test_zone_rejects_tampering_and_stale_maps(self):
        self.install_map()
        previous = await self.zone_request()
        current = await self.zone_request()
        self.assertNotEqual(previous["mapId"], current["mapId"])
        for change in (previous, {"mapId": "a" * 31}, {"mapId": None}, {"floor": False}, {"floor": None},
                       {"passes": 0}, {"passes": 4}, {"passes": True}, {"rooms": [16]}, {"scope": "all"},
                       {"scope": "rooms", "rooms": [16]}, {"zone": [0, 0, 10, 21]}, {"zone": [0, 0, 10, 9]}):
            with self.subTest(change=change):
                self.driver.last.clear()
                current = await self.zone_request()
                self.assertFalse((await self.request("start", **(current | change)))["ok"])
        for difference in ({"index": 4}, {"left": 151}, {"bottom": 111}, {"cell": 143},
                           {"removed": True}, {"wall": True}):
            with self.subTest(difference=difference):
                self.install_map()
                start = await self.zone_request()
                self.install_map(**difference)
                with self.assertRaises(PublicError):
                    await self.driver.start(self.v1, **start)
        self.send.assert_not_awaited()

    async def test_zone_token_expires_when_switching_floors_or_losing_map_access(self):
        refresh = self.install_map()
        start = await self.zone_request()
        for flag in (7, 3):
            self.data["map_status"] = flag
            await self.driver.status(self.v1)
        with self.assertRaises(PublicError):
            await self.driver.start(self.v1, **start)
        start = await self.zone_request()
        self.driver.device.direct = True
        with self.assertRaises(PublicError):
            await self.driver.start(self.v1, **start)
        self.driver.device.direct = False
        refresh.side_effect = TimeoutError("private-data")
        result = await self.request("start", **start)
        self.assertFalse(result["ok"])
        self.assertNotIn("private-data", str(result))
        self.send.assert_not_awaited()

    async def test_zone_requires_valid_floor_and_visible_cells(self):
        for cell in (0, 1, 8, 11, 129):
            self.install_map(cell=cell)
            start = await self.zone_request()
            with self.assertRaises(PublicError):
                await self.driver.start(self.v1, **start)
        self.install_map()
        start = await self.zone_request()
        with self.assertRaises(PublicError):
            await self.driver.start(self.v1, **(start | {"zone": [0, 10, 10, 20]}))
        for change in ({"map_status": 7}, {"in_cleaning": 1}, {"error_code": 4}, {"state": 5}):
            start = await self.zone_request()
            self.v1.command.send.side_effect = [self.data, self.data | change]
            with self.assertRaises(PublicError):
                await self.driver.start(self.v1, **start)
            self.v1.command.send.side_effect = None
        self.send.assert_not_awaited()

    async def test_zone_never_retries_or_changes_transport(self):
        self.install_map()
        self.v1.status.rpc_channel = RpcChannel(lambda: [NS(name="mqtt")], None)
        start = await self.zone_request()
        self.assertFalse((await self.request("start", **start))["ok"])
        self.send.assert_not_awaited()
        self.driver.last.clear()
        start = await self.zone_request()
        self.assertTrue((await self.request("start", **start, cloud=True))["ok"])
        self.send.assert_awaited_once()
        self.assertEqual(self.send.await_args.args[0].name, "mqtt")
        self.send.reset_mock()
        self.driver.last.clear()
        self.v1.status.rpc_channel = RpcChannel(lambda: [NS(name="local"), NS(name="mqtt")], None)
        start = await self.zone_request()
        self.send.side_effect = RoborockException("secret")
        self.assertFalse((await self.request("start", **start, cloud=True))["ok"])
        self.send.assert_awaited_once()
        self.assertEqual(self.send.await_args.args[0].name, "local")

    async def test_reset_part_requires_one_permission_and_reads_back_the_same_counter(self):
        events = []
        self.driver.control_check = AsyncMock(side_effect=lambda: events.append("check"))

        async def read(command):
            events.append(command)
            if command == Command.GET_STATUS:
                return [self.data]
            return [{field: 0 if "check" in events else 3600}]

        async def write(route, request, _logger):
            events.append((route.name, request.method, request.params))
            return ["ok"]

        self.v1.command.send.side_effect = read
        self.send.side_effect = write
        for model in (S7, S8):
            self.product.model = model
            for key, field, state in (("brush", "main_brush_work_time", 3), ("side", "side_brush_work_time", 8),
                                      ("filter", "filter_work_time", 100), ("sensor", "sensor_dirty_time", 8)):
                with self.subTest(model=model, key=key):
                    events.clear()
                    self.driver.last.clear()
                    self.data["state"] = state
                    self.assertEqual(await self.request("resetPart", part=key), {"ok": True})
                    self.assertEqual(events, [Command.GET_CONSUMABLE, Command.GET_STATUS, "check",
                                              ("local", Command.RESET_CONSUMABLE, [field]), Command.GET_CONSUMABLE])
                    self.assertFalse(self.driver.status_stale)

    async def test_reset_part_rejects_bad_requests_and_unconfirmed_counters(self):
        self.driver.control_check = AsyncMock()
        for args in ({}, {"part": "main_brush_work_time"}, {"part": "all"}, {"part": []}, {"part": True},
                     {"part": "sensor", "cloud": 1}, {"part": "brush", "confirmed": True}):
            with self.subTest(args=args):
                self.driver.last.clear()
                self.assertFalse((await self.request("resetPart", **args))["ok"])
        self.driver.status_stale = True
        self.assertFalse((await self.request("resetPart", part="filter"))["ok"])
        self.driver.status_stale = False
        self.v1.command.send.assert_not_awaited()
        for raw in ([], {}, 1, [None], [{"filter_work_time": 50}] * 2, {"sensor_dirty_time": 4},
                    *({"filter_work_time": value} for value in (0, -1, "30", True, 1.5, None, 2**32)),
                    TimeoutError("private")):
            with self.subTest(raw=raw):
                self.driver.last.clear()
                self.v1.command.send.side_effect = [raw, self.data]
                result = await self.request("resetPart", part="filter")
                self.assertFalse(result["ok"])
                self.assertNotIn("private", result["error"])
        self.driver.control_check.assert_not_awaited()
        self.send.assert_not_awaited()

    async def test_reset_part_requires_fresh_idle_state_and_live_permission(self):
        counter = {"sensor_dirty_time": 40}
        self.driver.control_check = AsyncMock()
        for change in ({"state": 5}, {"state": 6}, {"state": 10}, {"state": 101}, {"error_code": 6},
                       {"in_cleaning": 1}, {"in_cleaning": False}, {"in_cleaning": None}):
            with self.subTest(change=change):
                self.driver.last.clear()
                self.v1.command.send.side_effect = [counter, self.data | change]
                self.assertFalse((await self.request("resetPart", part="sensor"))["ok"])
        self.driver.control_check.assert_not_awaited()
        self.driver.last.clear()
        self.v1.command.send.side_effect = [counter, self.data]
        out = io.BytesIO()
        with patch.object(module, "Driver", return_value=self.driver):
            await module.serve(io.BytesIO(b'{"op":"resetPart","part":"sensor"}\nDENY\n'), out)
        checkpoint, result = map(json.loads, out.getvalue().splitlines())
        self.assertEqual(checkpoint, {"ok": True, "controlReady": True})
        self.assertFalse(result["ok"])
        self.send.assert_not_awaited()

    async def test_reset_part_does_not_fall_back_to_cloud_or_retry_uncertain_result(self):
        before = {"filter_work_time": 90}
        self.driver.control_check = AsyncMock()
        for ack, after in ((RoborockException("private"), None), (["failed"], None), (["ok"], before),
                           (["ok"], {"main_brush_work_time": 0}), (["ok"], {"filter_work_time": False}),
                           (["ok"], TimeoutError("private"))):
            with self.subTest(ack=ack, after=after):
                self.driver.last.clear()
                self.send.reset_mock()
                self.send.side_effect = [ack]
                self.v1.command.send.side_effect = [before, self.data, after]
                result = await self.request("resetPart", part="filter", cloud=True)
                self.assertFalse(result["ok"])
                self.assertNotIn("private", result["error"])
                self.assertIn("сброс", result["error"])
                self.send.assert_awaited_once()
                self.assertEqual(self.send.await_args.args[0].name, "local")
                self.assertFalse(self.driver.status_stale)

    async def test_reset_part_cloud_needs_explicit_consent(self):
        before = {"filter_work_time": 1}
        self.driver.control_check = AsyncMock()
        self.v1.status.rpc_channel = RpcChannel(lambda: [NS(name="mqtt")], None)
        self.v1.command.send.side_effect = [before, self.data, before, self.data, {"filter_work_time": 0}]
        self.assertFalse((await self.request("resetPart", part="filter"))["ok"])
        self.driver.control_check.assert_not_awaited()
        self.send.assert_not_awaited()
        self.driver.last.clear()
        self.assertEqual(await self.request("resetPart", part="filter", cloud=True), {"ok": True})
        self.assertEqual(self.send.await_args.args[0].name, "mqtt")
        self.send.assert_awaited_once()

    async def test_maintenance_refreshes_once_even_after_lost_reset_confirmation(self):
        self.driver.control_check = AsyncMock()
        self.v1.clean_summary = CleanSummaryTrait()
        before = {"main_brush_work_time": 1, "sensor_dirty_time": 108001,
                  "filter_work_time": "1", "side_brush_work_time": True}
        zero = {field: 0 for field in before}
        summary = [1200, 13000000, 25, []]
        for confirmed in (True, False):
            with self.subTest(confirmed=confirmed):
                self.driver.last.clear()
                self.v1.command.send.side_effect = [summary, [before], before, self.data,
                                                    zero if confirmed else TimeoutError(), summary, zero]
                first = await self.request("maintenance")
                self.assertEqual(first["resettable"], ["brush", "sensor"])
                self.assertEqual([first[key] for key in ("brush", "side", "filter", "sensor")],
                                 [300, None, None, 0])
                self.assertEqual((await self.request("resetPart", part="sensor"))["ok"], confirmed)
                fresh = await self.request("maintenance")
                self.assertEqual(fresh["resettable"], [])
                self.assertEqual([fresh[key] for key in ("brush", "side", "filter", "sensor")], [300, 200, 150, 30])
                self.assertIn("частые", (await self.request("maintenance"))["error"])

    async def test_parts_remain_visible_when_summary_unavailable(self):
        self.v1.clean_summary = CleanSummaryTrait()
        self.v1.command.send.side_effect = [TimeoutError(), {"filter_work_time": 3600}]
        stats = await self.request("maintenance")
        self.assertEqual((stats["filter"], stats["count"], stats["resettable"]), (149, None, ["filter"]))

    async def test_statistics_units_and_history_limit(self):
        summary = CleanSummaryTrait()
        summary._rpc_channel = NS(send_command=AsyncMock(side_effect=lambda cmd, params: [{
            "begin": params[0], "duration": 900, "area": 15000000, "complete": 1}]))
        self.v1.clean_summary = summary
        totals = [1200, 13000000, 25, list(range(1699999981, 1700000001))]
        self.v1.command.send.side_effect = [totals, {"main_brush_work_time": 3600}, totals]
        stats = await self.request("maintenance")
        self.assertEqual((stats["brush"], stats["side"], stats["area"], stats["count"]), (299, None, 13, 25))
        history = await self.request("history")
        self.assertEqual(len(history["runs"]), 10)
        self.assertEqual([c.kwargs["params"][0] for c in summary._rpc_channel.send_command.await_args_list],
                         list(range(1700000000, 1699999990, -1)))
        self.assertEqual(history["runs"][0], dict(start=1700000000, seconds=900, area=15, complete=True, canMap=False))
        self.assertEqual(history["nextOffset"], 10)


if __name__ == "__main__":
    unittest.main()
