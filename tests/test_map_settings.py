"""Test map operations with a mock SDK transport and no network."""

import json
import unittest
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from driver import map_settings as maps
from driver.driver import Command as C, Driver, PublicError, RoborockCategory, RpcChannel, S7, S8


MAP_TITLE = {"floor": 1, "title": "Main floor - 1"}
ROOM_TITLE = {"floor": 1, "room": 16, "title": "Main room"}
MAPS = [{"multi_map_count": 2, "map_info": [
    {"mapFlag": 1, "name": "Дом", "add_time": 1000, "private": "marker"},
    {"mapFlag": 2, "name": "Other", "add_time": 2000},
]}]
EMPTY = [{"multi_map_count": 0, "map_info": []}]


class MapSettingsTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.driver = Driver()
        self.driver.snapshot = (1, {16: ("Kitchen", "Комната 16"), 17: ("Hall", "Комната 17")})
        self.driver.map_selection = (1, "dummy")
        self.current = {"state": 8, "error_code": 0, "battery": 75, "in_cleaning": 0,
                        "map_status": 7, "map_present": 1, "lab_status": 3}
        self.read_status = AsyncMock(side_effect=lambda cmd: [self.current.copy()])
        local, mqtt = NS(name="local"), NS(name="mqtt")
        self.v1 = NS(
            status=NS(rpc_channel=RpcChannel(lambda: [local, mqtt], None)),
            maps=NS(rpc_channel=RpcChannel(lambda: [mqtt], None)),
            command=NS(send=self.read_status),
        )
        self.driver.device = NS(product=NS(model=S8, category=RoborockCategory.VACUUM),
                                device_info=NS(pv="1.0"), direct=False, v1_properties=self.v1)
        self.answers = {
            C.APP_GET_INIT_STATUS: [{"new_feature_info": 16384, "new_feature_info_str": "00004000"}],
            C.GET_MULTI_MAPS_LIST: deepcopy(MAPS),
            C.GET_OFFLINE_MAP_STATUS: [{"common_switch_status": 0, "private": "marker"}],
            C.GET_ROOM_MAPPING: [[16, "Kitchen"], [17, "Hall"]],
        }
        self.calls = []
        self.writes = []
        self.ack_only = self.timeout = False
        self.driver.control_check = AsyncMock(side_effect=lambda: self.calls.append("check"))
        self.enterContext(patch.object(RpcChannel, "_send_rpc", new=AsyncMock(side_effect=self.reply)))

    async def reply(self, channel, request, logger):
        method, params = request.method, request.params
        self.calls.append((channel.name, method, params))
        if method in self.answers:
            return deepcopy(self.answers[method])
        self.writes.append((method, params))
        if self.timeout:
            raise TimeoutError("marker")
        if self.ack_only:
            return ["ok"]
        if method == C.SET_LAB_STATUS:
            self.current["lab_status"] = params[0]["lab_status"]
        elif method == C.SET_OFFLINE_MAP_STATUS:
            self.answers[C.GET_OFFLINE_MAP_STATUS] = {"common_switch_status": params["status"]}
        elif method == C.NAME_MULTI_MAP:
            self.answers[C.GET_MULTI_MAPS_LIST][0]["map_info"][0]["name"] = params[0]["name"]
        elif method == C.NAME_SEGMENT:
            self.answers[C.GET_ROOM_MAPPING] = [[row["robotRoomId"], row["miRoomId"]] for row in params]
        else:
            raise AssertionError(method)
        return ["ok"]

    async def execute(self, command, args, *, cloud=False):
        return await maps.execute(self.driver, self.v1, command.name, args, cloud=cloud)

    async def blocked(self, command, args, *, cloud=False):
        with self.assertRaises(PublicError) as raised:
            await self.execute(command, args, cloud=cloud)
        self.assertNotIn("marker", str(raised.exception))
        self.assertEqual(self.writes, [])
        self.driver.control_check.assert_not_awaited()

    def empty_home(self):
        self.answers[C.GET_MULTI_MAPS_LIST] = deepcopy(EMPTY)
        self.current.update(lab_status=0, map_present=0, map_status=255)

    async def test_persistent_map_first_enable_only(self):
        self.empty_home()
        self.driver.device.product.model = S7
        self.assertEqual(await self.execute(C.SET_LAB_STATUS, {}), {"Сохранение карты": "Включено"})
        self.assertEqual(self.calls, [
            ("mqtt", C.GET_MULTI_MAPS_LIST, None), "check", ("local", C.SET_LAB_STATUS, [{"lab_status": 1}]),
        ])
        self.assertEqual(self.read_status.await_count, 2)
        self.driver.control_check.assert_awaited_once()

    async def test_never_replace_existing_map_or_multifloor_status(self):
        self.empty_home()
        for data in (MAPS, [{"map_info": []}], [{"multi_map_count": False, "map_info": []}],
                     [{"multi_map_count": 1, "map_info": []}], [], {}, None):
            self.answers[C.GET_MULTI_MAPS_LIST] = data
            await self.blocked(C.SET_LAB_STATUS, {})
        for change in ({"lab_status": 1}, {"lab_status": 2}, {"lab_status": 3}, {"lab_status": 4},
                       {"lab_status": False}, {"map_present": 1}, {"map_status": 3}, {"map_status": None}):
            self.empty_home()
            self.current.update(change)
            await self.blocked(C.SET_LAB_STATUS, {})

    async def test_offline_setting_requires_feature_and_readback(self):
        result = await self.execute(C.SET_OFFLINE_MAP_STATUS, {"enabled": 1})
        self.assertEqual(result, {"Локальная карта": "Включена"})
        self.assertEqual(self.calls, [
            ("local", C.APP_GET_INIT_STATUS, None),
            ("local", C.GET_OFFLINE_MAP_STATUS, None), "check",
            ("local", C.SET_OFFLINE_MAP_STATUS, {"status": 1}),
            ("local", C.GET_OFFLINE_MAP_STATUS, None),
        ])
        self.driver.control_check.assert_awaited_once()

    async def test_offline_setting_rejects_bad_current_state_or_missing_flag(self):
        for data in ([], 1, {"status": 0}, {"common_switch_status": False}, {"common_switch_status": 2},
                     {"common_switch_status": 1}, {"common_switch_status": 0, "commonSwitchStatus": 0}):
            self.answers[C.GET_OFFLINE_MAP_STATUS] = data
            await self.blocked(C.SET_OFFLINE_MAP_STATUS, {"enabled": 1})
        self.answers[C.APP_GET_INIT_STATUS] = [{"new_feature_info": 512}]
        self.answers[C.GET_OFFLINE_MAP_STATUS] = [{"common_switch_status": 0}]
        await self.blocked(C.SET_OFFLINE_MAP_STATUS, {"enabled": 1})

    async def test_map_rename_only_one_selected_floor_verifies_whole_list(self):
        result = await self.execute(C.NAME_MULTI_MAP, MAP_TITLE)
        self.assertEqual(result, {"Название карты": "Main floor - 1"})
        self.assertEqual(self.calls, [
            ("mqtt", C.GET_MULTI_MAPS_LIST, None), "check",
            ("local", C.NAME_MULTI_MAP, [{"length": 14, "multi_map": 1, "name": "Main floor - 1"}]),
            ("mqtt", C.GET_MULTI_MAPS_LIST, None),
        ])
        self.driver.control_check.assert_awaited_once()

    async def test_map_rename_requires_known_active_unambiguous_floor(self):
        await self.blocked(C.NAME_MULTI_MAP, dict(MAP_TITLE, floor=2))
        await self.blocked(C.NAME_MULTI_MAP, dict(MAP_TITLE, floor=3))
        await self.blocked(C.NAME_MULTI_MAP, dict(MAP_TITLE, title="OTHER"))
        for bad in ({"mapFlag": 2}, {"mapFlag": True}, {"name": None}, {"map_flag": 1}, {"add_time": -1}):
            data = deepcopy(MAPS)
            data[0]["map_info"][0].update(bad)
            self.answers[C.GET_MULTI_MAPS_LIST] = data
            await self.blocked(C.NAME_MULTI_MAP, MAP_TITLE)

    async def test_room_rename_preserves_complete_text_table_and_invalidates_old_selection(self):
        result = await self.execute(C.NAME_SEGMENT, ROOM_TITLE)
        self.assertEqual(result, {"Название комнаты": "Main room"})
        self.assertEqual(self.calls, [
            ("local", C.APP_GET_INIT_STATUS, None), ("local", C.GET_ROOM_MAPPING, None), "check",
            ("local", C.NAME_SEGMENT, [{"miRoomId": "Main room", "robotRoomId": 16},
                                       {"miRoomId": "Hall", "robotRoomId": 17}]),
            ("local", C.GET_ROOM_MAPPING, None),
        ])
        self.assertTrue(self.driver.rooms_stale)
        self.assertIsNone(self.driver.snapshot)
        self.assertIsNone(self.driver.map_selection)
        self.driver.control_check.assert_awaited_once()

    async def test_never_send_text_in_place_of_cloud_ids_or_assume_missing_tags(self):
        for rows in ([[16, "9"], [17, "5"]], [[16, 5], [17, 7]], [[16, "Kitchen", 2], [17, "Hall", 12]],
                     [[16, "Kitchen"], [17, "0"]], [[16, "Kitchen"], [17, ""]], [[16, "Hall"], [17, "Hall"]],
                     [[16, "Kitchen"], [16, "Bedroom"]], [[16, "Kitchen"]], [], [16, "Kitchen"]):
            with self.subTest(rows=rows):
                self.answers[C.GET_ROOM_MAPPING] = rows
                self.driver.snapshot = (1, {16: ("Kitchen", "Комната 16"), 17: ("Hall", "Комната 17")})
                if rows and isinstance(rows[0], list) and len(rows) == 2:
                    self.driver.snapshot = (1, {r[0]: (str(r[1]), "Имя") for r in rows})
                await self.blocked(C.NAME_SEGMENT, ROOM_TITLE)

    async def test_rename_rejects_stale_rooms_names_and_inconsistent_flags(self):
        await self.blocked(C.NAME_SEGMENT, dict(ROOM_TITLE, title="hall"))
        await self.blocked(C.NAME_SEGMENT, dict(ROOM_TITLE, floor=2))
        await self.blocked(C.NAME_SEGMENT, dict(ROOM_TITLE, room=21))
        self.answers[C.GET_ROOM_MAPPING][0][1] = "Changed"
        await self.blocked(C.NAME_SEGMENT, ROOM_TITLE)
        self.answers[C.GET_ROOM_MAPPING][0][1] = "Kitchen"
        self.current.update(map_status=5)
        await self.blocked(C.NAME_SEGMENT, ROOM_TITLE)
        self.current.update(map_status=7)
        self.driver.rooms_stale = True
        await self.blocked(C.NAME_SEGMENT, ROOM_TITLE)
        self.driver.rooms_stale = False
        self.answers[C.APP_GET_INIT_STATUS] = [{"new_feature_info": 512}]
        await self.blocked(C.NAME_SEGMENT, ROOM_TITLE)

    async def test_bad_arguments_direct_ip_and_disabled_writes_fail_before_any_request(self):
        for bad in ("", " ", " name", "name ", "name\n", "Кухня", "Bad/Name", "A"*25, 123, None, False):
            await self.blocked(C.NAME_MULTI_MAP, dict(MAP_TITLE, title=bad))
        for bad in ("4", "A"*24, "---"):
            await self.blocked(C.NAME_SEGMENT, dict(ROOM_TITLE, title=bad))
        for cmd, args in ((C.SET_LAB_STATUS, {"enabled": 0}), (C.SET_OFFLINE_MAP_STATUS, {"enabled": True}),
                          (C.NAME_SEGMENT, dict(ROOM_TITLE, floor=False)), (C.NAME_MULTI_MAP, {"floor": 1}),
                          (C.DEL_MAP, {}), (C.NAME_SEGMENT, dict(ROOM_TITLE, room=0))):
            await self.blocked(cmd, args)
        self.driver.device.direct = True
        await self.blocked(C.NAME_MULTI_MAP, MAP_TITLE)
        await self.blocked(C.SET_LAB_STATUS, {})
        await self.blocked(C.SET_OFFLINE_MAP_STATUS, {"enabled": 1}, cloud=True)
        self.driver.status_stale = True
        await self.blocked(C.NAME_SEGMENT, ROOM_TITLE)
        self.assertEqual(self.calls, [])
        self.read_status.assert_not_awaited()

    async def test_incomplete_cleaning_and_robot_error_block_writes(self):
        for change in ({"state": 5}, {"error_code": 1}, {"state": 8, "in_cleaning": 1}, {"in_cleaning": False}):
            self.current.update(state=8, error_code=0, in_cleaning=0)
            self.current.update(change)
            await self.blocked(C.NAME_MULTI_MAP, MAP_TITLE)
            await self.blocked(C.NAME_SEGMENT, ROOM_TITLE)
            await self.blocked(C.SET_OFFLINE_MAP_STATUS, {"enabled": 1})

    async def test_no_retry_after_transport_failure_or_matching_ack_with_unchanged_data(self):
        for lost in (True, False):
            for command, args in ((C.NAME_MULTI_MAP, MAP_TITLE), (C.SET_OFFLINE_MAP_STATUS, {"enabled": 1}),
                                  (C.SET_LAB_STATUS, {}), (C.NAME_SEGMENT, ROOM_TITLE)):
                with self.subTest(lost=lost, command=command):
                    self.current.update(lab_status=3, map_present=1, map_status=7)
                    self.answers[C.GET_MULTI_MAPS_LIST] = deepcopy(MAPS)
                    self.driver.rooms_stale = False
                    self.driver.snapshot = (1, {16: ("Kitchen", "Комната 16"), 17: ("Hall", "Комната 17")})
                    if command == C.SET_LAB_STATUS:
                        self.empty_home()
                    self.writes.clear()
                    self.driver.control_check.reset_mock()
                    self.timeout = lost
                    self.ack_only = not lost
                    with self.assertRaisesRegex(PublicError, "подтвердить изменение карты"):
                        await self.execute(command, args, cloud=True)
                    self.assertEqual(len(self.writes), 1)
                    self.driver.control_check.assert_awaited_once()

    async def test_switch_during_confirmation_blocks_success(self):
        self.read_status.side_effect = [[self.current], [dict(self.current, map_status=11)]]
        with self.assertRaisesRegex(PublicError, "подтвердить изменение карты"):
            await self.execute(C.NAME_MULTI_MAP, MAP_TITLE)
        self.assertEqual(len(self.writes), 1)

    async def test_native_dispatch_preserves_user_entered_title_and_requires_permission(self):
        async def submit(title):
            self.driver.last.clear()
            return await self.driver.process(json.dumps({
                "op": "writeCommand", "name": "NAME_MULTI_MAP", "args": {"floor": 1, "title": title},
            }).encode())

        title = "West  Wing - 12345678901"
        self.assertEqual(len(title), 24)
        permission = self.driver.control_check
        self.driver.control_check = None
        self.assertFalse((await submit(title))["ok"])
        self.driver.control_check = permission
        for invalid in (" West", "East ", f"{title}X", "Север", "West\n", 1, True):
            self.assertFalse((await submit(invalid))["ok"])
        self.assertFalse(self.calls)
        self.assertEqual(await submit(title), {"ok": True, "details": {"Название карты": title}})
        self.assertEqual(self.writes, [(C.NAME_MULTI_MAP, [{"length": 24, "multi_map": 1, "name": title}])])
        permission.assert_awaited_once()
