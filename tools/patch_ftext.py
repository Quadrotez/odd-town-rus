"""Patch literal strings inside blueprint bytecode (Ubergraph exports).

Bytecode strings are EX_StringConst (ANSI, null-terminated). Russian text
needs EX_UnicodeStringConst; changing a string's length shifts every
iCode offset after it, so we also fix jump targets, EX_Context skips,
the script size header, entry-point constants in stub functions of the
same package, and the uasset export table. Bytecode parse/rewrite is
delegated to the external Harness tool (UAssetAPI based).

Usage: patch_ftext.py <game Content> <tree Content> [harness.dll] [ftext.json]
Env: FTEXT_ONLY substring filter for testing.
"""
import os, sys, json, struct, subprocess, shutil, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from u5tool import Package

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HARNESS = sys.argv[3] if len(sys.argv) > 3 else os.path.join(_REPO, 'tools/harness/bin/Release/net10.0/Harness.dll')
TR_PATH = sys.argv[4] if len(sys.argv) > 4 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'translations/ftext_ru.json')


def harness(*args):
    r = subprocess.run(['dotnet', HARNESS, *args], capture_output=True, text=True)
    return r.stdout, r.stderr, r.returncode


def script_candidates(u, start, end):
    out = []
    for o in range(start, end - 8):
        mem, disk = struct.unpack_from('<ii', u, o)
        if disk == (end - 12) - (o + 8) and 0 < mem < 1000000 and disk > 0:
            out.append((o + 8, mem, disk))
    return out


def parse_script(uasset, uexp, script_start, storage, mem):
    out, _, rc = harness('parse', uasset, str(script_start), str(storage))
    if rc != 0:
        return False
    for ln in out.splitlines():
        if ln.startswith('done'):
            return f'consumedDisk={storage}' in ln and f'totalIcode={mem}' in ln
    return False


def get_offsets(uasset, script_start, storage):
    out, _, rc = harness('offsets', uasset, str(script_start), str(storage))
    if rc != 0:
        return None, None, None
    visit = set()
    strings = []
    total = None
    for ln in out.splitlines():
        p = ln.split()
        if not p:
            continue
        if p[0] == 'NODE':
            off = int(p[1])
            visit.add(off)
            if p[2] in ('EX_StringConst', 'EX_UnicodeStringConst') and 'val=' in ln:
                strings.append((off, ln.split('val=', 1)[1]))
        elif p[0] == 'TOTAL':
            total = int(p[1])
            visit.add(total)
    return visit, strings, total


def fix_exports(pk, script_start_uexp, delta):
    target = pk.info['uasset_size'] + script_start_uexp
    for k in range(pk.info['exp_count']):
        e = pk.info['exp_off'] + k * pk.es
        s, = struct.unpack_from('<q', pk.uasset, e + pk.pos_size)
        o, = struct.unpack_from('<q', pk.uasset, e + pk.pos_off)
        if o > target:
            struct.pack_into('<q', pk.uasset, e + pk.pos_off, o + delta)
        elif o <= target < o + s:
            struct.pack_into('<q', pk.uasset, e + pk.pos_size, s + delta)


def patch_package(content_in, tree_content, rel_base, tr):
    src_uasset = None
    for ext in ('.uasset', '.umap'):
        if os.path.exists(os.path.join(content_in, rel_base + ext)):
            src_uasset = os.path.join(content_in, rel_base + ext)
            break
    if not src_uasset:
        return None
    tree_uasset = os.path.join(tree_content, rel_base + os.path.splitext(src_uasset)[1])
    work_uasset = tree_uasset if os.path.exists(tree_uasset) else src_uasset
    work_uexp = os.path.splitext(work_uasset)[0] + '.uexp'
    if not os.path.exists(work_uexp):
        work_uexp = os.path.splitext(src_uasset)[0] + '.uexp'
    orig_uasset_bytes = open(work_uasset, 'rb').read()
    u = bytearray(open(work_uexp, 'rb').read())

    pk = Package(work_uasset)
    base = pk.info['uasset_size']
    exports = sorted(pk.exports(), key=lambda t: t[2])
    ranges = []
    for idx, (k, size, off) in enumerate(exports):
        ranges.append((k, off - base, off - base + size))

    # validate script candidates by parsing
    scripts = []  # (export_idx, script_start, mem, storage, visit, strings)
    for (k, start, end) in ranges:
        for (ss, mem, disk) in script_candidates(bytes(u), start, end):
            if not parse_script(work_uasset, work_uexp, ss, disk, mem):
                continue
            visit, strings, total = get_offsets(work_uasset, ss, disk)
            if visit is None:
                continue
            scripts.append((k, ss, mem, disk, visit, strings))
    targets = []
    for (k, ss, mem, disk, visit, strings) in scripts:
        hits = [(off, val) for off, val in strings if val in tr and tr[val] != val]
        if hits:
            targets.append((k, ss, mem, disk, visit, hits))
    if not targets:
        return None

    def delta_for(val):
        ru = tr[val]
        return 2 * (len(ru) + 1) - (len(val) + 1) if any(ord(c) > 127 for c in ru) else len(ru) - len(val)

    # remap entry-point constants in stub scripts of the same package (precise:
    # only IntConst params of calls to the patched Ubergraph function)
    target_exports = {t[0] for t in targets}
    stub_count = 0
    stub_scripts = [s for s in scripts if s[0] not in target_exports]
    for (tk, tss, tmem, tdisk, tvisit, thits) in targets:
        deltas = [(off, delta_for(val)) for off, val in thits]
        delta_map = {}
        for v in tvisit:
            add = sum(d for o, d in deltas if o < v)
            if add:
                delta_map[v] = v + add
        if not delta_map:
            continue
        with tempfile.TemporaryDirectory() as td:
            uexp_tmp = os.path.join(td, 'work.uexp')
            map_path = os.path.join(td, 'map.json')
            out_script = os.path.join(td, 'stub.bin')
            json.dump(delta_map, open(map_path, 'w'))
            for (k, ss, mem, disk, visit, strings) in stub_scripts:
                open(uexp_tmp, 'wb').write(bytes(u))
                out, err, rc = harness('stubpatch', work_uasset, uexp_tmp, str(ss), str(disk), str(tk), map_path, out_script)
                last = out.strip().splitlines()[-1] if out.strip() else ''
                try:
                    res = json.loads(last)
                except Exception:
                    print('stubpatch failed', rel_base if False else k, out, err, file=sys.stderr)
                    continue
                if 'error' in res:
                    print('stubpatch error', k, res, file=sys.stderr)
                    continue
                if res.get('remapped'):
                    new_script = open(out_script, 'rb').read()
                    assert len(new_script) == disk
                    u[ss:ss + disk] = new_script
                    stub_count += res['remapped']

    # patch target scripts in descending offset order; fix export table each round
    stage_uasset = orig_uasset_bytes
    replaced_all = []
    for (k, ss, mem, disk, visit, hits) in sorted(targets, key=lambda t: -t[1]):
        with tempfile.TemporaryDirectory() as td:
            in_uexp = os.path.join(td, 'in.uexp')
            out_uexp = os.path.join(td, 'out.uexp')
            in_uasset = os.path.join(td, 'in.uasset')
            open(in_uexp, 'wb').write(bytes(u))
            open(in_uasset, 'wb').write(stage_uasset)
            out, err, rc = harness('patch', in_uasset, in_uexp, str(ss), str(disk), TR_PATH, out_uexp, 'unicodewide')
            last = out.strip().splitlines()[-1] if out.strip() else ''
            try:
                res = json.loads(last)
            except Exception:
                print('harness failed', rel_base, out, err, file=sys.stderr)
                return None
            if 'error' in res:
                print('harness error', rel_base, res, file=sys.stderr)
                return None
            u = bytearray(open(out_uexp, 'rb').read())
            replaced_all += res['replaced']
            # fix export table in staged uasset bytes
            with open(os.path.join(td, 'dbg.uasset'), 'wb') as f:
                f.write(stage_uasset)
            # Package() reads uexp next to uasset; stage both in td
            shutil.copyfile(out_uexp, os.path.join(td, 'dbg.uexp'))
            pk2 = Package(os.path.join(td, 'dbg.uasset'))
            fix_exports(pk2, ss, res['diskDelta'])
            stage_uasset = bytes(pk2.uasset)

    # write pair to tree
    os.makedirs(os.path.dirname(tree_uasset), exist_ok=True)
    open(tree_uasset, 'wb').write(stage_uasset)
    open(os.path.splitext(tree_uasset)[0] + '.uexp', 'wb').write(bytes(u))
    return replaced_all, stub_count


def main(content_in, tree_content):
    tr = json.load(open(TR_PATH, encoding='utf-8'))
    only = os.environ.get('FTEXT_ONLY', '')
    needles = [s for s in tr if all(ord(c) < 128 for c in s)]
    with tempfile.NamedTemporaryFile('w', delete=False, suffix='.needles') as f:
        nf = f.name
        for s in needles:
            f.write(s + '\n')
    try:
        r = subprocess.run(['grep', '-rlaF', '-f', nf, content_in, '--include=*.uexp'],
                           capture_output=True, text=True)
        files = sorted(r.stdout.splitlines())
    finally:
        os.unlink(nf)
    changed = 0
    for f in files:
        rel = os.path.relpath(f, content_in)
        if only and only not in rel:
            continue
        rel_base = os.path.splitext(rel)[0]
        try:
            res = patch_package(content_in, tree_content, rel_base, tr)
        except Exception as e:
            print('skip', rel, e, file=sys.stderr)
            continue
        if res:
            replaced, stubs = res
            changed += 1
            print(f'{rel}: {replaced} stubs={stubs}', file=sys.stderr)
    print(f'ftext: patched {changed} packages', file=sys.stderr)


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
