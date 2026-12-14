"""Check the Y axis, removed cells and error handling with synthetic data."""
import base64
import struct
import unittest
from types import SimpleNamespace as Obj

from roborock.devices.traits.v1.map_content import MapContentTrait

from driver.geometry import Grid, scene


class GeometryTest(unittest.TestCase):
    def test_grid_edges_and_y_direction(self):
        # The map has an offset and unequal dimensions. The top of the screen
        # aligns with the upper edge of the final V1 map row.
        grid = Grid(left=151, bottom=110, width=30, height=20, index=5, digest=b"")
        self.assertEqual(grid.millimeters([0, 0, 30, 20]), [7550, 5500, 9050, 6500])
        self.assertEqual(grid.millimeters([1, 0, 11, 10]), [7600, 6000, 8100, 6500])
        self.assertEqual(grid.millimeters([20, 10, 30, 20]), [8550, 5500, 9050, 6000])
        for box in (None, {}, [], [0, 0, 10], [0, 0, 10, 10, 1], [False, 0, 10, 10],
                    [0, 0, 10, 10.0], [0, 0, 31, 10], [0, 0, 10, 21], [0, -1, 10, 10],
                    [-1, 0, 10, 10], [0, 0, 9, 10], [0, 0, 10, 9], [20, 0, 10, 10]):
            with self.subTest(box=box):
                self.assertIsNone(grid.millimeters(box))

    def test_cells(self):
        raw = struct.pack("<2sHIHHII", b"rr", 20, 28, 1, 0, 0, 0)
        raw += struct.pack("<HHIIIII", 2, 24, 4, 110, 150, 2, 2) + bytes([135, 255, 1, 0])
        content = MapContentTrait().converter.parse_map_content(raw)
        content.map_data.additional_parameters["removed_map"] = {1}
        content.map_data.vacuum_position = Obj(x=7500, y=5500)
        frame = scene(content)
        self.assertNotIn("carpet", frame)
        self.assertEqual(frame["bot"], [0.5, 1.5])
        self.assertEqual(base64.b64decode(frame["cells"]), bytes([135, 0, 1, 0]))
        for data in (raw[:-1], raw[:20]+bytes(16), b"", b"bad"):
            content.raw_api_response = data
            self.assertIsNone(scene(content))

    def test_carpet_uses_raw_cell_order_without_row_padding(self):
        # Width 5. The outer markers in separate rows span a byte boundary.
        cells = bytes([135, 1, 0, 135, 255, 143, 143, 143, 143, 143])
        flags = bytes([1, 1, 1, 9, 1, 1, 17, 1, 1, 0])
        blocks = struct.pack("<HHIIIII", 2, 24, len(cells), 110, 150, 2, 5) + cells
        blocks += struct.pack("<HHI", 17, 8, len(flags)) + flags
        raw = struct.pack("<2sHIHHII", b"rr", 20, len(blocks), 1, 0, 3, 0) + blocks
        content = MapContentTrait().converter.parse_map_content(raw)
        frame = scene(content)
        self.assertEqual(base64.b64decode(frame["carpet"], validate=True), bytes([0b10110001, 0b01]))
        self.assertEqual(base64.b64decode(frame["cells"]), bytes([135, 1, 0, 0, 255, 143, 0, 143, 143, 143]))
        # Removing the carpet changes neither zone bounds nor the map fingerprint.
        content.map_data.carpet_map = {1, 2, 3, 6}
        plain = scene(content)
        self.assertNotIn("carpet", plain)
        self.assertEqual(Grid.from_scene(content, frame), Grid.from_scene(content, plain))

    def test_invalid_carpet_does_not_break_map_or_infer_furniture(self):
        block = struct.pack("<HHIIIII", 2, 24, 4, 110, 150, 2, 2) + bytes([135] * 4)
        raw = struct.pack("<2sHIHHII", b"rr", 20, len(block), 1, 0, 3, 0) + block
        content = MapContentTrait().converter.parse_map_content(raw)
        expected = scene(content)
        self.assertIsNotNone(expected)
        content.map_data.obstacles = [Obj(x=7500, y=5500, type=26)]
        for invalid in (None, {}, "1", {0, 4}, {-1}, {True}, {1.5}):
            with self.subTest(invalid=invalid):
                content.map_data.carpet_map = invalid
                self.assertEqual(scene(content), expected)
