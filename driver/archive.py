# Map decoder adapted from python-roborock 7.40.1, roborock/protocols/v1_protocol.py,
# create_map_response_decoder (Apache-2.0). Changes restrict size and decompression
# and isolate each response from the live map.
"""V1 cleaning history. Accept only timestamps listed in the selected robot's summary."""
import asyncio
import base64
import secrets
import struct
import time
import zlib
from dataclasses import replace

from roborock import RoborockCommand as Command
from roborock.devices.rpc.v1_channel import RpcChannel
from roborock.devices.traits.v1.map_content import MapContentTrait
from roborock.map.dynamic_blocks import iter_blocks
from roborock.map.map_parser import MapParserConfig
from roborock.protocol import Utils
from roborock.protocols.v1_protocol import MapResponse
from roborock.roborock_message import RoborockMessageProtocol as Protocol

if __package__:
    from .connection import PublicError
    from .geometry import scene
else:
    from connection import PublicError
    from geometry import scene


UNAVAILABLE = "Архивные карты доступны только для совместимых роботов V1 через Roborock."
EXPIRED = "Обновите историю и выберите уборку ещё раз."
NO_MAP = "Робот не передал карту этой уборки с маршрутом."
NO_HISTORY = "Не удалось получить историю уборок. Попробуйте позже."
PAGE = 10
LIMIT = 60
TTL = 900
MAX_RAW = 8_000_000
FIRST_START, LAST_START = 946684800, 4102444800


def _valid(value, low, high):
    return type(value) is int and low <= value <= high


def _check(ok, error=NO_MAP):
    if not ok:
        raise PublicError(error)


def _decoder(security):
    """Use the SDK 7.40.1 create_map_response_decoder format and cap the output before inflating gzip."""
    endpoint = security.endpoint.encode()
    parts = {}
    total = 0

    def decode(message):
        nonlocal total
        if message.protocol not in (Protocol.MAP_RESPONSE_PART, Protocol.MAP_RESPONSE):
            return None
        payload = message.payload
        if not payload or total + len(payload) > MAX_RAW or len(parts) >= 8:
            return None
        total += len(payload)
        key = (message.random, message.timestamp)
        last = message.protocol == Protocol.MAP_RESPONSE
        if not last or key in parts or not payload.startswith(endpoint):
            batch = parts.setdefault(key, {})
            if len(batch) >= 256:
                return None
            batch[message.seq] = (last, payload)
            order = sorted(batch)
            if (not batch[order[-1]][0] or order[-1] - order[0] + 1 != len(order)
                    or not batch[order[0]][1].startswith(endpoint)):
                return None
            payload = b"".join(batch[num][1] for num in order)
            del parts[key]
        if len(payload) < 24 or not payload.startswith(endpoint):
            return None
        request_id, = struct.unpack_from("<H", payload, 16)
        try:
            compressed = Utils.decrypt_cbc(payload[24:], security.nonce)
            decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
            raw = decoder.decompress(compressed, MAX_RAW + 1)
            if not decoder.eof or decoder.unused_data or len(raw) > MAX_RAW:
                return None
            return MapResponse(request_id=request_id, data=raw)
        except (ValueError, zlib.error):
            return None

    return decode


async def _read_map(device, v1, start):
    # Use a separate decoder for each request. Leave the live map untouched.
    channel = v1.map_content.rpc_channel
    options = channel._rpc_strategies_cb()
    _check(len(options) == 1 and options[0].name == "mqtt", UNAVAILABLE)
    strategy = replace(options[0], decoder=_decoder(device.cloud._security_data))
    once = RpcChannel(lambda: [strategy], channel._logger)
    return await once.send_command(Command.GET_CLEAN_RECORD_MAP, params={"start_time": start})


def _frame(raw):
    """Pass only validated geometry blocks to the raster parser."""
    _check(type(raw) is bytes and 20 <= len(raw) <= MAX_RAW and raw.startswith(b"rr"))
    header, = struct.unpack_from("<H", raw, 2)
    _check(20 <= header < len(raw))
    blocks = {}
    for number, block in enumerate(iter_blocks(raw, header)):
        _check(number < 512)
        kind, data, extra = block.block_type, block.payload, block.extra_header
        if kind not in (1, 2, 3, 8, 9, 10, 12, 17):
            continue
        _check(kind not in blocks)
        if kind == 2:
            _check(len(extra) >= 16)
            bottom, left, height, width = struct.unpack("<iiii", extra[-16:])
            _check(0 <= left < left + width <= 1024 and 0 <= bottom < bottom + height <= 1024
                   and len(data) == width * height)
        elif kind == 3:
            _check(len(extra) == 12)
            count, size, _ = struct.unpack("<III", extra)
            _check(2 <= count <= 100_000 and size == 4 and len(data) == count * size)
            if count > 12_000:
                block = replace(block, payload=data[:48_000], extra_header=struct.pack("<I", 12_000) + extra[4:])
        elif kind in (1, 8):
            _check(len(data) in (8, 12))
        elif kind in (9, 10, 12):
            _check(len(extra) >= 2)
            n, = struct.unpack_from("<H", extra)
            _check(n <= 64 and len(data) == n * (8 if kind == 10 else 16))
        blocks[kind] = block
    _check(2 in blocks and 3 in blocks)
    _check(17 not in blocks or len(blocks[17].payload) == len(blocks[2].payload))
    body = b"".join(b.encode() for b in blocks.values())
    packet = struct.pack("<2sHI", b"rr", 20, len(body)) + raw[8:20] + body
    content = MapContentTrait(MapParserConfig(map_scale=1, drawables=[])).converter.parse_map_content(packet)
    frame = scene(content)
    _check(frame and any(len(path) >= 2 and any(point != path[0] for point in path[1:])
                         for path in frame["paths"]))
    index, = struct.unpack_from("<I", raw, 12)
    return frame, (index, left, bottom, width, height), count > 12_000


def _run(trait, raw, start):
    # Check the original types before SDK conversion. For a multi-stage run,
    # use the floor only if every stage reports the same one.
    phases = raw if isinstance(raw, list) else [raw]
    _check(1 <= len(phases) <= 64 and all(isinstance(p, dict) for p in phases))
    _check(type(phases[0].get("begin")) is int and phases[0]["begin"] == start)
    _check(all(_valid(p.get("duration"), 0, 604800) and _valid(p.get("area"), 0, 2**40) for p in phases))
    _check(_valid(phases[-1].get("complete"), 0, 1))
    record = trait.clean_record_converter.convert(raw)
    _check(record.begin == start and _valid(record.duration, 0, 604800) and _valid(record.area, 0, 2**40))
    flags = [p.get("map_flag", p.get("mapFlag")) for p in phases]
    floor = flags[0] if all(_valid(v, 0, 62) and v == flags[0] for v in flags) and not any(
        "map_flag" in p and "mapFlag" in p for p in phases) else None
    return dict(start=start, area=record.square_meter_area, seconds=record.duration,
                complete=record.complete == 1), floor


class Archive:
    """Discard permissions and floor plan samples when the device or summary changes."""

    def __init__(self):
        self.owner = None
        self.expires = 0
        self.starts = []
        self.authorized = {}
        self.groups = {}
        self.next_offset = None
        self.partial = False

    def _active(self, driver, device):
        _check(driver.archive is self and driver.device is device and self.owner ==
               (device.device_info.duid, device.product.model, device.direct)
               and time.monotonic() < self.expires, EXPIRED)

    async def page(self, driver, v1, offset=0):
        _check(_valid(offset, 0, LIMIT - PAGE) and offset % PAGE == 0, EXPIRED)
        device = driver.device
        deadline = time.monotonic() + 6
        if not offset:
            self.owner = (device.device_info.duid, device.product.model, device.direct)
            self.expires = time.monotonic() + TTL
            try:
                async with asyncio.timeout(3):
                    raw = await v1.command.send(Command.GET_CLEAN_SUMMARY)
            except Exception:
                raise PublicError(NO_HISTORY) from None
            self._active(driver, device)
            ids = raw.get("records") if isinstance(raw, dict) else raw[3] if isinstance(raw, list) and len(raw) >= 4 else None
            _check(isinstance(ids, list) and len(ids) <= 5000, NO_HISTORY)
            valid = sorted({t for t in ids if _valid(t, FIRST_START, LAST_START)}, reverse=True)
            self.starts = valid[:LIMIT]
            self.partial = len(self.starts) != len(ids)
        else:
            self._active(driver, device)
            _check(self.next_offset == offset, EXPIRED)
        maps = not device.direct and getattr(v1, "map_content", None) is not None
        runs = []
        for start in self.starts[offset:offset + PAGE]:
            self._active(driver, device)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self.partial = True
                break
            try:
                async with asyncio.timeout(min(remaining, 2)):
                    raw = await v1.clean_summary.rpc_channel.send_command(Command.GET_CLEAN_RECORD, params=[start])
                row, floor = _run(v1.clean_summary, raw, start)
            except TimeoutError:
                # Release the control queue after a timeout instead of waiting for more records.
                self.partial = True
                break
            except Exception:
                self.partial = True
                continue
            self._active(driver, device)
            runs.append(dict(**row, canMap=maps))
            if maps:
                self.authorized[start] = floor
        self._active(driver, device)
        self.next_offset = offset + PAGE if offset + PAGE < len(self.starts) else None
        return dict(runs=runs, partial=self.partial, nextOffset=self.next_offset, recordMaps=maps)

    def _group(self, floor, bounds, frame):
        if floor is None:
            return None
        # Sample every 20 cm. Compare each map with the first sample to keep
        # small differences from accumulating across successive snapshots.
        cells = base64.b64decode(frame["cells"], validate=True)
        width = frame["width"]
        labels = bytes(cell if cell & 7 == 7 else 0
                       for row in range(0, len(cells), width * 4) for cell in cells[row:row + width:4])
        area = len(labels) - labels.count(0)
        if not area:
            return None
        groups = self.groups.get((floor, bounds), ())
        for sample, token in groups:
            if sum(a != b for a, b in zip(sample, labels)) <= min(area, len(sample) - sample.count(0)) * .03:
                return token
        if sum(map(len, self.groups.values())) >= LIMIT:
            return None
        token = secrets.token_hex(16)
        self.groups.setdefault((floor, bounds), []).append((labels, token))
        return token

    async def record_map(self, driver, v1, start):
        device = driver.device
        _check(not device.direct, UNAVAILABLE)
        self._active(driver, device)
        _check(_valid(start, FIRST_START, LAST_START) and start in self.authorized, EXPIRED)
        floor = self.authorized[start]
        try:
            async with asyncio.timeout(6):
                raw = await _read_map(device, v1, start)
                self._active(driver, device)
                frame, bounds, partial = await asyncio.to_thread(_frame, raw)
        except PublicError:
            raise
        except Exception:
            raise PublicError(NO_MAP) from None
        self._active(driver, device)
        return dict(start=start, scene=frame, floor=floor, archiveId=self._group(floor, bounds, frame), partial=partial)
