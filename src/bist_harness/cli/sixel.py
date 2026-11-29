"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

A small Sixel encoder so charts can be drawn inside Sixel-capable terminals.

Output is ``ESC P q`` + raster attributes + colour registers (0-100 scale) + six-pixel
bands (``$`` returns to the band start for the next colour, ``-`` moves down a band,
``!n`` repeats a sixel character) + ``ESC \\``. Work is done per band with numpy.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

_DCS = "\x1bPq"
_ST = "\x1b\\"


def clamp_width(cells: int, cell_px: int = 10) -> int:
    """Image width in pixels for a terminal ``cells`` wide, limited to 320..1400."""
    return min(1400, max(320, cells * cell_px))


def _flatten(image: Image.Image) -> Image.Image:
    """RGB copy of ``image``; any transparency is composited onto white."""
    if image.mode in ("RGBA", "LA", "P", "PA"):
        rgba = image.convert("RGBA")
        base = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(base, rgba).convert("RGB")
    return image.convert("RGB")


def _indexed(rgb: Image.Image, max_colors: int) -> tuple[np.ndarray, np.ndarray]:
    """Return (H x W palette indices, N x 3 palette) with at most ``max_colors`` colours."""
    arr = np.asarray(rgb, dtype=np.uint8)
    packed = (
        (arr[..., 0].astype(np.uint32) << 16)
        | (arr[..., 1].astype(np.uint32) << 8)
        | arr[..., 2].astype(np.uint32)
    )
    uniq, inverse = np.unique(packed, return_inverse=True)
    if len(uniq) <= max_colors:
        palette = np.stack([(uniq >> 16) & 255, (uniq >> 8) & 255, uniq & 255], axis=1)
        return inverse.reshape(packed.shape), palette
    quant = rgb.quantize(colors=max_colors, method=Image.Quantize.MEDIANCUT)
    raw = quant.getpalette() or []
    n = max(int(np.asarray(quant).max()) + 1, 1)
    palette = np.asarray(raw[: n * 3], dtype=np.uint16).reshape(-1, 3)
    return np.asarray(quant, dtype=np.intp), palette


def _runs(chars: np.ndarray) -> str:
    """Run-length encode an array of sixel character codes (``!n`` for runs >= 4)."""
    change = np.flatnonzero(np.diff(chars)) + 1
    starts = np.concatenate(([0], change))
    lengths = np.diff(np.concatenate((starts, [len(chars)])))
    parts: list[str] = []
    for start, length in zip(starts.tolist(), lengths.tolist(), strict=True):
        ch = chr(int(chars[start]))
        parts.append(f"!{length}{ch}" if length >= 4 else ch * length)
    return "".join(parts)


def encode(image: Image.Image, *, max_colors: int = 256) -> str:
    """Encode ``image`` as a Sixel string (alpha is flattened onto white)."""
    rgb = _flatten(image)
    width, height = rgb.size
    idx, palette = _indexed(rgb, max_colors)
    out: list[str] = [_DCS, f'"1;1;{width};{height}']
    for i, (r, g, b) in enumerate(palette.tolist()):
        out.append(f"#{i};2;{round(r * 100 / 255)};{round(g * 100 / 255)};{round(b * 100 / 255)}")
    weights = (1 << np.arange(6, dtype=np.int64))[:, None]
    for top in range(0, height, 6):
        band = idx[top : top + 6]
        w = weights[: band.shape[0]]
        colours = np.unique(band).tolist()
        for n, colour in enumerate(colours):
            bits = ((band == colour) * w).sum(axis=0)
            out.append(f"#{colour}")
            out.append(_runs(bits + 63))
            out.append("$" if n < len(colours) - 1 else "")
        if top + 6 < height:
            out.append("-")
    out.append(_ST)
    return "".join(out)


def encode_png(path: Path, *, width: int, max_colors: int = 256) -> str:
    """Load a PNG, scale it to ``width`` keeping aspect, quantize and encode it."""
    with Image.open(path) as src:
        img = _flatten(src)
    if img.width != width:
        height = max(1, round(img.height * width / img.width))
        img = img.resize((width, height), Image.Resampling.LANCZOS)
    img = img.quantize(colors=max_colors, method=Image.Quantize.MEDIANCUT)
    return encode(img, max_colors=max_colors)
