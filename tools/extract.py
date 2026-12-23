"""Extract translatable FStrings from a cooked UE5 game tree.

Output: JSON lines {"s": "<english string>", "n": occurrences, "f": [first files]}
Strings are the stable keys: translations survive game updates because the
patcher re-scans the new build and matches by string value.
"""
import os, re, sys, json, struct

CYR = re.compile(r'[\u0400-\u04FF]')
EN = re.compile(r'[A-Za-z]')
UE_INTERNAL = re.compile(r'^(WidgetTree|BlueprintGeneratedClass|Default__.*|.*_C|.*_GEN_VARIABLE|.*__DelegateSignature)$')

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

def translatable(s):
    if CYR.search(s):
        return False
    if not EN.search(s):
        return False
    if '/' in s or '\\' in s or '::' in s:
        return False
    if s.startswith(('BP_', 'Default__')) or UE_INTERNAL.match(s):
        return False
    letters = sum(1 for c in s if c.isalpha())
    if letters < 4:
        return False
    if ' ' in s:
        return True
    return s.isalpha() and s[0].isupper() and len(s) >= 4

def main(root):
    seen = {}
    for dirpath, dirs, files in os.walk(root):
        for f in files:
            if not f.endswith(('.uexp', '.umap', '.ufont')):
                continue
            p = os.path.join(dirpath, f)
            rel = os.path.relpath(p, root)
            b = open(p, 'rb').read()
            for off, s in fstrings(b):
                if not translatable(s):
                    continue
                rec = seen.get(s)
                if rec is None:
                    seen[s] = {'s': s, 'n': 1, 'f': [rel]}
                else:
                    rec['n'] += 1
                    if len(rec['f']) < 3 and rel not in rec['f']:
                        rec['f'].append(rel)
    for rec in sorted(seen.values(), key=lambda r: -r['n']):
        print(json.dumps(rec, ensure_ascii=False))

if __name__ == '__main__':
    main(sys.argv[1])
