"""Test the catalog, session, selection and writes with real transports strictly disabled."""
import base64
import json
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

import aiohttp
from driver import catalog, equipment
from driver.driver import Command as C, Driver, RpcChannel, RoborockCategory, S8, cloud_session
from driver.geometry import Grid


class CommandTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.driver = Driver()
        self.status = dict(state=3, map_status=3, in_cleaning=0, battery=100, error_code=0)
        self.v1 = NS(status=NS(rpc_channel=RpcChannel(lambda: [NS(name="local")], None)),
                     command=NS(send=AsyncMock(side_effect=lambda cmd: [self.status])))
        self.device = self.driver.device = NS(device_info=NS(pv="1.0", duid="robot", fv="7.0"),
            product=NS(model=S8, category=RoborockCategory.VACUUM), direct=False,
            is_local_connected=True, v1_properties=self.v1, close=AsyncMock())
        self.driver.control_check = AsyncMock()
        self.sent = []
        self.table = []
        self.responses = {}
        self.enterContext(patch.object(RpcChannel, "_send_rpc", new=AsyncMock(side_effect=self.reply)))
        self.client = NS(get_scenes=AsyncMock(return_value=[NS(id=2100, name="Кухня")]),
                         execute_scene=AsyncMock(), set_silent_ota=AsyncMock(),
                         get_firmware_info=AsyncMock(return_value=NS(current_version="7", version="8", updatable=True)),
                         get_schedules=AsyncMock(return_value=[NS(cron="0 9 * * *", enabled=True)]))
        self.driver.user = NS(username="test", base_url="https://api.roborock.com", user_data=NS())
        self.driver.session = NS(_retry_connection=False)
        self.enterContext(patch.object(equipment, "RoborockApiClient", return_value=self.client))

    async def reply(self, channel, request, logger):
        method, params = request.method, request.params
        self.sent.append((method, params))
        if method == C.GET_TIMER:
            return json.loads(json.dumps(self.table))
        if method == C.SET_TIMER:
            uid, job = params[0]
            self.table.append([uid, "on", job])
        if method == C.UPD_TIMER:
            self.table[0][1] = params[1]
        if method == C.DEL_TIMER:
            self.table.clear()
        if method == C.GET_TIMER_DETAIL:
            return self.table
        return self.responses.get(method, ["ok"])

    async def request(self, name, args=None, *, op=None, **extra):
        self.driver.last.clear()
        op = op or ("writeCommand" if catalog.SPECS[name]["write"] else "readCommand")
        return await self.driver.process(json.dumps(dict(op=op, name=name, args=args or {}, **extra)).encode())

    async def test_no_generic_rpc_and_no_read_to_write_confusion(self):
        for name, spec in catalog.SPECS.items():
            fields = spec.get("fields", {})
            valid = {key: ("Home" if s[1] == "text" else s[1] if len(s)==3 else int(next(iter(s[1]))))
                     for key, s in fields.items()}
            self.assertTrue(catalog.valid(spec, spec["write"], valid), name)
            self.assertFalse(catalog.valid(spec, spec["write"], valid | {"url": 0}))
            for key in fields:
                self.assertFalse(catalog.valid(spec, spec["write"], valid | {key: True}))
                self.assertFalse(catalog.valid(spec, spec["write"], valid | {key: 2**64}))
            opposite = "readCommand" if spec["write"] else "writeCommand"
            self.assertFalse((await self.request(name,valid,op=opposite))["ok"])
        for method in set(c.name for c in C) - catalog.SPECS.keys():
            for op in ("readCommand", "writeCommand"):
                self.assertFalse((await self.request(method, op=op))["ok"])
        self.assertFalse((await self.request("GET_TIMER", cloud=True))["ok"])
        self.assertFalse((await self.request("APP_DELETE_WIFI", op="writeCommand"))["ok"])
        self.assertFalse(self.sent)
        self.driver.control_check.assert_not_awaited()

    async def test_untrusted_raw_fields_never_reach_webview(self):
        for name in equipment.PROBES:
            self.responses[C[name]] = [dict(clean_area=12_500_000, token="secret", status=1)]
            result = await self.request(name)
            self.assertEqual(result["details"], {"Статус":1, "Площадь, м²":"12,5"})
            self.assertNotIn("secret", str(result))
        self.responses[C.APP_GET_ROBOT_SETTING] = [{"common_switch_status":1}]
        self.assertTrue((await self.request("APP_GET_ROBOT_SETTING", {"setting":0}))["ok"])
        self.assertEqual(self.sent[-1][1], {"name":"identify_room_status"})

    async def test_local_diagnostics_do_not_use_mqtt(self):
        names = ("GET_SERIAL_NUMBER", "GET_TESTID", "GET_WASH_DEBUG_PARAMS")
        for connected in (False, True):
            self.device.is_local_connected = connected
            self.v1.status.rpc_channel = RpcChannel(lambda: [NS(name="mqtt")], None)
            for name in names:
                self.assertFalse((await self.request(name))["ok"])
        self.assertFalse(self.sent)

    async def test_identifiers_are_masked_in_driver(self):
        for name, field in (("GET_SERIAL_NUMBER", "serial_number"), ("GET_TESTID", "testid")):
            for raw in (["ABCDEF1234"], [{field: "ABCDEF1234", "token": "private"}]):
                self.responses[C[name]] = raw
                result = await self.request(name)
                self.assertEqual(list(result["details"].values()), ["•••• 1234"])
                self.assertNotIn("ABCDEF", str(result))
                self.assertNotIn("private", str(result))
            for raw in (["1234"], ["ABCDEF1234\n"], ["A"*65], [{"token":"ABCDEF1234"}], [True]):
                self.responses[C[name]] = raw
                self.assertFalse((await self.request(name))["ok"])
        self.driver.control_check.assert_not_awaited()

    async def test_wash_diagnostics_require_wash_dock_and_filter_data(self):
        self.responses[C.GET_STATUS] = [{"dock_type": 1}]
        self.assertFalse((await self.request("GET_WASH_DEBUG_PARAMS"))["ok"])
        self.assertEqual([x[0] for x in self.sent], [C.GET_STATUS])
        self.responses[C.GET_STATUS] = [{"dock_type": 7}]
        self.responses[C.GET_WASH_DEBUG_PARAMS] = [{"status": 1, "key": "private", "debug": 5}]
        self.assertEqual((await self.request("GET_WASH_DEBUG_PARAMS"))["details"], {"Статус": 1})
        self.driver.control_check.assert_not_awaited()

    async def test_timer_create_recheck_toggle_delete_and_foreign_change(self):
        task = {"days":8, "hour":9, "minute":30}
        self.assertFalse((await self.request("SET_TIMER", task))["ok"])
        self.status.update(fan_power=102, water_box_mode=202, mop_mode=300)
        self.assertTrue((await self.request("SET_TIMER", task))["ok"])
        self.assertEqual(self.table[0][2][0], "30 9 * * 1,2,3,4,5")
        self.assertEqual(self.table[0][2][1][1]["segments"], "0")
        self.assertFalse((await self.request("SET_TIMER", task))["ok"])

        async def choice():
            return {"choice": int(next(iter((await self.request("GET_TIMER"))["details"])))}

        self.assertTrue((await self.request("GET_TIMER_DETAIL", await choice()))["ok"])
        previous = await choice()
        self.table[0][2][0] = "45 9 * * *"
        self.assertFalse((await self.request("DEL_TIMER", previous))["ok"])
        self.assertTrue((await self.request("UPD_TIMER", await choice() | {"enabled":0}))["ok"])
        self.assertEqual(self.table[0][1], "off")
        self.assertTrue((await self.request("DEL_TIMER", await choice()))["ok"])
        self.assertEqual(self.driver.control_check.await_count, 3)
        self.assertFalse(self.table)

    async def test_scene_single_use_and_remote_authorization(self):
        async def choice():
            info = await self.request("get_scenes")
            return dict(choice=int(next(iter(info["details"]))))

        first = await choice()
        self.assertFalse((await self.request("execute_scene", first))["ok"])
        self.client.get_scenes.return_value[0].name = "Новый"
        self.assertFalse((await self.request("execute_scene", first, cloud=True))["ok"])
        entry = await choice()
        self.assertTrue((await self.request("execute_scene", entry, cloud=True))["ok"])
        self.assertFalse((await self.request("execute_scene", entry, cloud=True))["ok"])
        self.client.execute_scene.assert_awaited_once_with(self.driver.user.user_data, 2100)
        self.driver.control_check.assert_awaited_once()
        self.device.direct = True
        self.assertFalse((await self.request("get_scenes"))["ok"])
        await self.driver.disconnect()
        self.assertFalse(self.driver.choices)

    async def test_firmware_and_web_settings(self):
        self.assertTrue((await self.request("get_schedules"))["ok"])
        self.assertTrue((await self.request("get_firmware_info"))["ok"])
        for allow in (False, True):
            ok = await self.request("set_silent_ota", {"enabled":0}, cloud=allow)
            self.assertEqual(allow,ok["ok"])
        self.client.set_silent_ota.assert_awaited_once_with(self.driver.user.user_data, "robot", False)

    async def test_dropped_put_is_not_sent_twice(self):
        async with cloud_session() as session:
            with patch.object(aiohttp.TCPConnector, "connect", new=AsyncMock(
                    side_effect=aiohttp.ServerDisconnectedError())) as connect:
                with self.assertRaises(aiohttp.ServerDisconnectedError):
                    await session.put("https://api.roborock.com/test")
                connect.assert_awaited_once()

    async def test_manual_driving_only_local_short_and_fresh(self):
        self.device.is_local_connected=False
        self.assertFalse((await self.request("APP_RC_START", cloud=True))["ok"])
        self.device.is_local_connected=True
        self.assertTrue((await self.request("APP_RC_START"))["ok"])
        self.status["state"]=7
        self.assertTrue((await self.request("APP_RC_MOVE", {"step":0}))["ok"])
        self.assertEqual(self.sent[-1][1], [dict(velocity=0.1, omega=0, duration=500, seqnum=1)])
        self.driver.choices["manual"]-=61
        self.assertFalse((await self.request("APP_RC_MOVE", {"step":0}))["ok"])
        for name in ("APP_RC_STOP","APP_RC_END"):
            self.assertTrue((await self.request(name))["ok"])
        self.assertFalse((await self.request("APP_RC_MOVE", {"step":0}))["ok"])

    async def test_go_to_requires_confirmed_clear_floor_and_current_token(self):
        grid = Grid(100, 110, 30, 20, 1, b"test")
        frame = dict(width=30, height=20, walls=[], dry=[], forbidden=[],
                     cells=base64.b64encode(bytes([7]*600)).decode())
        self.driver.map_snapshot=AsyncMock(return_value=(None,frame,grid,self.status))
        token = "b"*32
        body = dict(op="goTo", floor=0, passes=1, zone=[5,4,25,16], mapId=token, scope="zone", rooms=[])
        for walls, expected in (([[[14, 8],[15, 15]]],False),([],True)):
            frame["walls"]=walls
            self.driver.map_selection = (token,0,grid)
            self.driver.last.clear()
            self.assertEqual((await self.driver.process(json.dumps(body).encode()))["ok"], expected)
        self.driver.last.clear()
        self.assertFalse((await self.driver.process(json.dumps(body).encode()))["ok"])
        self.assertEqual(self.sent, [(C.APP_GOTO_TARGET,[5750,6000])])
        self.driver.control_check.assert_awaited_once()
