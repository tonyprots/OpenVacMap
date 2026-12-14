"""Connect to one selected V1 robot. The driver owns the account session."""

import asyncio
import errno
import logging
import socket
import ssl
import time
from dataclasses import replace
from ipaddress import IPv4Address, IPv4Network

from aiomqtt import MqttCodeError
from paho.mqtt.client import Client as PahoClient
from roborock import RoborockCommand
from roborock.data import NetworkInfo
from roborock.devices.cache import DeviceCache, InMemoryCache
from roborock.devices.rpc.v1_channel import RpcChannel, RpcStrategy, create_v1_channel
from roborock.devices.traits import v1
from roborock.devices.transport.local_channel import LocalChannel
from roborock.mqtt.roborock_session import RoborockMqttSession
from roborock.mqtt.session import MqttSessionUnauthorized
from roborock.protocol import create_mqtt_params
from roborock.protocols.v1_protocol import decode_rpc_response
from roborock.roborock_message import RoborockMessageProtocol


class PublicError(Exception):
    """Expose only predefined messages that contain no device data."""


NETWORKS = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
LOGGER = logging.getLogger(__name__)


def outgoing_socket(client):
    """Let macOS choose the outgoing port. Paho still verifies TLS."""
    context = client._ssl_context
    if (client.transport != "tcp" or client._bind_address or client._bind_port or client._get_proxy()
            or not client._ssl or client._tls_insecure or context is None
            or not context.check_hostname or context.verify_mode != ssl.CERT_REQUIRED):
        raise PermissionError("Недопустимые параметры MQTT")
    return socket.create_connection((client.host, client.port), timeout=client.connect_timeout)


def configure_mqtt():
    # Paho 2.2.0 always passes source_address=("", 0), even when no address is set.
    # An explicit bind needs extra network privileges in App Sandbox. Change
    # only how the separate driver process creates outbound TCP sockets.
    PahoClient._create_socket_connection = outgoing_socket


def local_ip(value):
    """Accept only a private IPv4 address in numeric form. Reject names, URLs, ports and localhost."""
    try:
        if isinstance(value, str) and len(value) <= 15:
            ip = IPv4Address(value)
            if str(ip) == value and any(ip in net and ip not in (net.network_address, net.broadcast_address)
                                        for net in NETWORKS):
                return value
    except ValueError:
        pass
    raise PublicError("RR-LOCAL-IP · Укажите локальный IPv4 пылесоса без порта. Адрес есть в списке устройств роутера.")


def broker_failure(error):
    # aiomqtt wraps OSError using raise ... from None. Its type remains in
    # __context__. Both exceptions may include private data in their text.
    causes = []
    while error is not None and len(causes) < 12:
        causes.append(error)
        error = error.__cause__ or error.__context__

    def has(*types):
        return any(isinstance(cause, types) for cause in causes)

    if has(ssl.SSLCertVerificationError):
        return "RR-MQTT-CERT · Не удалось проверить сертификат Roborock. Соединение остановлено.", False
    if has(MqttSessionUnauthorized, MqttCodeError):
        return "RR-MQTT-AUTH · Сервер связи Roborock отклонил подключение. Подождите перед повтором.", False
    if has(socket.gaierror):
        return "RR-MQTT-DNS · Не удалось найти сервер связи Roborock. Проверьте подключение к интернету.", False
    if has(PermissionError):
        return "RR-MQTT-ACCESS · Система запретила исходящее соединение с Roborock.", False
    if has(ssl.SSLError):
        return "RR-MQTT-TLS · Не удалось установить защищённую связь с сервером Roborock.", True
    if any(isinstance(c, OSError) and c.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.EADDRNOTAVAIL)
           for c in causes):
        return "RR-MQTT-ROUTE · Не удаётся связаться с сервером Roborock. Сеть недоступна.", False
    if has(TimeoutError, ConnectionError):
        return "RR-MQTT-NET · Сервер связи Roborock недоступен. Проверьте сеть и повторите подключение.", True
    return "RR-MQTT-CONNECT · Подключиться к серверу связи Roborock не удалось.", False


async def start_broker(data):
    params = create_mqtt_params(data.rriot)
    if not params.tls or not params.verify_tls:
        raise PublicError("RR-MQTT-TLS · Для подключения нужна проверка сертификата Roborock.")
    # A nonstandard port may lack TLS. Only a transport failure warrants
    # trying the same verified host on the default port, still with TLS.
    ports = (params.port,) if params.port == 8883 else (params.port, 8883)
    for port in ports:
        current = replace(params, port=port, timeout=7)
        mqtt = RoborockMqttSession(current)
        try:
            async with asyncio.timeout(8):
                await mqtt.start()
            return current, mqtt
        except BaseException as error:
            await mqtt.close()
            if not isinstance(error, Exception):
                raise
            message, retry = broker_failure(error)
            if port == 8883 or not retry:
                raise PublicError(message) from None


class CachedRooms:
    """Direct IP connections use the room list already available."""

    async def get_rooms(self):
        return []

    async def get_shared_device_rooms(self, _duid):
        return []


class LocalHealth:
    """A TCP connection can remain open after Wi-Fi drops."""

    def __init__(self, channel):
        self.channel = channel

    async def on_timeout(self):
        self.channel.close()

    async def on_success(self):
        pass


def local_strategy(channel):
    return RpcStrategy(
        name="local", channel=channel, decoder=decode_rpc_response, health_manager=LocalHealth(channel),
        encoder=lambda request: request.encode_message(
            RoborockMessageProtocol.GENERAL_REQUEST, version=channel.protocol_version),
    )


class Connection:
    """Use the SDK transport and basic features without polling accessories or the dock."""

    def __init__(self, info, product):
        self.device_info = info
        self.product = product
        self.v1_properties = None
        self.direct = False
        self.mqtt = self.cloud = self.local = None
        self.probe = None
        self._local_ip = None
        self.next_probe = 0
        self._retry_delay = 0
        self._next_lookup = 0

    @property
    def is_local_connected(self):
        return self.local is not None and self.local.is_connected

    def strategies(self):
        options = [local_strategy(self.local)] if self.is_local_connected else []
        if self.cloud is not None:
            options.extend(self.cloud.mqtt_rpc_channel._rpc_strategies_cb())
        return options

    async def open(self, user, home, web, ip=None):
        data = user.user_data
        info = self.device_info
        cache = DeviceCache(info.duid, InMemoryCache())
        self.direct = ip is not None
        if self.direct:
            self._local_ip = local_ip(ip)
            self.local = LocalChannel(self._local_ip, info.local_key, info.duid)
            try:
                async with asyncio.timeout(16):
                    await self.local.connect()
            except Exception:
                raise PublicError("RR-LOCAL-CONNECT · Нет связи по IP. Проверьте адрес и доступ «OpenVacMap» к локальной сети. Mac и робот должны быть в одной сети Wi-Fi.") from None
        else:
            params, self.mqtt = await start_broker(data)
            self.cloud = create_v1_channel(data, params, self.mqtt, info, cache)

        # Each RPC subscribes to its own response and verifies the request ID.
        # In direct IP mode, skip MQTT and extra HTTP requests for room names.
        cloud = self.cloud
        self.v1_properties = v1.create(
            info.duid, self.product, home, RpcChannel(self.strategies, LOGGER),
            cloud.mqtt_rpc_channel if cloud else None,
            cloud.map_rpc_channel if cloud else None,
            cloud.blob_rpc_channel if cloud else None,
            cloud.add_dps_listener if cloud else None,
            web if cloud else CachedRooms(), device_cache=cache, region=data.region,
        )

    async def recover_local(self, read_status):
        """Probe the previous address locally on the next status read.

        Return only the result of this probe. A socket that stays open does
        not make the previous attempt's status current.
        """
        if self._local_ip is not None and time.monotonic() >= self.next_probe:
            return await self._probe(read_status, self._local_ip)

    async def prepare_local(self, read_status):
        if self.direct or self.is_local_connected:
            return
        # The connection may have dropped while reading the status or room list.
        if self._local_ip is not None and not self._retry_delay:
            await self.recover_local(read_status)
        elif time.monotonic() >= self._next_lookup:
            await self._probe(read_status, None)

    async def _probe(self, read_status, address):
        if self.is_local_connected or (self.probe and not self.probe.done()):
            return
        if address is None:
            # The one-minute limit applies only to MQTT address lookups.
            self._next_lookup = time.monotonic() + 60
        probe = self.probe = asyncio.create_task(self._try_local(read_status, address))
        # Preserve the cloud response even if a handshake takes a long time
        # or macOS is still waiting for local network permission.
        done, _ = await asyncio.wait([probe], timeout=1.5)
        if done:
            return probe.result()

    async def _try_local(self, read_status, address):
        local = None
        try:
            async with asyncio.timeout(25):
                if address is None:
                    network = await self.cloud.mqtt_rpc_channel.send_command(
                        RoborockCommand.GET_NETWORK_INFO, response_type=NetworkInfo)
                    if network.ip == self._local_ip:
                        return  # Recovery already checked this address.
                    self._local_ip = None
                    address = local_ip(network.ip)
                info = self.device_info
                local = LocalChannel(address, info.local_key, info.duid)
                await local.connect()
                # A TCP connection alone proves little. Verify the response using
                # the selected device's key with cloud fallback disabled.
                status = await read_status(RpcChannel(lambda: [local_strategy(local)], LOGGER))
                if not local.is_connected:
                    raise ConnectionError()
                self.next_probe = time.monotonic() + 8 if self._local_ip else 0
                self._retry_delay = 0
                self._local_ip = address
                self.local, local = local, None
                return status
        except Exception:
            # Retry on subsequent status requests only, without a timer.
            if self._local_ip is not None and address == self._local_ip:
                self._retry_delay = min(60, max(8, 2 * self._retry_delay))
                self.next_probe = time.monotonic() + self._retry_delay
        finally:
            if local is not None and local.is_connected:
                local.close()

    async def close(self):
        if self.probe:
            self.probe.cancel()
            await asyncio.gather(self.probe, return_exceptions=True)
        self._local_ip = None
        if self.is_local_connected:
            self.local.close()
        if self.v1_properties:
            self.v1_properties.close()
        if self.mqtt:
            await self.mqtt.close()
