"""Merge an indexed translation batch (idx<TAB>russian) into a JSON dictionary.

The index refers to the order of strings in translations/todo.json filtered by
the asset prefix used when the batch was generated. English keys are taken from
todo.json itself, so trailing spaces and quotes can never drift.
"""
import json, sys

def main(todo_path, tsv_path, prefix, out_path):
    todo = json.load(open(todo_path))
    raw = {}
    for line in open('translations/strings_raw.jsonl', encoding='utf-8'):
        r = json.loads(line)
        raw[r['s']] = r['f']
    ordered = [s for s in todo if any(f.startswith(prefix) for f in raw.get(s, []))]
    ru = {}
    for line in open(tsv_path, encoding='utf-8'):
        line = line.rstrip('\n')
        if not line or '\t' not in line:
            continue
        idx, text = line.split('\t', 1)
        idx = int(idx)
        en = ordered[idx]
        if text == en:
            continue
        ru[en] = text
    json.dump(ru, open(out_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, sort_keys=True)
    print(f'{len(ru)} translations from {len(ordered)} batch strings', file=sys.stderr)

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4])
