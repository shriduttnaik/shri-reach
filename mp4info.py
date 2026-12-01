"""Length and picture size of an MP4/MOV file, read from its header boxes (no ffmpeg needed)."""
import struct

CONTAINERS = {b"moov", b"trak", b"mdia", b"minf", b"stbl", b"edts"}


def _boxes(buf, start, end):
    i = start
    while i + 8 <= end:
        size, kind = struct.unpack(">I4s", buf[i:i + 8])
        head = 8
        if size == 1:
            size = struct.unpack(">Q", buf[i + 8:i + 16])[0]
            head = 16
        elif size == 0:
            size = end - i
        if size < head:
            return
        yield kind, i + head, min(i + size, end)
        i += size


def _moov(f):
    """The whole moov box (it can sit at the start or the end of the file)."""
    f.seek(0, 2)
    total = f.tell()
    pos = 0
    while pos + 8 <= total:
        f.seek(pos)
        head = f.read(16)
        size, kind = struct.unpack(">I4s", head[:8])
        if size == 1:
            size = struct.unpack(">Q", head[8:16])[0]
        elif size == 0:
            size = total - pos
        if size < 8:
            return None
        if kind == b"moov":
            if size > 200 * 1024 * 1024:
                return None
            f.seek(pos)
            return f.read(size)
        pos += size
    return None


def info(path):
    """{"seconds": float, "width": int, "height": int} - empty values when the file cannot be read."""
    out = {"seconds": 0.0, "width": 0, "height": 0}
    try:
        with open(path, "rb") as f:
            moov = _moov(f)
    except OSError:
        return out
    if not moov:
        return out
    for kind, s, e in _boxes(moov, 8, len(moov)):
        if kind == b"mvhd":
            v = moov[s]
            if v == 1:
                scale, dur = struct.unpack(">IQ", moov[s + 20:s + 32])
            else:
                scale, dur = struct.unpack(">II", moov[s + 12:s + 20])
            if scale:
                out["seconds"] = round(dur / scale, 2)
        elif kind == b"trak":
            w, h, video = _trak(moov, s, e)
            if video and w and h and not out["width"]:
                out["width"], out["height"] = w, h
    return out


def _trak(buf, s, e):
    w = h = 0
    video = False
    for kind, a, b in _boxes(buf, s, e):
        if kind == b"tkhd":
            v = buf[a]
            m = a + (4 + 32 if v == 1 else 4 + 20) + 8 + 8  # skip times/ids, reserved, layer..volume
            a_, b_ = struct.unpack(">ii", buf[m:m + 8])
            w, h = struct.unpack(">II", buf[m + 36:m + 44])
            w, h = w >> 16, h >> 16
            if a_ == 0 and abs(b_) == 0x10000:  # turned 90 or 270 degrees: the picture shows the other way round
                w, h = h, w
        elif kind == b"mdia":
            for k2, a2, b2 in _boxes(buf, a, b):
                if k2 == b"hdlr" and buf[a2 + 8:a2 + 12] == b"vide":
                    video = True
    return w, h, video
