"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The portfolio "B" logo drawn with half-block characters.

The SVG (two filled rounded rectangles and one stroked closed path) is parsed by a tiny
reader that understands only what that file uses, rasterized with Pillow and packed two
pixel rows per text row. Any failure falls back to a hand-drawn ASCII monogram.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree

ASSET = Path(__file__).resolve().parent / "assets" / "logo.svg"

ASCII_LOGO: tuple[str, ...] = (
    " ___________  ",
    "|  _______  \\ ",
    "| |       | | ",
    "| |_______| | ",
    "|  _______  / ",
    "| |       | | ",
    "| |       | | ",
    "| |_______| | ",
    "|___________/ ",
)

_BEZIER_STEPS = 16
_SUPERSAMPLE = 6
_THRESHOLD = 0.35
_TOKEN = re.compile(r"[MLCHVZmlchvz]|-?\d*\.?\d+(?:[eE][-+]?\d+)?")
_ARITY = {"M": 2, "L": 2, "C": 6, "H": 1, "V": 1, "Z": 0}

Point = tuple[float, float]
ViewBox = tuple[float, float, float, float]


@dataclass
class Shape:
    kind: str  # "rect" or "path"
    x: float = 0.0
    y: float = 0.0
    width: float = 0.0
    height: float = 0.0
    rx: float = 0.0
    stroke_width: float = 0.0
    subpaths: list[list[Point]] = field(default_factory=list)


def _bezier(p0: Point, p1: Point, p2: Point, p3: Point) -> list[Point]:
    pts = []
    for i in range(1, _BEZIER_STEPS + 1):
        t = i / _BEZIER_STEPS
        u = 1 - t
        pts.append(
            (
                u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
                u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1],
            )
        )
    return pts


def _parse_path(d: str) -> list[list[Point]]:
    """Absolute M/L/C/H/V/Z commands -> closed polylines (one per subpath)."""
    tokens = _TOKEN.findall(d)
    subpaths: list[list[Point]] = []
    cur: list[Point] = []
    pos: Point = (0.0, 0.0)
    cmd = ""
    i = 0

    def take(n: int) -> list[float]:
        nonlocal i
        vals = [float(t) for t in tokens[i : i + n]]
        if len(vals) != n:
            raise ValueError("truncated path data")
        i += n
        return vals

    while i < len(tokens):
        tok = tokens[i]
        if tok.isalpha():
            if tok not in _ARITY:
                raise ValueError(f"unsupported path command {tok!r}")
            cmd = tok
            i += 1
            if cmd == "Z":
                if cur:
                    subpaths.append(cur)
                    pos = cur[0]
                cur = []
                continue
        elif not cmd or cmd == "Z":
            raise ValueError("number without a command")
        vals = take(_ARITY[cmd])
        if cmd == "M":
            if cur:
                subpaths.append(cur)
            pos = (vals[0], vals[1])
            cur = [pos]
            cmd = "L"  # implicit lineto after a moveto
        elif cmd == "L":
            pos = (vals[0], vals[1])
            cur.append(pos)
        elif cmd == "H":
            pos = (vals[0], pos[1])
            cur.append(pos)
        elif cmd == "V":
            pos = (pos[0], vals[0])
            cur.append(pos)
        else:  # "C"
            end = (vals[4], vals[5])
            cur.extend(_bezier(pos, (vals[0], vals[1]), (vals[2], vals[3]), end))
            pos = end
    if cur:
        subpaths.append(cur)
    return subpaths


def load_svg_shapes(path: Path) -> tuple[list[Shape], ViewBox]:
    """Parse the logo SVG: <rect> (filled) and <path> (stroked) plus the viewBox."""
    root = ElementTree.fromstring(Path(path).read_text(encoding="utf-8"))
    vb = tuple(float(v) for v in root.attrib["viewBox"].replace(",", " ").split())
    if len(vb) != 4:
        raise ValueError("viewBox needs four numbers")
    shapes: list[Shape] = []
    for el in root.iter():
        name = el.tag.rsplit("}", 1)[-1]
        if name == "rect":
            shapes.append(
                Shape(
                    "rect",
                    x=float(el.attrib["x"]),
                    y=float(el.attrib["y"]),
                    width=float(el.attrib["width"]),
                    height=float(el.attrib["height"]),
                    rx=float(el.attrib.get("rx", 0)),
                )
            )
        elif name == "path":
            shapes.append(
                Shape(
                    "path",
                    stroke_width=float(el.attrib.get("stroke-width", 1)),
                    subpaths=_parse_path(el.attrib["d"]),
                )
            )
    return shapes, (vb[0], vb[1], vb[2], vb[3])


def rasterize(shapes: list[Shape], viewbox: ViewBox, *, rows: int) -> list[list[bool]]:
    """Draw the shapes into a boolean grid ``2*rows`` pixels high.

    A terminal cell is about twice as tall as wide and a text row holds two half-block
    pixels, so the pixels come out roughly square: width = height * (vb width / vb height).
    """
    from PIL import Image, ImageDraw

    vx, vy, vw, vh = viewbox
    height = 2 * rows
    width = max(1, round(height * vw / vh))
    k = _SUPERSAMPLE
    scale = height * k / vh
    img = Image.new("L", (width * k, height * k), 0)
    draw = ImageDraw.Draw(img)

    def px(p: Point) -> Point:
        return ((p[0] - vx) * scale, (p[1] - vy) * scale)

    for s in shapes:
        if s.kind == "rect":
            x0, y0 = px((s.x, s.y))
            x1, y1 = px((s.x + s.width, s.y + s.height))
            draw.rounded_rectangle((x0, y0, x1, y1), radius=s.rx * scale, fill=255)
        else:
            w = max(1, round(s.stroke_width * scale))
            for sub in s.subpaths:
                pts = [px(p) for p in sub]
                draw.line([*pts, pts[0]], fill=255, width=w, joint="curve")
    small = img.resize((width, height), Image.Resampling.BOX)
    cut = int(_THRESHOLD * 255)
    data = small.tobytes()
    return [[data[y * width + x] > cut for x in range(width)] for y in range(height)]


def half_blocks(mask: list[list[bool]]) -> list[str]:
    """Two pixel rows per text row: both on ``█``, top ``▀``, bottom ``▄``, none space."""
    chars = {(True, True): "█", (True, False): "▀", (False, True): "▄", (False, False): " "}
    lines = []
    for y in range(0, len(mask) - 1, 2):
        lines.append("".join(chars[(a, b)] for a, b in zip(mask[y], mask[y + 1], strict=True)))
    return lines


_CACHE: dict[int, tuple[str, ...]] = {}


def render(rows: int = 16) -> tuple[str, ...]:
    """The logo as immutable text lines.

    Only successful renders are cached; any failure returns ``ASCII_LOGO`` without
    pinning it, so a transient error does not stick.
    """
    cached = _CACHE.get(rows)
    if cached is not None:
        return cached
    try:
        shapes, viewbox = load_svg_shapes(ASSET)
        lines = tuple(half_blocks(rasterize(shapes, viewbox, rows=rows)))
        if len(lines) != rows or not any(line.strip() for line in lines):
            raise ValueError("empty raster")
    except Exception:
        return ASCII_LOGO
    _CACHE[rows] = lines
    return lines
