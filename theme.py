# -*- coding: utf-8 -*-
"""Tema visual bersama (gaya Pinterest): putih bersih, abu lembut, aksen merah, tombol pill."""
import base64, io, os, tempfile
import customtkinter as ctk

BG = '#FFFFFF'
SURFACE = '#F1F1F1'
SURFACE_H = '#E4E4E4'
INK = '#111111'
MUTED = '#767676'
LINE = '#E1E1E1'
RED = '#E60023'
RED_H = '#C8001E'
DISABLED_BG = '#E1E1E1'
DISABLED_FG = '#9A9A9A'
FONT = 'Segoe UI'


def font(size=13, weight='normal'):
    return (FONT, size, weight)


_KINDS = {
    'primary': (RED, RED_H, '#FFFFFF'),
    'dark': (INK, '#333333', '#FFFFFF'),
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


# ── Logo aplikasi (PNG transparan dua warna, ditanam di kode supaya tidak perlu file tambahan saat dibuat EXE) ──
LOGO_B64 = (
    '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'
)


_logo_cache = {}


def logo_image():
    """Logo sebagai gambar PIL RGBA (transparan)."""
    if 'img' not in _logo_cache:
        from PIL import Image
        _logo_cache['img'] = Image.open(io.BytesIO(base64.b64decode(LOGO_B64))).convert('RGBA')
    return _logo_cache['img'].copy()


def logo_square(size=256):
    """Logo di kanvas persegi transparan (untuk ikon jendela)."""
    from PIL import Image
    img = logo_image(); w = size - 12; h = round(w * img.height / img.width)
    sq = Image.new('RGBA', (size, size), (0, 0, 0, 0)); sq.alpha_composite(img.resize((w, h), Image.Resampling.LANCZOS), (6, (size - h) // 2))
    return sq


def set_app_icon(win):
    """Pasang logo sebagai ikon jendela/taskbar. Panggil dengan win.after(400, ...) karena CTk memasang ikon bawaannya sekitar 200 ms setelah start."""
    try:
        sq = logo_square(256)
        if os.name == 'nt':
            path = os.path.join(tempfile.gettempdir(), 'kompres_icon.ico')
            sq.save(path, format='ICO', sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]); win.iconbitmap(path)
        else:
            from PIL import ImageTk
            win._app_icon = ImageTk.PhotoImage(sq); win.iconphoto(True, win._app_icon)
    except Exception: pass
