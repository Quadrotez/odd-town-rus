"""Build the Russian Game.locres.

Sources, in priority order:
  1. translations/ru.json          (our dictionary, english value -> russian)
  2. the reference localizer       (matched by locres key, for entries we lack)
  3. the original english value

Usage: python3 merge_locres.py <game_locres> <reference_locres> <ru.json> <out>
"""
import json, re, sys
from locres import Locres

CYR = re.compile(r'[\u0400-\u04FF]')

def main(game_path, ref_path, tr_path, out_path):
    game = Locres(open(game_path, 'rb').read())
    import os
    ref = Locres(open(ref_path, 'rb').read()).as_dict() if os.path.exists(ref_path) else {}
    tr = json.load(open(tr_path, encoding='utf-8'))
    ours = refs = 0
    for e in game.entries:
        en = game.value(e)
        ru = tr.get(en)
        if ru:
            game.set_value(e, ru); ours += 1
        elif CYR.search(ref.get(e[0], '')):
            game.set_value(e, ref[e[0]]); refs += 1
    open(out_path, 'wb').write(game.to_bytes())
    print(f'locres: {ours} from our dictionary, {refs} from reference, {len(game.entries)} entries', file=sys.stderr)

if __name__ == '__main__':
    main(*sys.argv[1:])
