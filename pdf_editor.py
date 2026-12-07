# -*- coding: utf-8 -*-
"""PDF Editor ringan (mirip Adobe) — PyMuPDF + CustomTkinter."""
import copy, hashlib, math, os, re, time
from pathlib import Path
import tkinter as tk
from tkinter import font as tkfont
from tkinter import filedialog, messagebox, simpledialog, colorchooser
import customtkinter as ctk
import theme as T
from PIL import Image, ImageTk, ImageOps, ImageDraw
try:
    import pymupdf as fitz
except ImportError:
    import fitz

# ───────────── Operasi dokumen (tanpa GUI, bisa dites sendiri) ─────────────
FONTS = {('he', 0, 0): 'helv', ('he', 1, 0): 'hebo', ('he', 0, 1): 'heit', ('he', 1, 1): 'hebi',
         ('ti', 0, 0): 'tiro', ('ti', 1, 0): 'tibo', ('ti', 0, 1): 'tiit', ('ti', 1, 1): 'tibi',
         ('co', 0, 0): 'cour', ('co', 1, 0): 'cobo', ('co', 0, 1): 'coit', ('co', 1, 1): 'cobi'}

def _font_sets():
    win = os.path.join(os.environ.get('WINDIR', 'C:/Windows'), 'Fonts')
    mac = ('Arial.ttf', 'Arial Bold.ttf', 'Arial Italic.ttf', 'Arial Bold Italic.ttf')
    return [(win, ('arial.ttf', 'arialbd.ttf', 'ariali.ttf', 'arialbi.ttf')),
            ('/Library/Fonts', mac), ('/System/Library/Fonts/Supplemental', mac),
            ('/usr/share/fonts/truetype/msttcorefonts', ('Arial.ttf', 'Arial_Bold.ttf', 'Arial_Italic.ttf', 'Arial_Bold_Italic.ttf')),
            ('/usr/share/fonts/truetype/liberation', ('LiberationSans-Regular.ttf', 'LiberationSans-Bold.ttf', 'LiberationSans-Italic.ttf', 'LiberationSans-BoldItalic.ttf')),
            ('/usr/share/fonts/truetype/dejavu', ('DejaVuSans.ttf', 'DejaVuSans-Bold.ttf', 'DejaVuSans-Oblique.ttf', 'DejaVuSans-BoldOblique.ttf'))]


_FONTSET = next(((d, n) for d, n in _font_sets() if os.path.exists(os.path.join(d, n[0]))), None)  # Arial dulu; Liberation/DejaVu sebagai cadangan
UNI_FONT = os.path.join(_FONTSET[0], _FONTSET[1][0]) if _FONTSET else None
LINE_H = 1.15      # jarak antarbaris (kali ukuran font) untuk teks multi-baris
_ASC = {}


def font_path(bold=False, ital=False):
    """Path file font Arial (atau cadangan) untuk gaya tertentu; None jika tidak ada font TTF sama sekali."""
    if not _FONTSET: return None
    d, names = _FONTSET; p = os.path.join(d, names[int(bool(bold)) + 2 * int(bool(ital))])
    return p if os.path.exists(p) else UNI_FONT


def font_ascent(path):
    if path not in _ASC:
        try: _ASC[path] = fitz.Font(fontfile=path).ascender
        except Exception: _ASC[path] = 0.905
    return _ASC[path]


def font_style(name, flags):
    n = (name or '').lower()
    bold = bool(flags & 16) or any(k in n for k in ('bold', 'black', 'heavy'))
    ital = bool(flags & 2) or any(k in n for k in ('italic', 'oblique'))
    if flags & 8 or any(k in n for k in ('mono', 'courier', 'consol')): fam = 'co'
    elif (flags & 4 or any(k in n for k in ('times', 'serif', 'georgia', 'garamond', 'cambria', 'minion'))) and 'sans' not in n: fam = 'ti'
    else: fam = 'he'
    return fam, bold, ital


def pick_font(name, flags):
    fam, bold, ital = font_style(name, flags)
    return FONTS[(fam, int(bold), int(ital))]


def rgb(c): return (((c >> 16) & 255) / 255, ((c >> 8) & 255) / 255, (c & 255) / 255)


_SYSFONTS = None


def system_fonts():
    """{family: {(bold, ital): path}} dari font terpasang (Windows: registry; lainnya: fc-list). Dipindai sekali, saat pertama dibutuhkan."""
    global _SYSFONTS
    if _SYSFONTS is not None: return _SYSFONTS
    fams = {}

    prio = {}

    def add(family, style, path):
        st = style.lower(); b = 'bold' in st or 'black' in st or 'heavy' in st; i = 'italic' in st or 'oblique' in st
        pr = 1 if any(w in st for w in ('light', 'thin', 'condensed', 'narrow', 'semi', 'medium', 'extra', 'demi')) else 0
        k = (family.strip(), (b, i))
        if k not in prio or pr < prio[k]: prio[k] = pr; fams.setdefault(k[0], {})[k[1]] = path
    try:
        if os.name == 'nt':
            import winreg
            win = os.path.join(os.environ.get('WINDIR', 'C:/Windows'), 'Fonts')
            for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try: k = winreg.OpenKey(root, r'SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts')
                except OSError: continue
                with k:
                    for n in range(winreg.QueryInfoKey(k)[1]):
                        name, val, _ = winreg.EnumValue(k, n); path = val if os.path.isabs(val) else os.path.join(win, val)
                        if not path.lower().endswith(('.ttf', '.otf')): continue
                        name = re.sub(r'\s*\((TrueType|OpenType)\)\s*$', '', name); fam = name; style = ''
                        for w in ('Bold Italic', 'Bold Oblique', 'Bold', 'Italic', 'Oblique', 'Regular'):
                            if fam.endswith(' ' + w): fam = fam[:-len(w) - 1]; style = w; break
                        add(fam, style, path)
        else:
            import subprocess
            out = subprocess.run(['fc-list', '-f', '%{file}|%{family[0]}|%{style[0]}\\n'], capture_output=True, text=True, timeout=15).stdout
            for ln in out.splitlines():
                f, _, rest = ln.partition('|'); fam, _, st = rest.partition('|')
                if f.lower().endswith(('.ttf', '.otf')) and fam: add(fam, st, f)
    except Exception: pass
    _SYSFONTS = {f: d for f, d in fams.items() if (False, False) in d or d}
    return _SYSFONTS


def sys_font_file(family, bold=False, ital=False):
    d = system_fonts().get(family)
    if not d: return None
    return d.get((bool(bold), bool(ital))) or d.get((bool(bold), False)) or d.get((False, bool(ital))) or d.get((False, False)) or next(iter(d.values()))


def match_family(span_font):
    """Nama font dalam PDF (mis. 'ABCDEF+Calibri-Bold') -> nama keluarga font sistem yang cocok, atau None."""
    n = re.sub(r'^[A-Z]{6}\+', '', span_font or ''); n = re.split(r'[-,]', n)[0]
    key = re.sub(r'[^a-z0-9]', '', n.lower())
    if not key: return None
    fams = system_fonts()
    for f in fams:
        if re.sub(r'[^a-z0-9]', '', f.lower()) == key: return f
    for f in fams:
        k = re.sub(r'[^a-z0-9]', '', f.lower())
        if k and (k.startswith(key) or key.startswith(k)) and abs(len(k) - len(key)) <= 6: return f
    return None


def resolve_doc_font(doc, page, span, text):
    """Pilih font untuk menulis ulang teks agar sama dengan dokumen: (fontname, file, buffer). Urutan: font sistem bernama sama ->
    font yang tertanam di PDF (bila memuat semua huruf baru) -> padanan Arial/Times/Courier."""
    fam, bold, ital = font_style(span['font'], span['flags']); name = span['font']
    f = match_family(name)
    if f:
        p = sys_font_file(f, bold, ital)
        if p:
            try:
                ft = fitz.Font(fontfile=p)
                if all(ft.has_glyph(ord(c)) for c in text if not c.isspace()): return None, p, None
            except Exception: pass
    try:
        base = re.sub(r'^[A-Z]{6}\+', '', name)
        for x in page.get_fonts(full=True):
            if x[3].endswith(base) and x[0]:
                _, _, _, buf = doc.extract_font(x[0])
                if buf:
                    ft = fitz.Font(fontbuffer=buf)
                    if all(ft.has_glyph(ord(c)) for c in text if not c.isspace()): return None, None, buf
                break
    except Exception: pass
    use_arial = UNI_FONT and (fam == 'he' or any(ord(c) > 255 for c in text))
    return FONTS[(fam, int(bold), int(ital))], (font_path(bold, ital) if use_arial else None), None


def erase_stroke(page, pts, width, color):
    """Penghapus kuas: huruf yang tersapu dihapus dari teks, lalu goresan bulat berwarna latar menutup tampilannya."""
    rad = width / 2; keep = [pts[0]]
    for q in pts[1:]:
        if abs(q.x - keep[-1].x) + abs(q.y - keep[-1].y) >= max(0.5, width / 5): keep.append(q)
    if keep[-1] != pts[-1]: keep.append(pts[-1])
    hit = []
    box = fitz.Rect(min(q.x for q in keep) - rad, min(q.y for q in keep) - rad, max(q.x for q in keep) + rad, max(q.y for q in keep) + rad)
    for b in page.get_text('rawdict', clip=box)['blocks']:
        if b.get('type') != 0: continue
        for ln in b['lines']:
            for sp in ln['spans']:
                for ch in sp['chars']:
                    bb = fitz.Rect(ch['bbox']); cx, cy = (bb.x0 + bb.x1) / 2, (bb.y0 + bb.y1) / 2
                    if any((cx - q.x) ** 2 + (cy - q.y) ** 2 <= rad * rad for q in keep): hit.append(bb)
    if hit:
        for r in hit: page.add_redact_annot(r + (0.3, 0.3, -0.3, -0.3))
        try: page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=getattr(fitz, 'PDF_REDACT_LINE_ART_NONE', 0))
        except TypeError: page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE)
    sh = page.new_shape()
    if len(keep) == 1: sh.draw_circle(keep[0], rad); sh.finish(fill=color, color=None, width=0)
    else: sh.draw_polyline(keep); sh.finish(color=color, fill=None, width=width, lineCap=1, lineJoin=1, closePath=False)
    sh.commit()


def put_text(page, xy, text, size, color, font='helv', ttf=None, fbuf=None):
    kw = dict(fontsize=size, color=color, rotate=page.rotation)
    if fbuf: kw.update(fontname='fb' + hashlib.md5(fbuf[:2048]).hexdigest()[:6], fontbuffer=fbuf)
    elif ttf: kw.update(fontname='ttf' + hashlib.md5(ttf.encode()).hexdigest()[:6], fontfile=ttf)  # font yang sama hanya disematkan sekali per dokumen
    elif UNI_FONT and any(ord(ch) > 255 for ch in text): kw.update(fontname='uni', fontfile=UNI_FONT)
    else: kw['fontname'] = font
    page.insert_text(xy, text, **kw)


def apply_redact(page, rect, fill, images):
    page.add_redact_annot(rect, fill=fill)
    try: page.apply_redactions(images=images, graphics=getattr(fitz, 'PDF_REDACT_LINE_ART_NONE', 0))
    except TypeError: page.apply_redactions(images=images)


def find_line(page, pt):
    for b in page.get_text('dict')['blocks']:
        if b.get('type') != 0: continue
        for ln in b['lines']:
            if ln['spans'] and (fitz.Rect(ln['bbox']) + (-2, -2, 2, 2)).contains(pt):
                sp = next((s for s in ln['spans'] if fitz.Rect(s['bbox']).contains(pt)), ln['spans'][0])
                return ln, sp
    return None


def line_text(ln): return ''.join(s['text'] for s in ln['spans'])


def edit_line(page, ln, sp, new_text):
    apply_redact(page, fitz.Rect(ln['bbox']) + (0.4, 0.4, -0.4, -0.4), False, fitz.PDF_REDACT_IMAGE_NONE)
    if new_text.strip():
        fname, ttf, fbuf = resolve_doc_font(page.parent, page, sp, new_text)   # font & warna mengikuti teks aslinya
        put_text(page, ln['spans'][0]['origin'], new_text, sp['size'], rgb(sp['color']), fname or 'helv', ttf, fbuf)


def nearest_span(page, pt, maxd=60):
    """Span teks terdekat dari titik (untuk meniru gaya dokumen). None bila tidak ada teks dalam jarak maxd poin."""
    best = None; bd = maxd
    for b in page.get_text('dict')['blocks']:
        if b.get('type') != 0: continue
        for ln in b['lines']:
            for sp in ln['spans']:
                if not sp['text'].strip(): continue
                r = fitz.Rect(sp['bbox']); d = max(r.x0 - pt.x, 0, pt.x - r.x1) + max(r.y0 - pt.y, 0, pt.y - r.y1)
                if d < bd: bd, best = d, sp
    return best


def add_text(page, baseline_pt, text, size, color): put_text(page, baseline_pt, text, size, color)


def erase_area(page, rect): apply_redact(page, rect, (1, 1, 1), fitz.PDF_REDACT_IMAGE_PIXELS)


def highlight(page, rect):
    if page.add_highlight_annot(rect) is None: raise ValueError('Tidak ada teks di area yang disorot.')


def add_ink(page, pts, color, width=2):
    a = page.add_ink_annot([[(p.x, p.y) for p in pts]]); a.set_border(width=width); a.set_colors(stroke=color); a.update()


def add_image(page, rect, path): page.insert_image(rect, filename=path, keep_proportion=True)


def parse_pages(text, count):
    """'1-3, 5, 8-' / 'semua' -> daftar indeks halaman (0-based, unik, terurut). ValueError berisi pesan yang ramah."""
    t = re.sub(r'\s*-\s*', '-', (text or '').strip().lower())
    if not t: raise ValueError('Isi nomor halaman, misalnya 1-3, 5.')
    if t in ('semua', 'all', '*'): return list(range(count))
    pages = set()
    for part in re.split(r'[,;\s]+', t):
        if not part: continue
        m = re.fullmatch(r'(\d+)', part)
        if m: a = b = int(m.group(1))
        else:
            m = re.fullmatch(r'(\d*)-(\d*)', part)
            if not m or not (m.group(1) or m.group(2)): raise ValueError(f'"{part}" bukan nomor atau rentang yang valid.')
            a = int(m.group(1)) if m.group(1) else 1; b = int(m.group(2)) if m.group(2) else count
        if a > b: raise ValueError(f'Rentang {a}-{b} terbalik.')
        for x in (a, b):
            if not 1 <= x <= count: raise ValueError(f'Halaman {x} tidak ada (dokumen hanya {count} halaman).')
        pages.update(range(a - 1, b))
    return sorted(pages)


def ranges_label(pages):
    """[0,1,2,4] -> '1-3,5' (nomor halaman 1-based, untuk nama file)."""
    out = []; i = 0
    while i < len(pages):
        j = i
        while j + 1 < len(pages) and pages[j + 1] == pages[j] + 1: j += 1
        out.append(f'{pages[i] + 1}' if i == j else f'{pages[i] + 1}-{pages[j] + 1}'); i = j + 1
    return ','.join(out)


def plan_extract(pages, mode, n, stem):
    """Rencana file hasil: [(nama_file, [indeks halaman])]. mode: 'satu' | 'per' | 'bagi' (tiap n halaman)."""
    if mode == 'per':
        w = len(str(max(pages) + 1)); return [(f'{stem}_hal-{p + 1:0{w}d}.pdf', [p]) for p in pages]
    if mode == 'bagi':
        n = max(1, int(n)); chunks = [pages[i:i + n] for i in range(0, len(pages), n)]; w = len(str(len(chunks)))
        return [(f'{stem}_bagian-{i:0{w}d}_hal-{ranges_label(c).replace(",", "_")}.pdf', c) for i, c in enumerate(chunks, 1)]
    label = ranges_label(pages).replace(',', '_'); label = label if len(label) <= 40 else f'{len(pages)}-halaman'
    return [(f'{stem}_hal-{label}.pdf', list(pages))]


def burn_objs(doc, objs):
    """Tulis objek overlay ({halaman: [obj]}) ke dalam PDF. Koordinat objek = poin pada tampilan halaman (sudah terotasi)."""
    for pno in sorted(objs):
        if not 0 <= pno < doc.page_count: continue
        page = doc[pno]; dm = page.derotation_matrix
        for o in objs[pno]:
            if o['type'] == 'text':
                ttf = (sys_font_file(o.get('font'), o.get('bold'), o.get('ital')) if o.get('font') else None) or font_path(o.get('bold'), o.get('ital'))
                asc = font_ascent(ttf) if ttf else 0.905
                for i, line in enumerate(o['text'].split('\n')):
                    if line.strip(): put_text(page, fitz.Point(o['x'], o['y'] + (asc + i * LINE_H) * o['size']) * dm, line, o['size'], o['color'], 'helv', ttf)
            elif o['type'] == 'img':
                r = fitz.Rect(fitz.Point(o['x'], o['y']) * dm, fitz.Point(o['x'] + o['w'], o['y'] + o['h']) * dm).normalize()
                page.insert_image(r, filename=o['path'], keep_proportion=False, rotate=page.rotation)


def fmt_size(n):
    x = float(n)
    for u in ('B', 'KB', 'MB', 'GB'):
        if x < 1024 or u == 'GB': return f'{x:.2f} {u}'
        x /= 1024


def natural_key(path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', Path(path).name)]


def unique_path(folder, stem, ext):
    p = Path(folder) / f'{stem}{ext}'; k = 2
    while p.exists(): p = Path(folder) / f'{stem} ({k}){ext}'; k += 1
    return p


def combine_pdfs(paths, dst):
    """Gabungkan PDF (urut sesuai daftar) ke dst. Kembalikan (jumlah halaman, [(file, alasan) yang dilewati])."""
    out = fitz.open(); skipped = []
    try:
        for p in paths:
            try:
                d = fitz.open(stream=Path(p).read_bytes(), filetype='pdf')
                if d.needs_pass: d.close(); skipped.append((p, 'terkunci password')); continue
                out.insert_pdf(d); d.close()
            except Exception as e: skipped.append((p, str(e)))
        if out.page_count == 0: raise ValueError('Tidak ada halaman yang bisa digabung.')
        pages = out.page_count; out.save(str(dst), garbage=3, deflate=True)
    finally: out.close()
    return pages, skipped


def open_pdf_file(path, parent):
    """Buka PDF dari memori (file tidak terkunci), tanya password bila perlu. None bila gagal (pesan error sudah ditampilkan)."""
    try:
        d = fitz.open(stream=Path(path).read_bytes(), filetype='pdf')
        if d.needs_pass:
            pw = simpledialog.askstring('Password', f'{Path(path).name} terkunci. Masukkan password:', show='*', parent=parent)
            if not pw or not d.authenticate(pw): d.close(); messagebox.showerror('Gagal', 'Password salah.', parent=parent); return None
        if d.page_count == 0: d.close(); raise ValueError('PDF ini tidak punya halaman.')
        return d
    except Exception as e: messagebox.showerror('Gagal membuka PDF', str(e), parent=parent); return None


def ask_choice(parent, title, message, choices, big=None, sub=None):
    """Dialog pilihan ramah. choices = [(label, nilai, 'primary'|'soft'|'dark')]; mengembalikan nilai pilihan, atau None bila ditutup / Esc."""
    dlg = ctk.CTkToplevel(parent); dlg.title(title); dlg.configure(fg_color=T.BG); dlg.resizable(False, False); dlg.transient(parent.winfo_toplevel()); T.set_icon(dlg)
    ctk.CTkLabel(dlg, text=title, font=T.font(18, 'bold'), text_color=T.INK).pack(anchor='w', padx=28, pady=(24, 0))
    if big:
        ctk.CTkLabel(dlg, text=big, font=T.font(36, 'bold'), text_color=T.RED).pack(anchor='w', padx=28, pady=(10, 0))
        if sub: ctk.CTkLabel(dlg, text=sub, font=T.font(12), text_color=T.MUTED).pack(anchor='w', padx=28)
    ctk.CTkLabel(dlg, text=message, font=T.font(14), text_color=T.INK, wraplength=420, justify='left', anchor='w').pack(anchor='w', padx=28, pady=(12, 0))
    row = ctk.CTkFrame(dlg, fg_color='transparent'); row.pack(fill='x', padx=28, pady=(22, 24)); res = {'v': None}
    def pick(v): res['v'] = v; dlg.destroy()
    for label, value, kind in reversed(choices): T.pill(row, label, lambda v=value: pick(v), kind, height=44, width=max(110, len(label) * 11 + 44), size=13).pack(side='right', padx=(8, 0))
    dlg.bind('<Escape>', lambda e: dlg.destroy())
    dlg.update_idletasks(); w, h = dlg.winfo_reqwidth(), dlg.winfo_reqheight(); top = parent.winfo_toplevel()
    dlg.geometry(f'+{top.winfo_rootx() + max(0, (top.winfo_width() - w) // 2)}+{top.winfo_rooty() + max(0, (top.winfo_height() - h) // 3)}')
    dlg.after(80, lambda: (dlg.grab_set(), dlg.focus_set())); parent.wait_window(dlg); return res['v']


# ───────────── Dialog susun halaman (seret untuk memindah, gaya Adobe) ─────────────
CELL_W, CELL_H, THUMB_W, THUMB_H, GRID_PAD = 148, 218, 116, 156, 16
IW, IH, CY_OFF = CELL_W - 8, CELL_H - 8, 10 + THUMB_H / 2     # lebar/tinggi kartu, jarak pusat miniatur dari sisi atas sel
COL_CUR, COL_EXT, COL_BLANK = '#BDBDBD', T.RED, '#2F6FEB'


def ease_cubic(s): return 1 - (1 - s) ** 3
def ease_spring(s): return 1 - math.exp(-7 * s) * math.cos(10 * s)   # meluncur lalu "membal" sedikit (kesan cair)
def ease_smooth(s): return s * s * (3 - 2 * s)


def move_block(n, moving, slot):
    """Urutan baru (daftar indeks lama) bila blok `moving` dipindah ke titik sisip `slot` (0..n = sebelum item ke-slot pada urutan lama)."""
    mv = [i for i in range(n) if i in moving]; rest = [i for i in range(n) if i not in moving]
    s = slot - sum(1 for i in mv if i < slot)
    return rest[:s] + mv + rest[s:]


class PagePreview(tk.Canvas):
    """Mode perbesar halaman (menutupi dialog). Semua gerakan dihaluskan per-frame:
    roda mouse = zoom ke arah kursor · seret = geser · dobel-klik = 1× / 2.5× · ← → = halaman lain · + − 0 = zoom keyboard · Esc / Spasi / klik kanan = keluar."""
    BG, TOP, BOT, MAXZ = '#161616', 56, 52, 8.0

    def __init__(self, master, render, count, title, start, on_close):
        super().__init__(master, bg=self.BG, highlightthickness=0)
        self.render, self.count, self.title_fn, self.on_close = render, count, title, on_close
        self.n = start; self.lo = self.hi = None; self.z = 0.9; self.tz = 1.0; self.cx = self.cy = self.tcx = self.tcy = 0.0
        self.alpha = 0.0; self.talpha = 1.0; self.closing = False; self.photo = None; self._aid = self._hid = self._rid = self._qid = None
        self._last = time.perf_counter(); self._press = None; self._moved = False; self._size = (0, 0); self._bg = None
        self.img = self.create_image(0, 0, anchor='nw')
        self.bar_t = self.create_rectangle(0, 0, 1, 1, fill=self.BG, outline=''); self.bar_b = self.create_rectangle(0, 0, 1, 1, fill=self.BG, outline='')
        self.t_title = self.create_text(0, 0, fill='#FFFFFF', font=T.font(14, 'bold')); self.t_hint = self.create_text(0, 0, fill='#9A9A9A', font=T.font(11))
        self.t_zoom = self.create_text(0, 0, fill='#FFFFFF', font=T.font(12, 'bold'), anchor='e')
        self.bind('<ButtonPress-1>', self.on_press); self.bind('<B1-Motion>', self.on_drag); self.bind('<ButtonRelease-1>', self.on_release); self.bind('<Double-Button-1>', self.on_double)
        self.bind('<Button-3>', lambda e: self.close()); self.bind('<MouseWheel>', self.on_wheel)
        self.bind('<Button-4>', lambda e: self.on_wheel(e, 120)); self.bind('<Button-5>', lambda e: self.on_wheel(e, -120)); self.bind('<Configure>', self.on_cfg)
        for k in ('<Escape>', '<space>', '<Return>'): self.bind(k, lambda e: (self.close(), 'break')[1])
        self.bind('<Left>', lambda e: self.go(self.n - 1)); self.bind('<Right>', lambda e: self.go(self.n + 1)); self.bind('<Prior>', lambda e: self.go(self.n - 1)); self.bind('<Next>', lambda e: self.go(self.n + 1))
        for k in ('<plus>', '<equal>', '<KP_Add>'): self.bind(k, lambda e: self.zoom_at(1.3))
        for k in ('<minus>', '<KP_Subtract>'): self.bind(k, lambda e: self.zoom_at(1 / 1.3))
        self.bind('<Key-0>', lambda e: self.zoom_to(1.0))

    def open(self):
        self.place(x=0, y=0, relwidth=1, relheight=1); self.update_idletasks(); self.focus_set(); self.load(self.n, fresh=True); self.kick()

    # ── muat gambar ──
    def area(self):
        cw, ch = max(200, self.winfo_width()), max(200, self.winfo_height()); return cw, ch, ch - self.TOP - self.BOT

    def load(self, n, fresh=False, keep=None):
        cw, ch, vh = self.area(); self.n = n; self.lo = self.render(n, cw - 80, vh - 20); self.hi = None; self._size = (cw, ch)
        if keep: self.cx, self.cy, self.tcx, self.tcy = keep[0] * self.lo.width, keep[1] * self.lo.height, keep[2] * self.lo.width, keep[3] * self.lo.height
        else: self.cx = self.tcx = self.lo.width / 2; self.cy = self.tcy = self.lo.height / 2
        if fresh: self.z, self.tz, self.alpha = 0.9, 1.0, 0.0
        elif not keep: self.z, self.tz = 1.0, 1.0; self.alpha = 0.4
        self.talpha = 1.0; self.clamp_target(); self.hud()
        if self._hid: self.after_cancel(self._hid)
        self._hid = self.after(90, self.load_hi)

    def load_hi(self):
        """Versi resolusi tinggi (muncul sesaat setelah versi cepat) supaya zoom tetap tajam."""
        self._hid = None
        if self.closing or not self.winfo_exists() or not self.lo: return
        cw, ch, vh = self.area(); k = min(4.0, 4200 / max(self.lo.size))
        if k <= 1.15: return
        n = self.n
        try: hi = self.render(n, (cw - 80) * k, (vh - 20) * k)
        except Exception: return
        if n == self.n and not self.closing: self.hi = hi; self.kick()

    def on_cfg(self, e):
        if (e.width, e.height) == self._size or not self.lo: return
        if self._rid: self.after_cancel(self._rid)
        self._rid = self.after(120, self._resized)

    def _resized(self):
        self._rid = None
        if not self.winfo_exists() or self.closing: return
        keep = (self.cx / self.lo.width, self.cy / self.lo.height, self.tcx / self.lo.width, self.tcy / self.lo.height); self.load(self.n, keep=keep); self.kick()

    def hud(self):
        cw, ch, vh = self.area()
        self.coords(self.bar_t, 0, 0, cw, self.TOP); self.coords(self.bar_b, 0, ch - self.BOT, cw, ch)
        self.coords(self.t_title, cw / 2, self.TOP / 2); self.coords(self.t_hint, cw / 2, ch - self.BOT / 2); self.coords(self.t_zoom, cw - 22, self.TOP / 2)
        self.itemconfig(self.t_title, text=self.title_fn(self.n))
        self.itemconfig(self.t_hint, text='scroll = zoom   ·   seret = geser   ·   dobel-klik = 1× / 2.5×   ·   ← → halaman lain   ·   Esc = keluar')
        for it in (self.bar_t, self.bar_b, self.t_title, self.t_hint, self.t_zoom): self.tag_raise(it)

    # ── gerak ──
    def clamp_target(self):
        if not self.lo: return
        cw, ch, vh = self.area(); z = self.tz; lw, lh = self.lo.size
        self.tcx = lw / 2 if lw * z <= cw else T.clamp(self.tcx, cw / (2 * z), lw - cw / (2 * z))
        self.tcy = lh / 2 if lh * z <= vh else T.clamp(self.tcy, vh / (2 * z), lh - vh / (2 * z))

    def zoom_at(self, f, mx=None, my=None):
        if self.closing or not self.lo: return
        cw, ch, vh = self.area(); mx = cw / 2 if mx is None else mx; cy0 = self.TOP + vh / 2; my = cy0 if my is None else my
        ntz = T.clamp(self.tz * f, 1.0, self.MAXZ)
        if abs(ntz - self.tz) < 1e-6: return
        wx = self.tcx + (mx - cw / 2) / self.tz; wy = self.tcy + (my - cy0) / self.tz   # titik halaman di bawah kursor tetap di bawah kursor
        self.tz = ntz; self.tcx = wx - (mx - cw / 2) / ntz; self.tcy = wy - (my - cy0) / ntz; self.clamp_target(); self.kick()

    def zoom_to(self, z, mx=None, my=None): self.zoom_at(z / self.tz, mx, my)

    def on_wheel(self, e, delta=None):
        d = e.delta if delta is None else delta
        if d: self.zoom_at(1.22 ** (d / 120.0), e.x, e.y)

    def on_press(self, e): self._press = (e.x, e.y); self._moved = False

    def on_drag(self, e):
        if not self._press or self.tz <= 1.001: return
        dx, dy = e.x - self._press[0], e.y - self._press[1]
        if abs(dx) + abs(dy) < 3 and not self._moved: return
        self._moved = True; self._press = (e.x, e.y); self.tcx -= dx / self.tz; self.tcy -= dy / self.tz; self.clamp_target(); self.cx, self.cy = self.tcx, self.tcy; self.kick()

    def on_release(self, e):
        if self._press and not self._moved and self.tz <= 1.02: self.close()   # klik biasa saat tidak diperbesar = tutup
        self._press = None

    def on_double(self, e):
        if self.tz > 1.05: self.zoom_to(1.0)
        else: self.zoom_to(2.5, e.x, e.y)

    def go(self, n):
        if 0 <= n < self.count and not self.closing: self.load(n); self.kick()

    def close(self):
        if self.closing: return
        self.closing = True; self.talpha = 0.0; self.tz = 0.9; self.tcx, self.tcy = (self.lo.width / 2, self.lo.height / 2) if self.lo else (0, 0)
        for it in (self.bar_t, self.bar_b, self.t_title, self.t_hint, self.t_zoom): self.itemconfig(it, state='hidden')
        self.kick()

    # ── animasi per-frame ──
    def kick(self):
        if self._aid is None and self.winfo_exists(): self._last = time.perf_counter(); self._aid = self.after(6, self._tick)

    def _tick(self):
        self._aid = None
        if not self.winfo_exists(): return
        now = time.perf_counter(); dt = T.clamp(now - self._last, 0.003, 0.05); self._last = now; f = 1 - math.exp(-dt * 13); fa = 1 - math.exp(-dt * 15)
        self.z += (self.tz - self.z) * f; self.cx += (self.tcx - self.cx) * f; self.cy += (self.tcy - self.cy) * f; self.alpha += (self.talpha - self.alpha) * fa
        moving = abs(self.tz - self.z) > 0.002 or abs(self.tcx - self.cx) > 0.15 or abs(self.tcy - self.cy) > 0.15 or abs(self.talpha - self.alpha) > 0.01
        if not moving: self.z, self.cx, self.cy, self.alpha = self.tz, self.tcx, self.tcy, self.talpha
        if self.closing and self.alpha < 0.05: self._done(); return
        self.draw(Image.Resampling.BILINEAR if moving else Image.Resampling.LANCZOS)
        if moving: self._aid = self.after(max(1, 7 - int((time.perf_counter() - now) * 1000)), self._tick)
        elif self.hi is None and self._hid is None and self.tz > 1.01: self._hid = self.after(10, self.load_hi)

    def _done(self):
        for i in (self._hid, self._rid, self._qid):
            if i:
                try: self.after_cancel(i)
                except Exception: pass
        cb = self.on_close
        try: self.place_forget(); self.destroy()
        except Exception: pass
        cb()

    def draw(self, resample):
        if not self.lo: return
        cw, ch, vh = self.area(); lo = self.lo; src = self.hi or lo; k = src.width / lo.width; z = max(0.05, self.z); cy0 = self.TOP + vh / 2
        x0 = cw / 2 - self.cx * z; y0 = cy0 - self.cy * z; x1 = x0 + lo.width * z; y1 = y0 + lo.height * z
        ix0, iy0, ix1, iy1 = max(x0, 0.0), max(y0, 0.0), min(x1, float(cw)), min(y1, float(ch))
        if self._bg is None or self._bg.size != (cw, ch): self._bg = Image.new('RGB', (cw, ch), self.BG)
        fr = self._bg.copy()
        if ix1 - ix0 >= 1 and iy1 - iy0 >= 1:
            if z < 2: ImageDraw.Draw(fr).rectangle((x0 + 6, y0 + 8, x1 + 6, y1 + 8), fill='#0A0A0A')   # bayangan halaman
            box = (T.clamp((ix0 - x0) / z * k, 0, src.width), T.clamp((iy0 - y0) / z * k, 0, src.height), T.clamp((ix1 - x0) / z * k, 0, src.width), T.clamp((iy1 - y0) / z * k, 0, src.height))
            if box[2] - box[0] >= 1 and box[3] - box[1] >= 1: fr.paste(src.resize((max(1, round(ix1 - ix0)), max(1, round(iy1 - iy0))), resample, box=box), (round(ix0), round(iy0)))
        if self.alpha < 0.98: fr = Image.blend(self._bg, fr, max(0.0, self.alpha))
        self.photo = ImageTk.PhotoImage(fr); self.itemconfig(self.img, image=self.photo)
        self.itemconfig(self.t_zoom, text=f'{round(self.z * 100)}%' if self.tz > 1.01 else '', state='normal' if not self.closing else 'hidden')


class PageArranger(ctk.CTkToplevel):
    """Grid miniatur halaman dengan animasi. Item: {'k': 'cur'|'ext'|'blank', 'i': indeks halaman, 'd': id PDF sumber (ext)}.
    run() -> daftar item hasil akhir, atau None bila dibatalkan. on_open='delete' membuang halaman terpilih (animasi sampah) begitu dialog tampil."""

    def __init__(self, parent, doc, title, intro, ref_rect, items, sources, names, on_open=None):
        super().__init__(parent)
        self.doc, self.sources, self.names, self.ref, self.on_open = doc, sources, names, ref_rect, on_open
        self.title(title); self.geometry('1000x720'); self.minsize(700, 480); self.configure(fg_color=T.BG); self.transient(parent.winfo_toplevel()); T.set_icon(self)
        self._uid = 0; self.items = [self._mk(it) for it in items]; self.n_orig = sum(1 for it in self.items if it['k'] == 'cur')
        self.sel = {it['u'] for it in self.items if it.get('sel') or it['k'] != 'cur'}   # halaman baru langsung terpilih → bisa digeser sebagai satu blok
        self.anchor = None; self.drag = None; self.result = None; self.pos = {}; self.vis = {}; self.tw = {}; self.fly = []; self.num = {}; self.removed = 0
        self.cols = 1; self.gx = GRID_PAD; self._cw = 0; self.pil = {}; self.photos = {}; self.rot_cache = {}; self.undo_st = []; self.redo_st = []
        self.ghost = None; self.lid = 0.0; self.lid_to = 0.0; self.hot = False; self.d_rest = []; self.d_moved = []; self.d_slot = 0
        self._pump_id = self._cfg_id = self._tick_id = self._flash_id = None; self._pt = (0, 0); self._root_pt = (0, 0); self._frame = 0; self.pv = None; self.pv_n = 0
        self._next_did = max(sources, default=-1) + 1; self.protocol('WM_DELETE_WINDOW', self.cancel)

        ctk.CTkLabel(self, text=title, font=T.font(18, 'bold'), text_color=T.INK).pack(anchor='w', padx=22, pady=(16, 0))
        ctk.CTkLabel(self, text=intro, font=T.font(12), text_color=T.MUTED, anchor='w', justify='left', wraplength=930).pack(fill='x', padx=22, pady=(2, 8))
        tb = ctk.CTkFrame(self, fg_color='transparent'); tb.pack(fill='x', padx=22, pady=(0, 8))
        self.undo_btn = T.pill(tb, '↶', self.undo, 'soft', height=34, width=40, size=14); self.undo_btn.pack(side='left', padx=(0, 4))
        self.redo_btn = T.pill(tb, '↷', self.redo, 'soft', height=34, width=40, size=14); self.redo_btn.pack(side='left', padx=(0, 10))
        for label, cmd, w in (('+ Halaman kosong', self.add_blank, 142), ('+ Sisipkan PDF…', self.add_pdf, 138), ('Hapus', self.delete_selected, 78),
                              ('⇤ Ke awal', lambda: self.move_sel_to(0), 92), ('Ke akhir ⇥', lambda: self.move_sel_to(None), 96)):
            T.pill(tb, label, cmd, 'soft', height=34, width=w, size=11).pack(side='left', padx=(0, 6))
        foot = ctk.CTkFrame(self, fg_color='transparent'); foot.pack(side='bottom', fill='x', padx=22, pady=14)
        self.apply_btn = T.pill(foot, 'Terapkan', self.apply, 'primary', height=42, width=120); self.apply_btn.pack(side='right')
        T.pill(foot, 'Batal', self.cancel, 'soft', height=42, width=96).pack(side='right', padx=8)
        self.summary = ctk.CTkLabel(foot, text='', font=T.font(12, 'bold'), text_color=T.MUTED); self.summary.pack(side='left')
        self.area = area = tk.Frame(self, bg=T.c(T.SURFACE)); area.pack(fill='both', expand=True, padx=22)
        vs = ctk.CTkScrollbar(area, orientation='vertical', width=12, fg_color='transparent', button_color=T.SCROLL, button_hover_color=T.SCROLL_H); vs.pack(side='right', fill='y', padx=(0, 2), pady=4)
        self.cv = cv = tk.Canvas(area, bg=T.c(T.SURFACE), highlightthickness=0, yscrollincrement=24); cv.pack(side='left', fill='both', expand=True)
        vs.configure(command=cv.yview); cv.configure(yscrollcommand=vs.set)
        self.trash = tk.Canvas(area, width=72, height=88, bg=T.c(T.SURFACE), highlightthickness=0); self.trash.place(relx=1.0, rely=1.0, x=-26, y=-8, anchor='se')   # tempat sampah (di atas kanvas)
        cv.bind('<ButtonPress-1>', self.on_press); cv.bind('<B1-Motion>', self.on_move); cv.bind('<ButtonRelease-1>', self.on_release); cv.bind('<Configure>', self.on_cfg)
        cv.bind('<Button-3>', self.on_rclick); cv.bind('<Button-2>', self.on_rclick)
        cv.bind('<MouseWheel>', lambda e: cv.yview_scroll(int(-e.delta / 120), 'units'))
        cv.bind('<Button-4>', lambda e: cv.yview_scroll(-1, 'units')); cv.bind('<Button-5>', lambda e: cv.yview_scroll(1, 'units'))
        self.bind('<Escape>', lambda e: self.on_escape()); self.bind('<Delete>', lambda e: self.delete_selected()); self.bind('<BackSpace>', lambda e: self.delete_selected())
        self.bind('<Control-a>', lambda e: self.select_all()); self.bind('<Control-z>', lambda e: self.undo()); self.bind('<Control-y>', lambda e: self.redo()); self.bind('<Control-Z>', lambda e: self.redo())
        self.bind('<Alt-Left>', lambda e: self.nudge(-1)); self.bind('<Alt-Right>', lambda e: self.nudge(1)); self.bind('<space>', lambda e: self.preview_focus())
        self.draw_trash(); self.update_undo_btns()

    # ── data ──
    def _mk(self, it): self._uid += 1; return dict(it, u=self._uid)

    def run(self):
        def start():
            self.grab_set(); self.cv.focus_set(); self.redraw(); self.scroll_to_first_sel()
            if self.on_open == 'delete': self.after(350, self.delete_selected)
        self.after(80, start); self.wait_window(self); return self.result

    def finish(self, res):
        self.result = res
        for i in (self._pump_id, self._cfg_id, self._tick_id, self._flash_id):
            if i:
                try: self.after_cancel(i)
                except Exception: pass
        self._pump_id = self._cfg_id = self._tick_id = self._flash_id = None
        try: self.grab_release()
        except Exception: pass
        self.destroy()

    def cancel(self): self.finish(None)

    def on_escape(self):
        if self.pv_open(): self.close_preview()
        else: self.cancel()

    def apply(self):
        if self.items: self.finish(list(self.items))

    # ── undo / redo (setiap langkah) ──
    def snap(self): return (list(self.items), set(self.sel))

    def push_undo(self, op):
        self.undo_st.append((self.snap(), op)); self.redo_st = []; del self.undo_st[:-200]; self.update_undo_btns()

    def update_undo_btns(self):
        self.undo_btn.configure(state='normal' if self.undo_st else 'disabled'); self.redo_btn.configure(state='normal' if self.redo_st else 'disabled')

    def apply_snap(self, snap, fly, spawn):
        items, sel = snap; old = dict(self.vis); new_u = {it['u'] for it in items}
        flyers = [(it, (self.vis[it['u']][0] + IW / 2, self.vis[it['u']][1] + CY_OFF)) for it in self.items if fly and it['u'] not in new_u and it['u'] in self.vis]
        self.items = list(items); self.sel = set(sel); self.transition(old, flyers=flyers, spawn=spawn); self.update_undo_btns()

    def undo(self):
        if self.drag and self.drag.get('on') or not self.undo_st: return
        snap, op = self.undo_st.pop(); self.redo_st.append((self.snap(), op)); self.apply_snap(snap, False, 'trash' if op == 'delete' else 'drop')

    def redo(self):
        if self.drag and self.drag.get('on') or not self.redo_st: return
        snap, op = self.redo_st.pop(); self.undo_st.append((self.snap(), op)); self.apply_snap(snap, op == 'delete', 'drop')

    # ── miniatur ──
    def tkey(self, it): return (it['k'], it.get('d'), it['i'])

    def src_page(self, it): return self.doc[it['i']] if it['k'] == 'cur' else self.sources[it['d']][it['i']]

    def load_thumb(self, it):
        key = self.tkey(it)
        if key in self.pil: return
        try:
            pg = self.src_page(it); r = pg.rect; s = min(THUMB_W / r.width, THUMB_H / r.height)
            pix = pg.get_pixmap(matrix=fitz.Matrix(s, s), alpha=False); im = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
        except Exception: im = Image.new('RGB', (THUMB_W * 3 // 4, THUMB_H), '#EEEEEE')
        self.pil[key] = im

    def blank_size(self):
        s = min(THUMB_W / self.ref.width, THUMB_H / self.ref.height); return round(self.ref.width * s), round(self.ref.height * s)

    def base_pil(self, it):
        if it['k'] == 'blank': return Image.new('RGB', self.blank_size(), 'white')
        self.load_thumb(it); return self.pil[self.tkey(it)]

    def photo(self, key):
        ph = self.photos.get(key)
        if ph is None: ph = self.photos[key] = ImageTk.PhotoImage(self.pil[key])
        return ph

    def col_of(self, it): return {'cur': COL_CUR, 'ext': COL_EXT, 'blank': COL_BLANK}[it['k']]

    def ghost_photo(self, it, ang):
        key = ('g', self.tkey(it), ang); ph = self.rot_cache.get(key)
        if ph is None:
            im = ImageOps.expand(self.base_pil(it), border=3, fill=T.RED).convert('RGBA')
            if ang: im = im.rotate(ang, resample=Image.Resampling.BICUBIC, expand=True)
            ph = self.rot_cache[key] = ImageTk.PhotoImage(im)
        return ph

    def fly_photo(self, it, step):
        key = ('f', self.tkey(it), step); ph = self.rot_cache.get(key)
        if ph is None:
            im = ImageOps.expand(self.base_pil(it), border=2, fill='#8A8A8A'); f = 1 - 0.85 * step / 12
            im = im.resize((max(6, round(im.width * f)), max(8, round(im.height * f))), Image.Resampling.BILINEAR).convert('RGBA')
            if step: im = im.rotate(34 * step / 12, resample=Image.Resampling.BICUBIC, expand=True)
            ph = self.rot_cache[key] = ImageTk.PhotoImage(im)
        return ph

    def pump(self):
        """Render miniatur bertahap (yang terlihat dulu) supaya dialog tetap responsif untuk PDF besar."""
        self._pump_id = None
        if not self.winfo_exists(): return
        todo = [it for it in self.items if it['k'] != 'blank' and self.tkey(it) not in self.pil]
        if not todo: return
        top = self.cv.canvasy(0); bot = top + self.cv.winfo_height()
        todo.sort(key=lambda it: not (it['u'] in self.pos and self.pos[it['u']][1] + CELL_H > top and self.pos[it['u']][1] < bot))
        keys = set()
        for it in todo[:4]: self.load_thumb(it); keys.add(self.tkey(it))
        for it in self.items:
            if self.tkey(it) in keys: self.draw_tile(it)
        self._pump_id = self.after(8, self.pump)

    # ── tata letak & gambar ──
    def cell_pos(self, c): r, cc = divmod(c, self.cols); return (self.gx + cc * CELL_W, GRID_PAD + r * CELL_H)

    def layout(self):
        w = max(self.cv.winfo_width(), CELL_W + 2 * GRID_PAD)
        self.cols = max(1, (w - 2 * GRID_PAD) // CELL_W); self.gx = max(GRID_PAD, (w - self.cols * CELL_W) // 2)
        self.pos = {it['u']: self.cell_pos(n) for n, it in enumerate(self.items)}
        rows = -(-len(self.items) // self.cols); self.cv.configure(scrollregion=(0, 0, w, 2 * GRID_PAD + rows * CELL_H))

    def renumber(self):
        self.num = {it['u']: n for n, it in enumerate(self.items, 1)}; kept = len(self.items); added = sum(1 for it in self.items if it['k'] != 'cur')
        self.removed = max(0, self.n_orig - sum(1 for it in self.items if it['k'] == 'cur'))
        parts = [f'{kept} halaman hasil'] + ([f'{added} baru'] if added else []) + ([f'{self.removed} dibuang'] if self.removed else [])
        self.summary.configure(text='  ·  '.join(parts), text_color=T.MUTED); self.apply_btn.configure(state='normal' if kept else 'disabled'); self.draw_trash()

    def flash(self, msg):
        self.summary.configure(text=msg, text_color=T.RED)
        if self._flash_id: self.after_cancel(self._flash_id)
        self._flash_id = self.after(1800, self.renumber)

    def redraw(self):
        """Gambar ulang semua tanpa animasi (juga membatalkan animasi yang sedang berjalan)."""
        if self.drag and self.drag.get('on'): self.drag = None
        self.ghost = None; self.fly = []; self.tw = {}; self.cv.delete('all'); self.layout(); self.renumber(); self.vis = dict(self.pos)
        for it in self.items: self.draw_tile(it)
        if not self._pump_id: self._pump_id = self.after(10, self.pump)

    def refresh_tiles(self):
        self.renumber()
        for it in self.items: self.draw_tile(it)

    def draw_tile(self, it):
        c = self.cv; u = it['u']; c.delete(f't{u}')
        if u not in self.pos or (self.drag and self.drag.get('on') and u in self.drag['uids']): return
        x, y = self.vis.get(u) or self.pos[u]; tg = ('tile', f't{u}'); sel = u in self.sel; k = it['k']; col = self.col_of(it)
        if sel: c.create_rectangle(x, y, x + IW, y + IH, fill=T.c(T.SURFACE_H), outline=T.c(T.INK), width=2, tags=tg)
        cx, cy = x + IW / 2, y + CY_OFF
        if k == 'blank': tw, th = self.blank_size(); ph = None
        else:
            im = self.pil.get(self.tkey(it)); tw, th = im.size if im else (THUMB_W * 3 // 4, THUMB_H); ph = self.photo(self.tkey(it)) if im else None
        x0, y0, x1, y1 = cx - tw / 2, cy - th / 2, cx + tw / 2, cy + th / 2
        if ph: c.create_image(cx, cy, image=ph, tags=tg)
        else:
            c.create_rectangle(x0, y0, x1, y1, fill='#FFFFFF', outline='', tags=tg)
            c.create_text(cx, cy, text='Kosong' if k == 'blank' else '…', fill=T.c(T.MUTED), font=T.font(11 if k == 'blank' else 16), tags=tg)
        c.create_rectangle(x0, y0, x1, y1, outline=col, width=1 if k == 'cur' else 3, tags=tg)
        bx, by = x + IW - 14, y + 14
        c.create_oval(bx - 11, by - 11, bx + 11, by + 11, fill='#FFFFFF', outline=T.c(T.LINE), width=1, tags=tg); c.create_text(bx, by, text='✕', fill=T.RED, font=T.font(10, 'bold'), tags=tg)
        c.create_text(cx, y + 10 + THUMB_H + 15, text=str(self.num.get(u, '')), fill=T.c(T.INK), font=T.font(12, 'bold'), tags=tg)
        nm = self.names.get(it.get('d'), 'PDF'); nm = nm if len(nm) <= 15 else nm[:14] + '…'
        sub = {'cur': f"Asli · hal. {it['i'] + 1}", 'ext': f"{nm} · hal. {it['i'] + 1}", 'blank': 'Halaman kosong'}[k]
        c.create_text(cx, y + 10 + THUMB_H + 34, text=sub, fill=T.c(T.MUTED) if k == 'cur' else col, font=T.font(10), tags=tg)

    def on_cfg(self, e):
        if e.width == self._cw: return
        self._cw = e.width
        if self._cfg_id: self.after_cancel(self._cfg_id)
        self._cfg_id = self.after(80, self._relayout)

    def _relayout(self):
        self._cfg_id = None
        if self.drag and self.drag.get('on'): self._cfg_id = self.after(200, self._relayout); return
        self.redraw()

    def scroll_to(self, it):
        if it['u'] not in self.pos: return
        try: H = float(str(self.cv.cget('scrollregion')).split()[3])
        except (ValueError, IndexError): return
        y = self.pos[it['u']][1]; top = self.cv.canvasy(0); ch = self.cv.winfo_height()
        if y - 8 < top or y + CELL_H > top + ch: self.cv.yview_moveto(max(0.0, (y - GRID_PAD) / max(H, 1.0)))

    def scroll_to_first_sel(self):
        s = [it for it in self.items if it['u'] in self.sel]
        if s: self.scroll_to(next((it for it in s if it['k'] != 'cur'), s[0]))

    # ── tempat sampah ──
    def draw_trash(self):
        c = self.trash; c.delete('all'); body = T.RED if self.hot else '#8A8A8A'
        c.create_polygon(16, 40, 56, 40, 52, 80, 20, 80, fill=body, outline='')
        for x, dx in ((28, -1), (36, 0), (44, 1)): c.create_line(x, 48, x + dx, 74, fill='#FFFFFF', width=2)
        a = math.radians(-46 * self.lid); ca, sa = math.cos(a), math.sin(a)
        def rot(px, py): dx, dy = px - 14, py - 35; return (14 + dx * ca - dy * sa, 35 + dx * sa + dy * ca)
        c.create_polygon(*rot(12, 31), *rot(60, 31), *rot(60, 37), *rot(12, 37), fill=body, outline='')
        c.create_line(*rot(28, 31), *rot(28, 26), *rot(44, 26), *rot(44, 31), fill=body, width=3)
        if self.removed: c.create_oval(44, 4, 68, 28, fill=T.RED, outline='#FFFFFF', width=2); c.create_text(56, 16, text=str(self.removed), fill='#FFFFFF', font=T.font(10, 'bold'))

    def trash_center(self):
        return (self.trash.winfo_rootx() - self.cv.winfo_rootx() + 36 + self.cv.canvasx(0), self.trash.winfo_rooty() - self.cv.winfo_rooty() + 54 + self.cv.canvasy(0))

    def over_trash(self):
        x, y = self._root_pt; x0, y0 = self.trash.winfo_rootx(), self.trash.winfo_rooty()
        return x0 - 12 <= x <= x0 + self.trash.winfo_width() + 12 and y0 - 12 <= y <= y0 + self.trash.winfo_height() + 12

    # ── mesin animasi ──
    def _ensure_tick(self):
        if not self._tick_id and self.winfo_exists(): self._tick_id = self.after(1, self._tick)

    def tween(self, u, fn, to, dur, delay=0.0):
        self.tw[u] = {'t0': time.perf_counter(), 'delay': delay, 'dur': dur, 'fn': fn, 'to': to}; self._ensure_tick()

    def glide(self, u, to, dur=0.28, ease=ease_cubic, delay=0.0):
        fr = self.vis.get(u, to)
        if abs(fr[0] - to[0]) + abs(fr[1] - to[1]) < 0.5 and u not in self.tw: return
        self.tween(u, lambda s, fr=fr, to=to, ex=ease: (fr[0] + (to[0] - fr[0]) * ex(s), fr[1] + (to[1] - fr[1]) * ex(s)), to, dur, delay)

    def busy_anim(self): return bool(self.tw or self.fly or self.ghost or abs(self.lid - self.lid_to) > 0.01)

    def _tick(self):
        self._tick_id = None
        if not self.winfo_exists(): return
        now = time.perf_counter(); self._frame += 1; c = self.cv
        for u, tw in list(self.tw.items()):
            el = now - tw['t0'] - tw['delay']
            if el < 0: continue
            s = min(1.0, el / tw['dur']); nx, ny = tw['to'] if s >= 1 else tw['fn'](s); ox, oy = self.vis.get(u, tw['to'])
            if s >= 1: del self.tw[u]
            c.move(f't{u}', nx - ox, ny - oy); self.vis[u] = (nx, ny)
        T0 = self.trash_center() if self.fly else None
        for f in list(self.fly):
            el = now - f['t0'] - f['delay']
            if el < 0: continue
            s = min(1.0, el / f['dur']); e = s ** 1.7; sx, sy = f['S']; cx_, cy_ = (sx + T0[0]) / 2 - 30, min(sy, T0[1]) - 140
            x = (1 - e) ** 2 * sx + 2 * (1 - e) * e * cx_ + e * e * T0[0]; y = (1 - e) ** 2 * sy + 2 * (1 - e) * e * cy_ + e * e * T0[1]; step = int(s * 12)
            if step != f['step']: f['step'] = step; c.itemconfigure(f['id'], image=self.fly_photo(f['it'], step))
            c.coords(f['id'], x, y)
            if s >= 1: c.delete(f['id']); self.fly.remove(f)
        d = self.drag
        if d and d.get('on') and self.ghost:
            self.update_slot(); px, py = c.canvasx(self._pt[0]), c.canvasy(self._pt[1]); g = self.ghost
            for j, cd in enumerate(g['cards']):
                k = 0.34 - 0.06 * j; tx, ty = px + 10 + 7 * j, py + 10 + 7 * j
                cd['vx'] = (cd['vx'] + (tx - cd['x']) * k) * 0.66; cd['vy'] = (cd['vy'] + (ty - cd['y']) * k) * 0.66; cd['x'] += cd['vx']; cd['y'] += cd['vy']
                ang = max(-14, min(14, round(-cd['vx'] * 1.1)))
                if ang != cd['ang']: cd['ang'] = ang; c.itemconfigure(cd['id'], image=self.ghost_photo(cd['it'], ang))
                c.coords(cd['id'], cd['x'], cd['y'])
            if g['badge']: f0 = g['cards'][0]; bx, by = f0['x'] + THUMB_W / 2 - 4, f0['y'] - THUMB_H / 2 + 4; c.coords(g['badge'][0], bx - 13, by - 13, bx + 13, by + 13); c.coords(g['badge'][1], bx, by)
            if self._frame % 2 == 0:
                ey = self._pt[1]; h = c.winfo_height()
                if ey < 36: c.yview_scroll(-1, 'units')
                elif ey > h - 36: c.yview_scroll(1, 'units')
            hot = self.over_trash()
            if hot != self.hot: self.hot = hot; self.draw_trash()
        self.lid_to = 1.0 if (self.fly or self.hot) else 0.0
        if abs(self.lid - self.lid_to) > 0.01: self.lid += (self.lid_to - self.lid) * 0.35; self.draw_trash()
        elif self.lid != self.lid_to: self.lid = self.lid_to; self.draw_trash()
        if self.busy_anim(): self._tick_id = self.after(max(1, 9 - int((time.perf_counter() - now) * 1000)), self._tick)   # kejar ~60 fps; timer Windows kasar (15,6 ms) jadi jangan menunggu 16 ms penuh

    def transition(self, old_vis, flyers=None, spawn='drop', start=None):
        """Susun ulang dengan animasi: tile yang sudah ada meluncur dari posisi lama, tile baru muncul (jatuh / keluar dari sampah), tile yang dibuang terbang ke sampah."""
        self.redraw(); start = start or {}; n = 0
        for it in self.items:
            u = it['u']; fin = self.pos[u]; spring = False; delay = 0.0
            if u in start: src = start[u]; spring = True; delay = min(0.03 * n, 0.2); n += 1
            elif u in old_vis: src = old_vis[u]
            else:
                spring = True; delay = min(0.04 * n, 0.25); n += 1
                if spawn == 'trash': tx, ty = self.trash_center(); src = (tx - IW / 2, ty - CY_OFF)
                else: src = (fin[0], fin[1] - 50)
            if abs(src[0] - fin[0]) + abs(src[1] - fin[1]) < 0.5: continue
            self.cv.move(f't{u}', src[0] - fin[0], src[1] - fin[1]); self.vis[u] = src
            self.glide(u, fin, dur=0.55 if spring else 0.3, ease=ease_spring if spring else ease_cubic, delay=delay)
        now = time.perf_counter()
        for n, (it, (cx, cy)) in enumerate((flyers or [])[:8]):
            iid = self.cv.create_image(cx, cy, image=self.fly_photo(it, 0), tags=('fly',))
            self.fly.append({'it': it, 'id': iid, 'S': (cx, cy), 't0': now, 'delay': 0.07 * n, 'dur': 0.55, 'step': 0})
        self._ensure_tick()

    def commit(self, new_items, op, start=None, sel=None, flyers=None, spawn='drop'):
        self.push_undo(op); old = dict(self.vis); self.items = list(new_items)
        if sel is not None: self.sel = set(sel)
        self.transition(old, flyers=flyers, spawn=spawn, start=start)

    def shake(self, msg):
        """Goyang semua halaman (tindakan ditolak)."""
        for u, b in list(self.vis.items()):
            self.tween(u, lambda s, b=b: (b[0] + 9 * math.sin(s * math.pi * 7) * (1 - s), b[1]), b, 0.45)
        self.flash(msg)

    # ── hit-test ──
    def index_at(self, cx, cy):
        lx, ly = cx - self.gx, cy - GRID_PAD
        if lx < 0 or ly < 0: return None
        c, r = int(lx // CELL_W), int(ly // CELL_H)
        if c >= self.cols: return None
        n = r * self.cols + c
        if n >= len(self.items) or lx - c * CELL_W > IW or ly - r * CELL_H > IH: return None
        return n

    def on_x(self, cx, cy, it):
        x, y = self.pos[it['u']]; return abs(cx - (x + IW - 14)) <= 13 and abs(cy - (y + 14)) <= 13

    def slot_at(self, cx, cy):
        n = len(self.items); r = max(0, min(int((cy - GRID_PAD) // CELL_H), (n - 1) // self.cols)); first = r * self.cols; last = min(n, first + self.cols)
        k = int(math.floor((cx - self.gx) / CELL_W + 0.5)); return first + max(0, min(k, last - first))

    # ── mouse ──
    def on_press(self, e):
        self.cv.focus_set(); cx, cy = self.cv.canvasx(e.x), self.cv.canvasy(e.y); n = self.index_at(cx, cy); ctrl, shift = bool(e.state & 0x4), bool(e.state & 0x1)
        if n is None:
            if not ctrl: self.sel = set(); self.refresh_tiles()
            self.drag = None; return
        it = self.items[n]
        if self.on_x(cx, cy, it): self.drag = None; self.delete_uids({it['u']}); return
        was = it['u'] in self.sel
        if shift and self.anchor is not None: a, b = sorted((self.anchor, n)); self.sel = {x['u'] for x in self.items[a:b + 1]}
        else:
            if ctrl: self.sel ^= {it['u']}
            elif not was: self.sel = {it['u']}
            self.anchor = n
        self.refresh_tiles()
        self.drag = {'n': n, 'x0': cx, 'y0': cy, 'on': False, 'uids': None, 'collapse': was and not ctrl and not shift and len(self.sel) > 1} if it['u'] in self.sel else None

    def on_move(self, e):
        d = self.drag; self._pt = (e.x, e.y); self._root_pt = (e.x_root, e.y_root)
        if not d: return
        cx, cy = self.cv.canvasx(e.x), self.cv.canvasy(e.y)
        if not d['on']:
            if abs(cx - d['x0']) + abs(cy - d['y0']) < 6: return
            d['on'] = True; self.begin_drag()
        self.update_slot()

    def begin_drag(self):
        uids = set(self.sel); self.drag['uids'] = uids
        self.d_moved = [it for it in self.items if it['u'] in uids]; self.d_rest = [it for it in self.items if it['u'] not in uids]
        first = next(n for n, it in enumerate(self.items) if it['u'] in uids); self.d_slot = sum(1 for it in self.items[:first] if it['u'] not in uids)
        starts = {it['u']: self.vis.get(it['u'], self.pos[it['u']]) for it in self.d_moved}
        for it in self.d_moved: self.cv.delete(f"t{it['u']}"); self.tw.pop(it['u'], None)
        self.cv.configure(cursor='fleur'); self.make_ghost(starts); self.preview_layout(self.d_slot); self._ensure_tick()

    def make_ghost(self, starts):
        cards = [{'it': it, 'x': starts[it['u']][0] + IW / 2, 'y': starts[it['u']][1] + CY_OFF, 'vx': 0.0, 'vy': 0.0, 'ang': 0, 'id': None} for it in self.d_moved[:4]]
        for cd in reversed(cards): cd['id'] = self.cv.create_image(cd['x'], cd['y'], image=self.ghost_photo(cd['it'], 0), tags=('ghost',))
        badge = None
        if len(self.d_moved) > 1:
            o = self.cv.create_oval(0, 0, 0, 0, fill=T.RED, outline='#FFFFFF', width=2, tags=('ghost',)); t = self.cv.create_text(0, 0, text=str(len(self.d_moved)), fill='#FFFFFF', font=T.font(11, 'bold'), tags=('ghost',)); badge = (o, t)
        self.ghost = {'cards': cards, 'badge': badge}

    def preview_layout(self, slot):
        """Tile lain bergeser membuka celah di titik sisip (live), celah ditandai bingkai merah putus-putus."""
        k = len(self.d_moved)
        for i, it in enumerate(self.d_rest):
            u = it['u']; to = self.cell_pos(i if i < slot else i + k); cur = self.tw[u]['to'] if u in self.tw else self.vis.get(u)
            if cur is None or abs(cur[0] - to[0]) + abs(cur[1] - to[1]) > 0.5: self.glide(u, to, dur=0.24)
        self.cv.delete('gap')
        for j in range(min(k, 24)):
            x, y = self.cell_pos(slot + j); self.cv.create_rectangle(x + 2, y + 2, x + IW - 2, y + IH - 2, outline=T.RED, dash=(5, 4), width=2, tags=('gap',))
        self.cv.tag_lower('gap')

    def update_slot(self):
        d = self.drag
        if not (d and d['on']): return
        s = max(0, min(self.slot_at(self.cv.canvasx(self._pt[0]), self.cv.canvasy(self._pt[1])), len(self.d_rest)))
        if s != self.d_slot: self.d_slot = s; self.preview_layout(s)

    def on_release(self, e):
        self._pt = (e.x, e.y); self._root_pt = (e.x_root, e.y_root); d = self.drag
        if not d: return
        if not d['on']:
            self.drag = None
            if d['collapse']: self.sel = {self.items[d['n']]['u']}; self.refresh_tiles()
            return
        self.update_slot(); over = self.over_trash(); cards = self.ghost['cards']; slot = self.d_slot; moved, rest = self.d_moved, self.d_rest
        centers = [(cards[min(j, len(cards) - 1)]['x'], cards[min(j, len(cards) - 1)]['y']) for j in range(len(moved))]
        self.drag = None; self.ghost = None; self.hot = False; self.cv.delete('ghost'); self.cv.delete('gap'); self.cv.configure(cursor='')
        if over and rest:   # dilepas di atas tempat sampah → dibuang
            self.commit(rest, 'delete', sel=set(), flyers=[(it, c) for it, c in zip(moved, centers)])
        else:
            if over: self.flash('Minimal harus tersisa satu halaman.')
            new = rest[:slot] + moved + rest[slot:]; start = {it['u']: (c[0] - IW / 2, c[1] - CY_OFF) for it, c in zip(moved, centers)}
            if [it['u'] for it in new] != [it['u'] for it in self.items]: self.commit(new, 'move', start=start)
            else: self.transition(dict(self.vis), start=start)

    # ── preview halaman (klik kanan / spasi): mode perbesar dengan zoom scroll halus ──
    def pv_open(self): return bool(self.pv and self.pv.winfo_exists() and not self.pv.closing)

    def on_rclick(self, e):
        n = self.index_at(self.cv.canvasx(e.x), self.cv.canvasy(e.y))
        if n is not None: self.show_preview(n)

    def preview_focus(self):
        if self.pv_open(): self.close_preview(); return 'break'
        n = self.anchor if self.anchor is not None and self.anchor < len(self.items) else (next((i for i, it in enumerate(self.items) if it['u'] in self.sel), None))
        if n is not None: self.show_preview(n)
        return 'break'

    def pv_render(self, n, mw, mh):
        it = self.items[n]
        if it['k'] == 'blank':
            s = min(mw / self.ref.width, mh / self.ref.height); return Image.new('RGB', (max(1, round(self.ref.width * s)), max(1, round(self.ref.height * s))), 'white')
        try:
            pg = self.src_page(it); r = pg.rect; s = min(mw / r.width, mh / r.height); pix = pg.get_pixmap(matrix=fitz.Matrix(s, s), alpha=False)
            return Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
        except Exception: return Image.new('RGB', (max(2, int(mw) // 2), max(2, int(mh) // 2)), '#EEEEEE')

    def pv_title(self, n):
        it = self.items[n]; nm = self.names.get(it.get('d'), 'PDF')
        src = {'cur': 'halaman asli ' + str(it['i'] + 1), 'ext': f"{nm} · hal. {it['i'] + 1}", 'blank': 'halaman kosong'}[it['k']]
        return f'Halaman {n + 1} dari {len(self.items)}  ·  {src}'

    def show_preview(self, n):
        if not 0 <= n < len(self.items): return
        if self.pv_open(): self.pv.go(n); return
        self.pv_n = n; self.pv = PagePreview(self, self.pv_render, len(self.items), self.pv_title, n, self._pv_closed); self.pv.open()

    def close_preview(self):
        if self.pv_open(): self.pv.close()

    def _pv_closed(self):
        self.pv = None
        try: self.cv.focus_set()
        except Exception: pass

    # ── tombol & keyboard ──
    def insert_items(self, new):
        idx = [n for n, it in enumerate(self.items) if it['u'] in self.sel]; at = idx[-1] + 1 if idx else len(self.items)
        items = list(self.items); items[at:at] = new; self.anchor = at; self.commit(items, 'insert', sel={it['u'] for it in new}); self.scroll_to(new[0])

    def add_blank(self): self.insert_items([self._mk({'k': 'blank', 'i': 0})])

    def add_pdf(self):
        p = filedialog.askopenfilename(parent=self, title='Pilih PDF yang disisipkan', filetypes=[('PDF', '*.pdf')])
        if not p: return
        d = open_pdf_file(p, self)
        if d is None: return
        did = self._next_did; self._next_did += 1; self.sources[did] = d; self.names[did] = Path(p).name
        self.insert_items([self._mk({'k': 'ext', 'd': did, 'i': i}) for i in range(d.page_count)])

    def delete_uids(self, uids):
        uids = set(uids)
        if not uids: return
        if len(self.items) - len(uids) < 1: self.shake('Minimal harus tersisa satu halaman.'); return
        flyers = [(it, (self.vis[it['u']][0] + IW / 2, self.vis[it['u']][1] + CY_OFF)) for it in self.items if it['u'] in uids and it['u'] in self.vis]
        self.commit([it for it in self.items if it['u'] not in uids], 'delete', sel=set(), flyers=flyers)

    def delete_selected(self): self.delete_uids(set(self.sel))

    def select_all(self): self.sel = {it['u'] for it in self.items}; self.refresh_tiles()

    def move_sel_to(self, slot):
        idx = {n for n, it in enumerate(self.items) if it['u'] in self.sel}
        if not idx: return
        order = move_block(len(self.items), idx, len(self.items) if slot is None else slot)
        if order != list(range(len(order))): self.commit([self.items[i] for i in order], 'move'); self.scroll_to_first_sel()

    def nudge(self, d):
        idx = sorted(n for n, it in enumerate(self.items) if it['u'] in self.sel)
        if not idx or (d < 0 and idx[0] == 0) or (d > 0 and idx[-1] == len(self.items) - 1): return
        self.commit([self.items[i] for i in move_block(len(self.items), set(idx), idx[0] - 1 if d < 0 else idx[-1] + 2)], 'move'); self.scroll_to_first_sel()


# ───────────── Jendela editor ─────────────
class PDFEditor(ctk.CTkFrame):
    OFF = 24
    TOOLS = [('edit', '✎', 'Edit teks'), ('text', 'T', 'Teks'), ('hl', '▮', 'Sorot'),
             ('erase', '⌫', 'Penghapus'), ('img', '▣', 'Gambar'), ('ink', '〰', 'Coret')]
    HINT = {'edit': 'Klik teks PDF untuk mengubahnya · klik objek yang Anda tambahkan untuk menggesernya.',
            'text': 'Klik posisi untuk menambah teks (bisa digeser setelahnya).',
            'hl': 'Seret area teks yang ingin disorot.', 'erase': 'Seret seperti penghapus: hanya bagian yang tersapu kursor yang terhapus.',
            'img': 'Seret kotak untuk menaruh gambar / tanda tangan, atau klik sekali. Nanti bisa digeser dan diubah ukurannya.', 'ink': 'Tahan dan gambar bebas.'}

    def __init__(self, master, app=None):
        super().__init__(master, fg_color=T.BG, corner_radius=0); self.app = app
        self.doc = None; self.path = None; self.pno = 0; self.zoom = 1.2
        self.undo = []; self.redo_st = []; self.dirty = False; self.drag = None; self.photo = None; self.img_path = None
        self.ox = self.OFF; self.ph = 0; self.tool_btns = {}
        self.tool = ctk.StringVar(value='edit'); self.size_var = ctk.StringVar(value='12'); self.color = (0, 0, 0)
        self.font_family = None; self.bold = False; self.ital = False; self.auto_on = True; self.brush_var = ctk.StringVar(value='18'); self._pix = None; self.eyedrop = False
        self.page_var = ctk.StringVar(value='1')
        self.hits = []; self.hit_i = -1; self._hit_cache = {}; self._search_gen = 0; self._search_state = {}; self._search_after = None; self.sbar_on = True; self.query_var = ctk.StringVar()
        self.objs = {}; self.sel = None; self.uid = 0; self._photo_cache = {}; self._src_cache = {}; self._last_nudge = 0
        fams = set(tkfont.families(self.winfo_toplevel()))
        self.ui_family = next((f for f in ('Arial', 'Liberation Sans', 'DejaVu Sans', 'Helvetica') if f in fams), 'Helvetica')
        self._build()
        top = self.winfo_toplevel()
        for key, fn in (('<Control-z>', self.do_undo), ('<Control-y>', self.do_redo), ('<Control-Z>', self.do_redo), ('<Control-s>', self.save), ('<Prior>', lambda: self.goto(self.pno - 1)), ('<Next>', lambda: self.goto(self.pno + 1))):
            top.bind(key, (lambda f: lambda e: f() if self.winfo_ismapped() and self.doc and not self._typing() else None)(fn), add='+')
        self.canvas.bind('<Configure>', self.on_configure); self.canvas.bind('<Double-Button-1>', self.on_double); self.canvas.bind('<Motion>', self.on_hover); self.canvas.bind('<Leave>', lambda e: self.canvas.delete('brush'))
        for key, fn in (('<Delete>', self.delete_selected), ('<BackSpace>', self.delete_selected), ('<Escape>', lambda: self.select(None)),
                        ('<Left>', lambda: self.nudge(-1, 0)), ('<Right>', lambda: self.nudge(1, 0)), ('<Up>', lambda: self.nudge(0, -1)), ('<Down>', lambda: self.nudge(0, 1)),
                        ('<Shift-Left>', lambda: self.nudge(-10, 0)), ('<Shift-Right>', lambda: self.nudge(10, 0)), ('<Shift-Up>', lambda: self.nudge(0, -10)), ('<Shift-Down>', lambda: self.nudge(0, 10))):
            top.bind(key, (lambda f: lambda e: f() if self.winfo_ismapped() and self.doc and self.sel is not None and not self._typing() else None)(fn), add='+')
        for key, fn in (('<Control-f>', self.open_search), ('<Control-F>', self.open_search)):
            top.bind(key, (lambda f: lambda e: (f(), 'break')[1] if self.winfo_ismapped() and self.doc else None)(fn), add='+')
        top.bind('<F3>', lambda e: self.search_next(1) if self.winfo_ismapped() and self.sbar_on else None, add='+')
        top.bind('<Shift-F3>', lambda e: self.search_next(-1) if self.winfo_ismapped() and self.sbar_on else None, add='+')
        self.refresh_tools()

    def _typing(self):
        try: w = self.focus_get(); return w is not None and w.winfo_class() in ('Entry', 'Text', 'TEntry')
        except Exception: return False

    # ── UI ──
    def _build(self):
        bar = ctk.CTkFrame(self, fg_color=T.BG, corner_radius=0, height=60); bar.pack(fill='x'); bar.pack_propagate(False)
        T.pill(bar, 'Buka', self.ask_open, 'soft', height=38, width=76).pack(side='left', padx=(20, 6), pady=11)
        T.pill(bar, 'Simpan', self.save, 'primary', height=38, width=92).pack(side='left', padx=6)
        T.pill(bar, '↶', self.do_undo, 'soft', height=38, width=42, size=15).pack(side='left', padx=(6, 2))
        T.pill(bar, '↷', self.do_redo, 'soft', height=38, width=42, size=15).pack(side='left', padx=(2, 6))
        T.pill(bar, '⟳  Putar', self.rotate_page, 'soft', height=38, width=92).pack(side='right', padx=(6, 20))
        sg = ctk.CTkFrame(bar, fg_color=T.SURFACE, corner_radius=19); sg.pack(side='right', padx=6)   # pencarian: selalu tampil
        ctk.CTkLabel(sg, text='Cari', font=T.font(12, 'bold'), text_color=T.MUTED).pack(side='left', padx=(14, 4))
        self.search_entry = ctk.CTkEntry(sg, textvariable=self.query_var, width=170, height=34, corner_radius=17, border_width=0, fg_color=T.BG, font=T.font(12))
        self.search_entry.pack(side='left', padx=(0, 4), pady=2)
        self.count_lbl2 = ctk.CTkLabel(sg, text='', width=92, font=T.font(12, 'bold'), text_color=T.MUTED); self.count_lbl2.pack(side='left')
        T.pill(sg, '‹', lambda: self.search_next(-1), 'ghost', height=34, width=34, size=15).pack(side='left')
        T.pill(sg, '›', lambda: self.search_next(1), 'ghost', height=34, width=34, size=15).pack(side='left', padx=(0, 10))
        self.search_entry.bind('<Return>', lambda e: self.search_next(1)); self.search_entry.bind('<Shift-Return>', lambda e: self.search_next(-1)); self.search_entry.bind('<Escape>', lambda e: self.close_search())
        self.query_var.trace_add('write', self._query_changed)
        ctk.CTkFrame(self, height=1, fg_color=T.LINE, corner_radius=0).pack(fill='x')

        self.area = area = tk.Frame(self, bg=T.c(T.SURFACE)); area.pack(fill='both', expand=True)
        vs = ctk.CTkScrollbar(area, orientation='vertical', width=12, fg_color='transparent', button_color=T.SCROLL, button_hover_color=T.SCROLL_H)
        vs.pack(side='right', fill='y', padx=(0, 2), pady=4)
        self.main = main = tk.Frame(area, bg=T.c(T.SURFACE)); main.pack(side='left', fill='both', expand=True)
        self.strip = tk.Frame(main, bg=T.c(T.SURFACE))  # strip bawah: hint + dock alat
        self.canvas = tk.Canvas(main, bg=T.c(T.SURFACE), highlightthickness=0)
        vs.configure(command=self.canvas.yview); self.canvas.configure(yscrollcommand=vs.set)
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<ButtonPress-1>', self.on_press); self.canvas.bind('<B1-Motion>', self.on_move); self.canvas.bind('<ButtonRelease-1>', self.on_release)
        self.canvas.bind('<MouseWheel>', lambda e: self.canvas.yview_scroll(int(-e.delta / 120), 'units'))
        self.canvas.bind('<Shift-MouseWheel>', lambda e: self.canvas.xview_scroll(int(-e.delta / 120), 'units'))
        self.canvas.bind('<Control-MouseWheel>', lambda e: self.zoom_by(1.1 if e.delta > 0 else 1 / 1.1))
        self.canvas.bind('<Button-4>', lambda e: self.canvas.yview_scroll(-1, 'units')); self.canvas.bind('<Button-5>', lambda e: self.canvas.yview_scroll(1, 'units'))
        self.empty_btn = T.pill(self.canvas, 'Pilih file PDF', self.ask_open, 'primary', height=48, width=170, size=13)

        self.hrow = tk.Frame(self.strip, bg=T.c(T.SURFACE)); self.hrow.pack(fill='x', padx=18, pady=(8, 6))
        self.hint = ctk.CTkLabel(self.hrow, text='', height=20, font=T.font(11, 'bold'), text_color=T.MUTED, fg_color='transparent', anchor='w', justify='left', wraplength=440); self.hint.pack(side='left')
        self.hs = ctk.CTkScrollbar(self.strip, orientation='horizontal', height=12, fg_color='transparent', button_color=T.SCROLL, button_hover_color=T.SCROLL_H, command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=self.hs.set); self.hbar_on = False
        self.dock = ctk.CTkFrame(self.strip, fg_color=T.BG, corner_radius=32, border_width=1, border_color=T.LINE); self.dock.pack(pady=(0, 14))
        inner = ctk.CTkFrame(self.dock, fg_color='transparent'); inner.pack(padx=16, pady=8)
        trow = ctk.CTkFrame(inner, fg_color='transparent'); trow.pack(side='top')
        for key, icon, label in self.TOOLS:
            b = ctk.CTkButton(trow, text=f'{icon}  {label}', width=92, height=40, corner_radius=20, font=T.font(12, 'bold'), command=lambda k=key: self.select_tool(k))
            b.pack(side='left', padx=2); self.tool_btns[key] = b
        self.opts = ctk.CTkFrame(inner, fg_color='transparent')
        self.font_wrap = ctk.CTkFrame(self.opts, fg_color='transparent')
        self.auto_btn = T.pill(self.font_wrap, 'Ikuti dokumen', self.toggle_auto, 'soft', height=32, width=112, size=11); self.auto_btn.pack(side='left', padx=(0, 4))
        self.font_btn = T.pill(self.font_wrap, 'Arial', self.choose_font, 'soft', height=32, width=130, size=11); self.font_btn.pack(side='left', padx=2)
        self.b_btn = T.pill(self.font_wrap, 'B', self.toggle_bold, 'soft', height=32, width=32, size=12); self.b_btn.pack(side='left', padx=2)
        self.i_btn = T.pill(self.font_wrap, 'I', self.toggle_ital, 'soft', height=32, width=32, size=12); self.i_btn.pack(side='left', padx=(2, 4))
        self.size_wrap = ctk.CTkFrame(self.opts, fg_color='transparent')
        ctk.CTkLabel(self.size_wrap, text='Ukuran', font=T.font(11), text_color=T.MUTED).pack(side='left')
        self.size_entry = ctk.CTkEntry(self.size_wrap, textvariable=self.size_var, width=52, height=32, corner_radius=16, border_width=0, fg_color=T.SURFACE, justify='center')
        self.size_entry.pack(side='left', padx=6); self.size_entry.bind('<Return>', self.apply_style)
        self.brush_wrap = ctk.CTkFrame(self.opts, fg_color='transparent')
        ctk.CTkLabel(self.brush_wrap, text='Kuas', font=T.font(11), text_color=T.MUTED).pack(side='left')
        be = ctk.CTkEntry(self.brush_wrap, textvariable=self.brush_var, width=52, height=32, corner_radius=16, border_width=0, fg_color=T.SURFACE, justify='center'); be.pack(side='left', padx=6)
        self.color_wrap = ctk.CTkFrame(self.opts, fg_color='transparent')
        self.color_btn = ctk.CTkButton(self.color_wrap, text='', width=32, height=32, corner_radius=16, fg_color='#000000', hover=False, border_width=2, border_color=T.LINE, command=self.pick_color)
        self.color_btn.pack(side='left', padx=4)
        self.pipet_btn = T.pill(self.color_wrap, 'Pipet', self.start_eyedrop, 'soft', height=32, width=64, size=11); self.pipet_btn.pack(side='left', padx=2)

        # zoom + halaman: melayang di kanan bawah
        self.hud = ctk.CTkFrame(self.hrow, fg_color=T.BG, bg_color=T.SURFACE, corner_radius=22, border_width=1, border_color=T.LINE)
        T.pill(self.hud, '−', lambda: self.zoom_by(1 / 1.2), 'ghost', height=34, width=32, size=15).pack(side='left', padx=(10, 0), pady=4)
        self.zoom_lbl = ctk.CTkLabel(self.hud, text='120%', width=46, font=T.font(12, 'bold'), text_color=T.INK); self.zoom_lbl.pack(side='left')
        T.pill(self.hud, '+', lambda: self.zoom_by(1.2), 'ghost', height=34, width=32, size=15).pack(side='left')
        T.pill(self.hud, 'Lebar', self.fit_width, 'ghost', height=34, width=54, size=11).pack(side='left', padx=(0, 4))
        ctk.CTkFrame(self.hud, width=1, height=22, fg_color=T.LINE).pack(side='left', padx=4)
        T.pill(self.hud, '‹', lambda: self.goto(self.pno - 1), 'ghost', height=34, width=32, size=15).pack(side='left')
        e = ctk.CTkEntry(self.hud, textvariable=self.page_var, width=40, height=30, corner_radius=15, border_width=0, fg_color=T.BG, justify='center', font=T.font(12, 'bold')); e.pack(side='left', padx=2)
        e.bind('<Return>', self.on_page_entry)
        self.count_lbl = ctk.CTkLabel(self.hud, text='/ 0', width=38, font=T.font(12), text_color=T.MUTED); self.count_lbl.pack(side='left')
        T.pill(self.hud, '›', lambda: self.goto(self.pno + 1), 'ghost', height=34, width=32, size=15).pack(side='left', padx=(0, 10))

    def menu_items(self):
        return [('Putar halaman 90°', self.rotate_page), ('Atur / susun halaman…', self.arrange_pages), ('Geser ke depan', lambda: self.move_page(-1)), ('Geser ke belakang', lambda: self.move_page(1)),
                (None, None), ('Tambah halaman kosong…', self.blank_page), ('Gabung PDF…', self.merge_pdf), ('Ekstrak / pisah halaman…', self.extract_pages), (None, None), ('Hapus halaman…', self.delete_page)]

    def retheme(self):
        """Terapkan mode terang/gelap ke widget tk biasa (widget CustomTkinter berganti sendiri)."""
        sf = T.c(T.SURFACE)
        for w in (self.area, self.main, self.strip, self.hrow, self.canvas): w.configure(bg=sf)
        self.refresh_tools()
        if self.doc: self.render()
        else: self.show_empty()

    def _show_dock(self, on):
        if on: self.strip.pack(side='bottom', fill='x', before=self.canvas)
        else: self.strip.pack_forget()

    def set_status(self, msg):
        self.hint.configure(text=msg or '')

    def refresh_tools(self):
        cur = self.tool.get(); so = self.sel_obj(); txt_sel = bool(so and so['type'] == 'text')
        for k, b in self.tool_btns.items():
            on = k == cur
            b.configure(fg_color=T.INK if on else 'transparent', hover_color=T.INK if on else T.SURFACE, text_color=T.ONINK if on else T.INK)
        for w in (self.opts, self.font_wrap, self.size_wrap, self.brush_wrap, self.color_wrap): w.pack_forget()
        if cur in ('text', 'ink', 'erase') or txt_sel:
            self.opts.pack(side='top', pady=(8, 0))
            if cur == 'text' or txt_sel:
                self.font_wrap.pack(side='left'); self.size_wrap.pack(side='left'); self.color_wrap.pack(side='left')
                fam = (so.get('font') if txt_sel else self.font_family) or 'Arial'; bold = so.get('bold') if txt_sel else self.bold; ital = so.get('ital') if txt_sel else self.ital
                self.font_btn.configure(text=fam if len(fam) < 15 else fam[:14] + '…')
                self.auto_btn.configure(fg_color=T.RED if self.auto_on and not txt_sel else T.SURFACE, text_color='#FFFFFF' if self.auto_on and not txt_sel else T.INK)
                for b, on in ((self.b_btn, bold), (self.i_btn, ital)): b.configure(fg_color=T.INK if on else T.SURFACE, text_color=T.ONINK if on else T.INK)
            elif cur == 'ink': self.color_wrap.pack(side='left')
            else: self.brush_wrap.pack(side='left')

    def select_tool(self, key):
        self.tool.set(key); self.on_tool()

    def on_page_entry(self, _e=None):
        try: self.goto(int(self.page_var.get() or 1) - 1)
        except ValueError: self.page_var.set(str(self.pno + 1))

    def on_configure(self, _e=None):
        if self.doc: self.recenter()
        else: self.show_empty()

    # ── File ──
    def confirm_discard(self, incoming=None):
        """True = boleh lanjut, False = batal. Bila `incoming` (path PDF yang baru dilepas) diberikan, ada pilihan ketiga 'Mo gabung?' → hasilnya 'merge'."""
        if not (self.doc and self.dirty): return True
        choices = [('Jadi disimpan gak?', 'save', 'primary')] + ([('Mo gabung?', 'merge', 'soft')] if incoming else []) + [('Buang aja', 'discard', 'soft')]
        msg = f'{Path(self.path).name} sudah kamu edit tapi belum disimpan.' + (f'\n\nFile yang baru dilepas: {Path(incoming).name}' if incoming else '')
        r = ask_choice(self, 'Perubahan belum disimpan', msg, choices)
        if r is None: return False   # jendela ditutup / Esc = batal
        if r == 'merge': return 'merge'
        return self.save() if r == 'save' else True

    def ask_open(self):
        if not self.confirm_discard(): return
        p = filedialog.askopenfilename(parent=self, initialdir=getattr(self.app, 'last_dir', '') or None, filetypes=[('PDF', '*.pdf')])
        if p:
            if self.app is not None: self.app.last_dir = os.path.dirname(p)
            self.open_pdf(p)

    def open_pdf(self, path):
        try:
            doc = fitz.open(stream=Path(path).read_bytes(), filetype='pdf')  # dari memori: file tidak terkunci
            if doc.needs_pass:
                pw = simpledialog.askstring('Password', 'PDF terkunci. Masukkan password:', show='*', parent=self)
                if not pw or not doc.authenticate(pw): messagebox.showerror('Gagal', 'Password salah.', parent=self); return False
        except Exception as e:
            messagebox.showerror('Gagal membuka PDF', str(e), parent=self); return False
        self.doc, self.path, self.pno, self.undo, self.redo_st, self.dirty = doc, path, 0, [], [], False; self.objs = {}; self.sel = None; self.hits = []; self.hit_i = -1
        self.set_title(Path(path).name); self._show_dock(True); self.hud.pack(side='right'); self.refresh_tools(); self.update_idletasks(); self.fit_width()
        self.set_status(self.HINT[self.tool.get()])
        if self.sbar_on: self.run_search()
        return True

    def export_bytes(self):
        if not self.objs: return self.doc.tobytes(garbage=3, deflate=True)
        tmp = fitz.open(stream=self.doc.tobytes(), filetype='pdf')
        try: burn_objs(tmp, self.objs); return tmp.tobytes(garbage=3, deflate=True)
        finally: tmp.close()

    def save(self, suggest=None):
        if not self.doc: return False
        src = Path(self.path); name = suggest or (src.stem + ('' if src.stem.endswith('_edited') else '_edited') + '.pdf')
        p = filedialog.asksaveasfilename(parent=self, defaultextension='.pdf', initialdir=str(src.parent), initialfile=name, filetypes=[('PDF', '*.pdf')])
        if not p: return False
        try: Path(p).write_bytes(self.export_bytes())
        except Exception as e: messagebox.showerror('Gagal menyimpan', str(e), parent=self); return False
        self.path, self.dirty = p, False; self.set_title(Path(p).name); self.set_status(f'Tersimpan: {Path(p).name}'); return True

    def set_title(self, name=''): self.winfo_toplevel().title('Document Image Compressor' + (f'  —  {name}' if name else ''))

    def open_checked(self, path, offer_merge=False):
        r = self.confirm_discard(path if offer_merge else None)
        if r == 'merge': self.merge_into_current(path)
        elif r: self.open_pdf(path)

    def merge_into_current(self, path):
        """'Mo gabung?': PDF yang dilepas ditambahkan ke dokumen yang sedang diedit (edit yang belum disimpan tetap ada); urutannya bisa diatur di dialog."""
        other = open_pdf_file(path, self)
        if other is None: return
        self.open_arranger('Gabung PDF', self.cur_items() + [{'k': 'ext', 'd': 0, 'i': i} for i in range(other.page_count)], {0: other}, {0: Path(path).name})

    def use_image(self, path):
        self.img_path = path; self.tool.set('img'); self.refresh_tools(); self.set_status('Gambar siap — seret kotak di halaman untuk menempatkannya.')

    def show_empty(self):
        if self.doc: return
        c = self.canvas; c.delete('all'); w, h = c.winfo_width(), c.winfo_height(); self.hud.pack_forget()
        c.create_text(w / 2, h / 2 - 54, text='Buka PDF untuk mulai mengedit', fill=T.c(T.INK), font=T.font(24, 'bold'))
        c.create_text(w / 2, h / 2 - 16, text='Seret & lepas file PDF ke sini, atau pilih dari komputer.', fill=T.c(T.MUTED), font=T.font(12))
        c.create_window(w / 2, h / 2 + 40, window=self.empty_btn)

    # ── Render & navigasi ──
    def render(self):
        if not self.doc: return
        page = self.doc[self.pno]
        pix = page.get_pixmap(matrix=fitz.Matrix(self.zoom, self.zoom), alpha=False)
        self.photo = ImageTk.PhotoImage(Image.frombytes('RGB', (pix.width, pix.height), pix.samples)); self._pix = pix
        cw = self.canvas.winfo_width(); o = self.OFF; self.ph = pix.height
        self.ox = x = max(o, (cw - pix.width) // 2); self.canvas.delete('all')
        self.canvas.create_rectangle(x + 2, o + 3, x + pix.width + 4, o + pix.height + 5, fill=T.c(('#DADADA', '#0B0B0B')), outline='', tags='page')
        self.canvas.create_image(x, o, anchor='nw', image=self.photo, tags='page')
        self.canvas.configure(scrollregion=(0, 0, max(cw, pix.width + 2 * x), pix.height + 2 * o))
        self.page_var.set(str(self.pno + 1)); self.count_lbl.configure(text=f'/ {self.doc.page_count}'); self.zoom_lbl.configure(text=f'{round(self.zoom * 100)}%'); self.update_hbar(); self.draw_hits(); self.draw_objs()

    def update_hbar(self):
        need = bool(self.doc and self.photo and self.photo.width() + 2 * self.OFF > self.canvas.winfo_width() + 2)
        if need and not self.hbar_on: self.hs.pack(fill='x', padx=16, before=self.hrow); self.hbar_on = True
        elif not need and self.hbar_on: self.hs.pack_forget(); self.hbar_on = False

    def recenter(self):
        if not self.photo: return
        cw = self.canvas.winfo_width(); pw = self.photo.width(); nx = max(self.OFF, (cw - pw) // 2)
        if nx != self.ox: self.canvas.move('page', nx - self.ox, 0); self.ox = nx
        self.canvas.configure(scrollregion=(0, 0, max(cw, pw + 2 * nx), self.ph + 2 * self.OFF)); self.update_hbar()

    def goto(self, n):
        if not self.doc: return
        self.pno = max(0, min(self.doc.page_count - 1, n)); self.sel = None; self.render(); self.canvas.yview_moveto(0); self.refresh_tools()

    def zoom_by(self, f):
        if self.doc: self.zoom = max(0.3, min(4.0, self.zoom * f)); self.render()

    def fit_width(self):
        if not self.doc: return
        w = self.canvas.winfo_width() - 2 * self.OFF - 16
        if w > 100: self.zoom = max(0.3, min(4.0, w / self.doc[self.pno].rect.width))
        self.render()

    def on_tool(self):
        t = self.tool.get(); self.set_status(self.HINT[t])
        if t == 'img':
            p = filedialog.askopenfilename(parent=self, title='Pilih gambar / tanda tangan (PNG transparan disarankan)', filetypes=[('Gambar', '*.png *.jpg *.jpeg')])
            if p: self.img_path = p
            else: self.tool.set('edit'); self.set_status(self.HINT['edit'])
        self.refresh_tools()

    def set_color(self, rgbf):
        self.color = tuple(rgbf); self.color_btn.configure(fg_color=self.hexcolor(self.color)); o = self.sel_obj()
        if o and o['type'] == 'text': self.push_undo(False); o['color'] = self.color; self.dirty = True; self.draw_objs()

    def pick_color(self):
        c = colorchooser.askcolor(parent=self, title='Pilih warna', color=self.hexcolor(self.color))
        if c and c[0]: self.set_color(tuple(v / 255 for v in c[0]))

    def start_eyedrop(self):
        if not self.doc: return
        self.eyedrop = True; self.canvas.configure(cursor='crosshair'); self.set_status('Klik warna di halaman untuk menyamakan (teks PDF memakai warna aslinya).')

    def eyedrop_at(self, cx, cy, x, y):
        self.eyedrop = False; self.canvas.configure(cursor='')
        try:
            page = self.doc[self.pno]; sp = nearest_span(page, self.pt(x, y), 2)
            if sp: col = rgb(sp['color'])
            else:
                px, py = int(cx - self.ox), int(cy - self.OFF); pix = self._pix; cnt = {}
                for dx in range(-3, 4):
                    for dy in range(-3, 4):
                        qx, qy = px + dx, py + dy
                        if 0 <= qx < pix.width and 0 <= qy < pix.height: cnt[tuple(pix.pixel(qx, qy))] = cnt.get(tuple(pix.pixel(qx, qy)), 0) + 1
                bgc = max(cnt, key=cnt.get); col_i = max(cnt, key=lambda k: sum(abs(a - b) for a, b in zip(k, bgc))) if len(cnt) > 1 else bgc   # warna paling beda dari latar = warna tinta
                col = tuple(v / 255 for v in col_i[:3])
            self.set_color(col); self.set_status('Warna diambil.')
        except Exception: self.set_status('Gagal mengambil warna di titik itu.')

    def toggle_auto(self):
        self.auto_on = not self.auto_on; self.refresh_tools()
        self.set_status('Teks baru akan meniru font, ukuran & warna teks terdekat di dokumen.' if self.auto_on else 'Teks baru memakai font, ukuran & warna pilihan Anda.')

    def _style_change(self, **kw):
        o = self.sel_obj()
        if o and o['type'] == 'text': self.push_undo(False); o.update(kw); self.dirty = True; self.draw_objs()
        else:
            for k, v in kw.items(): setattr(self, {'font': 'font_family', 'bold': 'bold', 'ital': 'ital'}[k], v)
            self.auto_on = False
        self.refresh_tools()

    def toggle_bold(self):
        o = self.sel_obj(); cur = o.get('bold') if o and o['type'] == 'text' else self.bold; self._style_change(bold=not cur)

    def toggle_ital(self):
        o = self.sel_obj(); cur = o.get('ital') if o and o['type'] == 'text' else self.ital; self._style_change(ital=not cur)

    def choose_font(self):
        """Dialog pilih font: daftar font terpasang + pencarian + pratinjau."""
        fams = sorted(system_fonts(), key=str.lower)
        if not fams: messagebox.showinfo('Font', 'Tidak ada font TrueType yang ditemukan di komputer ini.', parent=self); return
        dlg = ctk.CTkToplevel(self); dlg.title('Pilih font'); dlg.geometry('420x520'); dlg.configure(fg_color=T.BG); dlg.transient(self.winfo_toplevel()); T.set_icon(dlg)
        q = ctk.StringVar(); ent = ctk.CTkEntry(dlg, textvariable=q, placeholder_text='Cari font…', height=36, corner_radius=18, border_width=0, fg_color=T.SURFACE); ent.pack(fill='x', padx=20, pady=(18, 8))
        box = tk.Listbox(dlg, activestyle='none', bd=0, highlightthickness=0, bg=T.c(T.SURFACE), fg=T.c(T.INK), selectbackground=T.RED, selectforeground='#FFFFFF', font=(T.FONT, 12)); box.pack(fill='both', expand=True, padx=20)
        prev = ctk.CTkLabel(dlg, text='Contoh teks AaBb 123', height=54, text_color=T.INK, fg_color=T.SURFACE, corner_radius=14); prev.pack(fill='x', padx=20, pady=10)
        shown = []
        def fill(*_):
            t = q.get().lower().strip(); shown[:] = [f for f in fams if t in f.lower()]; box.delete(0, 'end')
            for f in shown: box.insert('end', f)
        def show(_e=None):
            sel = box.curselection()
            if sel:
                try: prev.configure(font=(shown[sel[0]], 20))
                except Exception: pass
        def ok(_e=None):
            sel = box.curselection()
            if sel: dlg.destroy(); self._style_change(font=shown[sel[0]])
        q.trace_add('write', fill); fill(); box.bind('<<ListboxSelect>>', show); box.bind('<Double-Button-1>', ok)
        cur = (self.sel_obj() or {}).get('font') or self.font_family
        if cur in shown: box.selection_set(shown.index(cur)); box.see(shown.index(cur)); show()
        row = ctk.CTkFrame(dlg, fg_color='transparent'); row.pack(fill='x', padx=20, pady=(0, 16))
        T.pill(row, 'Pakai', ok, 'primary', height=38, width=90).pack(side='right'); T.pill(row, 'Batal', dlg.destroy, 'soft', height=38, width=84).pack(side='right', padx=8)
        dlg.bind('<Escape>', lambda e: dlg.destroy()); dlg.after(120, lambda: (dlg.grab_set(), ent.focus_set()))

    def size(self):
        try: return max(4.0, min(200.0, float(self.size_var.get().replace(',', '.'))))
        except ValueError: return 12.0

    # ── Mutasi dengan undo (dokumen + objek overlay) ──
    def push_undo(self, with_doc):
        self.redo_st = []
        self.undo.append((self.doc.tobytes() if with_doc else None, copy.deepcopy(self.objs)))
        while len(self.undo) > 10 or (len(self.undo) > 1 and sum(len(u[0] or b'') for u in self.undo) > 120 * 1024 * 1024): self.undo.pop(0)  # batasi memori untuk PDF besar

    def restore(self, entry):
        data, objs = entry
        if data is not None: self.doc.close(); self.doc = fitz.open(stream=data, filetype='pdf'); self.pno = min(self.pno, self.doc.page_count - 1)
        self.objs = objs; self.sel = None

    def commit_objs(self):
        """Bakar semua objek overlay ke dokumen (dipakai sebelum operasi yang mengubah susunan halaman)."""
        if self.objs: burn_objs(self.doc, self.objs); self.objs = {}; self.sel = None

    def mutate(self, fn, msg='', structural=False):
        if not self.doc: return False
        self.push_undo(True)
        try:
            if structural: self.commit_objs()
            fn()
        except Exception as e:
            self.restore(self.undo.pop()); self.render(); messagebox.showerror('Gagal', str(e), parent=self); return False
        self.dirty = True; self.render(); self.refresh_tools(); self.invalidate_search(); self.set_status(msg); return True

    def do_undo(self):
        if not self.doc or not self.undo: self.set_status('Tidak ada yang bisa di-undo.'); return
        self.redo_st.append((self.doc.tobytes(), copy.deepcopy(self.objs))); del self.redo_st[:-15]
        self.restore(self.undo.pop()); self.dirty = True; self.render(); self.refresh_tools(); self.invalidate_search(); self.set_status('Undo.')

    def do_redo(self):
        if not self.doc or not self.redo_st: self.set_status('Tidak ada yang bisa di-redo.'); return
        self.undo.append((self.doc.tobytes(), copy.deepcopy(self.objs))); self.restore(self.redo_st.pop())
        self.dirty = True; self.render(); self.refresh_tools(); self.invalidate_search(); self.set_status('Redo.')

    # ── Operasi halaman ──
    def rotate_page(self):
        p = self.doc[self.pno] if self.doc else None
        if p: self.mutate(lambda: p.set_rotation((p.rotation + 90) % 360), 'Halaman diputar.', True); self.fit_width()

    def move_page(self, d):
        if not self.doc: return
        n, c = self.pno, self.doc.page_count; t = n + d
        if not 0 <= t < c: return
        to = t if d < 0 else (t + 1 if t + 1 < c else -1)
        if self.mutate(lambda: self.doc.move_page(n, to), 'Halaman dipindah.', True): self.goto(t)

    ARR_INTRO = ('Seret halaman ke posisi yang diinginkan; halaman lain bergeser membuka celah. Klik untuk memilih, Ctrl/Shift+klik untuk memilih banyak lalu seret bersama-sama. '
                 'Klik ✕ atau seret ke tempat sampah untuk membuang. Klik kanan / Spasi = preview besar. Salah langkah? ↶ (Ctrl+Z). Dokumen tidak berubah sampai Anda menekan Terapkan.')

    def cur_items(self): return [{'k': 'cur', 'i': i} for i in range(self.doc.page_count)]

    def open_arranger(self, title, items, sources=None, names=None, on_open=None):
        """Dialog susun halaman (urutan, sisip, hapus) lalu terapkan hasilnya sebagai satu langkah undo. Dipakai oleh Atur, Gabung PDF, Tambah kosong, dan Hapus."""
        if not self.doc: return
        sources = {} if sources is None else sources; names = {} if names is None else names; merged = False
        n, pno = self.doc.page_count, self.pno; ref = fitz.Rect(self.doc[pno].rect)
        snap = fitz.open(stream=self.export_bytes(), filetype='pdf') if self.objs else self.doc  # miniatur ikut menampilkan teks/gambar yang belum disimpan
        try:
            try: final = PageArranger(self, snap, title, self.ARR_INTRO, ref, items, sources, names, on_open).run()
            finally:
                if snap is not self.doc: snap.close()
            if final is None: return
            if [(it['k'], it['i']) for it in final] == [('cur', i) for i in range(n)]: self.set_status('Tidak ada perubahan.'); return
            added = sum(1 for it in final if it['k'] != 'cur'); removed = n - sum(1 for it in final if it['k'] == 'cur'); merged = any(it['k'] == 'ext' for it in final)
            msg = ', '.join(([f'{added} halaman ditambahkan'] if added else []) + ([f'{removed} halaman dihapus'] if removed else []) or ['Urutan halaman diubah']) + '.'
            focus = next((i for i, it in enumerate(final) if it['k'] != 'cur'), next((i for i, it in enumerate(final) if it['i'] == pno), 0))
            def go():
                base = {}
                for it in final:  # PDF sumber dimasukkan sekali di akhir dokumen, lalu semua halaman disusun dengan select()
                    if it['k'] == 'ext' and it['d'] not in base: base[it['d']] = self.doc.page_count; self.doc.insert_pdf(sources[it['d']])
                order = []
                for it in final:
                    if it['k'] == 'cur': order.append(it['i'])
                    elif it['k'] == 'ext': order.append(base[it['d']] + it['i'])
                    else: self.doc.new_page(-1, width=ref.width, height=ref.height); order.append(self.doc.page_count - 1)
                self.doc.select(order)
            if self.mutate(go, msg, True): self.goto(focus)
            else: merged = False
        finally:
            for d in sources.values(): d.close()
        if merged: self.after_merge()

    def after_merge(self):
        """Setelah gabung: tampilkan ukuran akhir dan tawarkan kompres (kalau ya → simpan, lalu buka halaman Kompres dengan file itu)."""
        self.set_status('Menghitung ukuran akhir…'); self.update_idletasks()
        try: size = len(self.export_bytes())
        except Exception as e: self.set_status(f'Ukuran akhir tidak bisa dihitung: {e}'); return
        pages = self.doc.page_count; self.set_status(f'Hasil gabungan: {pages} halaman · {fmt_size(size)} (belum disimpan)')
        r = ask_choice(self, 'Gabung selesai', 'Filemu butuh dikompres gak?', [('Gas?', 'gas', 'primary'), ('Gak perlu!', None, 'soft')], big=fmt_size(size), sub=f'ukuran akhir · {pages} halaman · belum disimpan')
        if r != 'gas': return
        if self.app is None or not hasattr(self.app, 'send_to_compress'): self.set_status('Simpan dulu, lalu kompres lewat menu Kompres.'); return
        if self.save(suggest=Path(self.path).stem + ('' if Path(self.path).stem.endswith('_gabungan') else '_gabungan') + '.pdf'): self.app.send_to_compress(self.path)
        else: self.set_status('Penyimpanan dibatalkan, jadi belum dikompres.')

    def arrange_pages(self):
        if not self.doc: return
        items = self.cur_items(); items[self.pno]['sel'] = True; self.open_arranger('Atur halaman', items)

    def delete_page(self):
        if not self.doc: return
        items = self.cur_items(); items[self.pno]['sel'] = True; self.open_arranger('Hapus halaman', items, on_open='delete')

    def blank_page(self):
        if not self.doc: return
        n = self.pno + 1; cur = self.cur_items(); self.open_arranger('Tambah halaman kosong', cur[:n] + [{'k': 'blank', 'i': 0}] + cur[n:])

    def merge_pdf(self):
        if not self.doc: return
        p = filedialog.askopenfilename(parent=self, title='Pilih PDF yang ingin digabung', filetypes=[('PDF', '*.pdf')])
        if not p: return
        other = open_pdf_file(p, self)
        if other is None: return
        n = self.pno + 1; cur = self.cur_items()
        self.open_arranger('Gabung PDF', cur[:n] + [{'k': 'ext', 'd': 0, 'i': i} for i in range(other.page_count)] + cur[n:], {0: other}, {0: Path(p).name})

    # ── Seret & lepas file ke Editor ──
    def handle_drop(self, files):
        pdfs = [f for f in files if Path(f).suffix.lower() == '.pdf']; imgs = [f for f in files if Path(f).suffix.lower() in ('.png', '.jpg', '.jpeg')]
        if len(pdfs) >= 2: self.drop_combine(pdfs)
        elif pdfs: self.open_checked(pdfs[0], offer_merge=True)   # bila dokumen yang terbuka sudah diedit: "Jadi disimpan gak?" / "Mo gabung?" / "Buang aja"
        elif imgs and self.doc: self.use_image(imgs[0])
        else: self.set_status('Di Editor PDF, seret file PDF (atau gambar PNG/JPG untuk disisipkan).')

    def drop_combine(self, pdfs):
        names = ', '.join(Path(f).name for f in pdfs[:3]) + (f' (+{len(pdfs) - 3} lagi)' if len(pdfs) > 3 else '')
        r = ask_choice(self, 'Gabung PDF', f'{len(pdfs)} PDF dilepas: {names}. Gabung jadi satu?', [('Gabung?', 'ya', 'primary'), ('Eh salah', None, 'soft')])
        if r != 'ya' or not self.confirm_discard() or not self.open_pdf(pdfs[0]): return
        sources, names_by = {}, {}
        for i, f in enumerate(pdfs[1:]):
            d = open_pdf_file(f, self)
            if d is not None: sources[i] = d; names_by[i] = Path(f).name
        if not sources: self.set_status('Tidak ada PDF lain yang bisa digabung.'); return
        extra = [{'k': 'ext', 'd': did, 'i': i} for did, d in sources.items() for i in range(d.page_count)]
        self.open_arranger('Gabung PDF', self.cur_items() + extra, sources, names_by)

    # ── Pencarian teks (Ctrl+F) ──
    def open_search(self):
        if not self.doc: return
        self.search_entry.focus_set(); self.search_entry.select_range(0, 'end')
        if self.query_var.get().strip() and not self.hits: self.run_search()

    def close_search(self):
        self.query_var.set('')
        self._search_gen += 1; self.hits = []; self.hit_i = -1; self.draw_hits(); self.canvas.focus_set()

    def _query_changed(self, *_):
        if self._search_after: self.after_cancel(self._search_after)
        self._search_after = self.after(250, self.run_search)

    def invalidate_search(self):
        if self.sbar_on and self.query_var.get().strip(): self.run_search()
        else: self.hits = []; self.hit_i = -1; self.draw_hits()

    def run_search(self):
        self._search_after = None; self._search_gen += 1; gen = self._search_gen; q = self.query_var.get().strip(); self.hits = []; self.hit_i = -1
        self.draw_hits()
        if not q or not self.doc: self.count_lbl2.configure(text=''); return
        self._search_state = {'next': 0, 'q': q, 'start': self.pno}; self._search_step(gen)

    def _search_step(self, gen):
        if gen != self._search_gen or not self.doc: return
        st = self._search_state; end = min(self.doc.page_count, st['next'] + 12)
        for pno in range(st['next'], end):
            page = self.doc[pno]; m = page.rotation_matrix
            try: rects = page.search_for(st['q'])
            except Exception: rects = []
            for r in rects: self.hits.append((pno, fitz.Rect(r * m).normalize()))
        st['next'] = end
        if end < self.doc.page_count:
            self.count_lbl2.configure(text=f'Mencari… {len(self.hits)}'); self.after(1, lambda: self._search_step(gen)); return
        if self.hits:
            self.hit_i = next((i for i, h in enumerate(self.hits) if h[0] >= st['start']), 0); self.show_hit()
        else:
            self.draw_hits(); self.update_count()
            if not any(self.doc[i].get_text('text').strip() for i in range(min(self.doc.page_count, 30))): self.set_status('PDF ini tampaknya hasil scan (tanpa teks), jadi tidak bisa dicari.')

    def update_count(self):
        if self.hits: self.count_lbl2.configure(text=f'{self.hit_i + 1} / {len(self.hits)}', text_color=T.INK)
        else: self.count_lbl2.configure(text='Tidak ditemukan' if self.query_var.get().strip() else '', text_color=T.MUTED)

    def search_next(self, step=1):
        if not self.hits:
            if self.query_var.get().strip(): self.run_search()
            return
        self.hit_i = (self.hit_i + step) % len(self.hits); self.show_hit()

    def show_hit(self):
        pno, r = self.hits[self.hit_i]
        if pno != self.pno: self.goto(pno)
        else: self.draw_hits()
        self.reveal(r); self.update_count()

    def draw_hits(self):
        c = self.canvas; c.delete('hit')
        if not self.hits or not self.doc: return
        z = self.zoom; ox, oy = self.ox, self.OFF
        if len(self._hit_cache) > 300: self._hit_cache.clear()
        for i, (pno, r) in enumerate(self.hits):
            if pno != self.pno: continue
            cur = i == self.hit_i; x0, y0 = ox + r.x0 * z - 1, oy + r.y0 * z - 1; w, h = max(2, round((r.x1 - r.x0) * z + 2)), max(2, round((r.y1 - r.y0) * z + 2)); key = (w, h, cur)
            ph = self._hit_cache.get(key)
            if ph is None: ph = self._hit_cache[key] = ImageTk.PhotoImage(Image.new('RGBA', (w, h), (255, 140, 0, 105) if cur else (255, 221, 0, 120)))  # kuning transparan; orange untuk hasil aktif
            c.create_image(x0, y0, anchor='nw', image=ph, tags=('hit', 'page'))
            if cur: c.create_rectangle(x0, y0, x0 + w, y0 + h, outline='#E65100', width=2, tags=('hit', 'page'))

    def reveal(self, r):
        try: sr = [float(v) for v in str(self.canvas.cget('scrollregion')).split()]
        except ValueError: return
        if len(sr) < 4: return
        z = self.zoom; W, H = max(1.0, sr[2] - sr[0]), max(1.0, sr[3] - sr[1]); cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        top = self.canvas.canvasy(0); y0 = self.OFF + r.y0 * z; y1 = self.OFF + r.y1 * z
        if y0 < top + 40 or y1 > top + ch - 40: self.canvas.yview_moveto(max(0.0, (y0 - ch / 3) / H))
        if W > cw + 2:
            left = self.canvas.canvasx(0); x0 = self.ox + r.x0 * z; x1 = self.ox + r.x1 * z
            if x0 < left + 40 or x1 > left + cw - 40: self.canvas.xview_moveto(max(0.0, (x0 - cw / 3) / W))

    # ── Ekstrak / pisah halaman ──
    def ask_extract(self):
        n = self.doc.page_count
        dlg = ctk.CTkToplevel(self); dlg.title('Ekstrak / pisah halaman'); dlg.geometry('540x500'); dlg.configure(fg_color=T.BG); dlg.transient(self.winfo_toplevel()); dlg.resizable(False, False); T.set_icon(dlg)
        ctk.CTkLabel(dlg, text='Ekstrak / pisah halaman', font=T.font(18, 'bold'), text_color=T.INK).pack(anchor='w', padx=24, pady=(20, 2))
        ctk.CTkLabel(dlg, text=f'Dokumen ini punya {n} halaman.', font=T.font(12), text_color=T.MUTED).pack(anchor='w', padx=24)
        ctk.CTkLabel(dlg, text='Halaman yang diambil', font=T.font(13, 'bold'), text_color=T.INK).pack(anchor='w', padx=24, pady=(16, 6))
        rng = ctk.CTkEntry(dlg, height=40, corner_radius=20, border_color=T.LINE, fg_color=T.SURFACE, font=T.font(13), placeholder_text='mis. 1-3, 5, 8-   atau   semua'); rng.pack(fill='x', padx=24); rng.insert(0, str(self.pno + 1))
        ctk.CTkLabel(dlg, text='Hasil', font=T.font(13, 'bold'), text_color=T.INK).pack(anchor='w', padx=24, pady=(16, 6))
        mode = ctk.StringVar(value='satu'); row = ctk.CTkFrame(dlg, fg_color='transparent'); row.pack(fill='x', padx=24); btns = {}
        nrow = ctk.CTkFrame(dlg, fg_color='transparent'); nvar = ctk.StringVar(value='2')
        ctk.CTkLabel(nrow, text='Jumlah halaman per file', font=T.font(12), text_color=T.MUTED).pack(side='left')
        nent = ctk.CTkEntry(nrow, textvariable=nvar, width=64, height=34, corner_radius=17, border_color=T.LINE, fg_color=T.SURFACE, justify='center'); nent.pack(side='left', padx=10)
        summary = ctk.CTkLabel(dlg, text='', font=T.font(12), text_color=T.MUTED, anchor='w', justify='left', wraplength=490)
        def refresh(*_):
            for k, b in btns.items():
                on = mode.get() == k; b.configure(fg_color=T.INK if on else T.SURFACE, hover_color=T.INK if on else T.SURFACE_H, text_color=T.ONINK if on else T.INK)
            nrow.pack_forget()
            if mode.get() == 'bagi': nrow.pack(anchor='w', padx=24, pady=(10, 0), before=summary)
            try:
                pages = parse_pages(rng.get(), n)
                files = 1 if mode.get() == 'satu' else len(pages) if mode.get() == 'per' else math.ceil(len(pages) / max(1, int(nvar.get() or 1)))
                summary.configure(text=f'Akan membuat {files} file dari {len(pages)} halaman.', text_color=T.MUTED)
            except ValueError as e: summary.configure(text=str(e), text_color=T.RED)
        for k, label in (('satu', 'Satu file'), ('per', 'Satu file per halaman'), ('bagi', 'Bagi tiap N halaman')):
            b = T.pill(row, label, lambda k=k: (mode.set(k), refresh()), 'soft', height=38, width=150 if k != 'satu' else 100, size=12); b.pack(side='left', padx=(0, 6)); btns[k] = b
        summary.pack(anchor='w', padx=24, pady=(14, 0))
        rem = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(dlg, text='Hapus halaman ini dari dokumen setelah diekstrak', variable=rem, fg_color=T.RED, hover_color=T.RED_H, border_color=T.LINE, text_color=T.INK, font=T.font(12), corner_radius=8).pack(anchor='w', padx=24, pady=(14, 0))
        res = {'v': None}
        def ok(_e=None):
            try:
                pages = parse_pages(rng.get(), n); size = int(nvar.get()) if mode.get() == 'bagi' else 0
                if mode.get() == 'bagi' and size < 1: raise ValueError('Jumlah halaman per file minimal 1.')
                if rem.get() and len(pages) >= n: raise ValueError('Tidak bisa menghapus semua halaman dari dokumen.')
            except ValueError as e: summary.configure(text=str(e), text_color=T.RED); return
            res['v'] = {'pages': pages, 'mode': mode.get(), 'n': size, 'remove': rem.get()}; dlg.destroy()
        frow = ctk.CTkFrame(dlg, fg_color='transparent'); frow.pack(side='bottom', fill='x', padx=24, pady=18)
        T.pill(frow, 'Lanjut', ok, 'primary', height=42, width=110).pack(side='right')
        T.pill(frow, 'Batal', dlg.destroy, 'soft', height=42, width=90).pack(side='right', padx=8)
        rng.bind('<KeyRelease>', refresh); nent.bind('<KeyRelease>', refresh); rng.bind('<Return>', ok); dlg.bind('<Escape>', lambda e: dlg.destroy())
        refresh(); dlg.after(80, lambda: (dlg.grab_set(), rng.focus_set(), rng.select_range(0, 'end')))
        self.wait_window(dlg); return res['v']

    def extract_pages(self):
        if not self.doc: return
        opt = self.ask_extract()
        if not opt: return
        src = Path(self.path); plan = plan_extract(opt['pages'], opt['mode'], opt['n'], src.stem)
        if len(plan) > 30 and not messagebox.askyesno('Banyak file', f'Ini akan membuat {len(plan)} file. Lanjutkan?', parent=self): return
        if len(plan) == 1:
            p = filedialog.asksaveasfilename(parent=self, defaultextension='.pdf', initialdir=str(src.parent), initialfile=plan[0][0], filetypes=[('PDF', '*.pdf')])
            if not p: return
            targets = [(p, plan[0][1])]
        else:
            folder = filedialog.askdirectory(parent=self, initialdir=str(src.parent), title='Folder untuk menyimpan hasil')
            if not folder: return
            targets = [(os.path.join(folder, name), pg) for name, pg in plan]
            exist = [os.path.basename(t) for t, _ in targets if os.path.exists(t)]
            if exist and not messagebox.askyesno('File sudah ada', f'{len(exist)} file akan ditimpa:\n\n' + '\n'.join('• ' + x for x in exist[:5]) + ('\n…' if len(exist) > 5 else '') + '\n\nLanjutkan?', parent=self): return
        try:
            data = self.export_bytes()  # termasuk teks/gambar yang belum dibakar
            for i, (path, pgs) in enumerate(targets, 1):
                if len(targets) > 1: self.set_status(f'Membuat file {i}/{len(targets)}…'); self.update_idletasks()
                d = fitz.open(stream=data, filetype='pdf')
                try: d.select(pgs); d.save(path, garbage=3, deflate=True)
                finally: d.close()
        except Exception as e: messagebox.showerror('Gagal mengekstrak', str(e), parent=self); return
        where = os.path.dirname(targets[0][0]); names = '\n'.join('• ' + os.path.basename(t) for t, _ in targets[:6]) + ('\n…' if len(targets) > 6 else '')
        if opt['remove']:
            idx = sorted(opt['pages'], reverse=True)
            if self.mutate(lambda: [self.doc.delete_page(i) for i in idx], 'Halaman dipindahkan ke file baru.', True): self.goto(min(self.pno, self.doc.page_count - 1))
        else: self.set_status(f'{len(targets)} file dibuat.')
        messagebox.showinfo('Selesai', f'{len(targets)} file dibuat di:\n{where}\n\n{names}', parent=self)

    # ── Objek overlay: teks & gambar yang masih bisa digeser sebelum disimpan ──
    @staticmethod
    def hexcolor(c): return '#%02x%02x%02x' % tuple(int(round(v * 255)) for v in c)

    def new_uid(self): self.uid += 1; return self.uid

    def sel_obj(self):
        if self.sel is None: return None
        return next((o for o in self.objs.get(self.pno, []) if o['uid'] == self.sel), None)

    def select(self, o):
        self.sel = o['uid'] if o else None
        if o and o['type'] == 'text':
            self.size_var.set(f"{o['size']:g}"); self.color = o['color']; self.color_btn.configure(fg_color=self.hexcolor(o['color']))
        self.refresh_tools(); self.draw_selection()
        if o: self.set_status('Seret untuk memindah · tarik kotak merah di sudut untuk ubah ukuran · Delete untuk hapus' + (' · klik 2× untuk ubah teks' if o['type'] == 'text' else ''))

    def _src_img(self, path):
        if path not in self._src_cache:
            im = Image.open(path).convert('RGBA'); im.thumbnail((2400, 2400)); self._src_cache[path] = im
        return self._src_cache[path]

    def obj_photo(self, o):
        w = max(2, round(o['w'] * self.zoom)); h = max(2, round(o['h'] * self.zoom)); key = (o['path'], w, h)
        ph = self._photo_cache.get(key)
        if ph is None:
            try: ph = ImageTk.PhotoImage(self._src_img(o['path']).resize((w, h), Image.Resampling.BILINEAR))
            except Exception: return None
            self._photo_cache[key] = ph
            if len(self._photo_cache) > 80: self._photo_cache.pop(next(iter(self._photo_cache)))
        return ph

    def draw_objs(self):
        c = self.canvas; c.delete('obj'); c.delete('sel'); z = self.zoom; ox, oy = self.ox, self.OFF
        for o in self.objs.get(self.pno, []):
            tags = ('obj', f"o{o['uid']}", 'page')
            if o['type'] == 'text':
                fnt = (o.get('font') or self.ui_family, -max(1, round(o['size'] * z))) + tuple(w for w, on in (('bold', o.get('bold')), ('italic', o.get('ital'))) if on); col = self.hexcolor(o['color'])
                for i, line in enumerate(o['text'].split('\n')):
                    c.create_text(ox + o['x'] * z, oy + (o['y'] + i * LINE_H * o['size']) * z, text=line or ' ', anchor='nw', font=fnt, fill=col, tags=tags)
            else:
                ph = self.obj_photo(o)
                if ph: c.create_image(ox + o['x'] * z, oy + o['y'] * z, anchor='nw', image=ph, tags=tags)
        self.draw_selection()

    def draw_selection(self):
        c = self.canvas; c.delete('sel'); o = self.sel_obj()
        if not o: return
        bb = c.bbox(f"o{o['uid']}")
        if not bb: return
        x1, y1, x2, y2 = bb; p = 4
        c.create_rectangle(x1 - p, y1 - p, x2 + p, y2 + p, outline=T.RED, width=2, dash=(5, 3), tags=('sel', 'page'))
        c.create_rectangle(x2 + p - 6, y2 + p - 6, x2 + p + 6, y2 + p + 6, fill=T.RED, outline='#FFFFFF', width=2, tags=('sel', 'handle', 'page'))

    def hit_obj(self, cx, cy):
        for item in reversed(self.canvas.find_overlapping(cx - 3, cy - 3, cx + 3, cy + 3)):
            for tg in self.canvas.gettags(item):
                if len(tg) > 1 and tg[0] == 'o' and tg[1:].isdigit():
                    o = next((o for o in self.objs.get(self.pno, []) if o['uid'] == int(tg[1:])), None)
                    if o: return o
        return None

    def hit_handle(self, cx, cy):
        return any('handle' in self.canvas.gettags(i) for i in self.canvas.find_overlapping(cx - 2, cy - 2, cx + 2, cy + 2))

    def ask_text(self, title, initial=''):
        """Dialog teks multi-baris (Enter = baris baru, Ctrl+Enter = simpan)."""
        dlg = ctk.CTkToplevel(self); dlg.title(title); dlg.geometry('480x310'); dlg.configure(fg_color=T.BG); dlg.transient(self.winfo_toplevel()); dlg.resizable(False, False); T.set_icon(dlg)
        ctk.CTkLabel(dlg, text=title, font=T.font(16, 'bold'), text_color=T.INK).pack(anchor='w', padx=22, pady=(18, 8))
        box = ctk.CTkTextbox(dlg, height=150, corner_radius=16, border_width=1, border_color=T.LINE, fg_color=T.SURFACE, text_color=T.INK, font=(self.ui_family, 14)); box.pack(fill='x', padx=22)
        box.insert('1.0', initial); res = {'v': None}
        def ok(_e=None): res['v'] = box.get('1.0', 'end').rstrip('\n'); dlg.destroy(); return 'break'
        ctk.CTkLabel(dlg, text='Enter = baris baru  ·  Ctrl+Enter = simpan', font=T.font(11), text_color=T.MUTED).pack(anchor='w', padx=24, pady=(6, 0))
        row = ctk.CTkFrame(dlg, fg_color='transparent'); row.pack(fill='x', padx=22, pady=14)
        T.pill(row, 'Simpan', ok, 'primary', height=40, width=100).pack(side='right')
        T.pill(row, 'Batal', dlg.destroy, 'soft', height=40, width=90).pack(side='right', padx=8)
        dlg.bind('<Control-Return>', ok); dlg.bind('<Escape>', lambda e: dlg.destroy())
        dlg.after(80, lambda: (dlg.grab_set(), box.focus_set()))
        self.wait_window(dlg); return res['v']

    def apply_style(self, _e=None):
        o = self.sel_obj()
        if o and o['type'] == 'text' and abs(self.size() - o['size']) > 1e-6:
            self.push_undo(False); o['size'] = self.size(); self.dirty = True; self.draw_objs()

    def delete_selected(self):
        o = self.sel_obj()
        if not o: return
        self.push_undo(False); self.objs[self.pno].remove(o); self.sel = None; self.dirty = True; self.draw_objs(); self.refresh_tools(); self.set_status('Objek dihapus.')

    def nudge(self, dx, dy):
        o = self.sel_obj()
        if not o: return
        if time.time() - self._last_nudge > 0.8: self.push_undo(False)  # tahan tombol panah = satu langkah undo
        self._last_nudge = time.time(); o['x'] += dx; o['y'] += dy; self.dirty = True; self.draw_objs()

    def act_text(self, x, y):
        text = self.ask_text('Tambah teks')
        if not text or not text.strip(): return
        self.push_undo(False)
        o = {'uid': self.new_uid(), 'type': 'text', 'x': x / self.zoom, 'y': y / self.zoom, 'text': text, 'size': self.size(), 'color': self.color, 'font': self.font_family, 'bold': self.bold, 'ital': self.ital}
        if self.auto_on:   # tiru gaya teks terdekat di dokumen
            try:
                sp = nearest_span(self.doc[self.pno], self.pt(x, y))
                if sp:
                    fam, b, i = font_style(sp['font'], sp['flags']); f = match_family(sp['font']) or (None if os.name == 'nt' else None)
                    o.update(size=round(sp['size'], 1), color=rgb(sp['color']), font=f, bold=b, ital=i)
            except Exception: pass
        self.objs.setdefault(self.pno, []).append(o); self.dirty = True; self.draw_objs(); self.select(o)

    def act_image(self, x0, y0, x1, y1, moved):
        if not self.img_path: return
        try:
            with Image.open(self.img_path) as im: iw, ih = im.size
        except Exception as e: messagebox.showerror('Gagal membuka gambar', str(e), parent=self); return
        ratio = iw / ih; z = self.zoom
        if moved:
            w, h = abs(x1 - x0) / z, abs(y1 - y0) / z; left, top = min(x0, x1) / z, min(y0, y1) / z
            if w / max(h, 1e-6) > ratio: w = h * ratio
            else: h = w / ratio
        else: w = 150.0; h = w / ratio; left, top = x0 / z, y0 / z
        self.push_undo(False)
        o = {'uid': self.new_uid(), 'type': 'img', 'path': self.img_path, 'x': left, 'y': top, 'w': max(w, 8), 'h': max(h, 8)}
        self.objs.setdefault(self.pno, []).append(o); self.dirty = True; self.draw_objs(); self.select(o)

    # ── Mouse ──
    def cpos(self, e): return self.canvas.canvasx(e.x) - self.ox, self.canvas.canvasy(e.y) - self.OFF

    def pt(self, x, y): return fitz.Point(x / self.zoom, y / self.zoom) * self.doc[self.pno].derotation_matrix

    def brush(self):
        try: return max(2.0, min(200.0, float(self.brush_var.get().replace(',', '.'))))
        except ValueError: return 18.0

    def on_hover(self, e):
        c = self.canvas; c.delete('brush')
        if self.doc and self.tool.get() == 'erase' and not self.eyedrop:
            r = self.brush() * self.zoom / 2; cx, cy = c.canvasx(e.x), c.canvasy(e.y)
            c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=T.RED, width=2, tags='brush')

    def on_press(self, e):
        if not self.doc: return
        x, y = self.cpos(e); cx, cy = self.canvas.canvasx(e.x), self.canvas.canvasy(e.y); t = self.tool.get()
        if self.eyedrop: self.eyedrop_at(cx, cy, x, y); return
        so = self.sel_obj()
        if so and self.hit_handle(cx, cy):
            bb = self.canvas.bbox(f"o{so['uid']}") or (cx - 1, cy, cx, cy)
            self.drag = {'mode': 'resize', 'o': so, 'bx1': bb[0], 'bw': max(1.0, bb[2] - bb[0]), 'size0': so.get('size'), 'w0': so.get('w'), 'h0': so.get('h'), 'moved': False}; return
        if t in ('edit', 'text', 'img'):
            o = self.hit_obj(cx, cy)
            if o:
                self.select(o); self.drag = {'mode': 'move', 'o': o, 'x0': x, 'y0': y, 'ox': o['x'], 'oy': o['y'], 'moved': False}; return
        if self.sel is not None: self.select(None)
        self.drag = {'mode': 'tool', 'x0': x, 'y0': y, 'pts': [(x, y)]}

    def on_move(self, e):
        d = self.drag
        if not d: return
        x, y = self.cpos(e); cx = self.canvas.canvasx(e.x); z = self.zoom
        if d['mode'] == 'move':
            if not d['moved'] and abs(x - d['x0']) + abs(y - d['y0']) < 4: return
            if not d['moved']:
                o = d['o']; o['x'], o['y'] = d['ox'], d['oy']; self.push_undo(False); d['moved'] = True
            d['o']['x'] = d['ox'] + (x - d['x0']) / z; d['o']['y'] = d['oy'] + (y - d['y0']) / z; self.draw_objs(); return
        if d['mode'] == 'resize':
            if not d['moved']: self.push_undo(False); d['moved'] = True
            f = max(0.1, (cx - d['bx1']) / d['bw']); o = d['o']
            if o['type'] == 'text': o['size'] = min(300.0, max(4.0, d['size0'] * f)); self.size_var.set(f"{o['size']:.0f}")
            else: o['w'] = max(8.0, d['w0'] * f); o['h'] = max(8.0, d['h0'] * f)
            self.draw_objs(); return
        ox, oy = self.ox, self.OFF; t = self.tool.get()
        if t == 'ink':
            px, py = d['pts'][-1]; hx = self.hexcolor(self.color)
            self.canvas.create_line(px + ox, py + oy, x + ox, y + oy, fill=hx, width=2, tags='tmp'); d['pts'].append((x, y))
        elif t == 'erase':
            px, py = d['pts'][-1]; d['pts'].append((x, y)); r = self.brush() * z
            self.canvas.create_line(px + ox, py + oy, x + ox, y + oy, fill=T.c(('#F7B3BD', '#7A2C36')), width=r, capstyle='round', tags='tmp')
            self.canvas.delete('brush'); self.canvas.create_oval(x + ox - r / 2, y + oy - r / 2, x + ox + r / 2, y + oy + r / 2, outline=T.RED, width=2, tags='brush')
        elif t in ('hl', 'img'):
            self.canvas.delete('tmp'); self.canvas.create_rectangle(d['x0'] + ox, d['y0'] + oy, x + ox, y + oy, outline=T.RED, width=2, dash=(4, 3), tags='tmp')

    def on_release(self, e):
        d, self.drag = self.drag, None; self.canvas.delete('tmp')
        if not d or not self.doc: return
        if d['mode'] in ('move', 'resize'):
            if d['moved']: self.dirty = True
            return
        x, y = self.cpos(e); t = self.tool.get(); page = self.doc[self.pno]
        moved = abs(x - d['x0']) > 4 or abs(y - d['y0']) > 4
        if t == 'edit' and not moved: self.act_edit(page, self.pt(x, y))
        elif t == 'text' and not moved: self.act_text(x, y)
        elif t == 'img': self.act_image(d['x0'], d['y0'], x, y, moved)
        elif t == 'hl' and moved:
            r = fitz.Rect(self.pt(d['x0'], d['y0']), self.pt(x, y)).normalize()
            self.mutate(lambda: highlight(page, r), 'Teks disorot.')
        elif t == 'erase':
            pts = [self.pt(px, py) for px, py in d['pts']]; wd = self.brush() / 1.0
            try: pc = self._pix.pixel(max(0, min(self._pix.width - 1, int(d['x0']))), max(0, min(self._pix.height - 1, int(d['y0']))))
            except Exception: pc = (255, 255, 255)
            col = tuple(v / 255 for v in pc[:3]); self.mutate(lambda: erase_stroke(page, pts, wd, col), 'Dihapus.')
        elif t == 'ink' and len(d['pts']) > 2:
            pts = [self.pt(px, py) for px, py in d['pts']]; col = self.color; self.mutate(lambda: add_ink(page, pts, col), 'Coretan ditambahkan.')

    def on_double(self, e):
        if not self.doc: return
        o = self.hit_obj(self.canvas.canvasx(e.x), self.canvas.canvasy(e.y)); self.drag = None
        if o and o['type'] == 'text':
            new = self.ask_text('Ubah teks', o['text'])
            if new is not None and new.strip() and new != o['text']: self.push_undo(False); o['text'] = new; self.dirty = True; self.draw_objs()
            self.select(o)

    def act_edit(self, page, pt):
        found = find_line(page, pt)
        if not found: self.set_status('Tidak ada teks di titik itu (mungkin hasil scan). Pakai Hapus lalu Teks.'); return
        ln, sp = found; old = line_text(ln)
        new = simpledialog.askstring('Edit teks', 'Ubah teks baris ini (kosongkan untuk menghapus):', initialvalue=old, parent=self)
        if new is None or new == old: return
        self.mutate(lambda: edit_line(page, ln, sp, new), 'Teks diubah (font Arial; teks serif/monospace memakai padanan terdekat).')
