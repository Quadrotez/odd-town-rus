"""Harvest en->ru pairs by walking both uexp streams in parallel.

Same game version => identical structure, only string payloads differ.
At each divergence we try to parse an FString on both sides and pair them.
Accepted pairs must be english(source) -> russian(target).
"""
import os, sys, json, re, struct
from u5tool import fstrings

CYR = re.compile(r'[\u0400-\u04FF]')

def parse_str_at(b, i):
    n = len(b)
    if i + 4 > n:
        return None
    ln, = struct.unpack_from('<i', b, i)
    if -4096 < ln < 0 and i + 4 + 2 * (-ln) <= n:
        chunk = b[i + 4:i + 4 + 2 * (-ln)]
        try:
            s = chunk.decode('utf-16-le')
        except UnicodeDecodeError:
            return None
        if s.endswith('\x00') and all(31 < ord(c) or c == '\n' for c in s[:-1]):
            return s[:-1], i + 4 + 2 * (-ln)
    elif 4 < ln < 8192 and i + 4 + ln <= n:
        chunk = b[i + 4:i + 4 + ln]
        if chunk.endswith(b'\x00') and all(31 < c or c == 10 for c in chunk[:-1]):
            return chunk[:-1].decode('latin-1'), i + 4 + ln
    return None

def align(a, b):
    pairs = []
    i = j = 0
    la, lb = len(a), len(b)
    while i < la and j < lb:
        if a[i] == b[j]:
            i += 1; j += 1
            continue
        sa = parse_str_at(a, i)
        sb = parse_str_at(b, j)
        if sa and sb:
            pairs.append((sa[0], sb[0]))
            i, j = sa[1], sb[1]
            continue
        i += 1; j += 1
    return pairs

def main(game_root, ref_root, out_path):
    pairs = {}
    conflicts = 0
    for dirpath, dirs, files in os.walk(ref_root):
        for f in files:
            if not f.endswith(('.uexp', '.umap', '.ufont')):
                continue
            rp = os.path.join(dirpath, f)
            rel = os.path.relpath(rp, ref_root)
            gp = os.path.join(game_root, rel)
            if not os.path.exists(gp):
                continue
            a = open(gp, 'rb').read()
            b = open(rp, 'rb').read()
            for e, r in align(a, b):
                if not CYR.search(r) or CYR.search(e):
                    continue
                if e in pairs and pairs[e] != r:
                    conflicts += 1
                    continue
                pairs[e] = r
    json.dump(pairs, open(out_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, sort_keys=True)
    print(f'pairs: {len(pairs)}, conflicts: {conflicts}', file=sys.stderr)

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3])
