# -*- coding: utf-8 -*-
"""Tema visual bersama (gaya Pinterest): putih bersih, abu lembut, aksen merah, tombol pill."""
import os, sys
import customtkinter as ctk

# Token warna = (terang, gelap). Widget CustomTkinter menerima tuple ini langsung dan berganti otomatis saat mode berubah;
# untuk widget tk biasa / kanvas / PIL pakai c(token) yang mengembalikan string sesuai mode saat ini.
BG = ('#FFFFFF', '#161616')
SURFACE = ('#F1F1F1', '#262626')
SURFACE_H = ('#E4E4E4', '#363636')
INK = ('#111111', '#F2F2F2')
ONINK = ('#FFFFFF', '#111111')       # teks di atas tombol INK
INK_H = ('#333333', '#D4D4D4')
MUTED = ('#767676', '#A0A0A0')
LINE = ('#E1E1E1', '#383838')
RED = '#E60023'
RED_H = '#C8001E'
DISABLED_BG = ('#E1E1E1', '#2E2E2E')
DISABLED_FG = ('#9A9A9A', '#666666')
SCROLL = ('#C4C4C4', '#505050')
SCROLL_H = ('#9E9E9E', '#707070')
FONT = 'Segoe UI'


MODE = 'light'


def c(tok):
    """Token warna -> string hex untuk mode saat ini (untuk widget tk / kanvas / PIL)."""
    return (tok[1] if MODE == 'dark' else tok[0]) if isinstance(tok, (tuple, list)) else tok


def set_mode(mode):
    global MODE
    MODE = 'dark' if mode == 'dark' else 'light'; ctk.set_appearance_mode(MODE)
    return MODE


def font(size=13, weight='normal'):
    return (FONT, size, weight)



# ───────────── Sumber daya: ikon aplikasi & gambar header ─────────────
def resource_path(name):
    """Path file bawaan aplikasi: di samping skrip, atau di folder _internal (hasil PyInstaller)."""
    for b in (getattr(sys, '_MEIPASS', ''), os.path.dirname(os.path.abspath(__file__))):
        if b and os.path.exists(os.path.join(b, name)): return os.path.join(b, name)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), name)


ICON_PATH = resource_path('Kompresor.ico')
HEADER_PATH = resource_path('logo_push.png')


def set_icon(win):
    """Pasang ikon Kompresor. CustomTkinter memasang ikon bawaannya ~200 ms setelah jendela dibuat, jadi dipasang lagi sesudahnya."""
    def go():
        try:
            if win.winfo_exists() and os.name == 'nt' and os.path.exists(ICON_PATH): win.iconbitmap(ICON_PATH)
        except Exception: pass
    go()
    try: win.after(260, go)
    except Exception: pass


def header_image(height=44):
    """Gambar header (tumpukan merah + orang mendorong) sebagai CTkImage; None bila filenya tidak ada."""
    try:
        from PIL import Image
        im = Image.open(HEADER_PATH).convert('RGBA'); dk = im.copy(); px = dk.load()
        for y in range(dk.height):          # versi gelap: warna netral (hitam orang) dibalik jadi terang, merah tetap
            for x in range(dk.width):
                r, g, b, a = px[x, y]
                if a and max(r, g, b) - min(r, g, b) < 40: v = 255 - max(r, g, b) * 1; v = max(v, 225); px[x, y] = (v, v, v, a)
        return ctk.CTkImage(light_image=im, dark_image=dk, size=(round(im.width * height / im.height), height))
    except Exception: return None


def clamp(v, lo, hi): return lo if v < lo else hi if v > hi else v


_KINDS = {
    'primary': (RED, RED_H, '#FFFFFF'),
    'dark': (INK, INK_H, ONINK),
    'soft': (SURFACE, SURFACE_H, INK),
    'ghost': ('transparent', SURFACE_H, INK),
}


def pill(parent, text, command=None, kind='soft', height=40, width=None, size=12, **kw):
    """Tombol berbentuk pill. kind: primary (merah) | dark (hitam) | soft (abu) | ghost (transparan)."""
    fg, hover, tc = _KINDS[kind]
    args = dict(text=text, command=command, height=height, corner_radius=height // 2, fg_color=fg,
                hover_color=hover, text_color=tc, text_color_disabled=DISABLED_FG, font=font(size, 'bold'))
    if width:
        args['width'] = width
    args.update(kw)
    return ctk.CTkButton(parent, **args)
