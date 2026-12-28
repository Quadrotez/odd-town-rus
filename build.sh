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

REF_LOCRES="$HERE/build/reference/Game.locres"
REF_FONT="$HERE/build/reference/PixelGrunge.ufont"

rm -rf "$HERE/build/tree"
python3 "$HERE/tools/apply.py" "$CONTENT" "$HERE/$TR" "$HERE/build/tree/PixelCity/Content"
rm -f "$HERE/build/tree/PixelCity/missed.json"
python3 "$HERE/tools/patch_names.py" "$CONTENT" "$HERE/build/tree/PixelCity/Content"
if [ ! -f "$HERE/tools/harness/bin/Release/net10.0/Harness.dll" ]; then
    dotnet build "$HERE/tools/harness" -c Release >/dev/null 2>&1 || true
fi
if [ -f "$HERE/tools/harness/bin/Release/net10.0/Harness.dll" ]; then
    python3 "$HERE/tools/patch_ftext.py" "$CONTENT" "$HERE/build/tree/PixelCity/Content"
else
    echo "warning: ftext harness not built (tools/harness), skipping bytecode text patch" >&2
fi
python3 "$HERE/tools/import_layouts.py" "$CONTENT" "$HERE/layout_sources" "$HERE/build/tree/PixelCity/Content"

mkdir -p "$HERE/build/tree/PixelCity/Content/Localization/Game/en"
python3 "$HERE/tools/merge_locres.py" \
    "$CONTENT/Localization/Game/en/Game.locres" \
    "$REF_LOCRES" "$HERE/$TR" \
    "$HERE/build/tree/PixelCity/Content/Localization/Game/en/Game.locres"
mkdir -p "$HERE/build/tree/PixelCity/Content/Localization/Game/ru"
cp "$HERE/build/tree/PixelCity/Content/Localization/Game/en/Game.locres" \
   "$HERE/build/tree/PixelCity/Content/Localization/Game/ru/Game.locres"

if [ -f "$REF_FONT" ]; then
    mkdir -p "$HERE/build/tree/PixelCity/Content/Main_Menu"
    cp "$REF_FONT" "$HERE/build/tree/PixelCity/Content/Main_Menu/PixelGrunge.ufont"
fi

mkdir -p "$HERE/dist"
repak pack "$HERE/build/tree" "$HERE/dist/zzz_OddTown_RU_PixelCity-Windows_P.pak" \
    -m ../../../ --version V11
echo "built: $HERE/dist/zzz_OddTown_RU_PixelCity-Windows_P.pak"
