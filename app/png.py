"""Cut the empty space below a screenshot (standard library only)."""

from __future__ import annotations

import struct
import zlib

_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}


def _chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def trim_bottom(data: bytes, keep: int) -> tuple[bytes, int]:
    """Remove identical rows at the bottom except `keep` of them. Returns (png, number of identical rows found).

    A PNG row depends only on the rows above it, so rows can be dropped from the end without decoding any pixels.
    """
    if not data.startswith(_SIGNATURE):
        raise ValueError("Not a PNG file.")
    chunks, pos = [], len(_SIGNATURE)
    while pos < len(data):
        size, kind = struct.unpack(">I4s", data[pos:pos + 8])
        chunks.append((kind, data[pos + 8:pos + 8 + size]))
        pos += size + 12
    header = chunks[0][1]
    width, height, depth, color = struct.unpack(">IIBB", header[:10])
    stride = 1 + (width * depth * _CHANNELS[color] + 7) // 8
    rows = zlib.decompress(b"".join(body for kind, body in chunks if kind == b"IDAT"))
    last = rows[-stride:]
    empty = 1
    while empty < height and rows[-(empty + 1) * stride:-empty * stride] == last:
        empty += 1
    if empty <= keep:
        return data, empty
    height -= empty - keep
    extra = b"".join(_chunk(kind, body) for kind, body in chunks[1:] if kind not in (b"IDAT", b"IEND"))
    new_header = struct.pack(">II", width, height) + header[8:]
    return _SIGNATURE + _chunk(b"IHDR", new_header) + extra + _chunk(b"IDAT", zlib.compress(rows[:height * stride], 4)) + _chunk(b"IEND", b""), empty
