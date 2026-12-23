"""Redraw the baked-in labels of the Tab help textures in Russian.

Keyboard_Layout / Controller_Layout are PF_DXT5 Texture2D assets whose
labels exist only as pixels. We decode the single mip, repaint each label
(erase rect -> refill transparent/sampled background -> draw Russian text in original ink), then
re-encode ONLY the DXT5 blocks that intersect an edited rect, splicing them
into the original compressed payload byte-for-byte elsewhere.

Usage: python3 translate_layouts.py <game Content dir> <output tree Content dir>
Output paths mirror the game layout under <output tree>.
"""
import os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dxt5 import decode, encode_block
from PIL import Image, ImageDraw, ImageFont
import statistics

W, H = 2100, 1500
HDR = 141  # uexp header before mip0; mip0 = 525*375*16 = 3150000 bytes (export is 4 bytes shorter than file: trailing package footer)
FONT = '/usr/share/fonts/TTF/DejaVuSans-Bold.ttf'

# (x0,y0,x1,y1, text) label rects in the 2100x1500 texture

EDITS = {
 'Keyboard_Layout': [
   (0,140,535,225,'TAB — открыть/закрыть'),
   (85,285,270,350,'Пинок'),
   (105,385,330,445,'Движение'),
   (200,450,480,550,'Взаимодействие'),
   (510,370,1010,450,'Трясти NPC'),
   (610,450,980,530,'Сохранить игру'),
   (35,980,305,1075,'Спринт'),
   (475,965,660,1040,'Прыжок'),
   (305,1075,510,1150,'Драться'),
 ],
 'Controller_Layout': [
   (240,235,975,345,'Зум / удар левой','c','b'),
   (1025,235,2030,345,'Удар правой / бросок','c','b'),
   (400,430,655,540,'Пинок','c','b'),
   (1445,415,2055,600,'Трясти NPC\n(удерживать)','c','b'),
   (1490,600,1845,700,'Прыжок','c','b'),
   (1560,760,1850,845,'Драка','c','w'),
   (1560,920,1930,1015,'Действие','c','w'),
   (215,745,575,840,'Ходьба','c','w'),
   (60,820,920,935,'Бег (нажать)','l','w'),
   (620,1045,990,1155,'Сохранить','c','w'),
   (1025,1050,1330,1150,'Обзор','c','w'),
 ],
}

def border_stats(im, x0,y0,x1,y1):
    """Median RGB + opaque fraction along the rect border (RGBA image)."""
    px = im.load(); cols = []
    for x in range(x0,x1,7):
        for y in (y0,y0+1,y0+2,y1-3,y1-2,y1-1): cols.append(px[x,y])
    for y in range(y0,y1,7):
        for x in (x0,x0+1,x0+2,x1-3,x1-2,x1-1): cols.append(px[x,y])
    opaque = [c for c in cols if c[3] > 128]
    med = tuple(int(statistics.median(c[i] for c in opaque)) for i in range(3)) if opaque else (0,0,0)
    return med, len(opaque)/max(1,len(cols))

def fit_font(text, max_w, max_h):
    size = 200
    while size > 8:
        f = ImageFont.truetype(FONT, size)
        lines = text.split('\n')
        w = max(f.getbbox(l)[2]-f.getbbox(l)[0] for l in lines)
        h = sum((f.getbbox(l)[3]-f.getbbox(l)[1]) for l in lines) + 8*(len(lines)-1)
        if w <= max_w and h <= max_h: return f, size
        size -= 4
    return ImageFont.truetype(FONT, size), size

def process(src_uexp, dst_uexp, edits):
    data = open(src_uexp,'rb').read()
    assert len(data) - HDR == 3150000, len(data)
    rgba = decode(data[HDR:], W, H)
    im = Image.frombytes('RGBA',(W,H),bytes(rgba))
    dr = ImageDraw.Draw(im)
    for x0,y0,x1,y1,text,*rest in edits:
        align = rest[0] if rest else 'c'
        force = rest[1] if len(rest) > 1 else None
        med, opaque_frac = border_stats(im,x0,y0,x1,y1)
        # Original labels: WHITE glyphs at alpha ~85-110 with a black shadow
        # layer (alpha ~80, offset +4/+4) on transparent (255,255,255,0).
        # Opaque black text is invisible on the dark in-game background.
        shadow = None
        if force == 'p':
            dr.rectangle([x0,y0,x1,y1], fill=(255,255,255,100))
            ink = (255,255,255,110)
        elif force in ('b','w'):
            dr.rectangle([x0,y0,x1,y1], fill=(255,255,255,0))
            ink = (0,0,0,255) if force == 'b' else (255,255,255,255)
        elif force == 't' or opaque_frac < 0.5:
            dr.rectangle([x0,y0,x1,y1], fill=(255,255,255,0))
            ink = (255,255,255,110)
            shadow = (0,0,0,90)
        else:
            dr.rectangle([x0,y0,x1,y1], fill=med+(255,))
            ink = (255,255,255,255) if sum(med) < 384 else (0,0,0,255)
        f,_ = fit_font(text, (x1-x0)-20, (y1-y0)-12)
        lines = text.split('\n')
        lh = max(f.getbbox(l)[3]-f.getbbox(l)[1] for l in lines)
        ty = y0 + ((y1-y0) - lh*len(lines) - 8*(len(lines)-1))//2
        for ln in lines:
            if not ln: continue
            bb = f.getbbox(ln); tw = bb[2]-bb[0]
            tx = (x0 + 12 - bb[0]) if align == 'l' else x0 + ((x1-x0)-tw)//2 - bb[0]
            if shadow:
                dr.text((tx+4,ty-bb[1]+4), ln, font=f, fill=shadow, stroke_width=4, stroke_fill=shadow)
            dr.text((tx,ty-bb[1]), ln, font=f, fill=ink, stroke_width=4, stroke_fill=ink)
            ty += lh + 8
    # splice re-encoded blocks into the original payload
    out = bytearray(data)
    pix = im.load()
    touched = set()
    for _e in edits:
        x0,y0,x1,y1 = _e[:4]
        for by in range(max(0,y0//4-1), min(H//4, (y1+3)//4+1)):
            for bx in range(max(0,x0//4-1), min(W//4, (x1+3)//4+1)):
                touched.add((bx,by))
    bw = W//4
    for bx,by in touched:
        blk = []
        for py in range(4):
            for px_ in range(4):
                blk.append(pix[bx*4+px_, by*4+py])
        off = HDR + (by*bw+bx)*16
        out[off:off+16] = encode_block(blk)
    os.makedirs(os.path.dirname(dst_uexp), exist_ok=True)
    open(dst_uexp,'wb').write(out)
    print(f'{os.path.basename(dst_uexp)}: {len(touched)} blocks re-encoded, size unchanged ({len(out)})')

def main(content_in, content_out):
    rel = 'FirstPerson/UI/Widgets'
    for name, edits in EDITS.items():
        process(f'{content_in}/{rel}/{name}.uexp',
                f'{content_out}/{rel}/{name}.uexp', edits)
        shutil.copyfile(f'{content_in}/{rel}/{name}.uasset',
                        f'{content_out}/{rel}/{name}.uasset')

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
