"""Render Keyboard_Layout + Controller_Layout like the in-game Tab screen.

The game shows the keyboard texture cropped to its content square
(left ~1005x1015 px of the 2100x1500 texture) on top and the controller
texture (content area) below it, over the dark sepia Tab background.

Usage:
  python3 render_layout_preview.py <content_dir> <out.png>
<content_dir> is a PixelCity/Content dir (game install or build tree).
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dxt5 import decode
from PIL import Image

W, H, HDR = 2100, 1500, 113
PAYLOAD = 3150000
KB_CROP = (0, 150, 1005, 1165)        # visible keyboard region in texture
CTRL_CROP = (200, 240, 2030, 1150)    # visible controller region in texture
OUT_W = 480


def load_tex(content_dir, name):
    rel = f'FirstPerson/UI/Widgets/{name}.uexp'
    data = open(os.path.join(content_dir, rel), 'rb').read()
    return Image.frombytes('RGBA', (W, H), bytes(decode(data[HDR:HDR + PAYLOAD], W, H)))


def main(content_dir, out_path):
    kb = load_tex(content_dir, 'Keyboard_Layout').crop(KB_CROP)
    ctrl = load_tex(content_dir, 'Controller_Layout').crop(CTRL_CROP)
    disp_w = OUT_W - 30
    kb = kb.resize((disp_w, round(disp_w * kb.height / kb.width)), Image.LANCZOS)
    ctrl = ctrl.resize((disp_w, round(disp_w * ctrl.height / ctrl.width)), Image.LANCZOS)
    gap = 24
    canvas = Image.new('RGBA', (OUT_W, 15 + kb.height + gap + ctrl.height + 15), (58, 46, 30, 255))
    canvas.alpha_composite(kb, (15, 15))
    canvas.alpha_composite(ctrl, (15, 15 + kb.height + gap))
    canvas.convert('RGB').save(out_path)
    print(f'saved {out_path} {canvas.size}')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
