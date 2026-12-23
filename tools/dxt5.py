"""DXT5 (BC3) block decode/encode for single-mip Texture2D payloads."""
import struct

def _expand565(c):
    r = (c >> 11) & 31; g = (c >> 5) & 63; b = c & 31
    return ((r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2))

def decode(data, w, h):
    """data: bytes -> bytearray RGBA row-major w*h*4."""
    out = bytearray(w * h * 4)
    bw = (w + 3) // 4; bh = (h + 3) // 4
    o = 0
    for by in range(bh):
        for bx in range(bw):
            blk = data[o:o+16]; o += 16
            a0, a1 = blk[0], blk[1]
            alphas = [a0, a1]
            if a0 > a1:
                for i in range(1, 7): alphas.append(((7-i)*a0 + i*a1)//7)
            else:
                for i in range(1, 5): alphas.append(((5-i)*a0 + i*a1)//5)
                alphas += [0, 255]
            bits = int.from_bytes(blk[2:8], 'little')
            c0, c1 = struct.unpack_from('<HH', blk, 8)
            idx = int.from_bytes(blk[12:16], 'little')
            cols = [_expand565(c0), _expand565(c1)]
            if c0 > c1:
                cols.append(tuple(((2*cols[0][i]+cols[1][i])//3) for i in range(3)))
                cols.append(tuple(((cols[0][i]+2*cols[1][i])//3) for i in range(3)))
            else:
                cols.append(tuple(((cols[0][i]+cols[1][i])//2) for i in range(3)))
                cols.append((0, 0, 0))
            for py in range(4):
                for px in range(4):
                    p = py*4+px
                    x, y = bx*4+px, by*4+py
                    if x >= w or y >= h: continue
                    ai = (bits >> (3*p)) & 7
                    ci = (idx >> (2*p)) & 3
                    d = (y*w+x)*4
                    r,g,b = cols[ci]
                    out[d:d+4] = bytes((r,g,b,alphas[ai]))
    return out

def _quant565(r,g,b):
    return (((r*31+127)//255) << 11) | (((g*63+127)//255) << 5) | ((b*31+127)//255)

def encode_block(px):
    """px: 16 RGBA tuples -> 16 DXT5 bytes."""
    amax, amin = max(p[3] for p in px), min(p[3] for p in px)
    aidx = []
    for p in px:
        if amax == amin: aidx.append(0)
        else: aidx.append(round((amax-p[3])/(amax-amin)*7))
    abits = 0
    for i,a in enumerate(aidx): abits |= a << (3*i)
    dark = min(px, key=lambda p: p[0]*30+p[1]*59+p[2]*11)
    lite = max(px, key=lambda p: p[0]*30+p[1]*59+p[2]*11)
    c0 = _quant565(*lite[:3]); c1 = _quant565(*dark[:3])
    if c0 < c1: c0, c1 = c1, c0
    cols = [_expand565(c0), _expand565(c1)]
    cols.append(tuple((2*cols[0][i]+cols[1][i])//3 for i in range(3)))
    cols.append(tuple((cols[0][i]+2*cols[1][i])//3 for i in range(3)))
    cidx = []
    for p in px:
        best, bj = 1<<62, 0
        for j,c in enumerate(cols):
            dist = sum((p[i]-c[i])**2 for i in range(3))
            if dist < best: best, bj = dist, j
        cidx.append(bj)
    cbits = 0
    for i,c in enumerate(cidx): cbits |= c << (2*i)
    return bytes((amax, amin)) + abits.to_bytes(6,'little') + struct.pack('<HH', c0, c1) + cbits.to_bytes(4,'little')

def encode(rgba, w, h):
    """rgba bytes -> DXT5 bytes. Per-block endpoints = min/max luminance pixels."""
    out = bytearray()
    bw = (w+3)//4; bh = (h+3)//4
    for by in range(bh):
        for bx in range(bw):
            px = []
            for py in range(4):
                for px_ in range(4):
                    x = min(bx*4+px_, w-1); y = min(by*4+py, h-1)
                    d = (y*w+x)*4
                    px.append(tuple(rgba[d:d+4]))
            amax, amin = max(p[3] for p in px), min(p[3] for p in px)
            aidx = []
            for p in px:
                if amax == amin: aidx.append(0)
                else: aidx.append(round((amax-p[3])/(amax-amin)*7))
            abits = 0
            for i,a in enumerate(aidx): abits |= a << (3*i)
            # colour endpoints: darkest / brightest by luminance
            dark = min(px, key=lambda p: p[0]*30+p[1]*59+p[2]*11)
            lite = max(px, key=lambda p: p[0]*30+p[1]*59+p[2]*11)
            c0 = _quant565(*lite[:3]); c1 = _quant565(*dark[:3])
            if c0 < c1: c0, c1 = c1, c0
            cols = [_expand565(c0), _expand565(c1)]
            cols.append(tuple((2*cols[0][i]+cols[1][i])//3 for i in range(3)))
            cols.append(tuple((cols[0][i]+2*cols[1][i])//3 for i in range(3)))
            cidx = []
            for p in px:
                best, bj = 1<<62, 0
                for j,c in enumerate(cols):
                    dist = sum((p[i]-c[i])**2 for i in range(3))
                    if dist < best: best, bj = dist, j
                cidx.append(bj)
            cbits = 0
            for i,c in enumerate(cidx): cbits |= c << (2*i)
            out += bytes((amax, amin)) + abits.to_bytes(6,'little')
            out += struct.pack('<HH', c0, c1) + cbits.to_bytes(4,'little')
    return bytes(out)
