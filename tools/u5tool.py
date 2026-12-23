"""U5Tool: patch FStrings inside cooked UE5 pak assets (uasset+uexp pairs).

Works by locating the export table, auto-detecting the SerialSize/SerialOffset
fields, then shifting every export offset after an edited string and growing the
owning export's size. No engine source required.
"""
import struct, os, sys, json

def read_fstring(b, off):
    n = struct.unpack_from('<i', b, off)[0]; off += 4
    if n == 0:
        return '', off
    if n < 0:
        n = -n
        return b[off:off + 2 * n].decode('utf-16-le').rstrip('\x00'), off + 2 * n
    return b[off:off + n].decode('latin-1').rstrip('\x00'), off + n

def parse_summary(b):
    off = 0
    magic, = struct.unpack_from('<I', b, off); off += 4
    assert magic == 0x9E2A83C1, hex(magic)
    legacy, = struct.unpack_from('<i', b, off); off += 4
    if legacy != -4:
        off += 16
    cnt, = struct.unpack_from('<i', b, off); off += 4 + 20 * cnt
    off += 4  # total header size
    pkgname, off = read_fstring(b, off)
    off += 4  # flags
    name_count, name_offset = struct.unpack_from('<ii', b, off); off += 8
    # names table end = import offset, locate import table by validating 32-byte entries later
    names = []
    p = name_offset
    for _ in range(name_count):
        s, p = read_fstring(b, p); p += 4
        names.append(s)
    name_end = p
    ints = []
    q = off
    for _ in range(64):
        v, = struct.unpack_from('<i', b, q); q += 4
        ints.append(v)
    imp_count = 0
    for i in range(len(ints) - 1):
        if ints[i] > 0 and ints[i + 1] == name_end and name_end + 32 * ints[i] <= len(b):
            imp_count = ints[i]
            break
    # export table: find (count, offset) pair after imports where offset == imp_off + 32*imp_count
    imp_end = name_end + 32 * imp_count
    exp_count = exp_off = 0
    for i in range(len(ints) - 1):
        if ints[i] > 0 and ints[i + 1] == imp_end:
            exp_count, exp_off = ints[i], ints[i + 1]
            break
    return dict(pkgname=pkgname, names=names, imp_count=imp_count, imp_off=name_end,
                exp_count=exp_count, exp_off=exp_off, uasset_size=len(b))

def detect_exports(b, info, uexp_size):
    """Return (entry_size, pos_size, pos_off) or None."""
    exp_off, exp_n = info['exp_off'], info['exp_count']
    uasset_size = info['uasset_size']
    total = uasset_size + uexp_size
    best = None
    for es in range(64, 201, 4):
        if exp_off + es * exp_n > len(b):
            continue
        for pos in range(0, es - 16, 4):
            prev = uasset_size - 1
            ok = 0
            for k in range(0, min(exp_n, 500)):
                e = exp_off + k * es
                s, = struct.unpack_from('<q', b, e + pos)
                o, = struct.unpack_from('<q', b, e + pos + 8)
                if 0 <= o < total and 0 <= s <= total and o >= prev and o + s <= total:
                    ok += 1
                    prev = o
                else:
                    break
            if ok >= min(exp_n, 500) and (best is None or ok > best[0]):
                best = (ok, es, pos)
    if not best:
        return None
    return best[1], best[2], best[2] + 8

def fstrings(b, minlen=3):
    out = []
    i = 0
    n = len(b)
    while i + 4 <= n:
        ln, = struct.unpack_from('<i', b, i)
        if -4096 < ln < 0 and i + 4 + 2 * (-ln) <= n:
            chunk = b[i + 4:i + 4 + 2 * (-ln)]
            try:
                s = chunk.decode('utf-16-le')
            except UnicodeDecodeError:
                i += 1
                continue
            if s.endswith('\x00') and all(31 < ord(c) or c == '\n' for c in s[:-1]):
                body = s[:-1]
                if len(body) >= minlen:
                    out.append((i, body))
                    i += 4 + 2 * (-ln)
                    continue
        elif 4 < ln < 8192 and i + 4 + ln <= n:
            chunk = b[i + 4:i + 4 + ln]
            if chunk.endswith(b'\x00') and all(31 < c or c == 10 for c in chunk[:-1]):
                s = chunk.decode('latin-1')
                if len(s) - 1 >= minlen:
                    out.append((i, s[:-1]))
                    i += 4 + ln
                    continue
        i += 1
    return out

class Package:
    def __init__(self, uasset_path):
        self.uasset_path = uasset_path
        base = uasset_path.rsplit('.', 1)[0]
        self.uexp_path = base + '.uexp'
        self.uasset = bytearray(open(uasset_path, 'rb').read())
        self.uexp = bytearray(open(self.uexp_path, 'rb').read())
        self.info = parse_summary(bytes(self.uasset))
        det = detect_exports(bytes(self.uasset), self.info, len(self.uexp))
        if det is None:
            raise RuntimeError('export table not detected in ' + uasset_path)
        self.es, self.pos_size, self.pos_off = det

    def exports(self):
        out = []
        for k in range(self.info['exp_count']):
            e = self.info['exp_off'] + k * self.es
            s, = struct.unpack_from('<q', self.uasset, e + self.pos_size)
            o, = struct.unpack_from('<q', self.uasset, e + self.pos_off)
            out.append((k, s, o))
        return out

    def patch_string(self, uexp_off, new_text, expect=None):
        """Replace the FString at uexp_off with UTF-16 new_text (resizes and fixes offsets)."""
        ln, = struct.unpack_from('<i', self.uexp, uexp_off)
        if ln == 0:
            raise ValueError('empty string at offset')
        if ln < 0:
            old = bytes(self.uexp[uexp_off + 4:uexp_off + 4 - 2 * ln]).decode('utf-16-le').rstrip('\x00')
            old_payload_len = -2 * ln
        else:
            old = bytes(self.uexp[uexp_off + 4:uexp_off + 4 + ln]).decode('latin-1').rstrip('\x00')
            old_payload_len = ln
        if expect is not None and old != expect:
            raise ValueError(f'string mismatch: {old!r} != {expect!r}')
        new_payload = new_text.encode('utf-16-le') + b'\x00\x00'
        delta = len(new_payload) - old_payload_len
        prefix = struct.pack('<i', -(len(new_text) + 1))
        self.uexp[uexp_off:uexp_off + 4 + old_payload_len] = prefix + new_payload
        target = self.info['uasset_size'] + uexp_off
        for k in range(self.info['exp_count']):
            e = self.info['exp_off'] + k * self.es
            s, = struct.unpack_from('<q', self.uasset, e + self.pos_size)
            o, = struct.unpack_from('<q', self.uasset, e + self.pos_off)
            if o > target:
                struct.pack_into('<q', self.uasset, e + self.pos_off, o + delta)
            elif o <= target < o + s:
                struct.pack_into('<q', self.uasset, e + self.pos_size, s + delta)
        return delta

    def save(self, out_dir):
        os.makedirs(out_dir, exist_ok=True)
        rel = os.path.basename(self.uasset_path)
        a = os.path.join(out_dir, rel)
        x = os.path.join(out_dir, rel.rsplit('.', 1)[0] + '.uexp')
        open(a, 'wb').write(self.uasset)
        open(x, 'wb').write(self.uexp)
        return a, x

if __name__ == '__main__':
    pk = Package(sys.argv[1])
    print('pkg', pk.info['pkgname'], 'exports', pk.info['exp_count'],
          'entry size', pk.es, 'size@', pk.pos_size, 'off@', pk.pos_off)
    exp = pk.exports()
    print('first', exp[:3], 'last', exp[-3:])
