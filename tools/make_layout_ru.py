"""Generate Russian Tab-help PNGs from the true decoded original textures.

Erases only the white glyphs of the original English labels (keeping all
lines/keys/controller art), then draws Russian labels in the same positions.

Usage: python3 tools/make_layout_ru.py
"""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(HERE), 'layout_sources')
FONT = '/usr/share/fonts/TTF/DejaVuSans-Bold.ttf'
GREY = (198, 199, 198, 255)

KB = [
    (0,   145, 800,  235, 'TAB — открыть/закрыть', 'l', 58),
    (95,  280, 300,  355, 'Пинок',                  'c', 64),
    (155, 375, 370,  455, 'Движение',               'c', 40),
    (175, 460, 620,  540, 'Взаимодействие',         'l', 30),
    (510, 380, 1020, 460, 'Трясти NPC',             'c', 60),
    (500, 470, 1220, 545, 'Сохранить игру',         'c', 40),
    (0,  990, 300,  1075,'Спринт',                 'c', 64),
    (480, 958, 660,  1052,'Прыжок',                 'c', 50),
    (230, 1035, 470,  1175,'Драться',               'c', 64),
]

CTRL = [
    (240,  245, 1040, 345, 'Зум / удар левой',       'c', 62),
    (1050, 245, 1960, 345, 'Удар правой / бросок',   'c', 62),
    (410,  450, 620,  545, 'Пинок',                  'c', 64),
    (1480, 420, 2010, 585, 'Трясти NPC\n(удерживать)','c', 54),
    (1520, 610, 1790, 705, 'Прыжок',                 'c', 64),
    (1570, 760, 1830, 855, 'Драка',                  'c', 64),
    (1570, 915, 1940, 1015,'Действие',               'c', 64),
    (235,  750, 540,  840, 'Движение',               'l', 40),
    (235,  840, 960,  955, 'Бег (нажать)',           'l', 40),
    (740,  1030, 1030, 1140,'Сохранить',             'c', 44),
    (1070, 1030, 1360, 1140,'Обзор',                 'c', 44),
]

CTRL_BODY = [(660,545),(1395,545),(1490,600),(1555,760),(1565,930),(1500,1060),
             (1320,1105),(1080,1025),(960,1025),(740,1105),(575,1065),(535,900),
             (555,680),(600,580)]


def _dilate(mask, r=12):
    m = mask.copy()
    for _ in range(r):
        d = m.copy()
        d[1:, :] |= m[:-1, :]
        d[:-1, :] |= m[1:, :]
        d[:, 1:] |= m[:, :-1]
        d[:, :-1] |= m[:, 1:]
        m = d
    return m


def _erase_over_body(arr, rects):
    rgb = arr[:, :, :3].astype(int)
    alpha = arr[:, :, 3].astype(int)
    mean = rgb.mean(axis=2)
    neutral = (rgb.max(axis=2) - rgb.min(axis=2)) < 35
    text = neutral & (alpha > 0) & (mean > 248)
    seed = neutral & (alpha > 0) & (mean >= 90) & (mean <= 248)
    for x0, y0, x1, y1, *_ in rects:
        t = text[y0:y1, x0:x1]
        s = seed[y0:y1, x0:x1]
        dil = _dilate(s, 12)
        fill = t & dil
        fringe = neutral[y0:y1, x0:x1] & (alpha[y0:y1, x0:x1] > 0) & (mean[y0:y1, x0:x1] > 170) & _dilate(fill, 3)
        vals = arr[y0:y1, x0:x1, :3].astype(float)
        known = s & ~t & ~fringe
        target = fill | (fringe & dil)
        unknown = target.copy()
        for _ in range(48):
            if not unknown.any():
                break
            acc = np.zeros_like(vals)
            cnt = np.zeros(unknown.shape)
            acc[1:] += vals[:-1] * known[:-1, :, None]
            cnt[1:] += known[:-1]
            acc[:-1] += vals[1:] * known[1:, :, None]
            cnt[:-1] += known[1:]
            acc[:, 1:] += vals[:, :-1] * known[:, :-1, None]
            cnt[:, 1:] += known[:, :-1]
            acc[:, :-1] += vals[:, 1:] * known[:, 1:, None]
            cnt[:, :-1] += known[:, 1:]
            new = unknown & (cnt > 0)
            vals[new] = acc[new] / cnt[new, None]
            known[new] = True
            unknown[new] = False
        sub = arr[y0:y1, x0:x1]
        sub[(t | fringe) & ~target] = (0, 0, 0, 0)
        if target.any():
            rgba = np.dstack([np.clip(vals, 0, 255).astype(np.uint8),
                              np.full(vals.shape[:2], 255, np.uint8)])
            sub[target] = rgba[target]


def erase_glyphs(arr, rects, body_poly=None):
    """Replace text-like opaque glyph pixels in rects with their backdrop."""
    if body_poly:
        _erase_over_body(arr, rects)
        return
    rgb = arr[:, :, :3]
    alpha = arr[:, :, 3]
    bright = (rgb.min(axis=2) > 200)
    gray = ((rgb.max(axis=2) - rgb.min(axis=2)) < 30) & (rgb.mean(axis=2) > 80)
    red = (rgb[:, :, 0] > 200) & (rgb[:, :, 1] < 40) & (rgb[:, :, 2] < 40) & (alpha > 0)
    text_pixel = (bright | gray | red) | ((rgb.min(axis=2) > 180) & (alpha == 0))
    for x0, y0, x1, y1, *_ in rects:
        region = text_pixel[y0:y1, x0:x1]
        ys, xs = np.where(region)
        arr[y0 + ys, x0 + xs] = (0, 0, 0, 0)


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
