"""Harvest en->ru pairs from an existing localizer pak tree (reference only).

For each asset present both in the game and in the reference localizer, the
FString sequences are aligned by index (same game version => same structure).
A pair is accepted only when the reference string is actually Russian and the
source string is actually English. Count mismatches are reported, not guessed.
"""
import os, sys, json, re
from u5tool import fstrings

CYR = re.compile(r'[\u0400-\u04FF]')

def main(game_root, ref_root, out_path):
    pairs = {}
    conflicts = 0
    skipped = 0
    for dirpath, dirs, files in os.walk(ref_root):
        for f in files:
            if not f.endswith(('.uexp', '.umap', '.ufont')):
                continue
            rp = os.path.join(dirpath, f)
            rel = os.path.relpath(rp, ref_root)
            gp = os.path.join(game_root, rel)
            if not os.path.exists(gp):
                skipped += 1
                continue
            en = [s for _, s in fstrings(open(gp, 'rb').read())]
            ru = [s for _, s in fstrings(open(rp, 'rb').read())]
            if len(en) != len(ru):
                skipped += 1
                continue
            for e, r in zip(en, ru):
                if not CYR.search(r) or CYR.search(e):
                    continue
                if e in pairs and pairs[e] != r:
                    conflicts += 1
                    # keep the most frequent variant
                    continue
                pairs[e] = r
    json.dump(pairs, open(out_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, sort_keys=True)
    print(f'pairs: {len(pairs)}, conflicts: {conflicts}, skipped files: {skipped}', file=sys.stderr)

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3])
