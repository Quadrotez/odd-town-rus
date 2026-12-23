"""Apply translations to a cooked UE5 game tree and produce a patch tree.

Usage: python3 apply.py <game_content_dir> <translations.json> <out_dir>

translations.json: {"<english>": "<russian>", "<asset path>::<english>": "<russian>"}
Strings are matched by value (stable across game updates); an optional
per-asset override wins when the same English string needs different
translations in different places.

A fast grep prefilter keeps this usable on a 33k-file content tree.
Only files that actually changed are written to <out_dir>, preserving the
PixelCity/Content/... layout so the result can be packed into a .pak.
"""
import os, sys, json, subprocess, tempfile
from u5tool import Package, fstrings

def candidate_files(root, strings):
    found = set()
    ansi = [s for s in strings if s and '\n' not in s and all(ord(c) < 256 for c in s)]
    wide = [s for s in strings if s and '\n' not in s and any(ord(c) >= 256 for c in s)]
    if ansi:
        with tempfile.NamedTemporaryFile('wb', delete=False, suffix='.needles') as f:
            nf = f.name
            for s in ansi:
                f.write(s.encode('latin-1') + b'\n')
        try:
            r = subprocess.run(['grep', '-rlaF', '-f', nf, root,
                                '--include=*.uexp', '--include=*.umap', '--include=*.ufont'],
                               capture_output=True, text=True)
            for line in r.stdout.splitlines():
                found.add(os.path.relpath(line, root))
        finally:
            os.unlink(nf)
    if wide:
        # -F chokes on NUL bytes in pattern files, so use PCRE with \xNN escapes
        with tempfile.NamedTemporaryFile('wb', delete=False, suffix='.needles') as f:
            nf = f.name
            for s in wide:
                pat = ''.join('\\x%02x' % b for b in s.encode('utf-16-le') + b'\x00\x00')
                f.write(pat.encode() + b'\n')
        try:
            r = subprocess.run(['grep', '-rlaP', '-f', nf, root,
                                '--include=*.uexp', '--include=*.umap', '--include=*.ufont'],
                               capture_output=True, text=True)
            for line in r.stdout.splitlines():
                found.add(os.path.relpath(line, root))
        finally:
            os.unlink(nf)
    return found

def main(game_root, tr_path, out_root):
    with open(tr_path, encoding='utf-8') as f:
        tr = json.load(f)
    files = candidate_files(game_root, tr.keys())
    print(f'candidate files: {len(files)}', file=sys.stderr)
    changed = 0
    patched_strings = 0
    applied = set()
    for rel_uexp in sorted(files):
        base = os.path.splitext(rel_uexp)[0]
        p = None
        for ext in ('.uasset', '.umap'):
            if os.path.exists(os.path.join(game_root, base + ext)):
                p = os.path.join(game_root, base + ext)
                break
        if p is None:
            continue
        rel = os.path.relpath(p, game_root)
        try:
            pk = Package(p)
        except Exception as e:
            print('skip', rel, e, file=sys.stderr)
            continue
        hits = []
        for off, s in fstrings(pk.uexp):
            ru = tr.get(f'{rel}::{s}', tr.get(s))
            if ru is None or ru == s:
                continue
            hits.append((off, s, ru))
        if not hits:
            continue
        for off, s, ru in sorted(hits, reverse=True):
            pk.patch_string(off, ru, expect=s)
            patched_strings += 1
            applied.add(f'{rel}::{s}')
            applied.add(s)
        pk.save(os.path.join(out_root, os.path.dirname(rel)))
        changed += 1
    missed = [k for k in tr if k not in applied]
    print(f'patched {patched_strings} strings in {changed} assets; '
          f'{len(missed)} dictionary entries not found in this build', file=sys.stderr)
    if missed:
        with open(os.path.join(os.path.dirname(out_root.rstrip('/')) or '.', 'missed.json'), 'w', encoding='utf-8') as f:
            json.dump(sorted(missed), f, ensure_ascii=False, indent=1)

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3])
