"""app.ico uretici: yesil zemin uzerinde kilit sembolu (saf python)."""
import struct

SS = 4
BIG = 256 * SS  # 1024 px kenar


def px(x, y):
    """x,y -> 0..BIG araliginda renk (r,g,b,a) 0-255."""
    s = float(BIG)
    u, v = x / s, y / s
    # --- zemin: yuvarlatilmis kare, hafif degrade
    r = 0.20
    rad = r
    inside = True
    if u < rad and v < rad:
        inside = (u - rad) ** 2 + (v - rad) ** 2 <= rad ** 2
    elif u > 1 - rad and v < rad:
        inside = (u - (1 - rad)) ** 2 + (v - rad) ** 2 <= rad ** 2
    elif u < rad and v > 1 - rad:
        inside = (u - rad) ** 2 + (v - (1 - rad)) ** 2 <= rad ** 2
    elif u > 1 - rad and v > 1 - rad:
        inside = (u - (1 - rad)) ** 2 + (v - (1 - rad)) ** 2 <= rad ** 2
    if not inside:
        return (0, 0, 0, 0)
    t = v
    bg = (int(21 + 8 * t), int(115 - 30 * t), int(71 - 15 * t), 255)

    # --- kilit govdesi
    bx0, bx1, by0, by1, brad = 0.255, 0.745, 0.475, 0.815, 0.075
    body = False
    if bx0 <= u <= bx1 and by0 <= v <= by1:
        body = True
        if u < bx0 + brad and v < by0 + brad:
            body = (u - (bx0 + brad)) ** 2 + (v - (by0 + brad)) ** 2 <= brad ** 2
        elif u > bx1 - brad and v < by0 + brad:
            body = (u - (bx1 - brad)) ** 2 + (v - (by0 + brad)) ** 2 <= brad ** 2
        elif u < bx0 + brad and v > by1 - brad:
            body = (u - (bx0 + brad)) ** 2 + (v - (by1 - brad)) ** 2 <= brad ** 2
        elif u > bx1 - brad and v > by1 - brad:
            body = (u - (bx1 - brad)) ** 2 + (v - (by1 - brad)) ** 2 <= brad ** 2

    # --- kilit halkasi (U seklinde)
    cx, cy = 0.5, 0.475
    ro, ri = 0.205, 0.125
    d2 = (u - cx) ** 2 + (v - cy) ** 2
    ring = v <= cy and ri * ri <= d2 <= ro * ro
    leg = (0.5 - ro + 0.018 <= u <= 0.5 - ri - 0.018 and cy <= v <= 0.535) or \
          (0.5 + ri + 0.018 <= u <= 0.5 + ro - 0.018 and cy <= v <= 0.535)

    if ring or leg or body:
        # --- delik (halka + ucgen) -> zemin rengi gorunsun
        hx, hy, hr = 0.5, 0.605, 0.062
        hole = (u - hx) ** 2 + (v - hy) ** 2 <= hr ** 2
        if not hole and 0.605 <= v <= 0.735:
            w = 0.030 + (v - 0.605) * 0.30
            hole = abs(u - hx) <= w
        if hole:
            return bg
        return (255, 255, 255, 255)
    return bg


def render():
    grid = [None] * (BIG * BIG)
    for y in range(BIG):
        base = y * BIG
        for x in range(BIG):
            grid[base + x] = px(x, y)
    return grid


def downsample(grid, size):
    f = BIG / float(size)
    out = bytearray()
    for oy in range(size):
        y0, y1 = int(oy * f), int((oy + 1) * f) or (oy + 1)
        for ox in range(size):
            x0, x1 = int(ox * f), int((ox + 1) * f) or (ox + 1)
            n = (x1 - x0) * (y1 - y0)
            r = g = b = a = 0
            for yy in range(y0, y1):
                row = yy * BIG
                for xx in range(x0, x1):
                    p = grid[row + xx]
                    r += p[0]; g += p[1]; b += p[2]; a += p[3]
            out += bytes((b // n, g // n, r // n, a // n))
    return bytes(out)


def ico_entry(size, rgba):
    rows = []
    stride = ((size + 31) // 32) * 4
    mask = b"\x00" * stride
    data = bytearray()
    data += struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    for y in range(size - 1, -1, -1):
        data += rgba[y * size * 4:(y + 1) * size * 4]
    data += mask
    return bytes(data)


def main():
    grid = render()
    sizes = [256, 64, 48, 32, 16]
    imgs = [(s, ico_entry(s, downsample(grid, s))) for s in sizes]
    out = struct.pack("<HHH", 0, 1, len(imgs))
    offset = 6 + 16 * len(imgs)
    for s, blob in imgs:
        w = 0 if s >= 256 else s
        h = 0 if s >= 256 else s
        out += struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    for _s, blob in imgs:
        out += blob
    with open("app.ico", "wb") as fh:
        fh.write(out)
    print("app.ico yazildi, %d bayt" % len(out))


if __name__ == "__main__":
    main()
