"""Transliterate character names stored in uasset name tables (FName entries).

The in-game nameplate displays an FName; its string lives in the package
name table, not in uexp FStrings, so apply.py cannot reach it. For each
exact name we rewrite the ANSI name entry as a wide (UTF-16) entry in
place, splicing the name table and fixing every summary offset plus the
export SerialOffsets by the same delta. The .uexp bytes stay unchanged.

Usage: python3 patch_names.py <game Content dir> <tree Content dir>
Only changed packages are written, mirroring the Content-relative path.
If the tree already contains a patched .uexp (from apply.py) it is kept.
"""
import os, shutil, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from u5tool import Package, read_fstring

NAMES = {
    'Justine': 'Жюстин', 'Lucas': 'Лукас',
    'Huguette': 'Югетта', 'Michel': 'Мишель',
    'Lenny Fizzlebang': 'Ленни Физзлбэнг',
    'Pierre': 'Пьер', 'Claude': 'Клод', 'Eric': 'Эрик',
    'Kevin': 'Кевин', 'Eliot': 'Элиот',
    'Bernard': 'Бернар', 'Luigi': 'Луиджи',
    'Ginger': 'Рыжий', 'Shorty': 'Коротышка',
    'Headline : Another local reported missing!': 'Заголовок: ещё один местный объявлен пропавшим!',
    'Headline : Lenny Fizzlebang, former hollywood star, becomes new mayor!': 'Заголовок: Ленни Физзлбэнг, бывшая голливудская звезда, становится новым мэром!',
    'Headline : New Bistro Serves Croque-Monsieur': 'Заголовок: новое бистро подаёт крок-месье',
    'Headline : New Mayor, New Mesures, The Church must go! Says New Mayor.': 'Заголовок: новый мэр, новые меры! Церковь должна исчезнуть! — заявил новый мэр.',
    "Headline : Nobody's Missing, Says New Police Chief": 'Заголовок: «Никто не пропадал», — заявляет новый начальник полиции.',
    'Headline : Town Hall Hit by Sex Scandal!': 'Заголовок: мэрию потряс секс-скандал!',
    "I hope these guys know what they're doing...": 'Надеюсь, эти парни знают, что делают...',
    'With a crowbar, I could force open that door.': 'С монтировкой я мог бы вскрыть эту дверь.',
    "A VHS tape with yesterday's date written on it, I should take it.": 'Кассета VHS с вчерашней датой. Надо её взять.',
    "This VHS tape has yesterday's date written on it, I should take it.": 'На этой кассете вчерашняя дата. Надо её взять.',
    'Looks like a ceremonial robe, I should take it.': 'Похоже на церемониальную робу. Надо её взять.',
    'A reminder : Meeting at the usual bench at the usual time.': 'Напоминание: встретиться на обычной скамейке в обычное время.',
    'Claudes favorite drink, he was here...': 'Любимый напиток Клода. Он здесь был...',
    'Our friend favorite drink, he was here...': 'Любимый напиток нашего друга. Он здесь был...',
    "That's Michel's wife... she's dead.": 'Это жена Мишеля... она мертва.',
    'Looks like a note, important one I hope.': 'Похоже на записку. Надеюсь, важную.',
    'Of course they walled off this escape path.': 'Конечно, они замуровали этот путь к бегству.',
    'A kick should open that door.': 'Пинок должен открыть эту дверь.',
    'A good kick should open it.': 'Хороший пинок должен это открыть.',
    "Can't sleep here right now.": 'Сейчас здесь не поспишь.',
    'At least, the bed was made': 'По крайней мере, кровать застелена.',
    'I need a shovel for that': 'Мне нужна лопата для этого.',
    'Looks a torn piece of canvas': 'Выглядит как порванный кусок холста.',
    "Looks like Eliot's stash": 'Похоже на тайник Элиота.',
    'Poster of a missing person.': 'Плакат с пропавшим человеком.',
    'Punches deal double damage': 'Удары наносят двойной урон.',
    'The wall looks weak here': 'Стена здесь выглядит хлипкой.',
}
SCAN_DIRS = ('ANIMATION', 'FirstPerson', 'CHARACTERS', 'Interact_Objects', 'Night_Day')

def summary_layout(b):
    """Return (header_size_pos, ints_start, guid_start, guid_end, name_off)
    for the int32 fields following the name_count/name_offset pair."""
    off = 4
    legacy, = struct.unpack_from('<i', b, off); off += 4
    if legacy != -4: off += 16
    cnt, = struct.unpack_from('<i', b, off); off += 4
    hdr_pos = off; off += 20 * cnt + 4
    _, off = read_fstring(b, off)          # package name
    off += 4                                # flags
    name_count, name_off = struct.unpack_from('<ii', b, off); off += 8
    _, off = read_fstring(b, off)          # LocalizationId
    guid_start = off + 48                   # 12 fixed int32 fields, then Guid
    return hdr_pos, off, guid_start, guid_start + 16, name_off, name_count

def patch_package(uasset_path, uexp_path):
    b = open(uasset_path, 'rb').read()
    pk = Package(uasset_path)
    info = pk.info
    uexp_size = len(open(uexp_path, 'rb').read()) if os.path.exists(uexp_path) else 0
    hdr_pos, ints_start, guid_s, guid_e, name_off, name_count = summary_layout(b)
    assert 0 < name_off < info['imp_off']
    # parse name entries with byte ranges
    entries = []; o = name_off
    for _ in range(name_count):
        start = o
        s, o = read_fstring(b, o)
        o += 4  # hash
        entries.append((start, o, s))
    name_end = o
    assert name_end == info['imp_off'], (name_end, info['imp_off'])
    hits = [(s, NAMES[s]) for _, _, s in entries if s in NAMES]
    if not hits:
        return None
    seg = bytearray()
    for start, end, s in entries:
        chunk = b[start:end]
        if s in NAMES:
            ru = NAMES[s]
            chunk = struct.pack('<i', -(len(ru) + 1)) + ru.encode('utf-16-le') + b'\x00\x00' + chunk[-4:]
        seg += chunk
    delta = len(seg) - (name_end - name_off)
    out = bytearray(b[:name_off] + seg + b[name_end:])
    combined = info['uasset_size'] + uexp_size
    # header size
    v, = struct.unpack_from('<i', out, hdr_pos)
    struct.pack_into('<i', out, hdr_pos, v + delta)
    # summary int32 offsets at/after name_end (skipping the Guid bytes)
    p = ints_start
    while p < name_off:
        if guid_s <= p < guid_e:
            p += 4; continue
        v, = struct.unpack_from('<i', out, p)
        if name_end <= v <= combined:
            struct.pack_into('<i', out, p, v + delta)
        p += 4
    # export SerialOffsets (combined package offsets)
    for k, size, offv in pk.exports():
        e = info['exp_off'] + delta + k * pk.es
        struct.pack_into('<q', out, e + pk.pos_off, offv + delta)
    return bytes(out), hits

def main(content_in, tree_content):
    changed = 0
    for sub in SCAN_DIRS:
        root = os.path.join(content_in, sub)
        if not os.path.isdir(root): continue
        for dp, _, fn in os.walk(root):
            for f in fn:
                if not (f.endswith('.uasset') or f.endswith('.umap')): continue
                src = os.path.join(dp, f)
                rel = os.path.relpath(src, content_in)
                base = os.path.splitext(src)[0]
                uexp_src = base + '.uexp'
                tree_uasset = os.path.join(tree_content, rel)
                cur_uasset = tree_uasset if os.path.exists(tree_uasset) else src
                try:
                    r = patch_package(cur_uasset, uexp_src)
                except Exception as e:
                    print('skip', rel, e, file=sys.stderr); continue
                if not r: continue
                new_bytes, hits = r
                os.makedirs(os.path.dirname(tree_uasset), exist_ok=True)
                open(tree_uasset, 'wb').write(new_bytes)
                tree_uexp = os.path.splitext(tree_uasset)[0] + '.uexp'
                if not os.path.exists(tree_uexp) and os.path.exists(uexp_src):
                    shutil.copyfile(uexp_src, tree_uexp)
                changed += 1
                print(f'{rel}: {hits}', file=sys.stderr)
    print(f'names: patched {changed} packages', file=sys.stderr)

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
