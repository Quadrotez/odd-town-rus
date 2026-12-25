"""Generate Russian Tab-help PNGs from the true decoded original textures.

Erases only the white glyphs of the original English labels (keeping all
lines/keys/controller art), then draws Russian labels in the same positions.

Usage: python3 tools/make_layout_ru.py
"""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(HERE), 'layout_sources')
FONT = '/usr/share/fonts/TTF/DejaVuSans-Bold.ttf'
GREY = (198, 199, 198, 255)

KB = [
    (0,   145, 600,  235, 'TAB — открыть/закрыть', 'l', 58),
    (95,  280, 300,  355, 'Пинок',                  'c', 64),
    (155, 380, 390,  455, 'Движение',               'c', 60),
    (170, 455, 505,  540, 'Взаимодействие',         'l', 42),
    (510, 380, 1020, 470, 'Трясти NPC',             'c', 64),
    (660, 465, 1120, 545, 'Сохранить игру',         'c', 60),
    (45,  990, 300,  1075,'Спринт',                 'c', 64),
    (480, 970, 680,  1050,'Прыжок',                 'c', 64),
    (295, 1070, 500, 1155,'Драться',                'c', 64),
]

CTRL = [
    (240,  245, 1040, 345, 'Зум / удар левой',       'c', 62),
    (1050, 245, 1960, 345, 'Удар правой / бросок',   'c', 62),
    (410,  450, 620,  545, 'Пинок',                  'c', 64),
    (1480, 420, 2010, 585, 'Трясти NPC\n(удерживать)','c', 54),
    (1520, 610, 1790, 705, 'Прыжок',                 'c', 64),
    (1570, 760, 1830, 855, 'Драка',                  'c', 64),
    (1570, 915, 1940, 1015,'Действие',               'c', 64),
    (235,  765, 815,  920, 'Движение\nБег (нажать)', 'l', 48),
    (740,  1030, 1030, 1140,'Сохранить',             'c', 44),
    (1070, 1030, 1360, 1140,'Обзор',                 'c', 44),
]

CTRL_BODY = [(660,545),(1395,545),(1490,600),(1555,760),(1565,930),(1500,1060),
             (1320,1105),(1080,1025),(960,1025),(740,1105),(575,1065),(535,900),
             (555,680),(600,580)]


def erase_glyphs(arr, rects, body_poly=None):
    """Replace near-white opaque glyph pixels in rects with their backdrop."""
    body = Image.new('L', (arr.shape[1], arr.shape[0]), 0)
    if body_poly:
        ImageDraw.Draw(body).polygon(body_poly, fill=255)
    b = bytearray(body.tobytes())
    rgb = arr[:, :, :3]
    alpha = arr[:, :, 3]
    white = (rgb.min(axis=2) > 225) & (alpha > 0)
    body_white = (rgb.min(axis=2) > 204) & ((rgb.max(axis=2) - rgb.min(axis=2)) < 18) & (alpha > 0)
    for x0, y0, x1, y1, *_ in rects:
        sub = white[y0:y1, x0:x1]
        sub_b = body_white[y0:y1, x0:x1]
        if body_poly:
            for yy in range(y0, y1):
                row = yy * arr.shape[1]
                for xx in range(x0, x1):
                    if b[row+xx]:
                        if sub_b[yy-y0, xx-x0]:
                            arr[yy, xx] = GREY
                    elif sub[yy-y0, xx-x0]:
                        arr[yy, xx] = (0, 0, 0, 0)
        else:
            arr[y0:y1, x0:x1][sub] = (0, 0, 0, 0)


def draw_labels(im, rects):
    dr = ImageDraw.Draw(im)
    for x0, y0, x1, y1, text, align, size in rects:
        f = ImageFont.truetype(FONT, size)
        lines = text.split('\n')
        lh = int(size * 1.12)
        y = y0 + max(0, ((y1 - y0) - lh * len(lines)) // 2)
        for ln in lines:
            bb = dr.textbbox((0, 0), ln, font=f)
            tw = bb[2] - bb[0]
            tx = (x0 + 6 - bb[0]) if align == 'l' else x0 + ((x1 - x0) - tw) // 2 - bb[0]
            dr.text((tx, y - bb[1]), ln, font=f, fill=(255, 255, 255, 255))
            y += lh


def make(name, rects, body_poly=None):
    import numpy as np
    im = Image.open(os.path.join(SRC, f'{name}_orig.png')).convert('RGBA')
    arr = np.array(im).copy()
    erase_glyphs(arr, rects, body_poly)
    if body_poly:
        bm = Image.new('L', (arr.shape[1], arr.shape[0]), 0)
        ImageDraw.Draw(bm).polygon(body_poly, fill=255)
        b = np.array(bm) > 0
        arr[840:920, 530:815][b[840:920, 530:815]] = GREY
    out = Image.fromarray(arr, 'RGBA')
    draw_labels(out, rects)
    path = os.path.join(SRC, f'{name}_ru.png')
    out.save(path)
    bg = Image.new('RGBA', out.size, (58, 46, 30, 255))
    bg.alpha_composite(out)
    bg.convert('RGB').save(f'/tmp/opencode/make_{name}.jpg', quality=90)
    print('wrote', path)


if __name__ == '__main__':
    make('Keyboard_Layout', KB)
    make('Controller_Layout', CTRL, CTRL_BODY)
