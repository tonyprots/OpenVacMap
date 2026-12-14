"""Test V1 cleaning commands with simulated responses and no network access."""

import base64
import json
import struct
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from roborock.data.containers import HomeDataProduct
from roborock.map.dynamic_blocks import MapBlock

from driver import cleaning
from driver.driver import Command as C, Driver, PublicError, RoborockCategory, RpcChannel, S7, S8


def map_bytes(*blocks):
    data = b"".join(block.encode() for block in blocks)
    return struct.pack("<2sHIHHII", b"rr", 20, len(data), 1, 0, 0, 0) + data


class CleaningTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(cleaning, "_SETTLE", 0))
        self.product = HomeDataProduct("p", "S8", S8, RoborockCategory.VACUUM)
        local, mqtt = NS(name="local"), NS(name="mqtt")
        status = NS(rpc_channel=RpcChannel(lambda: [local, mqtt], None))
        maps = NS(rpc_channel=RpcChannel(lambda: [mqtt], None))
        self.current = {"state": 8, "error_code": 0, "battery": 71, "map_status": 3, "in_cleaning": 0,
                        "mop_mode": 300, "fan_power": 104, "water_box_mode": 201, "repeat": 1}
        self.status = AsyncMock(side_effect=lambda cmd: [self.current.copy()])
        self.v1 = NS(status=status, maps=maps, map_content=maps, command=NS(send=self.status))
        self.driver = Driver()
        self.driver.device = NS(device_info=NS(pv="1.0", duid="fake"), product=self.product,
                                direct=False, v1_properties=self.v1)
        self.rooms = {16: ("a", "Комната 16"), 17: ("b", "Комната 17"), 18: ("c", "Комната 18")}
        self.driver.snapshot = (0, self.rooms.copy())
        self.driver.read_rooms = AsyncMock(return_value=self.rooms)
        self.calls = []
        self.driver.control_check = AsyncMock(side_effect=lambda: self.calls.append("check"))
        self.rpc = self.enterContext(patch.object(RpcChannel, "_send_rpc", new=AsyncMock(side_effect=self.reply)))
        self.modes = [{"segment": 17, "fan_power": 102, "water_box_mode": 202, "mop_mode": 300,
                       "repeat": 2, "seq_type": 1}]
        self.flags = {"new_feature_info": (1 << 39) | 262144, "new_feature_info_str": "40400100",
                      "feature_info": [114]}
        self.answers = {
            C.APP_GET_INIT_STATUS: [self.flags],
            C.GET_CUSTOMIZE_CLEAN_MODE: self.modes,
            C.GET_MULTI_MAPS_LIST: [{"multi_map_count": 2, "map_info": [
                {"mapFlag": 0, "name": "Дом", "private": "secret"}, {"mapFlag": 1, "name": "Дача"}]}],
            C.GET_CLEAN_SEQUENCE: [17, 18, 16],
            C.GET_CLEAN_SUMMARY: [90, 300000, 2, [100, 200]],
        }

    async def reply(self, channel, request, _logger):
        self.calls.append((channel.name, request.method, request.params))
        cmd, params = request.method, request.params
        if cmd in self.answers:
            return self.answers[cmd]
        if cmd == C.SET_MOP_MODE:
            self.current["mop_mode"] = params[0]
        elif cmd == C.SET_CLEAN_MOTOR_MODE:
            self.current.update(params[0])
        elif cmd == C.SET_CUSTOMIZE_CLEAN_MODE:
            self.answers[C.GET_CUSTOMIZE_CLEAN_MODE] = params
        elif cmd == C.SET_CLEAN_SEQUENCE:
            self.answers[C.GET_CLEAN_SEQUENCE] = params
        elif cmd == C.SET_CLEAN_REPEAT_TIMES:
            self.current.update(params)
        elif cmd == C.LOAD_MULTI_MAP:
            self.current["map_status"] = params[0] * 4 + 3
        elif cmd not in {C.APP_SPOT, C.STOP_ZONED_CLEAN, C.STOP_SEGMENT_CLEAN,
                         C.APP_START_BUILD_MAP, C.APP_RESUME_BUILD_MAP}:
            raise AssertionError(cmd)
        return ["ok"]

    async def run_command(self, name, *, cloud=False, **args):
        self.calls.clear()
        self.driver.last.clear()
        op = "writeCommand" if cleaning.SPECS[name]["write"] else "readCommand"
        request = {"op": op, "name": name, "args": args}
        if cloud:
            request["cloud"] = True
        return await self.driver.process(json.dumps(request).encode())

    async def test_integrated_reads_report_only_known_values(self):
        self.answers.update({
            C.GET_FW_FEATURES: [114, 125, 65535], C.GET_DOCK_INFO: [{"sn": "secret", "version": "2.3.4"}],
            C.GET_CUSTOM_MODE: 108, C.GET_WATER_BOX_CUSTOM_MODE: [202], C.GET_MAP_STATUS: [3],
            C.GET_CLEAN_MOTOR_MODE: [self.current],
        })
        for cmd in (C.GET_FW_FEATURES, C.GET_DOCK_INFO, C.GET_CUSTOM_MODE, C.GET_WATER_BOX_CUSTOM_MODE,
                    C.GET_CLEAN_MOTOR_MODE, C.GET_CUSTOMIZE_CLEAN_MODE, C.GET_CLEAN_SEQUENCE,
                    C.GET_MAP_STATUS, C.GET_MULTI_MAPS_LIST):
            with self.subTest(cmd=cmd):
                result = await self.run_command(cmd.name)
                self.assertTrue(result["ok"], result)
                self.assertNotIn("secret", str(result))
                self.assertTrue(result["details"])
                self.assertEqual(self.calls, [("mqtt" if cmd == C.GET_MULTI_MAPS_LIST else "local", cmd, None)])
        self.driver.control_check.assert_not_awaited()

    async def test_strict_allowlist_with_no_calls_for_bad_requests(self):
        for name, args in (("START_CLEAN", {}), ("APP_SPOT", {"params": 1}), ("SET_MOP_MODE", {"route": 302}),
                           ("SET_CLEAN_MOTOR_MODE", {"mode": False}), ("SET_CLEAN_REPEAT_TIMES", {"repeat": 1.0}),
                           ("LOAD_MULTI_MAP", {"map": 1}), ("GET_CLEAN_DETAIL", {"record": 0})):
            with self.subTest(name=name), self.assertRaises(PublicError):
                await cleaning.execute(self.driver, self.v1, name, args)
        self.driver.device.direct = True
        for name in ("GET_MULTI_MAPS_LIST", "GET_DYNAMIC_DATA", "GET_DYNAMIC_MAP_DIFF"):
            self.assertFalse((await self.run_command(name))["ok"])
        self.assertEqual(self.calls, [])
        self.status.assert_not_awaited()
        self.rpc.assert_not_awaited()

    async def test_special_cleaning_requires_corresponding_job(self):
        for cmd, state, job in ((C.APP_SPOT, 3, 0), (C.STOP_ZONED_CLEAN, 17, 2), (C.STOP_SEGMENT_CLEAN, 18, 3)):
            with self.subTest(cmd=cmd):
                self.current.update(state=8, in_cleaning=0)
                self.assertFalse((await self.run_command(cmd.name))["ok"])
                self.assertEqual(self.calls, [])
                self.current.update(state=state, in_cleaning=job)
                result = await self.run_command(cmd.name)
                self.assertTrue(result["ok"], result)
                self.assertEqual(self.calls, ["check", ("local", cmd, None)])

    async def test_mode_payloads_are_sdk_values_and_writes_never_start_cleaning(self):
        for model in (S7, S8):
            self.product.model = model
            for mode, fan, water, route in ((1, 102, 200, 300), (2, 102, 202, 300),
                                            (3, 105, 202, 300), (4, 106, 204, 302)):
                with self.subTest(model=model, mode=mode):
                    result = await self.run_command("SET_CLEAN_MOTOR_MODE", mode=mode)
                    self.assertTrue(result["ok"], result)
                    params = [{"fan_power": fan, "water_box_mode": water, "mop_mode": route}]
                    self.assertEqual(self.calls[-2:], ["check", ("local", C.SET_CLEAN_MOTOR_MODE, params)])
                    self.assertEqual(self.calls.count("check"), 1)
                    self.assertFalse(self.driver.status_stale)

    async def test_route_and_repeat_check_feature_and_read_back(self):
        self.flags["new_feature_info_str"] = "00000000"
        for name, args in (("SET_MOP_MODE", {"route": 304}), ("SET_CLEAN_REPEAT_TIMES", {"repeat": 2})):
            self.assertFalse((await self.run_command(name, **args))["ok"])
        self.driver.control_check.assert_not_awaited()
        self.flags["new_feature_info_str"] = "40000100"
        self.assertTrue((await self.run_command("SET_MOP_MODE", route=304))["ok"])
        self.assertEqual(self.calls[-2:], ["check", ("local", C.SET_MOP_MODE, [304])])
        self.assertTrue((await self.run_command("SET_CLEAN_REPEAT_TIMES", repeat=2))["ok"])
        self.assertEqual(self.calls[-2:], ["check", ("local", C.SET_CLEAN_REPEAT_TIMES, {"repeat": 2})])

    async def test_room_write_preserves_others_and_existing_sequence_and_repeat(self):
        args = {"floor": 0, "room": 16, "fan": 108, "water": 203, "route": 301}
        result = await self.run_command("SET_CUSTOMIZE_CLEAN_MODE", **args)
        self.assertTrue(result["ok"], result)
        added = {"segment": 16, "fan_power": 108, "water_box_mode": 203, "mop_mode": 301}
        self.assertIn(("local", C.SET_CUSTOMIZE_CLEAN_MODE, [self.modes[0], added]), self.calls)
        args["room"] = 17
        self.assertTrue((await self.run_command("SET_CUSTOMIZE_CLEAN_MODE", **args))["ok"])
        changed = added | {"segment": 17, "repeat": 2, "seq_type": 1}
        self.assertIn(("local", C.SET_CUSTOMIZE_CLEAN_MODE, [changed, added]), self.calls)
        self.assertTrue((await self.run_command("SET_CLEAN_SEQUENCE", floor=0, room=16))["ok"])
        self.assertIn(("local", C.SET_CLEAN_SEQUENCE, [16, 17, 18]), self.calls)

    async def test_bad_room_data_changed_map_or_unsupported_setting_never_write(self):
        args = {"floor": 0, "room": 16, "fan": 108, "water": 202, "route": 300}
        row = self.modes[0]
        for modes in ([row, row], [row | {"segment": 19}], [row | {"fan_power": 106}],
                      [row | {"repeat": True}], [row | {"unexpected": "private"}], None):
            self.answers[C.GET_CUSTOMIZE_CLEAN_MODE] = modes
            self.assertFalse((await self.run_command("SET_CUSTOMIZE_CLEAN_MODE", **args))["ok"])
        self.answers[C.GET_CUSTOMIZE_CLEAN_MODE] = self.modes
        self.product.model = S7
        self.assertFalse((await self.run_command("SET_CUSTOMIZE_CLEAN_MODE", **args))["ok"])
        self.product.model = S8
        self.rooms[17] = ("changed", "Комната 17")
        self.assertFalse((await self.run_command("SET_CLEAN_SEQUENCE", floor=0, room=16))["ok"])
        self.rooms[17] = ("b", "Комната 17")
        self.current["map_status"] = 7
        self.assertFalse((await self.run_command("SET_CUSTOMIZE_CLEAN_MODE", **args))["ok"])
        self.driver.control_check.assert_not_awaited()

    async def test_permission_denied_timeout_and_unconfirmed_write_never_repeat(self):
        self.driver.control_check.side_effect = PublicError("Отмена")
        result = await self.run_command("SET_MOP_MODE", route=301)
        self.assertFalse(result["ok"])
        self.assertEqual(self.calls, [("local", C.APP_GET_INIT_STATUS, None)])
        self.driver.control_check.side_effect = None
        for reply in (TimeoutError("secret"), ["ok"]):
            self.driver.status_stale = False
            self.rpc.reset_mock()
            self.rpc.side_effect = [[self.flags], reply]
            result = await self.run_command("SET_MOP_MODE", route=301, cloud=True)
            self.assertFalse(result["ok"])
            self.assertNotIn("secret", str(result))
            self.assertEqual(self.rpc.await_count, 2)
            self.assertTrue(self.driver.status_stale)

    async def test_switch_floor_only_from_list_over_authorized_mqtt_and_discard_old_selection(self):
        self.driver.map_selection = ("fake", 0, None)
        for target in (0, 2):
            self.assertFalse((await self.run_command("LOAD_MULTI_MAP", map=target, cloud=True))["ok"])
        self.driver.control_check.assert_not_awaited()
        result = await self.run_command("LOAD_MULTI_MAP", map=1, cloud=True)
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.calls, [("mqtt", C.GET_MULTI_MAPS_LIST, None), "check", ("mqtt", C.LOAD_MULTI_MAP, [1])])
        self.assertIsNone(self.driver.snapshot)
        self.assertIsNone(self.driver.map_selection)
        self.assertTrue(self.driver.status_stale and self.driver.rooms_stale)

    async def test_build_map_requires_empty_list_and_resume_only_after_mapping_pause(self):
        self.current.update(map_status=255, map_present=0, lab_status=1)
        self.assertFalse((await self.run_command("APP_START_BUILD_MAP"))["ok"])
        self.assertFalse((await self.run_command("APP_RESUME_BUILD_MAP"))["ok"])
        self.driver.control_check.assert_not_awaited()
        self.answers[C.GET_MULTI_MAPS_LIST] = [{"map_info": [], "multi_map_count": 0}]
        self.assertTrue((await self.run_command("APP_START_BUILD_MAP"))["ok"])
        self.assertEqual(self.calls[-2:], ["check", ("local", C.APP_START_BUILD_MAP, None)])
        self.driver.status_stale = False
        self.current.update(state=10, in_cleaning=4)
        self.assertTrue((await self.run_command("APP_RESUME_BUILD_MAP"))["ok"])
        self.assertEqual(self.calls[-2:], ["check", ("local", C.APP_RESUME_BUILD_MAP, None)])

    async def test_saved_and_record_map_are_read_only_and_history_uses_verified_start_time(self):
        image = MapBlock(2, bytes([135, 135, 1, 143]), struct.pack("<iiii", 1, 2, 2, 2))
        path = MapBlock(3, bytes(8), struct.pack("<III", 2, 4, 0))
        self.answers[C.GET_MULTI_MAP] = map_bytes(image)
        self.answers[C.GET_CLEAN_RECORD_MAP] = map_bytes(image, path, MapBlock(18, bytes([1, 0])))
        self.answers[C.GET_CLEAN_DETAIL] = {"events": [{"t": 201, "i": 25}, {"t": 210, "i": 42,
                                                              "e": '{"2":16,"421":1,"private":"secret"}'}]}
        result = await self.run_command("GET_MULTI_MAP", map=1)
        self.assertEqual(result["details"]["Комнат на плане"], 2)
        result = await self.run_command("GET_CLEAN_RECORD_MAP", record=2)
        self.assertEqual(result["details"], {"Точек маршрута": 2, "Из них с мытьём": 1})
        self.assertEqual(self.calls[-1], ("mqtt", C.GET_CLEAN_RECORD_MAP, {"start_time": 100}))
        result = await self.run_command("GET_CLEAN_DETAIL", record=1)
        self.assertEqual(list(result["details"].values()), ["Начало уборки", "Комната 16"])
        self.assertEqual(self.calls[-1][2], {"begin": 200, "type": 0, "id": 0, "from": 0})
        self.driver.control_check.assert_not_awaited()

    async def test_map_variants_only_read_one_binary_response_without_replacing_live_map(self):
        image = MapBlock(2, bytes([135, 135, 7, 255, 143, 1]), struct.pack("<iiii", 11, 12, 2, 3))
        flags = MapBlock(17, bytes([0, 0, 0, 0, 16, 0]))
        selection = self.driver.map_selection = ("saved", 0, None)
        snapshot = self.driver.snapshot
        self.v1.map_content.raw_api_response = b"private cached bytes"
        for cmd in (C.GET_FRESH_MAP, C.GET_PERSIST, C.GET_MAP, C.GET_MAP_V2):
            with self.subTest(cmd=cmd):
                self.answers[cmd] = map_bytes(image, flags)
                result = await self.run_command(cmd.name)
                self.assertEqual(result, {"ok": True, "details": {"Комнат на плане": 1, "Сетка плана": "3 × 2 ячеек"}})
                self.assertEqual(self.calls, [("mqtt", cmd, None)])
                self.answers[cmd] = map_bytes(image)
                self.assertEqual((await self.run_command(cmd.name))["details"]["Комнат на плане"], 2)
                self.assertEqual(self.calls, [("mqtt", cmd, None)])
                self.driver.device.direct = True
                self.assertFalse((await self.run_command(cmd.name))["ok"])
                self.assertEqual(self.calls, [])
                self.driver.device.direct = False
        self.assertIs(self.driver.map_selection, selection)
        self.assertIs(self.driver.snapshot, snapshot)
        self.assertEqual(self.v1.map_content.raw_api_response, b"private cached bytes")
        self.assertNotIn("GET_RECOVER_MAP", cleaning.SPECS)
        self.status.assert_not_awaited()
        self.driver.control_check.assert_not_awaited()

    async def test_map_variants_reject_non_binary_ambiguous_or_malformed_images_without_retry(self):
        image = MapBlock(2, bytes([135, 135, 1, 0]), struct.pack("<iiii", 0, 0, 2, 2))
        for raw in (["retry"], "https://private.invalid", b"private", map_bytes(), map_bytes(image)[:-1],
                    map_bytes(image, image), map_bytes(image, MapBlock(17, bytes(1))),
                    map_bytes(MapBlock(2, bytes(4), struct.pack("<iiii", 0, 1023, 2, 2))),
                    map_bytes(MapBlock(2, bytes(4), struct.pack("<iiii", 0, 0, 2, 3)))):
            with self.subTest(raw=raw):
                self.answers[C.GET_MAP] = raw
                result = await self.run_command("GET_MAP")
                self.assertFalse(result["ok"])
                self.assertNotIn("private", result["error"])
                self.assertEqual(self.calls, [("mqtt", C.GET_MAP, None)])
        self.driver.control_check.assert_not_awaited()

    async def test_dynamic_data_is_bound_to_map_and_limited_to_reported_path(self):
        self.current.update(state=18, in_cleaning=3)
        nonce = MapBlock(34, struct.pack("<BI", 35, 91), struct.pack("<I", 1))
        self.answers[C.GET_MAP_V1] = map_bytes(nonce)
        self.answers[C.GET_DYNAMIC_MAP_DIFF] = {"result": 0, "nonce": 91, "diff": {"3": {"nonce": 4, "max_len": 900}}}
        data = MapBlock(3, bytes(8), struct.pack("<III", 2, 4, 0)).encode()
        self.answers[C.GET_DYNAMIC_DATA] = {"result": 0, "nonce": 4, "data_id": 3, "start": 400, "len": 2,
                                             "data": base64.b64encode(data).decode()}
        result = await self.run_command("GET_DYNAMIC_MAP_DIFF")
        self.assertTrue(result["ok"], result)
        result = await self.run_command("GET_DYNAMIC_DATA")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["details"], {"Точек маршрута": 2})
        self.assertEqual(self.calls[-1][2], {"nonce": 4, "data_id": 3, "start": 400, "len": 500})
        self.answers[C.GET_DYNAMIC_MAP_DIFF]["nonce"] = 92
        self.assertFalse((await self.run_command("GET_DYNAMIC_DATA"))["ok"])
        self.assertNotIn(C.GET_DYNAMIC_DATA, [call[1] for call in self.calls])
        self.driver.control_check.assert_not_awaited()
