"""Import hand-edited Tab-help label PNGs into the pak.

For each layout texture we take the manually edited PNG (2100x1500 RGBA)
from layout_sources/, and splice re-encoded DXT5 blocks into the original
mip payload: only 4x4 blocks whose pixels differ from the original decoded
texture are re-encoded, everything else stays byte-for-byte identical.

Usage: python3 import_layouts.py <game Content dir> <png dir> <output tree Content dir>
"""
import os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dxt5 import decode, encode_block
from PIL import Image

W, H = 2100, 1500
HDR = 113
PAYLOAD = 3150000
NAMES = ('Keyboard_Layout', 'Controller_Layout')

def process(name, content_in, png_in, content_out):
    rel = 'FirstPerson/UI/Widgets'
    png_path = f'{png_in}/{name}_ru.png'
    if not os.path.exists(png_path):
        print(f'{name}: no edited PNG at {png_path}, skipping'); return
    src = f'{content_in}/{rel}/{name}.uexp'
    data = bytearray(open(src,'rb').read())
    assert len(data) == HDR + PAYLOAD + 28, len(data)
    orig = Image.frombytes('RGBA',(W,H),bytes(decode(bytes(data[HDR:HDR+PAYLOAD]),W,H)))
    edit = Image.open(png_path).convert('RGBA')
    assert edit.size == (W,H), (png_path, edit.size)
    op, ep = orig.load(), edit.load()
    out = bytearray(data)
    changed = 0
    for by in range(H//4):
        for bx in range(W//4):
            blk = [ep[bx*4+px, by*4+py] for py in range(4) for px in range(4)]
            old = [op[bx*4+px, by*4+py] for py in range(4) for px in range(4)]
            if blk == old: continue
            off = HDR + (by*(W//4)+bx)*16
            out[off:off+16] = encode_block(blk)
            changed += 1
    dst = f'{content_out}/{rel}/{name}.uexp'
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    open(dst,'wb').write(out)
    shutil.copyfile(f'{content_in}/{rel}/{name}.uasset', f'{content_out}/{rel}/{name}.uasset')
    print(f'{name}: {changed} blocks imported from {os.path.basename(png_path)}')

def main(content_in, png_dir, content_out):
    for n in NAMES: process(n, content_in, png_dir, content_out)

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3])
