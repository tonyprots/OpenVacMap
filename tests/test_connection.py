"""Run the full S8 selection flow with V1 responses in place of sockets."""

import asyncio
import json
import socket
import ssl
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch

from aiomqtt import MqttError
from roborock.data.containers import HomeData, HomeDataDevice, HomeDataProduct
from roborock.devices.rpc import v1_channel
from roborock.devices.transport.local_channel import LocalChannel
from roborock.mqtt.roborock_session import RoborockMqttSession
from roborock.mqtt.session import MqttSessionUnauthorized, MqttSessionException
from roborock.protocol import create_mqtt_decoder, create_mqtt_encoder
from roborock.roborock_message import RoborockMessage, RoborockMessageProtocol

from driver.driver import Driver, S8, RoborockCategory, read_session
from driver.models import MODELS


class SelectionTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.driver = Driver()
        self.addAsyncCleanup(self.driver.close)
        self.driver.user = read_session({
            "version": 1, "base": "https://ruiot.roborock.com", "api": "https://api-ru.roborock.com",
            "mqtt": "ssl://mqtt-ru.roborock.com:1883", "region": "ru", "token": "fake-secret",
            "u": "test", "s": "secret", "h": "test", "k": "test",
        })
        product = HomeDataProduct("p", "S8", S8, RoborockCategory.VACUUM)
        self.info = HomeDataDevice("d", "S8", "0123456789abcdef", "p", pv="1.0")
        self.driver.home = HomeData(1, "Дом", [product], [self.info], [])
        self.driver.devices = [self.info]
        self.data = {"state": 8, "error_code": 0, "battery": 66, "map_status": 255}
        self.calls = []
        self.ports = []
        self.listeners = []
        self.failures = []
        self.address = "192.168.10.22"
        self.local_attempts = []
        self.offline = False
        self.enterContext(patch.object(socket.socket, "connect", side_effect=AssertionError("Network access is disabled")))

        async def open_session(session):
            params = session._params
            self.assertTrue(params.tls and params.verify_tls)
            self.ports.append(params.port)
            if self.failures:
                raise self.failures.pop(0)
            session._healthy = True

        async def subscribe(session, topic, callback):
            self.assertTrue(topic.endswith("/d"))
            self.listeners.append(callback)
            return lambda: self.listeners.remove(callback)

        async def publish(session, topic, payload, qos):
            self.assertTrue(topic.endswith("/d"))
            request, = create_mqtt_decoder(self.info.local_key)(payload)
            response = self.reply("mqtt", request)
            for listener in list(self.listeners):
                listener(create_mqtt_encoder(self.info.local_key)(response))

        async def open_local(channel):
            self.local_attempts.append(channel._host)
            if channel._host != self.address:
                raise ConnectionRefusedError()
            channel._transport = Mock()
            channel._is_connected = True

        async def send_local(channel, message):
            if not self.offline:
                channel._subscribers(self.reply("local", message))

        for name, method in (("start", open_session), ("subscribe", subscribe), ("publish", publish)):
            self.enterContext(patch.object(RoborockMqttSession, name, new=method))
        self.enterContext(patch.object(LocalChannel, "connect", new=open_local))
        self.enterContext(patch.object(LocalChannel, "publish", new=send_local))

    def reply(self, route, request):
        body = json.loads(json.loads(request.payload)["dps"]["101"])
        method = body["method"]
        self.calls.append((route, method))
        if method == "get_status":
            result = [self.data]
        elif method == "get_network_info":
            result = {"ip": self.address}
        elif method == "get_room_mapping":
            result = [[16, "r"]]
        else:
            raise MqttSessionException("fake-secret")
        message = {"id": body["id"], "result": result, "error": None}
        payload = {"dps": {"102": json.dumps(message)}, "t": int(time.time())}
        return RoborockMessage(protocol=RoborockMessageProtocol.RPC_RESPONSE,
                               payload=json.dumps(payload).encode(), seq=body["id"])

    async def select(self, **params):
        self.driver.last.clear()
        req = {"op": "select", "index": 0, **params}
        return await self.driver.process(json.dumps(req).encode())

    async def test_each_v1_takes_same_verified_path_to_wifi(self):
        """Try every code using the real codec and a mock transport."""
        for model in sorted(MODELS):
            with self.subTest(model=model):
                self.driver.home.products[0].model = model
                self.calls.clear()
                selected = await self.select()
                self.assertTrue(selected["ok"], selected)
                self.assertEqual(selected["model"], model)
                self.assertEqual(selected["hardware"]["protocol"], "v1")
                self.assertEqual(selected["battery"], 66)
                self.assertTrue(selected["local"])
                self.assertEqual(self.calls[0], ("mqtt", "get_status"))
                self.assertIn(("local", "get_status"), self.calls)
                self.assertTrue(all(op in ("get_status", "get_network_info", "get_room_mapping")
                                    for _, op in self.calls))
                await self.driver.disconnect()
                self.assertFalse(self.listeners)

    async def test_real_status_without_optional_features(self):
        # The simulator returns an error if asked for app_get_init_status.
        result = await self.select()
        self.assertTrue(result["ok"], result)
        self.assertEqual((result["battery"], result["model"]), (66, S8))
        self.assertEqual(self.calls[0], ("mqtt", "get_status"))
        self.assertNotIn("app_get_init_status", [x[1] for x in self.calls])
        self.assertTrue(result["local"])
        self.assertIn(("local", "get_status"), self.calls)
        await self.driver.disconnect()
        self.assertFalse(self.listeners)

    async def test_only_verified_tls_on_second_port_before_any_rpc(self):
        self.failures = [ssl.SSLEOFError("fake-secret")]
        result = await self.select()
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.ports, [1883, 8883])
        self.assertEqual(self.calls.count(("mqtt", "get_status")), 1)
        self.assertEqual(self.driver.user.user_data.rriot.r.m, "ssl://mqtt-ru.roborock.com:1883")

    async def test_nested_broker_errors_keep_login_without_exposing_credentials(self):
        for error, code in ((ssl.SSLCertVerificationError("fake-secret"), "CERT"),
                            (MqttSessionUnauthorized("fake-secret"), "AUTH"),
                            (socket.gaierror("fake-secret"), "DNS")):
            with self.subTest(code=code):
                try:
                    try:
                        raise error
                    except Exception:
                        raise MqttError("fake-secret") from None
                except MqttError as cause:
                    failure = MqttSessionException("fake-secret")
                    failure.__cause__ = cause
                self.ports.clear()
                self.failures = [failure]
                result = await self.select()
                self.assertEqual(self.ports, [1883])
                self.assertIn("RR-MQTT-" + code, result["error"])
                self.assertNotIn("fake-secret", str(result))
                self.assertIsNone(self.driver.device)
                self.assertIsNotNone(self.driver.user)
                self.assertFalse(self.calls)
        self.assertTrue((await self.select())["ok"])

    async def test_ip_uses_only_selected_robot_and_no_cloud(self):
        self.data["map_status"] = 3
        self.driver.user.user_data.rriot.r.m = None
        self.driver.broker_warning = "RR-MQTT-EMPTY"
        self.assertIn("RR-MQTT-EMPTY", (await self.select())["error"])
        with patch("driver.driver.create_web_api_wrapper") as web:
            result = await self.select(op="selectLocal", ip=self.address)
            self.assertTrue(result["ok"], result)
            self.assertTrue(result["direct"] and result["local"])
            self.assertNotIn(self.address, str(result))
            self.assertEqual([room["id"] for room in result["rooms"]], [16])
            again = await self.driver.process(b'{"op":"status"}')
            self.assertTrue(again["direct"])
            for request in (b'{"op":"map"}', b'{"op":"stop","cloud":true}'):
                self.assertFalse((await self.driver.process(request))["ok"])
            web.assert_not_called()
        self.assertFalse(self.ports)
        self.assertEqual(self.calls, [("local", "get_status"), ("local", "get_room_mapping"), ("local", "get_status")])

    async def test_rejects_non_lan_addresses_and_missing_ip(self):
        with patch.object(LocalChannel, "connect", new_callable=AsyncMock) as connect:
            for value in (None, True, 123, "198.51.100.1", "localhost", "127.0.0.1", "169.254.10.2",
                          "100.64.1.25", "172.32.0.7", "192.168.2.3:123", "10.0.0.1\n", "::1", "10.02.1.3"):
                with self.subTest(value=value):
                    result = await self.select(op="selectLocal", ip=value)
                    self.assertIn("RR-LOCAL-IP", result["error"])
            self.assertFalse((await self.select(op="selectLocal"))["ok"])
            self.address = "203.0.113.1"
            result = await self.select()
            self.assertTrue(result["ok"])
            self.assertFalse(result["local"])
            connect.assert_not_awaited()

    async def test_network_failure_does_not_block_status_or_enable_remote_control(self):
        with patch.object(LocalChannel, "connect", side_effect=TimeoutError()):
            result = await self.select()
            self.assertTrue(result["ok"])
            self.assertFalse(result["local"] or result["direct"])
            self.assertFalse((await self.driver.process(b'{"op":"stop"}'))["ok"])
            self.assertNotIn(("mqtt", "app_stop"), self.calls)
            self.assertIn("RR-LOCAL-CONNECT", (await self.select(op="selectLocal", ip=self.address))["error"])
        self.assertTrue((await self.select())["local"])

    async def test_no_local_response_prevents_stale_control(self):
        self.assertTrue((await self.select())["local"])
        self.offline = True
        with patch.object(v1_channel, "_TIMEOUT", 0.02):
            result = await self.driver.process(b'{"op":"status"}')
            self.assertTrue(result["ok"])
            self.assertFalse(result["local"])
            self.assertFalse((await self.driver.process(b'{"op":"stop"}'))["ok"])
            self.assertNotIn(("mqtt", "app_stop"), self.calls)
            result = await self.select(op="selectLocal", ip=self.address)
            self.assertIn("RR-LOCAL-STATUS", result["error"])
            self.assertIsNone(self.driver.device)

    async def test_short_disconnect_recovers_on_status_without_cloud_or_duplicate_read(self):
        for op in ("select", "selectLocal"):
            with self.subTest(op=op):
                options = {"ip": self.address} if op == "selectLocal" else {}
                self.assertTrue((await self.select(op=op, **options))["local"])
                self.driver.device.local.close()
                self.calls.clear()
                self.data["battery"] -= 1
                result = await self.driver.process(b'{"op":"status"}')
                self.assertTrue(result.get("local"), result)
                self.assertEqual(result["battery"], self.data["battery"])
                self.assertEqual(self.calls, [("local", "get_status")])
                self.assertEqual(result["direct"], op == "selectLocal")

    async def test_interrupted_reconnect_waits_then_rechecks_only_this_robot(self):
        with patch("driver.connection.time") as clock, patch.object(v1_channel, "_TIMEOUT", 0.02):
            clock.monotonic.return_value = 100
            self.assertTrue((await self.select())["local"])
            self.driver.device.local.close()
            self.offline = True
            first = await self.driver.process(b'{"op":"status"}')
            self.assertFalse(first["local"])
            self.assertEqual(len(self.local_attempts), 2)
            self.assertFalse((await self.driver.process(b'{"op":"stop"}'))["ok"])
            self.offline = False
            for moment in (101, 105, 107):
                self.driver.last.clear()
                clock.monotonic.return_value = moment
                self.assertFalse((await self.driver.process(b'{"op":"status"}'))["local"])
            self.assertEqual(len(self.local_attempts), 2)
            self.driver.last.clear()
            clock.monotonic.return_value = 108
            self.assertTrue((await self.driver.process(b'{"op":"status"}'))["local"])
            self.assertEqual(self.local_attempts, [self.address] * 3)
            self.assertEqual(self.calls.count(("mqtt", "get_network_info")), 1)
            self.assertNotIn(("mqtt", "app_stop"), self.calls)

    async def test_changed_address_requires_a_fresh_local_status(self):
        with patch("driver.connection.time") as clock:
            clock.monotonic.return_value = 100
            self.assertTrue((await self.select())["local"])
            previous = self.address
            self.address = "192.168.10.23"
            self.driver.device.local.close()
            clock.monotonic.return_value = 161
            result = await self.driver.process(b'{"op":"status"}')
            self.assertTrue(result["local"])
            self.assertEqual(self.local_attempts, [previous, previous, self.address])
            self.assertEqual(self.calls.count(("mqtt", "get_network_info")), 2)
            self.assertEqual(self.calls[-1], ("local", "get_status"))

    async def test_cached_address_does_not_replace_robot_verification(self):
        self.assertTrue((await self.select())["local"])
        self.driver.device.local.close()

        async def incomplete(channel, message):
            with patch.dict(self.data, {"battery": False}):
                channel._subscribers(self.reply("local", message))

        with patch.object(LocalChannel, "publish", new=incomplete):
            result = await self.driver.process(b'{"op":"status"}')
        self.assertTrue(result["ok"])
        self.assertFalse(result["local"])
        self.assertFalse((await self.driver.process(b'{"op":"stop"}'))["ok"])
        self.assertNotIn(("mqtt", "app_stop"), self.calls)

    async def test_disconnect_cancels_the_only_active_reconnect(self):
        self.assertTrue((await self.select())["local"])
        device = self.driver.device
        device.local.close()
        started = asyncio.Event()

        async def hold(channel):
            started.set()
            await asyncio.Event().wait()

        with patch.object(LocalChannel, "connect", side_effect=hold, autospec=True) as connect:
            waiting = asyncio.create_task(device.recover_local(self.driver.check_local))
            await asyncio.wait_for(started.wait(), timeout=1)
            self.assertIsNone(await device.recover_local(self.driver.check_local))
            await self.driver.disconnect()
            with self.assertRaises(asyncio.CancelledError):
                await waiting
            connect.assert_awaited_once()
            self.assertFalse(device.is_local_connected)
            self.assertFalse(self.listeners)

    async def test_recovery_never_replays_an_unconfirmed_command(self):
        self.assertTrue((await self.select())["local"])
        self.calls.clear()

        async def lost(channel, request):
            message = json.loads(json.loads(request.payload)["dps"]["101"])
            self.calls.append(("local", message["method"]))

        with patch.object(LocalChannel, "publish", new=lost), patch.object(v1_channel, "_TIMEOUT", 0.02):
            result = await self.driver.process(b'{"op":"stop","cloud":true}')
            self.assertFalse(result["ok"])
        self.assertTrue((await self.driver.process(b'{"op":"status"}'))["local"])
        self.assertEqual(self.calls, [("local", "app_stop"), ("local", "get_status")])

    async def test_bad_reply_does_not_unlock_robot(self):
        self.data["battery"] = False
        result = await self.select()
        self.assertIn("RR-STATUS-DATA", result["error"])
        self.assertIsNone(self.driver.device)
        self.assertFalse((await self.driver.process(b'{"op":"stop"}'))["ok"])
        self.assertFalse(self.listeners)

    async def test_cancellation_releases_transport_but_keeps_account(self):
        started = asyncio.Event()
        async def hold(_channel):
            started.set()
            await asyncio.Event().wait()

        with patch.object(LocalChannel, "connect", new=hold):
            task = asyncio.create_task(self.select())
            await asyncio.wait_for(started.wait(), timeout=2)
            probe = self.driver.device.probe
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertTrue(probe.done())
            self.assertFalse(self.listeners)
            self.assertIsNone(self.driver.device)
            self.assertIsNotNone(self.driver.user)
