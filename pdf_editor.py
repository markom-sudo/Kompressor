# -*- coding: utf-8 -*-
"""PDF Editor ringan (mirip Adobe) — PyMuPDF + CustomTkinter."""
import copy, hashlib, math, os, re, time
from pathlib import Path
import tkinter as tk
from tkinter import font as tkfont
from tkinter import filedialog, messagebox, simpledialog, colorchooser
import customtkinter as ctk
import theme as T
from PIL import Image, ImageTk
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


def put_text(page, xy, text, size, color, font='helv', ttf=None):
    kw = dict(fontsize=size, color=color, rotate=page.rotation)
    if ttf: kw.update(fontname='ttf' + hashlib.md5(ttf.encode()).hexdigest()[:6], fontfile=ttf)  # font yang sama hanya disematkan sekali per dokumen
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
        fam, bold, ital = font_style(sp['font'], sp['flags'])
        use_arial = UNI_FONT and (fam == 'he' or any(ord(c) > 255 for c in new_text))
        put_text(page, ln['spans'][0]['origin'], new_text, sp['size'], rgb(sp['color']), FONTS[(fam, int(bold), int(ital))], font_path(bold, ital) if use_arial else None)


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
    ttf = font_path(); asc = font_ascent(ttf) if ttf else 0.905
    for pno in sorted(objs):
        if not 0 <= pno < doc.page_count: continue
        page = doc[pno]; dm = page.derotation_matrix
        for o in objs[pno]:
            if o['type'] == 'text':
                for i, line in enumerate(o['text'].split('\n')):
                    if line.strip(): put_text(page, fitz.Point(o['x'], o['y'] + (asc + i * LINE_H) * o['size']) * dm, line, o['size'], o['color'], 'helv', ttf)
            elif o['type'] == 'img':
                r = fitz.Rect(fitz.Point(o['x'], o['y']) * dm, fitz.Point(o['x'] + o['w'], o['y'] + o['h']) * dm).normalize()
                page.insert_image(r, filename=o['path'], keep_proportion=False, rotate=page.rotation)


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


# ───────────── Dialog susun halaman (seret untuk memindah, gaya Adobe) ─────────────
CELL_W, CELL_H, THUMB_W, THUMB_H, GRID_PAD = 148, 218, 116, 156, 16
COL_CUR, COL_EXT, COL_BLANK = '#BDBDBD', T.RED, '#2F6FEB'


def move_block(n, moving, slot):
    """Urutan baru (daftar indeks lama) bila blok `moving` dipindah ke titik sisip `slot` (0..n = sebelum item ke-slot pada urutan lama)."""
    mv = [i for i in range(n) if i in moving]; rest = [i for i in range(n) if i not in moving]
    s = slot - sum(1 for i in mv if i < slot)
    return rest[:s] + mv + rest[s:]


class PageArranger(ctk.CTkToplevel):
    """Grid miniatur halaman. Item: {'k': 'cur'|'ext'|'blank', 'i': indeks halaman, 'd': id PDF sumber (ext), 'del': ditandai hapus}.
    run() -> daftar item hasil akhir (tanpa yang dihapus), atau None bila dibatalkan."""

    def __init__(self, parent, doc, title, intro, ref_rect, items, sources, names):
        super().__init__(parent)
        self.doc, self.sources, self.names, self.ref = doc, sources, names, ref_rect
        self.title(title); self.geometry('1000x720'); self.minsize(680, 460); self.configure(fg_color=T.BG); self.transient(parent.winfo_toplevel())
        self._uid = 0; self.items = [self._mk(it) for it in items]
        self.sel = {it['u'] for it in self.items if it.get('sel') or it['k'] != 'cur'}   # halaman baru langsung terpilih → bisa digeser sebagai satu blok
        self.anchor = None; self.drag = None; self.result = None; self.pos = {}; self.num = {}; self.cols = 1; self.gx = GRID_PAD; self._cw = 0
        self.pil = {}; self.photos = {}; self._pump_id = self._cfg_id = self._auto_id = None; self._pt = (0, 0)
        self._next_did = max(sources, default=-1) + 1; self.protocol('WM_DELETE_WINDOW', self.cancel)

        ctk.CTkLabel(self, text=title, font=T.font(18, 'bold'), text_color=T.INK).pack(anchor='w', padx=22, pady=(16, 0))
        ctk.CTkLabel(self, text=intro, font=T.font(12), text_color=T.MUTED, anchor='w', justify='left', wraplength=930).pack(fill='x', padx=22, pady=(2, 8))
        tb = ctk.CTkFrame(self, fg_color='transparent'); tb.pack(fill='x', padx=22, pady=(0, 8))
        for label, cmd, w in (('+ Halaman kosong', self.add_blank, 142), ('+ Sisipkan PDF…', self.add_pdf, 138), ('Hapus / pulihkan', self.toggle_selected, 142),
                              ('⇤ Ke awal', lambda: self.move_sel_to(0), 92), ('Ke akhir ⇥', lambda: self.move_sel_to(None), 96)):
            T.pill(tb, label, cmd, 'soft', height=34, width=w, size=11).pack(side='left', padx=(0, 6))
        foot = ctk.CTkFrame(self, fg_color='transparent'); foot.pack(side='bottom', fill='x', padx=22, pady=14)
        self.apply_btn = T.pill(foot, 'Terapkan', self.apply, 'primary', height=42, width=120); self.apply_btn.pack(side='right')
        T.pill(foot, 'Batal', self.cancel, 'soft', height=42, width=96).pack(side='right', padx=8)
        self.summary = ctk.CTkLabel(foot, text='', font=T.font(12, 'bold'), text_color=T.MUTED); self.summary.pack(side='left')
        area = tk.Frame(self, bg=T.SURFACE); area.pack(fill='both', expand=True, padx=22)
        vs = ctk.CTkScrollbar(area, orientation='vertical', width=12, fg_color='transparent', button_color='#C4C4C4', button_hover_color='#9E9E9E'); vs.pack(side='right', fill='y', padx=(0, 2), pady=4)
        self.cv = cv = tk.Canvas(area, bg=T.SURFACE, highlightthickness=0, yscrollincrement=24); cv.pack(side='left', fill='both', expand=True)
        vs.configure(command=cv.yview); cv.configure(yscrollcommand=vs.set)
        cv.bind('<ButtonPress-1>', self.on_press); cv.bind('<B1-Motion>', self.on_move); cv.bind('<ButtonRelease-1>', self.on_release); cv.bind('<Configure>', self.on_cfg)
        cv.bind('<MouseWheel>', lambda e: cv.yview_scroll(int(-e.delta / 120), 'units'))
        cv.bind('<Button-4>', lambda e: cv.yview_scroll(-1, 'units')); cv.bind('<Button-5>', lambda e: cv.yview_scroll(1, 'units'))
        self.bind('<Escape>', lambda e: self.cancel()); self.bind('<Delete>', lambda e: self.toggle_selected()); self.bind('<Control-a>', lambda e: self.select_all())
        self.bind('<Alt-Left>', lambda e: self.nudge(-1)); self.bind('<Alt-Right>', lambda e: self.nudge(1))

    # ── data ──
    def _mk(self, it): self._uid += 1; return dict(it, u=self._uid, **{'del': bool(it.get('del'))})

    def run(self):
        self.after(80, lambda: (self.grab_set(), self.cv.focus_set(), self.redraw(), self.scroll_to_first_sel()))
        self.wait_window(self); return self.result

    def finish(self, res):
        self.result = res
        for i in (self._pump_id, self._cfg_id, self._auto_id):
            if i: self.after_cancel(i)
        self._pump_id = self._cfg_id = self._auto_id = None
        try: self.grab_release()
        except Exception: pass
        self.destroy()

    def cancel(self): self.finish(None)

    def apply(self):
        final = [it for it in self.items if not it['del']]
        if final: self.finish(final)

    # ── gambar ──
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

    def photo(self, key, faded):
        ph = self.photos.get((key, faded))
        if ph is None:
            im = self.pil[key]
            if faded: im = Image.blend(im, Image.new('RGB', im.size, 'white'), 0.6)
            ph = self.photos[(key, faded)] = ImageTk.PhotoImage(im)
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
        self._pump_id = self.after(15, self.pump)

    def layout(self):
        w = max(self.cv.winfo_width(), CELL_W + 2 * GRID_PAD)
        self.cols = max(1, (w - 2 * GRID_PAD) // CELL_W); self.gx = max(GRID_PAD, (w - self.cols * CELL_W) // 2); self.pos = {}
        for n, it in enumerate(self.items):
            r, c = divmod(n, self.cols); self.pos[it['u']] = (self.gx + c * CELL_W, GRID_PAD + r * CELL_H)
        rows = -(-len(self.items) // self.cols); self.cv.configure(scrollregion=(0, 0, w, 2 * GRID_PAD + rows * CELL_H))

    def renumber(self):
        k = 0; self.num = {}
        for it in self.items:
            if not it['del']: k += 1; self.num[it['u']] = k
        kept = k; added = sum(1 for it in self.items if not it['del'] and it['k'] != 'cur'); removed = sum(1 for it in self.items if it['del'] and it['k'] == 'cur')
        if kept == 0: self.summary.configure(text='Minimal harus tersisa satu halaman.', text_color=T.RED); self.apply_btn.configure(state='disabled'); return
        parts = [f'{kept} halaman hasil'] + ([f'{added} baru'] if added else []) + ([f'{removed} dihapus'] if removed else [])
        self.summary.configure(text='  ·  '.join(parts), text_color=T.MUTED); self.apply_btn.configure(state='normal')

    def redraw(self):
        self.cv.delete('all'); self.layout(); self.renumber()
        for it in self.items: self.draw_tile(it)
        if not self._pump_id: self._pump_id = self.after(10, self.pump)

    def refresh_tiles(self):
        self.renumber()
        for it in self.items: self.draw_tile(it)

    def draw_tile(self, it):
        c = self.cv; u = it['u']; c.delete(f't{u}')
        if u not in self.pos: return
        x, y = self.pos[u]; tg = ('tile', f't{u}'); iw, ih = CELL_W - 8, CELL_H - 8; sel = u in self.sel; k = it['k']
        moving = bool(self.drag and self.drag['on'] and u in self.drag['uids']); col = {'cur': COL_CUR, 'ext': COL_EXT, 'blank': COL_BLANK}[k]
        if sel: c.create_rectangle(x, y, x + iw, y + ih, fill=T.SURFACE_H, outline=T.INK, width=2, tags=tg)
        cx, cy = x + iw / 2, y + 10 + THUMB_H / 2; ph = None
        if k == 'blank':
            s = min(THUMB_W / self.ref.width, THUMB_H / self.ref.height); tw, th = round(self.ref.width * s), round(self.ref.height * s)
        else:
            im = self.pil.get(self.tkey(it)); tw, th = im.size if im else (THUMB_W * 3 // 4, THUMB_H)
            if im and not moving: ph = self.photo(self.tkey(it), it['del'])
        x0, y0, x1, y1 = cx - tw / 2, cy - th / 2, cx + tw / 2, cy + th / 2
        if moving: c.create_rectangle(x0, y0, x1, y1, fill=T.SURFACE_H, outline=col, dash=(4, 3), width=2, tags=tg)
        else:
            if ph: c.create_image(cx, cy, image=ph, tags=tg)
            else:
                c.create_rectangle(x0, y0, x1, y1, fill='#FFFFFF', outline='', tags=tg)
                c.create_text(cx, cy, text='Kosong' if k == 'blank' else '…', fill=T.MUTED, font=T.font(11 if k == 'blank' else 16), tags=tg)
            c.create_rectangle(x0, y0, x1, y1, outline=col, width=1 if k == 'cur' else 3, tags=tg)
            if it['del']: c.create_line(x0, y0, x1, y1, fill=T.RED, width=3, tags=tg); c.create_line(x1, y0, x0, y1, fill=T.RED, width=3, tags=tg)
            bx, by = x + iw - 14, y + 14
            c.create_oval(bx - 11, by - 11, bx + 11, by + 11, fill='#FFFFFF', outline=T.LINE, width=1, tags=tg)
            c.create_text(bx, by, text='↺' if it['del'] else '✕', fill=T.INK if it['del'] else T.RED, font=T.font(10, 'bold'), tags=tg)
        if it['del']: lab, lc = 'Dihapus', T.RED
        else: lab, lc = str(self.num.get(u, '')), T.INK
        c.create_text(cx, y + 10 + THUMB_H + 15, text=lab, fill=lc, font=T.font(12, 'bold'), tags=tg)
        nm = self.names.get(it.get('d'), 'PDF'); nm = nm if len(nm) <= 15 else nm[:14] + '…'
        sub = {'cur': f"Asli · hal. {it['i'] + 1}", 'ext': f"{nm} · hal. {it['i'] + 1}", 'blank': 'Halaman kosong'}[k]
        c.create_text(cx, y + 10 + THUMB_H + 34, text=sub, fill=T.MUTED if k == 'cur' else col, font=T.font(10), tags=tg)

    def on_cfg(self, e):
        if e.width == self._cw: return
        self._cw = e.width
        if self._cfg_id: self.after_cancel(self._cfg_id)
        self._cfg_id = self.after(80, self._relayout)

    def _relayout(self): self._cfg_id = None; self.redraw()

    def scroll_to(self, it):
        if it['u'] not in self.pos: return
        try: H = float(str(self.cv.cget('scrollregion')).split()[3])
        except (ValueError, IndexError): return
        y = self.pos[it['u']][1]; top = self.cv.canvasy(0); ch = self.cv.winfo_height()
        if y - 8 < top or y + CELL_H > top + ch: self.cv.yview_moveto(max(0.0, (y - GRID_PAD) / max(H, 1.0)))

    def scroll_to_first_sel(self):
        s = [it for it in self.items if it['u'] in self.sel]
        if s: self.scroll_to(next((it for it in s if it['k'] != 'cur'), s[0]))

    # ── hit-test ──
    def index_at(self, cx, cy):
        lx, ly = cx - self.gx, cy - GRID_PAD
        if lx < 0 or ly < 0: return None
        c, r = int(lx // CELL_W), int(ly // CELL_H)
        if c >= self.cols: return None
        n = r * self.cols + c
        if n >= len(self.items) or lx - c * CELL_W > CELL_W - 8 or ly - r * CELL_H > CELL_H - 8: return None
        return n

    def on_x(self, cx, cy, it):
        x, y = self.pos[it['u']]; return abs(cx - (x + CELL_W - 8 - 14)) <= 13 and abs(cy - (y + 14)) <= 13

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
        if self.on_x(cx, cy, it): it['del'] = not it['del']; self.refresh_tiles(); self.drag = None; return
        was = it['u'] in self.sel
        if shift and self.anchor is not None:
            a, b = sorted((self.anchor, n)); self.sel = {x['u'] for x in self.items[a:b + 1]}
        else:
            if ctrl: self.sel ^= {it['u']}
            elif not was: self.sel = {it['u']}
            self.anchor = n
        self.drag = {'n': n, 'x0': cx, 'y0': cy, 'on': False, 'uids': None, 'slot': n, 'collapse': was and not ctrl and not shift and len(self.sel) > 1}
        self.refresh_tiles()
        if it['u'] not in self.sel: self.drag = None

    def on_move(self, e):
        d = self.drag
        if not d: return
        self._pt = (e.x, e.y); cx, cy = self.cv.canvasx(e.x), self.cv.canvasy(e.y)
        if not d['on']:
            if abs(cx - d['x0']) + abs(cy - d['y0']) < 6: return
            d['on'] = True; d['uids'] = set(self.sel); self.cv.configure(cursor='fleur'); self.refresh_tiles(); self._auto()
        self.drag_update()

    def drag_update(self):
        d = self.drag
        if not d or not d['on']: return
        c = self.cv; cx, cy = c.canvasx(self._pt[0]), c.canvasy(self._pt[1]); d['slot'] = slot = self.slot_at(cx, cy); c.delete('drag')
        first = next(it for it in self.items if it['u'] in d['uids']); im = self.pil.get(self.tkey(first)) if first['k'] != 'blank' else None
        gx, gy = cx + 12, cy + 12
        if im: c.create_image(gx, gy, image=self.photo(self.tkey(first), False), tags='drag'); w, h = im.size
        else: w, h = THUMB_W * 3 // 4, THUMB_H; c.create_rectangle(gx - w / 2, gy - h / 2, gx + w / 2, gy + h / 2, fill='#FFFFFF', outline='', tags='drag')
        c.create_rectangle(gx - w / 2, gy - h / 2, gx + w / 2, gy + h / 2, outline=T.RED, width=3, tags='drag')
        if len(d['uids']) > 1:
            c.create_oval(gx + w / 2 - 14, gy - h / 2 - 14, gx + w / 2 + 14, gy - h / 2 + 14, fill=T.RED, outline='#FFFFFF', width=2, tags='drag')
            c.create_text(gx + w / 2, gy - h / 2, text=str(len(d['uids'])), fill='#FFFFFF', font=T.font(11, 'bold'), tags='drag')
        n = len(self.items); row_last = min(n, (slot // self.cols) * self.cols + self.cols)
        if slot < row_last: ix, iy = self.pos[self.items[slot]['u']]; ix -= 5
        else: ix, iy = self.pos[self.items[slot - 1]['u']]; ix += CELL_W - 8 + 4
        c.create_rectangle(ix - 2, iy, ix + 2, iy + CELL_H - 8, fill=T.RED, outline='', tags='drag')
        c.create_oval(ix - 6, iy - 4, ix + 6, iy + 8, fill=T.RED, outline='', tags='drag'); c.create_oval(ix - 6, iy + CELL_H - 16, ix + 6, iy + CELL_H - 4, fill=T.RED, outline='', tags='drag')

    def _auto(self):
        """Gulir otomatis saat menyeret ke tepi atas/bawah daftar."""
        self._auto_id = None; d = self.drag
        if not (d and d['on']): return
        ey, h = self._pt[1], self.cv.winfo_height()
        if ey < 36: self.cv.yview_scroll(-1, 'units')
        elif ey > h - 36: self.cv.yview_scroll(1, 'units')
        self.drag_update(); self._auto_id = self.after(40, self._auto)

    def on_release(self, e):
        d, self.drag = self.drag, None; self.cv.delete('drag'); self.cv.configure(cursor='')
        if not d: return
        if d['on']:
            idx = {n for n, it in enumerate(self.items) if it['u'] in d['uids']}
            self.items = [self.items[i] for i in move_block(len(self.items), idx, d['slot'])]; self.redraw(); self.scroll_to_first_sel()
        elif d['collapse']: self.sel = {self.items[d['n']]['u']}; self.refresh_tiles()

    # ── tombol & keyboard ──
    def insert_items(self, new):
        idx = [n for n, it in enumerate(self.items) if it['u'] in self.sel]; at = idx[-1] + 1 if idx else len(self.items)
        self.items[at:at] = new; self.sel = {it['u'] for it in new}; self.anchor = at; self.redraw(); self.scroll_to(new[0])

    def add_blank(self): self.insert_items([self._mk({'k': 'blank', 'i': 0})])

    def add_pdf(self):
        p = filedialog.askopenfilename(parent=self, title='Pilih PDF yang disisipkan', filetypes=[('PDF', '*.pdf')])
        if not p: return
        d = open_pdf_file(p, self)
        if d is None: return
        did = self._next_did; self._next_did += 1; self.sources[did] = d; self.names[did] = Path(p).name
        self.insert_items([self._mk({'k': 'ext', 'd': did, 'i': i}) for i in range(d.page_count)])

    def toggle_selected(self):
        t = [it for it in self.items if it['u'] in self.sel]
        if not t: return
        to = not all(it['del'] for it in t)
        for it in t: it['del'] = to
        self.refresh_tiles()

    def select_all(self): self.sel = {it['u'] for it in self.items}; self.refresh_tiles()

    def move_sel_to(self, slot):
        idx = {n for n, it in enumerate(self.items) if it['u'] in self.sel}
        if not idx: return
        self.items = [self.items[i] for i in move_block(len(self.items), idx, len(self.items) if slot is None else slot)]; self.redraw(); self.scroll_to_first_sel()

    def nudge(self, d):
        idx = sorted(n for n, it in enumerate(self.items) if it['u'] in self.sel)
        if not idx or (d < 0 and idx[0] == 0) or (d > 0 and idx[-1] == len(self.items) - 1): return
        self.items = [self.items[i] for i in move_block(len(self.items), set(idx), idx[0] - 1 if d < 0 else idx[-1] + 2)]; self.redraw(); self.scroll_to_first_sel()


# ───────────── Jendela editor ─────────────
class PDFEditor(ctk.CTkFrame):
    OFF = 24
    TOOLS = [('edit', '✎', 'Edit teks'), ('text', 'T', 'Teks'), ('hl', '▮', 'Sorot'),
             ('erase', '⌫', 'Hapus'), ('img', '▣', 'Gambar'), ('ink', '〰', 'Coret')]
    HINT = {'edit': 'Klik teks PDF untuk mengubahnya · klik objek yang Anda tambahkan untuk menggesernya.',
            'text': 'Klik posisi untuk menambah teks (bisa digeser setelahnya).',
            'hl': 'Seret area teks yang ingin disorot.', 'erase': 'Seret area yang ingin dihapus / ditutup putih.',
            'img': 'Seret kotak untuk menaruh gambar / tanda tangan, atau klik sekali. Nanti bisa digeser dan diubah ukurannya.', 'ink': 'Tahan dan gambar bebas.'}

    def __init__(self, master, app=None):
        super().__init__(master, fg_color=T.BG, corner_radius=0); self.app = app
        self.doc = None; self.path = None; self.pno = 0; self.zoom = 1.2
        self.undo = []; self.dirty = False; self.drag = None; self.photo = None; self.img_path = None
        self.ox = self.OFF; self.ph = 0; self.tool_btns = {}
        self.tool = ctk.StringVar(value='edit'); self.size_var = ctk.StringVar(value='12'); self.color = (0, 0, 0)
        self.page_var = ctk.StringVar(value='1')
        self.hits = []; self.hit_i = -1; self._hit_cache = {}; self._search_gen = 0; self._search_state = {}; self._search_after = None; self.sbar_on = False; self.query_var = ctk.StringVar()
        self.objs = {}; self.sel = None; self.uid = 0; self._photo_cache = {}; self._src_cache = {}; self._last_nudge = 0
        fams = set(tkfont.families(self.winfo_toplevel()))
        self.ui_family = next((f for f in ('Arial', 'Liberation Sans', 'DejaVu Sans', 'Helvetica') if f in fams), 'Helvetica')
        self._build()
        top = self.winfo_toplevel()
        for key, fn in (('<Control-z>', self.do_undo), ('<Control-s>', self.save), ('<Prior>', lambda: self.goto(self.pno - 1)), ('<Next>', lambda: self.goto(self.pno + 1))):
            top.bind(key, (lambda f: lambda e: f() if self.winfo_ismapped() and self.doc and not self._typing() else None)(fn), add='+')
        self.canvas.bind('<Configure>', self.on_configure); self.canvas.bind('<Double-Button-1>', self.on_double)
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
        T.pill(bar, '↶', self.do_undo, 'soft', height=38, width=42, size=15).pack(side='left', padx=6)
        T.pill(bar, 'Cari', self.open_search, 'soft', height=38, width=62).pack(side='left', padx=6)

        self.pages_btn = T.pill(bar, 'Halaman  ▾', self.page_menu, 'soft', height=38, width=118)
        self.pages_btn.pack(side='right', padx=20)

        zg = ctk.CTkFrame(bar, fg_color=T.SURFACE, corner_radius=19); zg.pack(side='left', padx=(14, 0))
        T.pill(zg, '−', lambda: self.zoom_by(1 / 1.2), 'ghost', height=34, width=34, size=15).pack(side='left', padx=(12, 0), pady=2)
        self.zoom_lbl = ctk.CTkLabel(zg, text='120%', width=48, font=T.font(12, 'bold'), text_color=T.INK); self.zoom_lbl.pack(side='left')
        T.pill(zg, '+', lambda: self.zoom_by(1.2), 'ghost', height=34, width=34, size=15).pack(side='left')
        T.pill(zg, 'Lebar', self.fit_width, 'ghost', height=34, width=58, size=11).pack(side='left', padx=(0, 12))

        pg = ctk.CTkFrame(bar, fg_color=T.SURFACE, corner_radius=19); pg.pack(side='left', padx=(12, 0))
        T.pill(pg, '‹', lambda: self.goto(self.pno - 1), 'ghost', height=34, width=34, size=15).pack(side='left', padx=(12, 0), pady=2)
        e = ctk.CTkEntry(pg, textvariable=self.page_var, width=42, height=30, corner_radius=15, border_width=0, fg_color=T.BG, justify='center', font=T.font(12, 'bold'))
        e.pack(side='left', padx=2)
        e.bind('<Return>', self.on_page_entry)
        self.count_lbl = ctk.CTkLabel(pg, text='/ 0', width=40, font=T.font(12), text_color=T.MUTED); self.count_lbl.pack(side='left')
        T.pill(pg, '›', lambda: self.goto(self.pno + 1), 'ghost', height=34, width=34, size=15).pack(side='left', padx=(0, 12))

        self.menu = tk.Menu(self, tearoff=0, bg=T.BG, fg=T.INK, activebackground=T.SURFACE, activeforeground=T.INK, bd=0, relief='flat', font=(T.FONT, 10))
        for label, cmd in (('Cari teks…      Ctrl+F', self.open_search), (None, None), ('Putar 90°', self.rotate_page), ('Atur / susun halaman…', self.arrange_pages), ('Geser ke depan', lambda: self.move_page(-1)), ('Geser ke belakang', lambda: self.move_page(1)),
                           (None, None), ('Tambah halaman kosong…', self.blank_page), ('Gabung PDF…', self.merge_pdf), ('Ekstrak / pisah halaman…', self.extract_pages), (None, None), ('Hapus halaman…', self.delete_page)):
            if label is None: self.menu.add_separator()
            else: self.menu.add_command(label=label, command=cmd)

        ctk.CTkFrame(self, height=1, fg_color=T.LINE, corner_radius=0).pack(fill='x')

        self.sbar = ctk.CTkFrame(self, fg_color=T.BG, corner_radius=0, height=54)
        sg = ctk.CTkFrame(self.sbar, fg_color=T.SURFACE, corner_radius=22); sg.pack(side='left', padx=(20, 0), pady=7)
        self.search_entry = ctk.CTkEntry(sg, textvariable=self.query_var, width=300, height=34, corner_radius=17, border_width=0, fg_color=T.BG, placeholder_text='Cari teks di PDF…', font=T.font(12))
        self.search_entry.pack(side='left', padx=(12, 4), pady=2)
        self.count_lbl2 = ctk.CTkLabel(sg, text='', width=104, font=T.font(12, 'bold'), text_color=T.MUTED); self.count_lbl2.pack(side='left')
        T.pill(sg, '‹', lambda: self.search_next(-1), 'ghost', height=34, width=34, size=15).pack(side='left')
        T.pill(sg, '›', lambda: self.search_next(1), 'ghost', height=34, width=34, size=15).pack(side='left', padx=(0, 12))
        T.pill(self.sbar, '✕', self.close_search, 'ghost', height=34, width=34).pack(side='left', padx=8)
        self.search_entry.bind('<Return>', lambda e: self.search_next(1)); self.search_entry.bind('<Shift-Return>', lambda e: self.search_next(-1)); self.search_entry.bind('<Escape>', lambda e: self.close_search())
        self.query_var.trace_add('write', self._query_changed)

        self.area = area = tk.Frame(self, bg=T.SURFACE); area.pack(fill='both', expand=True)
        vs = ctk.CTkScrollbar(area, orientation='vertical', width=12, fg_color='transparent', button_color='#C4C4C4', button_hover_color='#9E9E9E')
        vs.pack(side='right', fill='y', padx=(0, 2), pady=4)
        main = tk.Frame(area, bg=T.SURFACE); main.pack(side='left', fill='both', expand=True)
        self.strip = tk.Frame(main, bg=T.SURFACE)  # strip bawah: hint + dock alat
        self.canvas = tk.Canvas(main, bg=T.SURFACE, highlightthickness=0)
        vs.configure(command=self.canvas.yview); self.canvas.configure(yscrollcommand=vs.set)
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<ButtonPress-1>', self.on_press); self.canvas.bind('<B1-Motion>', self.on_move); self.canvas.bind('<ButtonRelease-1>', self.on_release)
        self.canvas.bind('<MouseWheel>', lambda e: self.canvas.yview_scroll(int(-e.delta / 120), 'units'))
        self.canvas.bind('<Shift-MouseWheel>', lambda e: self.canvas.xview_scroll(int(-e.delta / 120), 'units'))
        self.canvas.bind('<Control-MouseWheel>', lambda e: self.zoom_by(1.1 if e.delta > 0 else 1 / 1.1))
        self.canvas.bind('<Button-4>', lambda e: self.canvas.yview_scroll(-1, 'units')); self.canvas.bind('<Button-5>', lambda e: self.canvas.yview_scroll(1, 'units'))
        self.empty_btn = T.pill(self.canvas, 'Pilih file PDF', self.ask_open, 'primary', height=48, width=170, size=13)

        self.hint = ctk.CTkLabel(self.strip, text='', height=20, font=T.font(11, 'bold'), text_color=T.MUTED, fg_color='transparent'); self.hint.pack(pady=(8, 6))
        self.hs = ctk.CTkScrollbar(self.strip, orientation='horizontal', height=12, fg_color='transparent', button_color='#C4C4C4', button_hover_color='#9E9E9E', command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=self.hs.set); self.hbar_on = False
        self.dock = ctk.CTkFrame(self.strip, fg_color=T.BG, corner_radius=32, border_width=1, border_color=T.LINE); self.dock.pack(pady=(0, 14))
        inner = ctk.CTkFrame(self.dock, fg_color='transparent'); inner.pack(padx=16, pady=8)
        for key, icon, label in self.TOOLS:
            b = ctk.CTkButton(inner, text=f'{icon}  {label}', width=92, height=40, corner_radius=20, font=T.font(12, 'bold'), command=lambda k=key: self.select_tool(k))
            b.pack(side='left', padx=2); self.tool_btns[key] = b
        self.opts = ctk.CTkFrame(inner, fg_color='transparent')
        ctk.CTkFrame(self.opts, width=1, height=26, fg_color=T.LINE).pack(side='left', padx=10)
        self.size_wrap = ctk.CTkFrame(self.opts, fg_color='transparent')
        ctk.CTkLabel(self.size_wrap, text='Ukuran', font=T.font(11), text_color=T.MUTED).pack(side='left')
        self.size_entry = ctk.CTkEntry(self.size_wrap, textvariable=self.size_var, width=52, height=32, corner_radius=16, border_width=0, fg_color=T.SURFACE, justify='center')
        self.size_entry.pack(side='left', padx=6); self.size_entry.bind('<Return>', self.apply_style)
        self.color_btn = ctk.CTkButton(self.opts, text='', width=32, height=32, corner_radius=16, fg_color='#000000', hover=False, border_width=2, border_color=T.LINE, command=self.pick_color)
        self.color_btn.pack(side='left', padx=4)

    def _show_dock(self, on):
        if on: self.strip.pack(side='bottom', fill='x', before=self.canvas)
        else: self.strip.pack_forget()

    def set_status(self, msg):
        self.hint.configure(text=msg or '')

    def refresh_tools(self):
        cur = self.tool.get(); so = self.sel_obj(); txt_sel = bool(so and so['type'] == 'text')
        for k, b in self.tool_btns.items():
            on = k == cur
            b.configure(fg_color=T.INK if on else 'transparent', hover_color=T.INK if on else T.SURFACE, text_color='#FFFFFF' if on else T.INK)
        self.opts.pack_forget(); self.size_wrap.pack_forget()
        if cur in ('text', 'ink') or txt_sel:
            self.opts.pack(side='left')
            if cur == 'text' or txt_sel: self.size_wrap.pack(side='left', before=self.color_btn)

    def select_tool(self, key):
        self.tool.set(key); self.on_tool()

    def page_menu(self):
        if not self.doc: return
        b = self.pages_btn
        try: self.menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height() + 4)
        finally: self.menu.grab_release()

    def on_page_entry(self, _e=None):
        try: self.goto(int(self.page_var.get() or 1) - 1)
        except ValueError: self.page_var.set(str(self.pno + 1))

    def on_configure(self, _e=None):
        if self.doc: self.recenter()
        else: self.show_empty()

    # ── File ──
    def confirm_discard(self):
        if not (self.doc and self.dirty): return True
        r = messagebox.askyesnocancel('Perubahan belum disimpan', 'Simpan perubahan sebelum melanjutkan?', parent=self)
        if r is None: return False
        return self.save() if r else True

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
                if not pw or not doc.authenticate(pw): messagebox.showerror('Gagal', 'Password salah.', parent=self); return
        except Exception as e:
            messagebox.showerror('Gagal membuka PDF', str(e), parent=self); return
        self.doc, self.path, self.pno, self.undo, self.dirty = doc, path, 0, [], False; self.objs = {}; self.sel = None; self.hits = []; self.hit_i = -1
        self.set_title(Path(path).name); self._show_dock(True); self.refresh_tools(); self.update_idletasks(); self.fit_width()
        self.set_status(self.HINT[self.tool.get()])
        if self.sbar_on: self.run_search()

    def export_bytes(self):
        if not self.objs: return self.doc.tobytes(garbage=3, deflate=True)
        tmp = fitz.open(stream=self.doc.tobytes(), filetype='pdf')
        try: burn_objs(tmp, self.objs); return tmp.tobytes(garbage=3, deflate=True)
        finally: tmp.close()

    def save(self):
        if not self.doc: return False
        src = Path(self.path)
        p = filedialog.asksaveasfilename(parent=self, defaultextension='.pdf', initialdir=str(src.parent), initialfile=src.stem + ('' if src.stem.endswith('_edited') else '_edited') + '.pdf', filetypes=[('PDF', '*.pdf')])
        if not p: return False
        try: Path(p).write_bytes(self.export_bytes())
        except Exception as e: messagebox.showerror('Gagal menyimpan', str(e), parent=self); return False
        self.path, self.dirty = p, False; self.set_title(Path(p).name); self.set_status(f'Tersimpan: {Path(p).name}'); return True

    def set_title(self, name=''): self.winfo_toplevel().title('Document Image Compressor' + (f'  —  {name}' if name else ''))

    def open_checked(self, path):
        if self.confirm_discard(): self.open_pdf(path)

    def use_image(self, path):
        self.img_path = path; self.tool.set('img'); self.refresh_tools(); self.set_status('Gambar siap — seret kotak di halaman untuk menempatkannya.')

    def show_empty(self):
        if self.doc: return
        c = self.canvas; c.delete('all'); w, h = c.winfo_width(), c.winfo_height()
        c.create_text(w / 2, h / 2 - 54, text='Buka PDF untuk mulai mengedit', fill=T.INK, font=T.font(24, 'bold'))
        c.create_text(w / 2, h / 2 - 16, text='Seret & lepas file PDF ke sini, atau pilih dari komputer.', fill=T.MUTED, font=T.font(12))
        c.create_window(w / 2, h / 2 + 40, window=self.empty_btn)

    # ── Render & navigasi ──
    def render(self):
        if not self.doc: return
        page = self.doc[self.pno]
        pix = page.get_pixmap(matrix=fitz.Matrix(self.zoom, self.zoom), alpha=False)
        self.photo = ImageTk.PhotoImage(Image.frombytes('RGB', (pix.width, pix.height), pix.samples))
        cw = self.canvas.winfo_width(); o = self.OFF; self.ph = pix.height
        self.ox = x = max(o, (cw - pix.width) // 2); self.canvas.delete('all')
        self.canvas.create_rectangle(x + 2, o + 3, x + pix.width + 4, o + pix.height + 5, fill='#DADADA', outline='', tags='page')
        self.canvas.create_image(x, o, anchor='nw', image=self.photo, tags='page')
        self.canvas.configure(scrollregion=(0, 0, max(cw, pix.width + 2 * x), pix.height + 2 * o))
        self.page_var.set(str(self.pno + 1)); self.count_lbl.configure(text=f'/ {self.doc.page_count}'); self.zoom_lbl.configure(text=f'{round(self.zoom * 100)}%'); self.update_hbar(); self.draw_hits(); self.draw_objs()

    def update_hbar(self):
        need = bool(self.doc and self.photo and self.photo.width() + 2 * self.OFF > self.canvas.winfo_width() + 2)
        if need and not self.hbar_on: self.hs.pack(fill='x', padx=16, before=self.hint); self.hbar_on = True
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

    def pick_color(self):
        c = colorchooser.askcolor(parent=self, title='Pilih warna')
        if c and c[0]:
            self.color = tuple(v / 255 for v in c[0]); self.color_btn.configure(fg_color=c[1]); o = self.sel_obj()
            if o and o['type'] == 'text': self.push_undo(False); o['color'] = self.color; self.dirty = True; self.draw_objs()

    def size(self):
        try: return max(4.0, min(200.0, float(self.size_var.get().replace(',', '.'))))
        except ValueError: return 12.0

    # ── Mutasi dengan undo (dokumen + objek overlay) ──
    def push_undo(self, with_doc):
        self.undo.append((self.doc.tobytes() if with_doc else None, copy.deepcopy(self.objs)))
        while len(self.undo) > 15 or (len(self.undo) > 1 and sum(len(u[0] or b'') for u in self.undo) > 300 * 1024 * 1024): self.undo.pop(0)  # batasi memori untuk PDF besar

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
        self.restore(self.undo.pop()); self.dirty = True; self.render(); self.refresh_tools(); self.invalidate_search(); self.set_status('Undo.')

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

    ARR_INTRO = ('Seret halaman ke posisi yang diinginkan (garis merah = tempat jatuhnya). Klik untuk memilih, Ctrl/Shift+klik untuk memilih banyak lalu seret bersama-sama. '
                 'Klik ✕ pada halaman untuk menghapusnya. Bingkai merah/biru = halaman baru. Dokumen tidak berubah sampai Anda menekan Terapkan.')

    def cur_items(self): return [{'k': 'cur', 'i': i} for i in range(self.doc.page_count)]

    def open_arranger(self, title, items, sources=None, names=None):
        """Dialog susun halaman (urutan, sisip, hapus) lalu terapkan hasilnya sebagai satu langkah undo. Dipakai oleh Atur, Gabung PDF, Tambah kosong, dan Hapus."""
        if not self.doc: return
        sources = {} if sources is None else sources; names = {} if names is None else names
        n, pno = self.doc.page_count, self.pno; ref = fitz.Rect(self.doc[pno].rect)
        snap = fitz.open(stream=self.export_bytes(), filetype='pdf') if self.objs else self.doc  # miniatur ikut menampilkan teks/gambar yang belum disimpan
        try:
            try: final = PageArranger(self, snap, title, self.ARR_INTRO, ref, items, sources, names).run()
            finally:
                if snap is not self.doc: snap.close()
            if final is None: return
            if [(it['k'], it['i']) for it in final] == [('cur', i) for i in range(n)]: self.set_status('Tidak ada perubahan.'); return
            added = sum(1 for it in final if it['k'] != 'cur'); removed = n - sum(1 for it in final if it['k'] == 'cur')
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
        finally:
            for d in sources.values(): d.close()

    def arrange_pages(self):
        if not self.doc: return
        items = self.cur_items(); items[self.pno]['sel'] = True; self.open_arranger('Atur halaman', items)

    def delete_page(self):
        if not self.doc: return
        items = self.cur_items(); items[self.pno].update(sel=True, **{'del': True}); self.open_arranger('Hapus halaman', items)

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

    # ── Pencarian teks (Ctrl+F) ──
    def open_search(self):
        if not self.doc: return
        if not self.sbar_on: self.sbar.pack(fill='x', before=self.area); self.sbar_on = True
        self.search_entry.focus_set(); self.search_entry.select_range(0, 'end')
        if self.query_var.get().strip() and not self.hits: self.run_search()

    def close_search(self):
        if self.sbar_on: self.sbar.pack_forget(); self.sbar_on = False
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
        dlg = ctk.CTkToplevel(self); dlg.title('Ekstrak / pisah halaman'); dlg.geometry('540x500'); dlg.configure(fg_color=T.BG); dlg.transient(self.winfo_toplevel()); dlg.resizable(False, False)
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
                on = mode.get() == k; b.configure(fg_color=T.INK if on else T.SURFACE, hover_color=T.INK if on else T.SURFACE_H, text_color='#FFFFFF' if on else T.INK)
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
                fnt = (self.ui_family, -max(1, round(o['size'] * z))); col = self.hexcolor(o['color'])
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
        dlg = ctk.CTkToplevel(self); dlg.title(title); dlg.geometry('480x310'); dlg.configure(fg_color=T.BG); dlg.transient(self.winfo_toplevel()); dlg.resizable(False, False)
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
        o = {'uid': self.new_uid(), 'type': 'text', 'x': x / self.zoom, 'y': y / self.zoom, 'text': text, 'size': self.size(), 'color': self.color}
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

    def on_press(self, e):
        if not self.doc: return
        x, y = self.cpos(e); cx, cy = self.canvas.canvasx(e.x), self.canvas.canvasy(e.y); t = self.tool.get()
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
        elif t in ('hl', 'erase', 'img'):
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
        elif t in ('hl', 'erase') and moved:
            r = fitz.Rect(self.pt(d['x0'], d['y0']), self.pt(x, y)).normalize()
            if t == 'hl': self.mutate(lambda: highlight(page, r), 'Teks disorot.')
            else: self.mutate(lambda: erase_area(page, r), 'Area dihapus.')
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
