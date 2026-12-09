"""Validate static PNG uploads before storing or serving them."""
import struct
import zlib

SIGNATURE = b"\x89PNG\r\n\x1a\n"
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
DEPTHS = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}
ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
         (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))


def valid_png(data):
    if not data.startswith(SIGNATURE):
        return False
    try:
        return inspect_chunks(data)
    except (ValueError, struct.error, zlib.error):
        return False


def inspect_chunks(data):
    offset = len(SIGNATURE)
    header = None
    palette = False
    compressed = bytearray()
    data_finished = False
    while offset + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, offset)
        start = offset + 8
        end = start + length
        if end + 4 > len(data) or not kind.isalpha() or not kind[2:3].isupper():
            return False
        payload = data[start:end]
        checksum, = struct.unpack_from(">I", data, end)
        if zlib.crc32(kind + payload) != checksum:
            return False
        offset = end + 4

        if header is None:
            if kind != b"IHDR":
                return False
            header = struct.unpack(">IIBBBBB", payload)
            width, height, depth, color, compression, filtering, interlace = header
            if (not 0 < width * height <= 20_000_000 or depth not in DEPTHS.get(color, ())
                    or compression or filtering or interlace not in (0, 1)):
                return False
        elif kind == b"PLTE":
            if (palette or compressed or color in (0, 4) or not 0 < length <= 768
                    or length % 3 or (color == 3 and length // 3 > 2 ** depth)):
                return False
            palette = True
        elif kind == b"IDAT":
            if data_finished or (color == 3 and not palette):
                return False
            compressed.extend(payload)
        elif kind == b"IEND":
            return length == 0 and offset == len(data) and valid_scanlines(header, compressed)
        elif kind[0:1].isupper() or kind in (b"acTL", b"fcTL", b"fdAT"):
            return False
        elif compressed:
            data_finished = True
    return False


def valid_scanlines(header, compressed):
    width, height, depth, color, _, _, interlace = header
    passes = ADAM7 if interlace else ((0, 0, 1, 1),)
    layouts = []
    for x, y, x_stride, y_stride in passes:
        columns = (width - x + x_stride - 1) // x_stride
        rows = (height - y + y_stride - 1) // y_stride
        if columns > 0 and rows > 0:
            row_bytes = (columns * depth * CHANNELS[color] + 7) // 8
            layouts.append((rows, row_bytes + 1))

    expected = sum(rows * stride for rows, stride in layouts)
    if expected > 64 * 1024 * 1024:
        return False
    decoder = zlib.decompressobj()
    decoded = decoder.decompress(compressed, expected + 1)
    if len(decoded) != expected or not decoder.eof or decoder.unused_data:
        return False
    offset = 0
    for rows, stride in layouts:
        end = offset + rows * stride
        if any(value > 4 for value in decoded[offset:end:stride]):
            return False
        offset = end
    return True
