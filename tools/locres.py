"""Minimal UE5 .locres reader/writer (optimized format, version 3).

Layout (reverse engineered from Odd Town / UE 5.3):
  header (50 bytes): magic u32, version u8, ..., StringTableOffset (u32 at 0x11)
  entries: [FString key][u32 a][u32 string_index][u32 c]  x EntryCount
  string table at StringTableOffset:
      [u32 count][ [i32 len][payload][u32 refcount] ] x count
Payload is UTF-16LE when len < 0 (len = -chars incl NUL), ANSI otherwise.
"""
import struct

MAGIC = 0x7574140E

class Locres:
    def __init__(self, data):
        self.header = bytearray(data[:50])
        magic, = struct.unpack_from('<I', self.header, 0)
        assert magic == MAGIC, hex(magic)
        self.version = self.header[4]
        self.table_off, = struct.unpack_from('<I', self.header, 0x11)
        self.entries = []  # (key, a, string_index, c)
        o = 50
        while o < self.table_off:
            key, o = self._read_fstring(data, o)
            a, idx, c = struct.unpack_from('<III', data, o); o += 12
            self.entries.append([key, a, idx, c])
        self.strings = []  # (text, refcount)
        o = self.table_off
        count, = struct.unpack_from('<I', data, o); o += 4
        for _ in range(count):
            s, o = self._read_fstring(data, o)
            rc, = struct.unpack_from('<I', data, o); o += 4
            self.strings.append([s, rc])
        assert o == len(data), (o, len(data))

    @staticmethod
    def _read_fstring(data, o):
        ln, = struct.unpack_from('<i', data, o); o += 4
        if ln < 0:
            n = -ln
            return data[o:o + 2 * n].decode('utf-16-le').rstrip('\x00'), o + 2 * n
        return data[o:o + ln].decode('latin-1').rstrip('\x00'), o + ln

    @staticmethod
    def _fstring(s):
        if all(ord(c) < 256 for c in s):
            return struct.pack('<i', len(s) + 1) + s.encode('latin-1') + b'\x00'
        return struct.pack('<i', -(len(s) + 1)) + s.encode('utf-16-le') + b'\x00\x00'

    def value(self, entry):
        return self.strings[entry[2]][0]

    def set_value(self, entry, text):
        for i, (s, rc) in enumerate(self.strings):
            if s == text:
                entry[2] = i
                self.strings[i][1] += 1
                return
        self.strings.append([text, 1])
        entry[2] = len(self.strings) - 1

    def to_bytes(self):
        table = bytearray()
        table += struct.pack('<I', len(self.strings))
        for s, rc in self.strings:
            table += self._fstring(s)
            table += struct.pack('<I', rc)
        out = bytearray(self.header)
        out += b''.join(self._fstring(k) + struct.pack('<III', a, i, c)
                        for k, a, i, c in self.entries)
        table_off = len(out)
        struct.pack_into('<I', out, 0x11, table_off)
        out += table
        return bytes(out)

    def as_dict(self):
        return {e[0]: self.value(e) for e in self.entries}

if __name__ == '__main__':
    import sys
    l = Locres(open(sys.argv[1], 'rb').read())
    print('version', l.version, 'entries', len(l.entries), 'strings', len(l.strings), 'table@', l.table_off)
    for e in l.entries[:5]:
        print(e[0], '->', l.value(e)[:60], e[1:])
    # round-trip check
    assert Locres(l.to_bytes()).as_dict() == l.as_dict()
    print('roundtrip ok')
