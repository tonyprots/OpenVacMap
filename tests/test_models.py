"""Check models, protocols and setting ranges offline without connecting to devices."""
import json
import re
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from roborock import const
from roborock.data.code_mappings import SHORT_MODEL_TO_ENUM
from roborock.data.containers import HomeData, HomeDataDevice, HomeDataProduct

from driver import models, qseries
from driver.driver import Command, Driver, PublicError, RoborockCategory, RpcChannel, S7, S8


class ModelsTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.driver = Driver()
        self.info = HomeDataDevice("device", "Тест", "key", "p", pv="1.0", fv="7.0")
        self.product = HomeDataProduct("p", "Робот", S8, RoborockCategory.VACUUM)
        self.driver.devices = [self.info]
        self.driver.home = HomeData(1, "Дом", [self.product], [self.info])
        self.current = dict(state=8, battery=71, error_code=0, in_cleaning=0, map_status=3,
                            fan_power=102, water_box_mode=202, mop_mode=300)
        self.read = AsyncMock(side_effect=lambda cmd: [self.current.copy()])
        self.rooms = NS(rooms=[], refresh=AsyncMock())
        self.v1 = NS(rooms=self.rooms, command=NS(send=self.read),
                     status=NS(rpc_channel=RpcChannel(lambda: [NS(name="local")], None)))
        self.driver.device = NS(device_info=self.info, product=self.product, direct=False,
                                is_local_connected=True, prepare_local=AsyncMock(), close=AsyncMock(),
                                v1_properties=self.v1)
        self.send = self.enterContext(patch.object(RpcChannel, "_send_rpc", new=AsyncMock(return_value=["ok"])))
        self.driver.control_check = AsyncMock()

    async def request(self, op, **args):
        self.driver.last.clear()
        return await self.driver.process(json.dumps({"op": op, **args}).encode())

    async def test_sdk_vacuum_coverage_and_no_default_nickname(self):
        catalog = models.model_catalog()
        expected = {"roborock.vacuum." + suffix for suffix in SHORT_MODEL_TO_ENUM}
        expected.update(value.lower() for value in vars(const).values() if isinstance(value, str)
                        and re.fullmatch(r"roborock\.vacuum\.[a-z0-9_-]+", value.lower()))
        self.assertEqual(set(catalog), expected)
        self.assertEqual(sum(r["protocol"] == "v1" for r in catalog.values()), 154)
        self.assertEqual(json.loads(json.dumps(catalog)), catalog)
        for model, spec in catalog.items():
            if spec["protocol"] != "v1":
                continue
            with self.subTest(model=model):
                self.product.model = model
                row = self.driver.device_row(0)
                self.assertTrue(row["supported"] and row["vacuum"])
                self.assertEqual(row["protocol"], "v1")
                self.assertEqual(row["title"], spec["title"])
                status = await self.request("status")
                self.assertEqual((status["model"], status["title"]), (model, spec["title"]))
                self.assertTrue(status["hardware"]["knownModel"])
                self.assertEqual(status["hardware"]["waters"], spec["waters"])
                self.assertEqual(status["hardware"]["presets"], bool(spec["waters"]))
                self.assertEqual(status["hardware"]["carpetLift"], spec["carpetLift"])
        self.product.model = const.ROBOROCK_V1
        self.assertEqual(self.driver.device_row(0)["model"], "roborock.vacuum.v1")
        self.assertEqual((await self.request("status"))["hardware"]["waters"], [])
        self.assertIsNone(models.baseline("roborock.vacuum.a9999"))
        self.send.assert_not_awaited()

    async def test_strict_category_model_protocol_and_b01_local_refusal(self):
        for model in ("roborock.vacuum.", "malicious.vacuum.a51", "roborock.wetdryvac.a51",
                      "roborock.vacuum.a51.other", "roborock.vacuum." + "a" * 25,
                      "roborock.vacuum.sc05", "roborock.vacuum.ss07", "roborock.vacuum.A51",
                      "roborock.vacuum.a51\n", "roborock.vacuum.а51"):
            self.product.model = model
            self.assertFalse(self.driver.device_row(0)["supported"], model)
            self.assertFalse((await self.request("status"))["ok"])
        self.product.model = S7
        self.product.category = RoborockCategory.WET_DRY_VAC
        self.assertFalse(self.driver.device_row(0)["vacuum"])
        self.product.category = RoborockCategory.VACUUM
        self.info.pv = "B01"
        self.assertFalse(self.driver.device_row(0)["supported"])
        self.product.model = const.ROBOROCK_Q10
        self.assertEqual(self.driver.device_row(0)["protocol"], "q10")
        with patch.object(qseries, "Connection") as factory:
            with self.assertRaises(PublicError):
                await self.driver.select(0, ip="192.168.1.1")
            factory.assert_not_called()
        self.read.assert_not_awaited()

    async def test_unlisted_v1_only_basic_control_after_status(self):
        self.product.model = "roborock.vacuum.new-robot"
        self.current.update(dock_type=7, private="hidden")
        self.assertFalse((await self.request("dock"))["ok"])
        state = await self.request("status")
        self.assertEqual(state["title"], "Roborock NEW-ROBOT")
        self.assertNotIn("hidden", str(state))
        hardware = state["hardware"]
        self.assertEqual(hardware["ops"], ["start", "pause", "stop", "dock", "locate"])
        for key in ("knownModel", "fans", "waters", "settings", "maintenance", "history", "presets",
                    "roomCleaning", "map", "wash", "dry", "collect"):
            self.assertFalse(hardware[key])
        self.rooms.refresh.assert_not_awaited()
        args = dict(scope="all", rooms=[], passes=1, floor=0)
        for op, fields in (("capabilities", {}), ("map", {}), ("setFan", {"value": 102}),
                           ("setWater", {"value": 202}), ("setProfile", {"fan": 102, "water": 202}),
                           ("start", args | {"scope": "rooms", "rooms": [16]}),
                           ("readCommand", {"name": "GET_TIMER", "args": {}}),
                           ("writeCommand", {"name": "APP_START_WASH", "args": {}})):
            self.assertFalse((await self.request(op, **fields))["ok"], op)
        self.send.assert_not_awaited()
        for op in hardware["ops"]:
            self.assertTrue((await self.request(op, **(args if op == "start" else {})))["ok"], op)
        self.assertEqual(self.driver.control_check.await_count, 5)
        self.info.duid = "other"
        self.assertFalse((await self.request("locate"))["ok"])

    async def test_attachment_sensors_are_independent_strict_booleans_from_one_status(self):
        for model in (S8, S7):
            self.product.model = model
            for tank, mop in ((1, 0), (0, 1)):
                self.current.update(water_box_status=tank, water_box_carriage_status=mop)
                self.read.reset_mock()
                state = await self.request("status")
                self.read.assert_awaited_once_with(Command.GET_STATUS)
                self.assertIs(state["tankAttached"], tank == 1)
                self.assertIs(state["mopAttached"], mop == 1)
        for raw, field in (("water_box_status", "tankAttached"), ("water_box_carriage_status", "mopAttached")):
            for invalid in (None, True, False, 0.0, 1.0, "0", "1", -1, 2, 255, [], {}):
                with self.subTest(field=field, invalid=invalid):
                    self.current.update(water_box_status=1, water_box_carriage_status=1)
                    self.current[raw] = invalid
                    result = await self.request("status")
                    self.assertNotIn(field, result)
                    self.assertIs(result["mopAttached" if field == "tankAttached" else "tankAttached"], True)
            self.current.pop(raw)
            self.assertNotIn(field, await self.request("status"))
        self.send.assert_not_awaited()

    async def test_attachment_sensors_require_confirmed_hardware_and_stable_state(self):
        async def check_absent():
            result = await self.request("status")
            self.assertTrue(result["ok"])
            self.assertNotIn("tankAttached", result)
            self.assertNotIn("mopAttached", result)

        self.current.update(water_box_status=1, water_box_carriage_status=0)
        for model in (const.ROBOROCK_Q5, const.ROBOROCK_QREVO_CURV, const.ROBOROCK_S8_PRO_ULTRA,
                      "roborock.vacuum.future"):
            self.product.model = model
            await check_absent()
        self.product.model = S8
        for code in (0, 1, 13, 14, 33, 34, 101, 65535):
            self.current.update(state=code)
            await check_absent()
        self.current.update(state=8)
        for bit in (80, 128, 129):
            self.send.return_value = [{"new_feature_info_str": f"{1 << bit:x}"}]
            self.assertTrue((await self.request("capabilities"))["ok"])
            await check_absent()

    async def test_old_fans_and_no_electronic_water(self):
        self.product.model = const.ROBOROCK_S5
        self.current.update(fan_power=60)
        hardware = (await self.request("status"))["hardware"]
        self.assertEqual(hardware["fans"], [38, 60, 75, 100])
        self.assertEqual(hardware["waters"], [])
        self.assertFalse(hardware["presets"])
        self.assertFalse((await self.request("setWater", value=201))["ok"])
        self.assertFalse((await self.request("setFan", value=103))["ok"])
        self.assertTrue((await self.request("setFan", value=75))["ok"])
        msg = self.send.await_args.args[1]
        self.assertEqual((msg.method, msg.params), (Command.SET_CUSTOM_MODE, [75]))
        self.product.model = const.ROBOROCK_Q5
        self.current["fan_power"] = 102
        self.assertFalse((await self.request("setFan", value=108))["ok"])
        self.assertFalse((await self.request("setProfile", fan=103, water=201))["ok"])
        self.product.model = const.ROBOROCK_Q8_MAX
        self.assertTrue((await self.request("setFan", value=108))["ok"])
        self.assertTrue((await self.request("setWater", value=201))["ok"])

    async def test_slider_and_roller_are_scoped_to_confirmed_device(self):
        self.product.model = const.ROBOROCK_QREVO_CURV
        self.current.update(water_box_mode=232)
        self.assertEqual((await self.request("status"))["hardware"]["waters"], [])
        self.send.return_value = [{"new_feature_info": 8, "new_feature_info_str": f"{1 << 106:x}"}]
        result = await self.request("capabilities")
        self.assertEqual(result["modes"], [])
        self.assertEqual(result["mopRoutes"], [])
        self.send.reset_mock()
        self.send.return_value = ["ok"]
        state = await self.request("status")
        self.assertEqual(state["water"], 232)
        self.assertEqual(state["hardware"]["waters"], [200, 221, 225, 230, 235, 240, 245, 250])
        self.assertFalse(state["hardware"]["presets"] or state["profileAllowed"])
        self.assertFalse((await self.request("setProfile", fan=102, water=202))["ok"])
        for code in (201, 202, 203, 222, 251):
            self.assertFalse((await self.request("setWater", value=code))["ok"])
        self.send.assert_not_awaited()
        self.assertTrue((await self.request("setWater", value=235))["ok"])
        self.assertEqual(self.send.await_args.args[1].params, [235])
        self.info.duid = "other"
        self.assertFalse((await self.request("setWater", value=235))["ok"])
        await self.driver.disconnect()
        self.assertIsNone(self.driver.reported)

    async def test_failed_capabilities_refresh_keeps_confirmed_slider_when_water_is_off(self):
        self.product.model = const.ROBOROCK_QREVO_CURV
        self.current.update(water_box_mode=200)
        self.send.return_value = [{"new_feature_info": 8, "new_feature_info_str": f"{1 << 106:x}"}]
        self.assertTrue((await self.request("capabilities"))["ok"])
        self.send.side_effect = [[], TimeoutError()]
        for _ in range(2):
            self.assertFalse((await self.request("capabilities"))["ok"])
            state = await self.request("status")
            self.assertEqual(state["hardware"]["waters"], [200, 221, 225, 230, 235, 240, 245, 250])
            self.assertFalse(state["hardware"]["presets"] or state["profileAllowed"])
        self.send.reset_mock(side_effect=True)
        self.send.return_value = ["ok"]
        self.assertFalse((await self.request("setWater", value=202))["ok"])
        self.assertFalse((await self.request("setProfile", fan=102, water=202))["ok"])
        self.send.assert_not_awaited()
        self.assertTrue((await self.request("setWater", value=235))["ok"])

    async def test_capabilities_cannot_cross_selection_of_same_model(self):
        self.product.model = const.ROBOROCK_QREVO_CURV
        self.current.update(water_box_mode=200)
        slider = [{"new_feature_info": 8, "new_feature_info_str": f"{1 << 106:x}"}]
        self.send.return_value = slider
        self.assertTrue((await self.request("capabilities"))["ok"])
        other = HomeDataDevice("other", "Тест", "key", "p", pv="1.0", fv="7.0")
        self.driver.devices.append(other)
        other_device = NS(**(vars(self.driver.device) | {"device_info": other, "open": AsyncMock()}))

        async def late_response(*args, **kwargs):
            with patch("driver.driver.Connection", return_value=other_device):
                await self.driver.select(1, ip="192.168.1.1")
            return slider

        self.send.side_effect = late_response
        self.assertFalse((await self.request("capabilities"))["ok"])
        self.assertIs(self.driver.device, other_device)
        self.send.side_effect = None
        self.send.return_value = []
        self.assertFalse((await self.request("capabilities"))["ok"])
        self.assertIsNone(self.driver.reported)
        self.assertFalse((await self.request("setWater", value=235))["ok"])

    async def test_stop_matches_last_robot_activity(self):
        """Additional reads and retries must never delay stopping."""
        for state, method in ((16,"stop_goto_target"), (4,"app_rc_stop"), (7,"app_rc_stop"), (5,"app_stop")):
            with self.subTest(state=state):
                self.current["state"] = state
                self.assertTrue((await self.request("status"))["ok"])
                self.send.reset_mock()
                self.read.reset_mock()
                self.assertTrue((await self.request("stop"))["ok"])
                self.read.assert_not_awaited()
                self.send.assert_awaited_once()
                self.assertIn(method, str(self.send.await_args))

    async def test_other_v1_station_uses_reported_dock_and_verified_action(self):
        self.product.model = const.ROBOROCK_SAROS_10R
        self.current.update(dock_type=7, dock_error_status=0)
        self.assertTrue((await self.request("status"))["hardware"]["wash"])
        self.read.side_effect = [[self.current], [self.current | {"state": 23}]]
        result = await self.request("writeCommand", name="APP_START_WASH", args={})
        self.assertTrue(result["ok"], result)
        self.send.assert_awaited_once()
        self.assertEqual(self.send.await_args.args[1].method, Command.APP_START_WASH)
        self.read.side_effect = [[self.current | {"dock_type": 1}]]
        self.assertFalse((await self.request("writeCommand", name="APP_START_WASH", args={}))["ok"])
        self.send.assert_awaited_once()
