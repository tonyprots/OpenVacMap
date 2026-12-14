"""Test the V1 cleaning archive with synthetic packets, SDK replies and devices."""
import asyncio
import gzip
import json
import struct
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from roborock import const
from roborock.devices.rpc.v1_channel import RpcStrategy
from roborock.devices.traits.v1.clean_summary import CleanSummaryTrait
from roborock.map.dynamic_blocks import MapBlock
from roborock.protocol import Utils

from driver import archive
from driver.driver import Command, Driver, RoborockCategory, RpcChannel, S8


def packet(cells=None, index=10, seq=1, count=3, extra=b""):
    if cells is None:
        cells = bytes([135]) * 1024
    image = MapBlock(2, cells, struct.pack("<iiii", 1, 2, 32, 32))
    path = MapBlock(3, b"".join(struct.pack("<HH", 100 + i % 30 * 50, 50) for i in range(count)),
                    struct.pack("<III", count, 4, 0))
    body = image.encode() + path.encode() + extra
    return struct.pack("<2sHIHHII", b"rr", 20, len(body), 1, 0, index, seq) + body


def record(start, **fields):
    return [{"begin": start, "duration": 456, "area": 4_600_000, "complete": 1,
             "map_flag": 0, "private": "secret"} | fields]


class ArchiveTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.driver = Driver()
        self.start = 1710000000
        self.summary = AsyncMock(return_value={"records": [self.start]})
        self.details = AsyncMock(side_effect=lambda cmd, params: record(params[0]))
        clean = CleanSummaryTrait()
        clean._rpc_channel = NS(send_command=self.details)
        strategy = RpcStrategy("mqtt", None, None, None)
        self.live = NS(rpc_channel=RpcChannel(lambda: [strategy], None), raw_api_response=b"live",
                       map_data="unchanged", image_content=b"png", refresh=AsyncMock())
        self.v1 = NS(clean_summary=clean, command=NS(send=self.summary), map_content=self.live)
        self.security = NS(endpoint="example1", nonce=b"0" * 16)
        self.device = self.driver.device = NS(device_info=NS(pv="1.0", duid="robot"),
            product=NS(model=S8, category=RoborockCategory.VACUUM), direct=False, close=AsyncMock(),
            cloud=NS(_security_data=self.security), v1_properties=self.v1)
        self.send = self.enterContext(patch.object(RpcChannel, "_send_rpc", new=AsyncMock(return_value=packet())))
        self.driver.control_check = AsyncMock()
        self.driver.map_selection = ("live", 3, "grid")
        self.driver.snapshot = (3, {16: "room"})

    async def request(self, op="recordMap", fresh=True, **args):
        if fresh:
            self.driver.last.clear()
        return await self.driver.process(json.dumps({"op": op, **args}).encode())

    async def test_pages_bound_number_rate_and_scope(self):
        self.summary.return_value = [1, 2, 99, list(range(self.start - 80, self.start + 1))]
        for offset in (-10, 0, True, 1, 10, 11, 60, "10", 10.0):
            self.assertFalse((await self.request("history", offset=offset))["ok"])
        self.summary.assert_not_awaited()
        first = await self.request("history")
        self.assertEqual(first["runs"][0], dict(start=self.start, area=4.6, seconds=456, complete=True, canMap=True))
        self.assertTrue(first["partial"] and first["recordMaps"])
        self.assertEqual(first["nextOffset"], 10)
        self.assertEqual(self.details.await_count, 10)
        self.assertFalse((await self.request("history", offset=10, fresh=False))["ok"])
        self.assertFalse((await self.request(start=self.start - 10))["ok"])
        self.assertFalse((await self.request("history", offset=20))["ok"])
        for offset in range(10, 60, 10):
            page = await self.request("history", offset=offset)
            self.assertEqual(page["runs"][0]["start"], self.start - offset)
            self.assertEqual(page["nextOffset"], offset + 10 if offset < 50 else None)
        self.summary.assert_awaited_once_with(Command.GET_CLEAN_SUMMARY)
        self.assertEqual(self.details.await_count, 60)
        self.send.assert_not_awaited()

    async def test_partial_never_authorizes_unverified_dates_or_coerced_flags(self):
        now = self.start
        self.summary.return_value = {"records": [now, now - 1, now - 2, now - 3, now - 4, True, "1234", 0]}
        self.details.side_effect = [record(now, map_flag=True), ValueError(), record(now),
                                    record(now - 3, duration=False), record(now - 4, complete=2)]
        result = await self.request("history")
        self.assertTrue(result["partial"])
        self.assertEqual([r["start"] for r in result["runs"]], [now])
        self.assertNotIn("secret", str(result))
        for start in (now - 1, now - 2, now - 3, now - 4, True, 1, str(now), float(now), None):
            self.assertFalse((await self.request(start=start))["ok"])
        self.send.assert_not_awaited()
        archive_map = await self.request(start=now)
        self.assertIsNone(archive_map["floor"])
        self.assertIsNone(archive_map["archiveId"])

    async def test_exact_timestamp_and_live_map_isolation(self):
        self.assertFalse((await self.request(start=self.start))["ok"])
        self.assertTrue((await self.request("history"))["ok"])
        result = await self.request(start=self.start)
        self.assertTrue(result["ok"], result)
        self.assertEqual(set(result), {"ok", "start", "scene", "floor", "archiveId", "partial"})
        self.assertEqual(result["floor"], 0)
        self.assertRegex(result["archiveId"], r"^[0-9a-f]{32}$")
        self.assertEqual(result["scene"]["paths"], [[[.5, 31.5], [1.5, 31.5], [2.5, 31.5]]])
        self.assertIsNone(result["scene"]["bot"])
        self.assertEqual(self.driver.map_selection, ("live", 3, "grid"))
        self.assertEqual(self.driver.snapshot, (3, {16: "room"}))
        self.assertEqual((self.live.raw_api_response, self.live.map_data, self.live.image_content),
                         (b"live", "unchanged", b"png"))
        self.live.refresh.assert_not_awaited()
        self.driver.control_check.assert_not_awaited()
        self.assertFalse((await self.request(start=self.start, fresh=False))["ok"])
        self.send.assert_awaited_once()
        transport, rpc, _ = self.send.await_args.args
        self.assertEqual((transport.name, rpc.method, rpc.params), ("mqtt", Command.GET_CLEAN_RECORD_MAP,
                                                                   {"start_time": self.start}))

    async def test_delayed_selection_after_history_refresh_never_retargets_or_publishes_old_map(self):
        await self.request("history")

        async def late(*args):
            self.summary.return_value = {"records": [self.start + 10]}
            refreshed = await self.request("history")
            self.assertEqual(refreshed["runs"][0]["start"], self.start + 10)
            return packet()

        self.send.side_effect = late
        self.assertFalse((await self.request(start=self.start))["ok"])
        self.assertFalse((await self.request(start=self.start))["ok"])
        self.assertFalse((await self.request(start=self.start + 1))["ok"])
        self.send.assert_awaited_once()

    async def test_no_retry_after_failed_map_rpc_and_no_fanout_after_timeout(self):
        self.summary.return_value = {"records": [self.start, self.start - 1, self.start - 2]}
        self.details.side_effect = [record(self.start), TimeoutError(), record(self.start - 2)]
        result = await self.request("history")
        self.assertTrue(result["partial"])
        self.assertEqual(self.details.await_count, 2)
        self.send.side_effect = TimeoutError()
        self.assertFalse((await self.request(start=self.start))["ok"])
        self.send.assert_awaited_once()
        self.live.refresh.assert_not_awaited()

    async def test_path_needs_no_furniture_or_live_objects(self):
        plain, _, _ = archive._frame(packet())
        with_other, _, _ = archive._frame(packet(extra=MapBlock(35, b"unknown").encode()))
        self.assertEqual(plain["paths"], with_other["paths"])
        self.assertEqual(len(plain["paths"][0]), 3)
        self.assertIsNone(plain["bot"])
        self.assertIsNone(plain["dock"])

    async def test_archive_groups_ignore_small_obstacles_not_another_map_or_floor(self):
        self.summary.return_value = {"records": [self.start, self.start - 1]}
        self.details.side_effect = [record(self.start), record(self.start - 1, map_flag=1)]
        await self.request("history")
        first = await self.request(start=self.start)
        self.send.return_value = packet(cells=b"\x00" + bytes([135]) * 1023, seq=99)
        self.assertEqual((await self.request(start=self.start))["archiveId"], first["archiveId"])
        self.assertNotEqual((await self.request(start=self.start - 1))["archiveId"], first["archiveId"])
        for changed in (packet(index=11), packet(cells=bytes([143]) * 1024)):
            self.send.return_value = changed
            self.assertNotEqual((await self.request(start=self.start))["archiveId"], first["archiveId"])

    async def test_bounded_binary_map_no_url_or_missing_route(self):
        await self.request("history")
        for raw in ("https://example.invalid/file", {"url":"secret"}, b"https://example.invalid",
                    b"rr", b"rr" + b"x" * archive.MAX_RAW, packet()[:-1], packet(count=0), packet(count=1),
                    packet(cells=b"x"), packet(extra=MapBlock(2, b"").encode()),
                    packet(extra=MapBlock(75, b"").encode() * 513)):
            self.send.return_value = raw
            result = await self.request(start=self.start)
            self.assertEqual(result, {"ok": False, "error": archive.NO_MAP})
        self.send.return_value = packet(count=12_001)
        result = await self.request(start=self.start)
        self.assertTrue(result["partial"])
        self.assertEqual(len(result["scene"]["paths"][0]), 12_000)

    async def test_direct_and_b01_cannot_read_archived_maps(self):
        self.device.direct = True
        result = await self.request("history")
        self.assertFalse(result["recordMaps"] or result["runs"][0]["canMap"])
        self.assertFalse((await self.request(start=self.start))["ok"])
        self.device.direct = False
        self.device.device_info.pv = "B01"
        for model in (const.ROBOROCK_Q7_TF_PLUS, const.ROBOROCK_Q10):
            self.device.product.model = model
            self.assertFalse((await self.request(start=self.start))["ok"])
            self.assertFalse((await self.request("history", offset=10))["ok"])
        self.send.assert_not_awaited()

    async def test_expiry_selection_and_disconnect_during_fetch(self):
        await self.request("history")
        self.device.device_info.duid = "other"
        self.assertFalse((await self.request(start=self.start))["ok"])
        self.driver.archive.expires = 0
        self.device.device_info.duid = "robot"
        self.assertFalse((await self.request(start=self.start))["ok"])
        self.send.assert_not_awaited()
        await self.request("history")

        async def late(*args):
            await self.driver.disconnect()
            return packet()

        self.send.side_effect = late
        self.assertFalse((await self.request(start=self.start))["ok"])
        self.assertFalse(self.driver.archive.authorized)
        self.assertNotIn("recordMap", self.driver.last)

    def test_compressed_payload_size_and_out_of_order_parts(self):
        def message(seq, payload, last):
            protocol = archive.Protocol.MAP_RESPONSE if last else archive.Protocol.MAP_RESPONSE_PART
            return NS(seq=seq, random=1, timestamp=2, protocol=protocol, payload=payload)

        def envelope(raw):
            return struct.pack("<8s8sH6s", b"example1", b"", 42, b"") + Utils.encrypt_cbc(
                gzip.compress(raw), self.security.nonce)

        decode = archive._decoder(self.security)
        payload = envelope(packet())
        self.assertIsNone(decode(message(3, payload[60:], True)))
        self.assertIsNone(decode(message(1, payload[:40], False)))
        decoded = decode(message(2, payload[40:60], False))
        self.assertEqual((decoded.request_id, decoded.data), (42, packet()))
        with patch.object(archive, "MAX_RAW", 1024):
            self.assertIsNone(decode(message(1, envelope(b"z" * 1025), True)))
