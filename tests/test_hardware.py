"""Derive UI hints from one status snapshot without a network or account."""

import json
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from roborock.device_features import RoborockDockFeatures

from driver.advanced import hardware_hints
from driver.driver import Command, Driver, RoborockCategory, S8


NONE = dict(collect=False, wash=False, dry=False, docked=False, collecting=False,
            washing=False, drying=False, roomNames=False, mopRoute=None)
CURRENT = {"state": 8, "error_code": 0, "battery": 71, "in_cleaning": 0, "map_status": 7,
           "map_present": 1, "lab_status": 3, "dock_type": 7, "dock_error_status": 0}
ROOMS = {16: ("Dining room", "Комната 16"), 17: ("Hall", "Комната 17")}


class HardwareTest(unittest.IsolatedAsyncioTestCase):
    def test_station_capabilities_do_not_follow_product_name(self):
        for dock_type, expected in ((0, (False, False, False)), (1, (True, False, False)),
                                    (2, (False, True, False)), (3, (True, True, False)),
                                    (5, (True, False, False)), (7, (True, True, True))):
            with self.subTest(dock_type=dock_type):
                result = hardware_hints(dict(CURRENT, dock_type=dock_type), {})
                self.assertEqual((result["collect"], result["wash"], result["dry"]), expected)
                self.assertTrue(result["docked"])
                self.assertFalse(any(result[k] for k in ("collecting", "washing", "drying")))

    def test_dss_low_bits_select_am_variant(self):
        for dss, expected in ((None, None), (6, True), (7, False)):
            with patch.object(RoborockDockFeatures, "from_dock_type",
                              wraps=RoborockDockFeatures.from_dock_type) as detect:
                hardware_hints(dict(CURRENT, dss=dss), {})
                detect.assert_called_once()
                self.assertIs(detect.call_args.args[1], expected)

    def test_station_activity_and_physical_presence(self):
        for state, drying, expected in (
            (8, 1, {"docked", "drying"}), (100, 0, {"docked"}), (22, 0, {"docked", "collecting"}),
            (23, 0, {"docked", "washing"}), (25, 0, {"docked", "washing"}),
            (8, True, {"docked"}), (8, 2, {"docked"}), (26, 0, set()), (15, 0, set()), (3, 1, set()),
        ):
            result = hardware_hints(dict(CURRENT, state=state, dry_status=drying), {})
            self.assertEqual({k for k in ("docked", "collecting", "washing", "drying") if result[k]}, expected)
        self.assertFalse(hardware_hints(dict(CURRENT, state=22, dock_type=2), {})["collecting"])
        self.assertFalse(hardware_hints(dict(CURRENT, state=23, dock_type=1), {})["washing"])
        self.assertFalse(hardware_hints(dict(CURRENT, dry_status=1, dock_type=3), {})["drying"])

    def test_bad_station_data_hides_only_station(self):
        for bad in ({"dock_type": None}, {"dock_type": True}, {"dock_type": 4}, {"dock_type": -9999},
                    {"dock_type": "7"}, {"dss": False}, {"dss": 2**32}, {"dss": -1},
                    {"dock_error_status": 34}, {"dock_error_status": False}):
            self.assertEqual(hardware_hints(dict(CURRENT, mop_mode=300) | bad, ROOMS),
                             dict(NONE, roomNames=True, mopRoute=300))

    def test_error_offline_and_unknown_state_hide_all(self):
        for bad in (None, {}, [CURRENT]):
            self.assertEqual(hardware_hints(bad, {}), NONE)
        for bad in ({"state": 0}, {"state": 9}, {"state": 12}, {"state": 101}, {"state": True},
                    {"state": 65000}, {"state": "8"}, {"error_code": 1}, {"error_code": False}):
            self.assertEqual(hardware_hints(dict(CURRENT, mop_mode=301) | bad, ROOMS), NONE)

    def test_room_name_hint_requires_all_names_and_active_segmented_map(self):
        self.assertTrue(hardware_hints(CURRENT, ROOMS)["roomNames"])
        for bad in ({}, {16: ("12345", "Кухня")}, {16: ("0", "Hall")}, {16: ("None", "Hall")},
                    {16: ("Hall", "Hall"), 17: ("HALL", "HALL")}, {16: ("Hall ", "Hall")},
                    {16: ("Kitchen", "Кухня"), 17: ("21", "Зал")}, {16: ("A"*24, "Зал")},
                    {16: ("Кухня", "Кухня")}, {False: ("Hall", "Hall")}, {16: ()}, {16: (None, "Зал")}):
            self.assertIs(hardware_hints(CURRENT, bad)["roomNames"], False)
        for bad in ({"map_status": 5}, {"map_status": 255}, {"map_present": 0}, {"lab_status": 0}):
            self.assertFalse(hardware_hints(CURRENT | bad, ROOMS)["roomNames"])

    def test_only_confirmed_standard_mop_routes(self):
        for route in (300, 301, 303, 304, 305):
            self.assertEqual(hardware_hints(dict(CURRENT, mop_mode=route), {})["mopRoute"], route)
        for route in (302, 306, 999, None, "300", False, 300.0):
            self.assertIsNone(hardware_hints(dict(CURRENT, mop_mode=route), {})["mopRoute"])

    async def test_native_reply_uses_only_cached_rooms_and_one_existing_status_read(self):
        driver = Driver()
        driver.snapshot = (1, ROOMS)
        driver.room_time = time.monotonic()
        send = AsyncMock(return_value=[dict(CURRENT, mop_mode=303, private="marker")])
        robot = NS(command=NS(send=send), rooms=NS(refresh=AsyncMock()))
        driver.device = NS(device_info=NS(pv="1.0", duid="fake-id", fv="7.0"),
                           product=NS(model=S8, category=RoborockCategory.VACUUM),
                           direct=False, is_local_connected=True, prepare_local=AsyncMock(), v1_properties=robot)
        reply = await driver.process(b'{"op":"status"}')
        self.assertTrue(reply["ok"], reply)
        hints = json.loads(json.dumps(reply))["hardware"]
        self.assertEqual(hints, dict(NONE, collect=True, wash=True, dry=True, docked=True, roomNames=True, mopRoute=303,
                                     protocol="v1", knownModel=True, fans=[], waters=[], carpetLift=3, generatedRooms=[],
                                     map=True, roomCleaning=True, presets=False, settings=True,
                                     history=True, maintenance=True))
        self.assertTrue(all(type(value) is bool for key, value in hints.items()
                            if key not in {"mopRoute", "protocol", "carpetLift", "fans", "waters", "generatedRooms"}))
        send.assert_awaited_once_with(Command.GET_STATUS)
        robot.rooms.refresh.assert_not_awaited()
        driver.rooms_stale = True
        robot.rooms.refresh.side_effect = TimeoutError()
        stale = await driver.status(robot)
        self.assertFalse(stale["hardware"]["roomNames"])
