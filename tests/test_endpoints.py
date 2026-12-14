"""Sign in through the real SDK client with simulated HTTP replies and no network."""
import json
import errno
import socket
import ssl
import unittest
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import urlsplit

from aiomqtt import MqttError
from paho.mqtt.client import Client as PahoClient
from roborock.mqtt.roborock_session import RoborockMqttSession
from roborock.protocol import create_mqtt_params
from roborock.exceptions import RoborockInvalidCredentials, RoborockRateLimit
from roborock.web_api._request import PreparedRequest
from driver import driver as module


class LoginTest(unittest.IsolatedAsyncioTestCase):
    async def verify(self, broker, api="https://api-ru.roborock.com", *, remember=False, failure=None):
        driver = module.Driver()
        self.addAsyncCleanup(driver.close)
        self.paths = []
        self.driver = driver
        # SDK 7.40.1 handles login, home data retrieval and transport setup.
        # Mock only HTTP. Stop before connecting to the robot.
        async def fake_http(request, method, url, **kwargs):
            path = "/" + url.strip("/")
            self.paths.append(path)
            if path == "/api/v1/getUrlByEmail":
                data = {"url":"https://ruiot.roborock.com", "country":"RU", "countrycode":"7"}
            elif path == "/api/v4/email/code/send":
                data = {}
            elif path == "/api/v3/key/sign":
                data = {"k":"fake"}
            elif path == "/api/v3/app/agreement/latest":
                data = {"majorVersion":1,"minorVersion":1}
            elif path == "/api/v4/auth/email/login/code":
                data = {"region":"ru","token":"fake-private","rriot":{
                    "u":"fake","s":"fake","h":"fake","k":"fake","r":{"a":api,"m":broker,"r":"RU"}}}
            elif path == "/api/v1/getHomeDetail":
                if failure:
                    raise failure
                data = {"rrHomeId":123}
            elif path == "/v3/user/homes/123":
                self.assertEqual(urlsplit(request.base_url).hostname,"api-ru.roborock.com")
                return {"success":True,"result":{
                    "id":123,"name":"Дом","products":[{"id":"p","name":"S8","model":module.S8,
                    "category":"robot.vacuum.cleaner"}],"devices":[{"duid":"test","name":"Тестовый S8",
                    "localKey":"test","productId":"p","pv":"1.0"}]}}
            else:
                raise AssertionError("Unexpected API call")
            return {"code":200,"data":data}

        # Per-process SDK quotas should be independent of the number of tests.
        self.fake_http = fake_http
        with patch.object(PreparedRequest, "request", new=fake_http), \
             patch.object(module.LoginClient,"_login_limiter") as auth, \
             patch.object(module.RoborockApiClient,"_home_data_limiter") as home:
            auth.try_acquire_async = AsyncMock(return_value=True)
            home.try_acquire.return_value = True
            start = await driver.process(b'{"op":"login","email":"fake@example.org"}')
            self.assertTrue(start["ok"], start)
            request = {"op":"verify","code":"012345"}
            if remember:
                request["remember"] = True
            return await driver.process(json.dumps(request).encode())

    async def test_sdk_uses_verified_tls_for_every_supported_spelling(self):
        for broker in ("ssl://mqtt-ru.roborock.com:8883","tcp://mqtt-ru.roborock.com:8883",
                       "mqtts://mqtt-ru.roborock.com:8883/", "tls://mqtt-ru.roborock.com",
                       "ssl://mqtt-ru.roborock.com", "ssl://mqtt-ru.roborock.com:8883/",
                       "tcp://mqtt-ru.roborock.com"):
            with self.subTest(broker=broker):
                result = await self.verify(broker)
                self.assertTrue(result["ok"], result)
                self.assertEqual(result["devices"],[{"index":0, "name":"Тестовый S8","model":module.S8,
                                  "title":"Roborock S8","supported":True,"reason":"","protocol":"v1","vacuum":True}])
                self.assertNotIn("session",result)
                params = create_mqtt_params(self.driver.user.user_data.rriot)
                self.assertTrue(params.tls and params.verify_tls)
                self.assertEqual((params.host,params.port),("mqtt-ru.roborock.com",8883))

    async def test_provider_port_survives_login_and_certificate_failure_stops_mqtt(self):
        # Exercise the real user_data → create_mqtt_params → aiomqtt → Paho path.
        # Mock the socket and certificate check to test rejection offline.
        for scheme, port in (("ssl", 443), ("mqtts", 8884), ("tls", 10443),
                             ("tcp", 1883), ("ssl", 65535)):
            with self.subTest(scheme=scheme, port=port):
                host = "mqtt-ru-2.roborock.com"
                result = await self.verify(f"{scheme}://{host}:{port}")
                self.assertTrue(result["ok"], result)
                self.assertEqual(result["devices"][0]["model"], module.S8)
                params = create_mqtt_params(self.driver.user.user_data.rriot)
                self.assertEqual((params.host, params.port), (host, port))
                self.assertTrue(params.tls and params.verify_tls)
                session = RoborockMqttSession(params)
                checked = []

                def reject_certificate(context, sock, **kw):
                    checked.append((kw.get("server_hostname"), context.verify_mode, context.check_hostname))
                    raise ssl.SSLCertVerificationError("Test certificate rejected")

                with patch.object(PahoClient, "_create_socket_connection", autospec=True) as connect, \
                     patch.object(ssl.SSLContext, "wrap_socket", new=reject_certificate), \
                     patch.object(PahoClient, "_send_connect", side_effect=AssertionError("No MQTT traffic expected")) as send:
                    with self.assertRaises(MqttError):
                        async with session._mqtt_client(params):
                            self.fail("Accepted an untrusted certificate")
                    connect.assert_called_once()
                    self.assertEqual(connect.call_args.args[0]._port, port)
                    self.assertEqual(checked, [(host, ssl.CERT_REQUIRED, True)])
                    send.assert_not_called()

    async def test_signed_in_s8_broker_rejection_is_visible_before_status(self):
        response = await self.verify("ssl://mqtt-ru.roborock.com:443", remember=True)
        self.assertIn("session", response)
        # The actual aiomqtt and Paho code must retain the failure reason,
        # close the transport and send no authentication packets.
        with patch.object(PahoClient, "_create_socket_connection", autospec=True) as connect, \
             patch.object(ssl.SSLContext, "wrap_socket", side_effect=ssl.SSLCertVerificationError("fake-private")), \
             patch.object(PahoClient, "_send_connect", side_effect=AssertionError("No MQTT traffic expected")) as send:
            result = await self.driver.process(b'{"op":"select","index":0}')
            self.assertIn("RR-MQTT-CERT", result["error"])
            self.assertNotIn("fake-private", str(result))
            self.assertIsNotNone(self.driver.user)
            self.assertIsNone(self.driver.device)
            connect.assert_called_once()
            send.assert_not_called()

    async def test_sandbox_does_not_require_bind_for_outgoing_tls(self):
        # App Sandbox returns EPERM for bind(ANY, 0). Mock the network
        # below Paho to exercise the actual create_connection.
        await self.verify("ssl://mqtt-ru.roborock.com:443")
        tcp = Mock()
        tcp.bind.side_effect = PermissionError(errno.EPERM, "App Sandbox")
        target = ("192.0.2.1", 443)
        resolved = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", target)]
        checked = []

        def verify_host(context, sock, **kw):
            checked.append((sock, kw["server_hostname"], context.check_hostname, context.verify_mode))
            raise ssl.SSLCertVerificationError("fake-private")

        with patch.object(socket, "getaddrinfo", return_value=resolved), \
             patch.object(socket, "socket", return_value=tcp), \
             patch.object(PahoClient, "_create_socket_connection", PahoClient._create_socket_connection), \
             patch.object(ssl.SSLContext, "wrap_socket", new=verify_host), \
             patch.object(PahoClient, "_send_connect") as send:
            module.configure_mqtt()
            result = await self.driver.process(b'{"op":"select","index":0}')
            tcp.bind.assert_not_called()
            tcp.connect.assert_called_once_with(target)
            self.assertEqual(checked, [(tcp, "mqtt-ru.roborock.com", True, ssl.CERT_REQUIRED)])
            self.assertIn("RR-MQTT-CERT", result["error"])
            send.assert_not_called()

    async def test_invalid_mqtt_preserves_local_option_and_blocks_broker(self):
        for value, kind in [(None,"EMPTY"),("","EMPTY"),("tcp://mqtt-ru.roborock.com:0","PORT"),
                            ("ssl://mqtt-ru.roborock.com:65536","PORT"),
                            ("ssl://mqtt-ru.roborock.com:-1","PORT"),
                            ("ssl://mqtt-ru.roborock.com:","PORT"),
                            ("ssl://mqtt-ru.roborock.com.evil.example:10443","HOST"),
                            ("mqtt://mqtt-ru.roborock.com:1883","SCHEME"),
                            ("ssl://fake-private@mqtt-ru.roborock.com:8883","URL"),
                            ("ssl://mqtt-ru.roborock.com:8883/?fake-private","URL"),
                            ("ssl://mqtt-ru.roborock.com.evil.example:8883","HOST"),
                            ("ssl://localhost:8883","HOST"), ("ssl://mqtt-ru.roborock.com:no","PORT")]:
            with self.subTest(kind=kind, value=value):
                result = await self.verify(value)
                self.assertTrue(result["ok"])
                self.assertIn("RR-MQTT-"+kind,result["warning"])
                self.assertIn("/api/v1/getHomeDetail",self.paths)
                self.assertIsNotNone(self.driver.user)
                self.assertTrue(result["devices"][0]["supported"])
                with self.assertRaises(module.PublicError):
                    await self.driver.select(0)
                self.assertNotIn("fake-private",json.dumps(result))

    async def test_remember_and_restore_only_session_without_device_fields(self):
        response = await self.verify("tls://mqtt-ru.roborock.com:443", remember=True)
        saved = response["session"]
        self.assertEqual(set(saved), {"version","base","api","mqtt","token","u","s","h","k","region"})
        self.assertEqual(saved["mqtt"], "ssl://mqtt-ru.roborock.com:443")
        for value in ("012345","fake@example.org","Тестовый S8","localKey","duid"):
            self.assertNotIn(value,json.dumps(saved,ensure_ascii=False))
        await self.driver.close()
        self.paths.clear()
        restored = module.Driver()
        self.addAsyncCleanup(restored.close)
        with patch.object(PreparedRequest,"request",new=self.fake_http), \
                patch.object(module.RoborockApiClient,"_home_data_limiter") as quota:
            quota.try_acquire.return_value = True
            result = await restored.process(json.dumps({"op":"restore","session":saved}).encode())
            self.assertEqual(result, {"ok":True,"devices":response["devices"]})
            self.assertEqual(self.paths, ["/api/v1/getHomeDetail","/v3/user/homes/123"])
            self.assertTrue(create_mqtt_params(restored.user.user_data.rriot).tls)
            restored.device = device = AsyncMock()
            refreshed = await restored.process(b'{"op":"devices"}')
            self.assertEqual(result,refreshed)
            device.close.assert_awaited_once()
            self.assertNotIn("session",refreshed)
            self.assertEqual(await restored.process(b'{"op":"status"}'),
                             {"ok":False,"error":"Выберите пылесос Roborock."})

    async def test_bad_session_never_contacts_server(self):
        saved = (await self.verify("ssl://mqtt-ru.roborock.com",remember=True))["session"]
        with patch.object(PreparedRequest,"request",new_callable=AsyncMock) as http:
            for change in ({"version":True}, {"extra":1}, {"token":"bad\nheader"}, {"token":[]},
                           {"u":"a/+"},{"s":'aa"bb'},{"region":{}},{"k":None},{"h":""},
                           {"api":"http://api-ru.roborock.com"},{"base":"https://untrusted.invalid"},
                           {"mqtt":"ssl://untrusted.invalid:8883"}):
                other = module.Driver()
                self.addAsyncCleanup(other.close)
                answer = await other.process(json.dumps({"op":"restore","session":saved|change}).encode())
                self.assertFalse(answer["ok"])
                self.assertNotIn("fake-private",str(answer))
                self.assertIsNone(other.user)
            http.assert_not_awaited()

    async def test_list_failure_preserves_session_and_revocation_clears_it(self):
        for failure in (TimeoutError(), RoborockRateLimit("private")):
            response = await self.verify("ssl://mqtt-ru.roborock.com",remember=True,failure=failure)
            self.assertTrue(response["ok"])
            self.assertTrue(response["warning"])
            self.assertEqual(response["devices"],[])
            self.assertIsNotNone(self.driver.user)
            web = AsyncMock()
            web.get_home_data.return_value.get_all_devices = lambda: []
            with patch.object(module,"create_web_api_wrapper",return_value=web):
                empty = await self.driver.process(b'{"op":"devices"}')
                self.assertTrue(empty["ok"])
                self.assertNotIn("session",empty)
                self.assertIsNotNone(self.driver.user)
                web.get_home_data.side_effect = RoborockInvalidCredentials("private")
                driver = module.Driver()
                self.addAsyncCleanup(driver.close)
                answer = await driver.process(json.dumps({"op":"restore","session":response["session"]}).encode())
                self.assertFalse(answer["ok"])
                self.assertIn("RR-SESSION-EXPIRED",answer["error"])
                self.assertNotIn("private",str(answer))
                self.assertIsNone(driver.user)

    async def test_home_and_broker_failures_are_distinguishable(self):
        for api in ("http://api-ru.roborock.com","https://api-ru.roborock.com:444",
                    "https://api-ru.roborock.com:10443",
                    "https://fake-private.example.org","https://api-ru.roborock.com/fake-private"):
            with self.subTest(api=api):
                result = await self.verify("ssl://mqtt-ru.roborock.com:8883",api)
                self.assertFalse(result["ok"])
                self.assertIn("RR-API-",result["error"])
                self.assertNotIn("fake-private",result["error"])
                self.assertNotIn("/api/v1/getHomeDetail",self.paths)
