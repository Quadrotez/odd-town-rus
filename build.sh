#!/bin/bash
# Build the Russian localizer pak from a game installation and translations.
#
# deps: repak (cargo install --git https://github.com/trumank/repak), python3
#
# usage: ./build.sh <game_dir> [translations/ru.json]
#   <game_dir> - folder containing PixelCity/Content (e.g. "Odd Town")
set -e
GAME_DIR="${1:?game dir}"
TR="${2:-translations/ru.json}"
HERE="$(cd "$(dirname "$0")" && pwd)"
CONTENT="$GAME_DIR/PixelCity/Content"
[ -d "$CONTENT" ] || CONTENT="$GAME_DIR"   # allow passing Content directly

rm -rf "$HERE/build/tree"
python3 "$HERE/tools/apply.py" "$CONTENT" "$HERE/$TR" "$HERE/build/tree"

mkdir -p "$HERE/dist"
repak pack "$HERE/build/tree" "$HERE/dist/zzz_OddTown_RU_P.pak" \
    -m ../../../ --version V11
echo "built: $HERE/dist/zzz_OddTown_RU_P.pak"
