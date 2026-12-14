"""Roborock V1 maps and conversion of a selected rectangle to millimeters."""
import base64
import hashlib
import json
import math
import struct
from dataclasses import dataclass
from itertools import islice


@dataclass(frozen=True)
class Grid:
    """Grid coordinates and a floor plan fingerprint. The driver retains no image."""

    left: int
    bottom: int
    width: int
    height: int
    index: int
    digest: bytes

    @classmethod
    def from_scene(cls, content, frame):
        data = content.map_data
        dim = data.image.dimensions
        # Frame numbers, paths and robot positions change even on the same floor plan.
        digest = hashlib.sha256(frame["cells"].encode("ascii"))
        digest.update(json.dumps([frame["walls"], frame["forbidden"], frame["dry"]]).encode())
        return cls(dim.left, dim.top, dim.width, dim.height,
                   data.additional_parameters["map_index"], digest.digest())

    def millimeters(self, zone):
        if not isinstance(zone, list) or len(zone) != 4 or any(type(v) is not int for v in zone):
            return None
        x0, y0, x1, y1 = zone
        if not (0 <= x0 <= x1 - 10 and x1 <= self.width and 0 <= y0 <= y1 - 10 and y1 <= self.height):
            return None
        # Roborock's top field denotes the bottom row. Screen Y increases downward.
        # Use cell edges for selections and cell centers for markers.
        upper = self.bottom + self.height
        return [(self.left + x0) * 50, (upper - y1) * 50, (self.left + x1) * 50, (upper - y0) * 50]


def has_floor(frame, zone):
    """Check a zone already constrained to the grid. The low bits 111 indicate floor."""
    x0, y0, x1, y1 = zone
    width, height = frame["width"], frame["height"]
    cells = base64.b64decode(frame["cells"], validate=True)
    return any(cell & 7 == 7 for row in range(height - y1, height - y0)
               for cell in cells[row * width + x0:row * width + x1])


def valid_target(frame, zone):
    """Require clear floor around the robot's body, allowing up to 25 cm of clearance."""
    x0, y0, x1, y1 = zone
    x, y = (x0 + x1) / 2, (y0 + y1) / 2
    width, height = frame["width"], frame["height"]
    cells = base64.b64decode(frame["cells"], validate=True)
    if not (5 <= x < width - 5 and 5 <= y < height - 5):
        return False
    for row in range(int(y)-5, int(y)+6):
        for col in range(int(x)-5, int(x)+6):
            if cells[(height-1-row)*width+col] & 7 != 7:
                return False
    # A conservative bound also covers angled exclusion zones.
    for shape in frame["forbidden"] + frame["dry"] + frame["walls"]:
        xs, ys = zip(*shape)
        if min(xs)-6 <= x <= max(xs)+6 and min(ys)-6 <= y <= max(ys)+6:
            return False
    return True


def _cells(raw, dim):
    if not raw or len(raw) > 8_000_000 or raw[:2] != b"rr":
        return None
    cursor = struct.unpack_from("<H", raw, 2)[0]
    cells = None
    for _ in range(512):
        if cursor == len(raw):
            return cells
        kind, head, size = struct.unpack_from("<HHI", raw, cursor)
        end = cursor + head + size
        if head < 8 or end > len(raw):
            return None
        if kind == 2:
            if head < 24 or cells is not None:
                return None
            box = struct.unpack_from("<iiii", raw, cursor + head - 16)
            if box != (dim.top, dim.left, dim.height, dim.width):
                return None
            if not (0 <= dim.top < dim.top + dim.height <= 1024
                    and 0 <= dim.left < dim.left + dim.width <= 1024 and size == dim.height * dim.width):
                return None
            cells = bytearray(raw[cursor + head:end])
        cursor = end
    return None


def _carpet_mask(indices, cells):
    """V1 block 17. Store one bit per cell in grid order, least significant bit first."""
    if not isinstance(indices, (set, frozenset)) or not indices or len(indices) > len(cells):
        return None
    mask = bytearray((len(cells) + 7) // 8)
    for i in indices:
        if type(i) is not int or not 0 <= i < len(cells):
            return None
        # Removed cells are already zero. Skip carpet on walls and outside the map.
        if cells[i] & 7 == 7:
            mask[i >> 3] |= 1 << (i & 7)
    return base64.b64encode(mask).decode("ascii") if any(mask) else None


def scene(content):
    """Fall back to the SDK's PNG when the format is unknown. Never invent a floor plan."""
    try:
        data = content.map_data
        dim = data.image.dimensions
        cells = _cells(content.raw_api_response, dim)
        if not cells or type(data.additional_parameters.get("map_index")) is not int:
            return None
        for index in data.additional_parameters.get("removed_map") or ():
            if 0 <= index < len(cells):
                cells[index] = 0

        def point(x, y):
            a, b = x / 50 - dim.left + 0.5, dim.height - y / 50 + dim.top - 0.5
            if not (math.isfinite(a) and math.isfinite(b) and abs(a) < 2048 and abs(b) < 2048):
                raise ValueError
            return [round(a, 2), round(b, 2)]

        def xy(p):
            return point(p.x, p.y) if p else None

        def polygons(shapes):
            return [[point(a.x0, a.y0), point(a.x1, a.y1), point(a.x2, a.y2), point(a.x3, a.y3)]
                    for a in islice(shapes or (), 64)]

        paths = []
        budget = 12000
        for part in islice(data.path.path if data.path else (), 128):
            sampled = [xy(p) for p in islice(part, budget)]
            paths.append(sampled)
            budget -= len(sampled)
            if budget == 0:
                break
        frame = dict(width=dim.width, height=dim.height, cells=base64.b64encode(cells).decode("ascii"),
                     bot=xy(data.vacuum_position), dock=xy(data.charger), paths=paths,
                     walls=[[point(w.x0, w.y0), point(w.x1, w.y1)] for w in islice(data.walls or (), 64)],
                     forbidden=polygons(data.no_go_areas), dry=polygons(data.no_mopping_areas))
        if carpet := _carpet_mask(getattr(data, "carpet_map", None), cells):
            frame["carpet"] = carpet
        return frame
    except (AttributeError, ValueError, TypeError, IndexError, OverflowError, struct.error):
        return None
