"""Test V1 offline with simulated firmware and dock responses."""

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call, patch

from roborock import RoborockCommand as C

from driver import advanced as module
from driver.connection import PublicError
from driver.driver import Driver, RoborockCategory, RpcChannel


TIMES = {"start_hour": 23, "start_minute": 15, "end_hour": 6, "end_minute": 45}
TIMER = dict(TIMES, enabled=1)
ACTIONS = {"resume": 1, "vol": 1, "led": 0, "dust": 0, "dry": 1}
DOCKED = {"state": 8, "error_code": 0, "dock_type": 7, "dock_error_status": 0, "dry_status": 0}
CARPET = {"enable": 0, "stall_time": 9, "current_low": 395, "current_high": 501, "current_integral": 460}
FLAGS = {setting.feature for setting in module.SETTINGS.values() if setting.feature} | {
    "is_support_custom_dnd", "is_supported_valley_electricity",
}


class AdvancedTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.v1 = object()
        self.send = AsyncMock()
        self.driver = SimpleNamespace(
            device=SimpleNamespace(product=SimpleNamespace(model="roborock.vacuum.a51"), direct=False),
            read_status=AsyncMock(return_value=DOCKED.copy()), one_command=AsyncMock(),
            single_channel=Mock(return_value=SimpleNamespace(send_command=self.send)),
            firmware_features=Mock(return_value=FLAGS),
        )

    def replies(self, query, *data):
        responses = iter(data)

        async def send(command):
            if command == C.APP_GET_INIT_STATUS:
                return [{"new_feature_info": 512}]
            self.assertEqual(command, query)
            reply = next(responses)
            if isinstance(reply, Exception):
                raise reply
            return reply

        self.send.reset_mock()
        self.driver.one_command.reset_mock()
        self.send.side_effect = send

    async def execute(self, command, args=None, *, cloud=False):
        return await module.execute(self.driver, self.v1, command.name, args or {}, cloud=cloud)

    async def test_switches_require_matching_read_and_write_exact_format(self):
        switches = (
            (C.GET_CHILD_LOCK_STATUS, C.SET_CHILD_LOCK_STATUS, "lock_status"),
            (C.GET_FLOW_LED_STATUS, C.SET_FLOW_LED_STATUS, "status"),
            (C.GET_COLLISION_AVOID_STATUS, C.SET_COLLISION_AVOID_STATUS, "status"),
            (C.APP_GET_CARPET_DEEP_CLEAN_STATUS, C.APP_SET_CARPET_DEEP_CLEAN_STATUS, "status"),
            (C.GET_IDENTIFY_FURNITURE_STATUS, C.SET_IDENTIFY_FURNITURE_STATUS, "status"),
            (C.GET_IDENTIFY_GROUND_MATERIAL_STATUS, C.SET_IDENTIFY_GROUND_MATERIAL_STATUS, "status"),
            (C.GET_CLEAN_FOLLOW_GROUND_MATERIAL_STATUS, C.SET_CLEAN_FOLLOW_GROUND_MATERIAL_STATUS, "status"),
            (C.GET_MAP_BEAUTIFICATION_STATUS, C.SET_MAP_BEAUTIFICATION_STATUS, "status"),
            (C.GET_DUST_COLLECTION_SWITCH_STATUS, C.SET_DUST_COLLECTION_SWITCH_STATUS, "status"),
            (C.GET_DUST_COLLECTION_MODE, C.SET_DUST_COLLECTION_MODE, "mode"),
            (C.GET_WASH_TOWEL_MODE, C.SET_WASH_TOWEL_MODE, "wash_mode"),
            (C.APP_GET_DRYER_SETTING, C.APP_SET_DRYER_SETTING, "status"),
            (C.GET_AUTO_DELIVERY_CLEANING_FLUID, C.SET_AUTO_DELIVERY_CLEANING_FLUID, "status"),
            (C.GET_STRETCH_TAG_STATUS, C.SET_STRETCH_TAG_STATUS, "status"),
            (C.GET_RIGHT_BRUSH_STRETCH_STATUS, C.SET_RIGHT_BRUSH_STRETCH_STATUS, "status"),
            (C.GET_DIRTY_OBJECT_DETECT_STATUS, C.SET_DIRTY_OBJECT_DETECT_STATUS, "status"),
            (C.GET_GAP_DEEP_CLEAN_STATUS, C.SET_GAP_DEEP_CLEAN_STATUS, "status"),
            (C.GET_PET_SUPPLIES_DEEP_CLEAN_STATUS, C.SET_PET_SUPPLIES_DEEP_CLEAN_STATUS, "status"),
        )
        for read, write, key in switches:
            with self.subTest(read=read):
                self.replies(read, [{key: 0, "private": "marker"}])
                self.assertNotIn("marker", str(await self.execute(read)))
                self.driver.one_command.assert_not_awaited()
                self.replies(read, [{key: 0}], {key: 1, "private": "marker"})
                self.assertNotIn("marker", str(await self.execute(write, {"value": 1})))
                self.driver.one_command.assert_awaited_once_with(self.v1, write, {key: 1}, cloud=False)
                self.assertEqual(self.send.await_args_list[-2:], [call(read), call(read)])

    async def test_sound_and_lights_use_single_value_lists(self):
        for read, write, value in ((C.GET_SOUND_VOLUME, C.CHANGE_SOUND_VOLUME, 92),
                                   (C.GET_LED_STATUS, C.SET_LED_STATUS, 1)):
            self.replies(read, [0], [value])
            await self.execute(write, {"value": value}, cloud=True)
            self.driver.single_channel.assert_called_with(self.v1, cloud=True)
            self.driver.one_command.assert_awaited_once_with(self.v1, write, [value], cloud=True)
        self.replies(C.GET_SOUND_VOLUME, [76])
        self.assertEqual((await self.execute(C.TEST_SOUND_VOLUME))["Громкость"], "76 %")
        self.driver.one_command.assert_awaited_once_with(self.v1, C.TEST_SOUND_VOLUME, None, cloud=False)
        self.replies(C.GET_LED_STATUS, 1)
        with self.assertRaises(PublicError):
            await self.execute(C.SET_LED_STATUS, {"value": 0})
        self.driver.one_command.assert_not_awaited()

    async def test_read_only_fields_and_private_data(self):
        self.driver.device.direct = True
        self.driver.read_status.return_value["dock_type"] = 29
        for query, source, expected in (
            (C.GET_CURRENT_SOUND, {"sid_in_use": 122, "language": "en", "location": "de"},
             {"Номер пакета": 122, "Язык": "en"}),
            (C.GET_CURRENT_SOUND, {"sid_in_use": 5, "language": "не язык"}, {"Номер пакета": 5}),
            (C.GET_SOUND_PROGRESS, {"progress": 64, "state": 1, "error": 0},
             {"Установлено": "64 %", "Код состояния": 1, "Код ошибки": 0}),
            (C.GET_WASH_WATER_TEMPERATURE, {"wash_water_temperature": 2}, {"Уровень нагрева воды": 2}),
            (C.GET_HANDLE_LEAK_WATER_STATUS, {"status": 1}, {"Обнаружение протечек": "Вкл."}),
            (C.GET_AP_MIC_LED_STATUS, {"status": 0}, {"Индикатор голосового управления": "Выкл."}),
        ):
            with self.subTest(query=query):
                self.replies(query, [dict(source, token="marker")])
                self.assertEqual(await self.execute(query), expected)
                self.driver.single_channel.assert_called_with(self.v1, cloud=False)
                self.driver.one_command.assert_not_awaited()

    async def test_carpet_boost_preserves_device_thresholds_and_rejects_unknown_shapes(self):
        expected = dict(CARPET, enable=1)
        self.replies(C.GET_CARPET_MODE, [CARPET], expected)
        await self.execute(C.SET_CARPET_MODE, {"value": 1})
        self.driver.one_command.assert_awaited_once_with(self.v1, C.SET_CARPET_MODE, [expected], cloud=False)
        for bad in ({"enable": 1}, dict(CARPET, extra=5), dict(CARPET, stall_time=True),
                    dict(CARPET, current_low=-1), dict(CARPET, current_integral="450")):
            with self.subTest(bad=bad):
                self.replies(C.GET_CARPET_MODE, bad)
                with self.assertRaises(PublicError):
                    await self.execute(C.SET_CARPET_MODE, {"value": 1})
                self.driver.one_command.assert_not_awaited()
        self.replies(C.GET_CARPET_MODE, CARPET, dict(expected, stall_time=10))
        with self.assertRaisesRegex(PublicError, "подтвердить результат"):
            await self.execute(C.SET_CARPET_MODE, {"value": 1})
        self.driver.one_command.assert_awaited_once()

    async def test_carpet_lift_is_model_specific(self):
        for model, lift in (("roborock.vacuum.a15", 1), ("roborock.vacuum.a51", 3)):
            self.driver.device.product.model = model
            self.replies(C.GET_CARPET_CLEAN_MODE, {"carpet_clean_mode": 0}, [{"carpet_clean_mode": lift}])
            result = await self.execute(C.SET_CARPET_CLEAN_MODE, {"value": 1})
            self.assertEqual(result["Ковры при влажной уборке"], "Поднимать салфетку")
            self.driver.one_command.assert_awaited_once_with(
                self.v1, C.SET_CARPET_CLEAN_MODE, {"carpet_clean_mode": lift}, cloud=False)
            self.replies(C.GET_CARPET_CLEAN_MODE, {"carpet_clean_mode": 4 - lift})
            with self.assertRaises(PublicError):
                await self.execute(C.SET_CARPET_CLEAN_MODE, {"value": 0})
            self.driver.one_command.assert_not_awaited()

    async def test_two_level_collision_avoidance_does_not_accept_binary_controls(self):
        self.driver.firmware_features.return_value = {"is_two_gears_no_collision_supported"}
        self.replies(C.GET_COLLISION_AVOID_STATUS, {"status": 1})
        with self.assertRaises(PublicError):
            await self.execute(C.SET_COLLISION_AVOID_STATUS, {"value": 1})
        self.driver.one_command.assert_not_awaited()
        self.replies(C.GET_COLLISION_AVOID_STATUS, {"status": 1}, {"status": 2})
        result = await self.execute(C.SET_COLLISION_AVOID_STATUS, {"value": 3})
        self.assertEqual(result["Объезд препятствий"], "Меньше касаний")
        self.driver.one_command.assert_awaited_once_with(
            self.v1, C.SET_COLLISION_AVOID_STATUS, {"status": 2}, cloud=False)

    async def test_timers_cross_midnight_and_close_without_parameters(self):
        for read, write, close in (
            (C.GET_DND_TIMER, C.SET_DND_TIMER, C.CLOSE_DND_TIMER),
            (C.GET_VALLEY_ELECTRICITY_TIMER, C.SET_VALLEY_ELECTRICITY_TIMER, C.CLOSE_VALLEY_ELECTRICITY_TIMER),
        ):
            self.replies(read, {"enabled": 0}, [TIMER])
            result = await self.execute(write, TIMES)
            self.assertEqual((result["Начало"], result["Конец"]), ("23:15", "06:45"))
            self.driver.one_command.assert_awaited_once_with(self.v1, write, [23, 15, 6, 45], cloud=False)
            self.replies(read, TIMER, [{"enabled": 0}])
            self.assertEqual(await self.execute(close), {"Режим": "Выкл."})
            self.driver.one_command.assert_awaited_once_with(self.v1, close, None, cloud=False)
            self.replies(read, TIMER)
            with self.assertRaises(PublicError):
                await self.execute(write, dict(TIMES, end_hour=23, end_minute=15))
            self.driver.one_command.assert_not_awaited()

    async def test_dnd_actions_need_complete_matching_schema(self):
        current = dict(TIMER, actions=dict(ACTIONS, vol=0))
        self.replies(C.GET_DND_TIMER, current, dict(TIMER, actions=ACTIONS))
        result = await self.execute(C.SET_DND_TIMER_ACTIONS, ACTIONS)
        self.assertEqual(result["Убавить громкость"], "Вкл.")
        self.driver.one_command.assert_awaited_once_with(self.v1, C.SET_DND_TIMER_ACTIONS, ACTIONS, cloud=False)
        for bad in (None, {}, {"led": 1}, dict(ACTIONS, extra=1), dict(ACTIONS, vol=9)):
            self.replies(C.GET_DND_TIMER, dict(TIMER, actions=bad))
            with self.assertRaises(PublicError):
                await self.execute(C.SET_DND_TIMER_ACTIONS, ACTIONS)
            self.driver.one_command.assert_not_awaited()

    async def test_smart_wash_converts_minutes_preserving_interval_in_room_mode(self):
        first = {"smart_wash": 0, "wash_interval": 1200}
        for choice, expected in ((15, {"smart_wash": 0, "wash_interval": 900}),
                                 (0, {"smart_wash": 1, "wash_interval": 1200})):
            self.replies(C.GET_SMART_WASH_PARAMS, first, expected)
            await self.execute(C.SET_SMART_WASH_PARAMS, {"minutes": choice})
            self.driver.one_command.assert_awaited_once_with(self.v1, C.SET_SMART_WASH_PARAMS, expected, cloud=False)

    async def test_dock_modes_follow_firmware_flags(self):
        for read, write, key, value, flag in (
            (C.GET_DUST_COLLECTION_SWITCH_STATUS, C.SET_DUST_COLLECTION_SWITCH_STATUS,
             "status", 2, "is_auto_collection_2_supported"),
            (C.GET_WASH_TOWEL_MODE, C.SET_WASH_TOWEL_MODE, "wash_mode", 8, "is_super_deep_wash_supported"),
            (C.GET_WASH_TOWEL_MODE, C.SET_WASH_TOWEL_MODE, "wash_mode", 10, "is_dirty_replenish_clean_supported"),
        ):
            self.driver.firmware_features.return_value = FLAGS
            self.replies(read, {key: 1})
            with self.assertRaises(PublicError):
                await self.execute(write, {"value": value})
            self.driver.one_command.assert_not_awaited()
            self.driver.firmware_features.return_value = FLAGS | {flag}
            self.replies(read, {key: 1}, {key: value})
            await self.execute(write, {"value": value})
            self.driver.one_command.assert_awaited_once_with(self.v1, write, {key: value}, cloud=False)
        self.replies(C.GET_DUST_COLLECTION_MODE, {"mode": 3})
        self.assertIn("Сильная", (await self.execute(C.GET_DUST_COLLECTION_MODE)).values())
        self.driver.one_command.assert_not_awaited()

    async def test_station_action_requires_actual_transition(self):
        for command, args, before, after, params in (
            (C.APP_START_COLLECT_DUST, {}, {}, {"state": 22}, None),
            (C.APP_STOP_COLLECT_DUST, {}, {"state": 22}, {}, None),
            (C.APP_START_WASH, {}, {}, {"state": 23}, None),
            (C.APP_STOP_WASH, {}, {"state": 25}, {}, None),
            (C.APP_SET_DRYER_STATUS, {"value": 1}, {}, {"dry_status": 1}, {"status": 1}),
            (C.APP_SET_DRYER_STATUS, {"value": 0}, {"dry_status": 1}, {}, {"status": 0}),
        ):
            with self.subTest(command=command, args=args):
                self.driver.read_status.side_effect = [DOCKED | before, DOCKED | after]
                self.driver.one_command.reset_mock()
                await self.execute(command, args)
                self.driver.one_command.assert_awaited_once_with(self.v1, command, params, cloud=False)
        for after in (DOCKED, dict(DOCKED, state=22, dock_type=1), TimeoutError("marker")):
            self.driver.read_status.side_effect = [DOCKED, after]
            self.driver.one_command.reset_mock()
            with self.assertRaisesRegex(PublicError, "подтвердить результат"):
                await self.execute(C.APP_START_COLLECT_DUST)
            self.driver.one_command.assert_awaited_once()

    async def test_incompatible_or_busy_dock_prevents_action(self):
        for command, changes in (
            (C.APP_START_COLLECT_DUST, {"dock_type": 2}), (C.APP_START_WASH, {"dock_type": 1}),
            (C.APP_START_WASH, {"dock_type": 0}), (C.APP_START_WASH, {"dock_type": 65534}),
            (C.APP_START_WASH, {"state": 5}), (C.APP_START_WASH, {"dry_status": 1}),
            (C.APP_START_COLLECT_DUST, {"dock_error_status": 34}), (C.APP_START_WASH, {"error_code": 2}),
            (C.APP_STOP_WASH, {"state": 22}), (C.APP_STOP_COLLECT_DUST, {"state": 23}),
            (C.GET_WASH_TOWEL_MODE, {"dock_type": True}), (C.APP_GET_DRYER_SETTING, {"dock_type": 3}),
        ):
            with self.subTest(command=command, changes=changes):
                self.driver.read_status.return_value = DOCKED | changes
                with self.assertRaises(PublicError):
                    await self.execute(command)
                self.driver.one_command.assert_not_awaited()
                self.send.assert_not_awaited()

    async def test_missing_feature_or_bad_current_value_blocks_write(self):
        self.driver.firmware_features.return_value = set()
        self.replies(C.GET_CHILD_LOCK_STATUS, {"lock_status": 0})
        with self.assertRaisesRegex(PublicError, "поддержку"):
            await self.execute(C.SET_CHILD_LOCK_STATUS, {"value": 1})
        self.send.assert_awaited_once_with(C.APP_GET_INIT_STATUS)
        self.driver.one_command.assert_not_awaited()
        self.driver.firmware_features.return_value = FLAGS
        for bad in ([], 0, None, {}, {"status": 1}, {"lock_status": False}, {"lock_status": 3},
                    {"lockStatus": 1, "lock_status": 1}, [{"lock_status": 1}, {"lock_status": 0}],
                    TimeoutError("marker")):
            self.replies(C.GET_CHILD_LOCK_STATUS, bad)
            with self.assertRaises(PublicError) as error:
                await self.execute(C.SET_CHILD_LOCK_STATUS, {"value": 1})
            self.assertNotIn("marker", str(error.exception))
            self.driver.one_command.assert_not_awaited()

    async def test_transport_failure_or_ambiguous_reply_no_repeat(self):
        for error, after in ((TimeoutError("marker"), [40]), (PublicError("Отказ"), [40]),
                             (None, TimeoutError("marker")), (None, [39]), (None, [False])):
            self.replies(C.GET_SOUND_VOLUME, [32], after)
            self.driver.one_command.side_effect = error
            with self.assertRaises(PublicError) as raised:
                await self.execute(C.CHANGE_SOUND_VOLUME, {"value": 40})
            self.assertNotIn("marker", str(raised.exception))
            self.driver.one_command.assert_awaited_once_with(self.v1, C.CHANGE_SOUND_VOLUME, [40], cloud=False)
            self.assertEqual(self.send.await_count, 1 if error else 2)

    async def test_driver_requires_control_once_between_fresh_read_and_write(self):
        events = []
        driver = Driver()
        rpc = RpcChannel(lambda: [SimpleNamespace(name="local"), SimpleNamespace(name="mqtt")], None)
        status = AsyncMock(return_value=[dict(DOCKED, battery=71)])
        v1 = SimpleNamespace(status=SimpleNamespace(rpc_channel=rpc), command=SimpleNamespace(send=status))
        driver.device = SimpleNamespace(
            direct=False, device_info=SimpleNamespace(pv="1.0"), v1_properties=v1,
            product=SimpleNamespace(model="roborock.vacuum.a51", category=RoborockCategory.VACUUM))
        request = {"name": "SET_CHILD_LOCK_STATUS", "args": {"value": 1}}
        replies = iter([[{"new_feature_info": 256}], [{"lock_status": 0}], ["ok"], [{"lock_status": 1}]])

        async def send(strategy, message, logger):
            events.append((strategy.name, message.method, message.params))
            return next(replies)

        with patch.object(RpcChannel, "_send_rpc", new=AsyncMock(side_effect=send)):
            with self.assertRaises(PublicError):
                await driver.dispatch("writeCommand", request)
            driver.control_check = AsyncMock(side_effect=lambda: events.append("control"))
            with self.assertRaises(PublicError):
                await driver.dispatch("readCommand", request)
            status.assert_not_awaited()
            self.assertEqual(events, [])
            result = await driver.dispatch("writeCommand", request)
            self.assertEqual(result, {"details": {"Блокировка кнопок": "Вкл."}})
        status.assert_awaited_once_with(C.GET_STATUS)
        driver.control_check.assert_awaited_once()
        self.assertEqual(events, [
            ("local", C.APP_GET_INIT_STATUS, None), ("local", C.GET_CHILD_LOCK_STATUS, None),
            "control", ("local", C.SET_CHILD_LOCK_STATUS, {"lock_status": 1}),
            ("local", C.GET_CHILD_LOCK_STATUS, None),
        ])

    async def test_additional_switches_accept_documented_numeric_reply(self):
        self.replies(C.GET_CLEAN_FOLLOW_GROUND_MATERIAL_STATUS, [0], 1)
        await self.execute(C.SET_CLEAN_FOLLOW_GROUND_MATERIAL_STATUS, {"value": 1})
        self.driver.one_command.assert_awaited_once_with(
            self.v1, C.SET_CLEAN_FOLLOW_GROUND_MATERIAL_STATUS, {"status": 1}, cloud=False)

    async def test_unknown_commands_extra_arguments_and_wrong_types_never_reach_device(self):
        self.assertFalse(module.SPECS.keys() & module.REASONS.keys())
        for name, args in (
            ("GET_STATUS", {}), ("RESET_MAP", {}), ("SET_HANDLE_LEAK_WATER_STATUS", {"value": 0}),
            ("SET_CHILD_LOCK_STATUS", {"value": True}), ("SET_LED_STATUS", {"value": "1"}),
            ("SET_DUST_COLLECTION_MODE", {"value": 3}), ("CHANGE_SOUND_VOLUME", {"value": 101}),
            ("SET_SMART_WASH_PARAMS", {"minutes": 19}), ("SET_DND_TIMER", dict(TIMES, start_hour=24)),
            ("SET_DND_TIMER", dict(TIMES, end_minute=-1)), ("SET_DND_TIMER", {}),
            ("APP_START_WASH", {"params": []}), ("GET_DND_TIMER", {"other": 1}),
        ):
            with self.subTest(name=name, args=args):
                with self.assertRaises(PublicError):
                    await module.execute(self.driver, self.v1, name, args)
        self.driver.read_status.assert_not_awaited()
        self.driver.single_channel.assert_not_called()
        self.driver.one_command.assert_not_awaited()
