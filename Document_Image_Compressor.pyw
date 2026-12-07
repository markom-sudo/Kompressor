# -*- coding: utf-8 -*-
"""Document Image Compressor v8 — kompresi + PDF Editor (UI minimalis ala Pinterest)."""
import os, sys, shutil, tempfile, threading, queue, zipfile, io, math, json, socket, time
from pathlib import Path
import customtkinter as ctk
import tkinter as tk
from tkinter import filedialog, messagebox
from PIL import Image, ImageFile
try:
    import pymupdf as fitz
except ImportError:
    import fitz
try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
    DND_OK = True; _DndBase = TkinterDnD.DnDWrapper
except Exception:
    DND_OK = False; _DndBase = object
import theme as T
try:   # CustomTkinter mengecek mode tampilan tiap 30 ms & DPI tiap 100 ms; di sini cukup jarang supaya CPU idle hampir nol
    from customtkinter.windows.widgets.appearance_mode.appearance_mode_tracker import AppearanceModeTracker
    from customtkinter.windows.widgets.scaling.scaling_tracker import ScalingTracker
    AppearanceModeTracker.update_loop_interval = 1000; ScalingTracker.update_loop_interval = 500
except Exception: pass
from pdf_editor import PDFEditor, ask_choice, combine_pdfs, unique_path, natural_key
ImageFile.LOAD_TRUNCATED_IMAGES = False

CHUNK = 4 * 1024 * 1024
ZIP_FORMATS = {'.xlsx', '.xlsm', '.docx', '.pptx', '.odt', '.ods', '.odp'}
SUPPORTED = ZIP_FORMATS | {'.pdf'}
IMAGE_EXTS = {'.jpg', '.jpeg', '.png'}
MEDIA_MARKERS = ('/media/', '/pictures/')

# Profiles are deliberately conservative: native document text is not rasterized.
PRESETS = {
    'Meh':      {'quality': 92, 'scale': 1.00, 'dpi': 220, 'desc': 'Kualitas gambar paling dekat ke asli'},
    'Hihu':     {'quality': 84, 'scale': 0.96, 'dpi': 150, 'desc': 'Hemat ruang, detail tetap terjaga'},
    'Josjis':   {'quality': 76, 'scale': 0.90, 'dpi': 110, 'desc': 'Ukuran sekecil mungkin, teks tetap utuh'},
}


def human_size(n):
    x = float(n)
    for u in ('B', 'KB', 'MB', 'GB', 'TB'):
        if x < 1024 or u == 'TB': return f'{x:.2f} {u}'
        x /= 1024


def media_entry(name):
    low = '/' + name.lower().replace('\\', '/').lstrip('/')
    return any(m in low for m in MEDIA_MARKERS) and Path(name).suffix.lower() in IMAGE_EXTS


def transform_image(data, ext, quality, scale):
    ext = ext.lower()
    with Image.open(io.BytesIO(data)) as original:
        original.load(); im = original.copy()
        if scale < .999:
            im = im.resize((max(1, round(im.width*scale)), max(1, round(im.height*scale))), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        if ext in ('.jpg', '.jpeg'):
            if im.mode not in ('RGB', 'L'):
                if 'A' in im.getbands():
                    rgba = im.convert('RGBA'); bg = Image.new('RGB', rgba.size, 'white'); bg.paste(rgba, mask=rgba.getchannel('A')); im = bg
                else: im = im.convert('RGB')
            im.save(out, 'JPEG', quality=quality, optimize=True, progressive=True, subsampling='4:2:0')
        elif ext == '.png':
            im.save(out, 'PNG', optimize=True, compress_level=9)
        result = out.getvalue()
        return result if len(result) < len(data) else data


class Cancelled(BaseException):
    """Dilempar dari callback progress saat pengguna menekan Batal (BaseException agar tidak tertelan except Exception)."""


def make_zip_candidate(src, dst, quality, scale, progress_cb=None):
    with zipfile.ZipFile(src, 'r') as zin:
        bad = zin.testzip()
        if bad: raise ValueError(f'Arsip dokumen rusak pada entri: {bad}')
        infos = zin.infolist()
        with zipfile.ZipFile(dst, 'w', allowZip64=True) as zout:
            for idx, info in enumerate(infos, 1):
                if info.is_dir(): zout.writestr(info, b'')
                elif media_entry(info.filename):
                    raw = zin.read(info)
                    try: new = transform_image(raw, Path(info.filename).suffix, quality, scale)
                    except Exception: new = raw
                    zout.writestr(info, new)
                else:
                    with zin.open(info, 'r') as fi, zout.open(info, 'w') as fo: shutil.copyfileobj(fi, fo, CHUNK)
                if progress_cb and (idx % 20 == 0 or idx == len(infos) or media_entry(info.filename)):
                    progress_cb(idx/max(1,len(infos))*100, f'Menyusun dokumen • {idx}/{len(infos)} bagian')


_PDF_CS_OK = ('DeviceRGB', 'DeviceGray', 'ICC', 'CalRGB', 'CalGray')


def pdf_image_plans(doc):
    """Gambar PDF yang aman dikompres (JPEG & Flate 8-bit RGB/gray), beserta DPI efektif terendah
    (dari penempatan terbesar — supaya hasil tetap tajam di mana pun gambar dipakai)."""
    plans = {}
    for page in doc:
        for im in page.get_images(full=True):
            xref = im[0]; w, h = im[2], im[3]
            pl = plans.setdefault(xref, {'xref': xref, 'smask': im[1], 'w': w, 'h': h, 'bpc': im[4], 'cs': str(im[5] or ''), 'filter': str(im[8] or '') if len(im) > 8 else '', 'dpi': None})
            try:
                dpis = [72 * math.sqrt(w * h / (r.width * r.height)) for r in page.get_image_rects(xref) if r.width > 1 and r.height > 1]
            except Exception: dpis = []
            if dpis: pl['dpi'] = min(dpis) if pl['dpi'] is None else min(pl['dpi'], min(dpis))
    out = []
    for pl in plans.values():
        xref = pl['xref']
        if pl['bpc'] != 8 or pl['filter'] not in ('DCTDecode', 'FlateDecode') or not any(k in pl['cs'] for k in _PDF_CS_OK): continue
        try:
            if doc.xref_get_key(xref, 'ImageMask')[1] == 'true' or doc.xref_get_key(xref, 'Mask')[0] != 'null' or doc.xref_get_key(xref, 'Decode')[0] != 'null': continue  # stensil / color-key / Decode (mis. CMYK terbalik): jangan disentuh
            if len(doc.xref_stream_raw(xref)) < 8192: continue  # terlalu kecil untuk berarti
        except Exception: continue
        out.append(pl)
    return out


def pdf_load_image(doc, pl):
    """Muat gambar PDF sebagai PIL ('L'/'RGB'). Kembalikan (gambar, keep_cs) atau None."""
    xref = pl['xref']
    if pl['filter'] == 'DCTDecode':
        im = Image.open(io.BytesIO(doc.xref_stream_raw(xref))); im.load(); keep = True  # stream asli (bukan hasil konversi extract_image) agar JPEG CMYK terdeteksi & dilewati
    else:
        pix = fitz.Pixmap(doc, xref)
        if pix.colorspace is None: return None
        n0 = pix.colorspace.n
        if n0 > 3: pix = fitz.Pixmap(fitz.csRGB, pix)
        if pix.alpha: pix = fitz.Pixmap(pix, 0)
        mode = 'L' if pix.n == 1 else 'RGB'
        im = Image.frombytes(mode, (pix.width, pix.height), bytes(pix.samples)) if pix.stride == pix.width * pix.n else Image.frombuffer(mode, (pix.width, pix.height), pix.samples, 'raw', mode, pix.stride, 1)
        keep = n0 == pix.n  # ruang warna asli (mis. ICC) boleh dipertahankan jika jumlah kanalnya sama
    return (im, keep) if im.mode in ('L', 'RGB') else None


def pdf_encode(img, pl, quality, dpi_target, raw_len):
    """Turunkan resolusi ke batas DPI (bila perlu) lalu simpan sebagai JPEG. None jika tidak cukup menghemat."""
    if pl['dpi'] and dpi_target and pl['dpi'] > dpi_target * 1.05:
        f = dpi_target / pl['dpi']; img = img.resize((max(8, round(img.width * f)), max(8, round(img.height * f))), Image.Resampling.LANCZOS)
    out = io.BytesIO(); img.save(out, 'JPEG', quality=quality, optimize=True, progressive=True, subsampling='4:2:0'); data = out.getvalue()
    return data if len(data) < (raw_len if pl['filter'] == 'DCTDecode' else raw_len * 0.9) else None  # ganti format Flate->JPEG hanya jika hemat >=10%


def replace_pdf_jpeg(doc, xref, data, set_cs=True):
    """Timpa stream gambar dengan JPEG di tempat (tanpa membuat salinan objek baru). SMask tidak disentuh."""
    with Image.open(io.BytesIO(data)) as im: w, h = im.size; cs = '/DeviceGray' if im.mode == 'L' else '/DeviceRGB'
    doc.update_stream(xref, data, compress=False)
    for key, val in (('Filter', '/DCTDecode'), ('Width', w), ('Height', h), ('BitsPerComponent', 8)) + ((('ColorSpace', cs),) if set_cs else ()):
        doc.xref_set_key(xref, key, str(val))
    for key in ('DecodeParms', 'Decode'): doc.xref_set_key(xref, key, 'null')


def make_pdf_candidate(src, dst, quality, scale, progress_cb=None, dpi=None):
    doc = fitz.open(src)
    if doc.needs_pass: doc.close(); raise ValueError('PDF dikunci password. Buka kuncinya dulu sebelum dikompres.')
    dpi = dpi or 300 * scale; plans = pdf_image_plans(doc)
    for idx, pl in enumerate(plans, 1):
        try:
            loaded = pdf_load_image(doc, pl)
            if loaded:
                img, keep = loaded; data = pdf_encode(img, pl, quality, dpi, len(doc.xref_stream_raw(pl['xref'])))
                if data: replace_pdf_jpeg(doc, pl['xref'], data, set_cs=not keep)
        except Exception: pass
        if progress_cb: progress_cb(idx / max(1, len(plans)) * 100, f'Mengoptimalkan gambar PDF • {idx}/{len(plans)}')
    doc.save(dst, garbage=4, deflate=True, clean=False); doc.close()


def create_candidate(src, dst, quality, scale, progress_cb, dpi=None):
    ext = Path(src).suffix.lower()
    if ext in ZIP_FORMATS: make_zip_candidate(src, dst, quality, scale, progress_cb)
    elif ext == '.pdf': make_pdf_candidate(src, dst, quality, scale, progress_cb, dpi)
    else: raise ValueError('Format file belum didukung.')


def optimize(src, dst, mode, preset, target_mb, progress_cb, log_cb):
    original = os.path.getsize(src); ext = Path(src).suffix.lower()
    if mode == 'preset':
        p = PRESETS[preset]; stages = [(p['quality'], p['scale'], p['dpi'])]
    else:
        if target_mb <= 0: raise ValueError('Target ukuran harus lebih besar dari 0 MB.')
        target = int(target_mb * 1024 * 1024)
        if target >= original:
            shutil.copy2(src, dst); return original, os.path.getsize(dst), 'Target lebih besar dari ukuran sumber; file disalin tanpa kompresi.', True
        # Keep document text/vector content untouched; progressively reduce embedded raster images.
        stages = [(q, sc, round(300 * sc)) for q, sc in ((90,1.00),(86,.96),(82,.92),(78,.88),(74,.84),(70,.80),(65,.75),(60,.70),(55,.65),(50,.60),(45,.55),(40,.50),(35,.45),(30,.40),(25,.35),(20,.30))]  # untuk PDF: batas dpi = 300 x skala
    best = None; best_size = None; best_desc = ''
    with tempfile.TemporaryDirectory(prefix='doc_compress_') as td:
        td = Path(td)
        for i, (q, scale, dpi) in enumerate(stages, 1):
            candidate = td / f'candidate_{i}{ext}'; res_txt = f'maks {dpi} dpi' if ext == '.pdf' else f'resolusi gambar {round(scale*100)}%'
            log_cb(f'Tahap {i}/{len(stages)} • JPEG quality {q} • {res_txt}')
            create_candidate(src, candidate, q, scale, lambda p, m, i=i: progress_cb(((i - 1) + p / 100) / len(stages) * 100, m), dpi)
            size = candidate.stat().st_size; log_cb(f'Hasil tahap {i}: {human_size(size)}')
            if mode == 'preset':
                best = candidate; best_size = size; best_desc = f'Preset {preset}: quality {q}, {res_txt}.'; break
            if best_size is None or (size <= target and (best_size > target or size > best_size)) or (best_size > target and size < best_size):
                best_size = size; best = td / 'best'; shutil.copy2(candidate, best)
                best_desc = f'Tahap terpilih: quality {q}, {res_txt}.'
            if size <= target:
                best_size = size; best = td / 'best'; shutil.copy2(candidate, best)
                best_desc = f'Target tercapai • quality {q}, {res_txt}.'
                break
        if best is None: raise RuntimeError('Gagal membuat file hasil.')
        if best_size >= original:
            return original, original, 'Hasil tidak lebih kecil dari file asli, jadi tidak disimpan. Coba tingkat kompresi yang lebih tinggi.', False
        shutil.copy2(best, dst)
    if mode == 'target' and best_size > target:
        best_desc += ' Target belum tercapai; hasil terkecil dari tahapan yang tersedia tetap lebih besar.'
    return original, os.path.getsize(dst), best_desc, True


def estimate_presets(src, callback):
    """Fast preview: estimate output by measuring embedded-image deltas, without rebuilding the document."""
    original = os.path.getsize(src)
    ext = Path(src).suffix.lower()
    deltas = {name: 0 for name in PRESETS}
    total = 0
    try:
        if ext in ZIP_FORMATS:
            with zipfile.ZipFile(src, 'r') as z:
                for info in z.infolist():
                    if not info.is_dir() and media_entry(info.filename):
                        raw = z.read(info)
                        total += 1
                        for name, cfg in PRESETS.items():
                            try:
                                new = transform_image(raw, Path(info.filename).suffix, cfg['quality'], cfg['scale'])
                                deltas[name] += max(0, len(raw)-len(new))
                            except Exception:
                                pass
        elif ext == '.pdf':
            doc = fitz.open(src); plans = pdf_image_plans(doc); total = len(plans)
            for pl in plans:
                try:
                    loaded = pdf_load_image(doc, pl)
                    if not loaded: continue
                    raw_len = len(doc.xref_stream_raw(pl['xref']))
                    for name, cfg in PRESETS.items():
                        data = pdf_encode(loaded[0], pl, cfg['quality'], cfg['dpi'], raw_len)
                        if data: deltas[name] += raw_len - len(data)
                except Exception:
                    pass
            doc.close()
        # ZIP/PDF overhead and duplicate image references are not fully modeled; present as estimate.
        callback({name: max(0, original-delta) for name,delta in deltas.items()}, total)
    except Exception as exc:
        callback({'error': str(exc)}, 0)


def short(text, n):
    return text if len(text) <= n else text[:n - 1] + '…'


# ───────────── Satu jendela untuk banyak file (menu klik kanan Explorer) ─────────────
# Explorer menjalankan satu proses per file terpilih. Proses pertama membuka port lokal (127.0.0.1) dan
# mengumpulkan file dari proses lain, supaya semua file muncul di satu jendela.
IPC_PORT = int(os.environ.get('DIC_IPC_PORT', '49733'))
ipc_inbox = queue.Queue()


def parse_args(argv):
    mode = 'combine' if '--combine' in argv else 'open'
    return [os.path.abspath(a) for a in argv if not a.startswith('--') and os.path.isfile(a)], mode


def ipc_send(payload, timeout=0.6):
    try:
        with socket.create_connection(('127.0.0.1', IPC_PORT), timeout=timeout) as c:
            c.sendall(json.dumps(payload).encode('utf-8') + b'\n'); c.settimeout(timeout)
            return c.recv(16).startswith(b'DIC-OK')   # jabat tangan: pastikan yang menjawab memang aplikasi ini
    except OSError: return False


def _ipc_serve(srv):
    while True:
        try: conn, _ = srv.accept()
        except OSError: return
        try:
            conn.settimeout(1.0); data = b''
            while not data.endswith(b'\n') and len(data) < 65536:
                chunk = conn.recv(4096)
                if not chunk: break
                data += chunk
            msg = json.loads(data.decode('utf-8'))
            if isinstance(msg, dict) and isinstance(msg.get('files'), list):
                conn.sendall(b'DIC-OK\n'); ipc_inbox.put({'files': [f for f in msg['files'] if isinstance(f, str)], 'mode': 'combine' if msg.get('mode') == 'combine' else 'open'})
        except Exception: pass
        finally: conn.close()


def ipc_bind():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if os.name != 'nt': srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)   # Linux/Mac: abaikan TIME_WAIT. Di Windows JANGAN (memungkinkan dua pendengar di port yang sama)
    try: srv.bind(('127.0.0.1', IPC_PORT)); srv.listen(16)
    except OSError: srv.close(); return None
    threading.Thread(target=_ipc_serve, args=(srv,), daemon=True).start(); return srv


def ipc_start(files, mode):
    """(server, diteruskan). Diteruskan=True: jendela lain sudah berjalan dan menerima file → proses ini cukup keluar."""
    for _ in range(12 if files else 1):
        if files and ipc_send({'files': files, 'mode': mode}): return None, True
        srv = ipc_bind()
        if srv: return srv, False
        if not files: break
        time.sleep(0.25)   # proses saudara mungkin baru saja membuka port; coba lagi
    return None, False


CTX_KEY = r'Software\Classes\SystemFileAssociations\.pdf\shell\KompressorGabung'


def ctx_command():
    if getattr(sys, 'frozen', False): return f'"{sys.executable}" --combine "%1"'
    py = Path(sys.executable); pyw = py.with_name('pythonw.exe')
    return f'"{pyw if pyw.exists() else py}" "{Path(__file__).resolve()}" --combine "%1"'


def ctx_installed():
    if os.name != 'nt': return False
    import winreg
    try: winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, CTX_KEY)); return True
    except OSError: return False


def ctx_current():
    """Perintah yang tersimpan di registry ('' bila belum terpasang)."""
    if os.name != 'nt': return ''
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CTX_KEY + r'\command') as k: return winreg.QueryValueEx(k, '')[0]
    except OSError: return ''


def ctx_install():
    import winreg
    icon = f'"{sys.executable}",0' if getattr(sys, 'frozen', False) else (T.ICON_PATH if os.path.exists(T.ICON_PATH) else sys.executable)
    # 'Document' = Explorer menjalankan satu proses per file terpilih (bekerja untuk berapa pun file); semuanya dikumpulkan jadi satu jendela lewat IPC di atas.
    # (Model 'Player' hanya meneruskan satu path lewat "%1" pada sebagian versi Windows, sehingga menu tampak "tidak berfungsi".)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CTX_KEY) as k:
        winreg.SetValueEx(k, '', 0, winreg.REG_SZ, 'Gabung PDF lalu kompres'); winreg.SetValueEx(k, 'MultiSelectModel', 0, winreg.REG_SZ, 'Document'); winreg.SetValueEx(k, 'Icon', 0, winreg.REG_SZ, icon)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CTX_KEY + r'\command') as k: winreg.SetValueEx(k, '', 0, winreg.REG_SZ, ctx_command())


def ctx_uninstall():
    import winreg
    for key in (CTX_KEY + r'\command', CTX_KEY):
        try: winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except OSError: pass


SETTINGS_PATH = Path.home() / '.document_image_compressor.json'


class App(ctk.CTk, _DndBase):
    def __init__(self):
        super().__init__()
        if DND_OK:
            try: self.TkdndVersion = TkinterDnD._require(self)
            except Exception: globals()['DND_OK'] = False
        ctk.set_default_color_theme('green')
        self.title('Document Image Compressor'); self.geometry('1100x820'); self.minsize(940, 700); self.configure(fg_color=T.BG); T.set_icon(self)
        self.events = queue.Queue(); self.busy = False; self.estimate_token = 0; self.page_key = 'compress'; self.last_dst = ''
        self.files = []; self.out_dir = ''; self.cancel_ev = threading.Event(); self.output_var = ctk.StringVar()
        try: st = json.loads(SETTINGS_PATH.read_text(encoding='utf-8'))
        except Exception: st = {}
        self.theme_mode = T.set_mode('dark' if st.get('mode') == 'dark' else 'light')
        self.last_dir = st.get('last_dir', '') if os.path.isdir(st.get('last_dir', '')) else ''; self.choice = 'Hihu'; self.ctx_asked = bool(st.get('ctx_asked'))
        self.target_var = ctk.StringVar(value=str(st.get('target', '78')))
        self.mode_var = ctk.StringVar(value='preset'); self.preset_var = ctk.StringVar(value='Hihu')
        self.est_labels = {}; self.cards = {}; self.pend_files = []; self.pend_mode = 'open'; self.flush_id = None; self.flush_retry = False
        self._build(); self.show_page('compress'); self.select(self._migrate(st.get('choice'))); self.refresh_start()
        self.after(200, self.poll); self.protocol('WM_DELETE_WINDOW', self.on_close); self.after(400, self.setup_dnd); self.after(1200, self.ctx_startup)

    # ── Kerangka: nav atas + dua halaman ──
    def _build(self):
        nav = ctk.CTkFrame(self, fg_color=T.BG, corner_radius=0, height=68); nav.pack(fill='x'); nav.pack_propagate(False)
        brand = ctk.CTkFrame(nav, fg_color='transparent'); brand.pack(side='left', padx=(24, 0))
        hdr = T.header_image(46)   # gambar 'push': tumpukan halaman merah, orang hitam
        if hdr: ctk.CTkLabel(brand, text='', image=hdr).pack(side='left')
        ctk.CTkLabel(brand, text='Kompres?', font=T.font(22, 'bold'), text_color=T.RED).pack(side='left', padx=(12, 0))
        seg = ctk.CTkFrame(nav, fg_color=T.SURFACE, corner_radius=24); seg.place(relx=.5, rely=.5, anchor='center')
        self.nav_btns = {}
        for key, label in (('compress', 'Kompres'), ('editor', 'Editor PDF')):
            b = ctk.CTkButton(seg, text=label, width=112, height=38, corner_radius=19, font=T.font(13, 'bold'), command=lambda k=key: self.show_page(k))
            b.pack(side='left', padx=(14, 4) if key == 'compress' else (4, 14), pady=4); self.nav_btns[key] = b
        self.gear_btn = T.pill(nav, '⚙', self.gear_menu, 'soft', height=40, width=44, size=17); self.gear_btn.pack(side='right', padx=(6, 24))
        self.mode_btn = T.pill(nav, '☀' if self.theme_mode == 'dark' else '☾', self.toggle_mode, 'soft', height=40, width=44, size=16); self.mode_btn.pack(side='right')
        ctk.CTkFrame(self, height=1, fg_color=T.LINE, corner_radius=0).pack(fill='x')
        foot = ctk.CTkFrame(self, fg_color=T.BG, corner_radius=0, height=30); foot.pack(side='bottom', fill='x'); foot.pack_propagate(False)   # footer (dipasang sebelum body supaya selalu di dasar jendela)
        ctk.CTkFrame(foot, height=1, fg_color=T.LINE, corner_radius=0).pack(fill='x', side='top')
        ctk.CTkLabel(foot, text='Markom Elitech (C) 2026', font=T.font(11), text_color=T.MUTED).pack(expand=True)
        self.body = ctk.CTkFrame(self, fg_color=T.BG, corner_radius=0); self.body.pack(fill='both', expand=True)
        self.editor = PDFEditor(self.body, self)
        self.compress_page = ctk.CTkFrame(self.body, fg_color=T.BG, corner_radius=0)
        self._build_compress(self.compress_page)

    def gear_menu(self):
        ed = self.editor; m = tk.Menu(self, tearoff=0, bg=T.c(T.BG), fg=T.c(T.INK), activebackground=T.c(T.SURFACE_H), activeforeground=T.c(T.INK), bd=0, relief='flat', font=(T.FONT, 10))
        usable = self.page_key == 'editor' and ed.doc is not None
        for label, cmd in ed.menu_items():
            if label is None: m.add_separator()
            else: m.add_command(label=label, command=cmd, state='normal' if usable else 'disabled')
        if os.name == 'nt':
            m.add_separator(); m.add_command(label='Menu klik kanan Explorer…', command=self.open_ctx_dialog)
        b = self.gear_btn
        try: m.tk_popup(b.winfo_rootx() - 150, b.winfo_rooty() + b.winfo_height() + 4)
        finally: m.grab_release()

    def toggle_mode(self):
        self.theme_mode = T.set_mode('light' if self.theme_mode == 'dark' else 'dark')
        self.mode_btn.configure(text='☀' if self.theme_mode == 'dark' else '☾')
        self.configure(fg_color=T.BG); self.editor.retheme(); self.save_settings()

    def show_page(self, key):
        self.page_key = key
        (self.compress_page if key == 'editor' else self.editor).pack_forget()
        (self.editor if key == 'editor' else self.compress_page).pack(fill='both', expand=True)
        for k, b in self.nav_btns.items():
            on = k == key
            b.configure(fg_color=T.INK if on else 'transparent', hover_color=T.INK if on else T.SURFACE_H, text_color=T.ONINK if on else T.INK)

    # ── Halaman Kompres ──
    def _build_compress(self, page):
        self.column = col = ctk.CTkFrame(page, fg_color='transparent'); col.pack(fill='both', expand=True, padx=40, pady=(30, 24))
        page.bind('<Configure>', lambda e: self.column.pack_configure(padx=max(32, (e.width - 880) // 2)))
        ctk.CTkLabel(col, text='Perkecil ukuran dokumen', font=T.font(30, 'bold'), text_color=T.INK).pack(anchor='w')
        ctk.CTkLabel(col, text='Yang dikompres hanya gambar di dalam dokumen. Teks dan tata letak tetap utuh.', font=T.font(13), text_color=T.MUTED).pack(anchor='w', pady=(4, 20))

        # Dropzone: dua keadaan (kosong / file terpilih)
        self.zone = ctk.CTkFrame(col, fg_color=T.SURFACE, corner_radius=28, height=220); self.zone.pack(fill='x'); self.zone.pack_propagate(False)
        self.zone_empty = ctk.CTkFrame(self.zone, fg_color='transparent')
        badge = ctk.CTkFrame(self.zone_empty, width=56, height=56, corner_radius=28, fg_color=T.RED); badge.pack()
        ctk.CTkLabel(badge, text='↑', font=T.font(26, 'bold'), text_color='#FFFFFF').place(relx=.5, rely=.5, anchor='center')
        ctk.CTkLabel(self.zone_empty, text='Seret & lepas dokumen ke sini', font=T.font(18, 'bold'), text_color=T.INK).pack(pady=(14, 2))
        ctk.CTkLabel(self.zone_empty, text='XLSX · XLSM · DOCX · PPTX · ODT · ODS · ODP · PDF', font=T.font(11), text_color=T.MUTED).pack()
        T.pill(self.zone_empty, 'Pilih file', self.pick_input, 'dark', height=42, width=140, size=13).pack(pady=(16, 0))

        self.zone_file = ctk.CTkFrame(self.zone, fg_color='transparent')
        ebox = ctk.CTkFrame(self.zone_file, width=64, height=64, corner_radius=18, fg_color=T.BG); ebox.pack(side='left')
        self.ext_lbl = ctk.CTkLabel(ebox, text='', font=T.font(14, 'bold'), text_color=T.RED); self.ext_lbl.place(relx=.5, rely=.5, anchor='center')
        info = ctk.CTkFrame(self.zone_file, fg_color='transparent'); info.pack(side='left', padx=16)
        self.name_lbl = ctk.CTkLabel(info, text='', font=T.font(16, 'bold'), text_color=T.INK, anchor='w'); self.name_lbl.pack(anchor='w')
        self.size_lbl = ctk.CTkLabel(info, text='', font=T.font(12), text_color=T.MUTED, anchor='w'); self.size_lbl.pack(anchor='w')
        btns = ctk.CTkFrame(self.zone_file, fg_color='transparent'); btns.pack(side='right')
        self.edit_btn = T.pill(btns, 'Buka di Editor', self.open_editor, 'soft', height=38, width=130, fg_color=T.BG)
        self.replace_btn = T.pill(btns, 'Ganti', self.pick_input, 'dark', height=38, width=84); self.replace_btn.pack(side='left', padx=4)
        T.pill(btns, '✕', self.clear_input, 'ghost', height=38, width=38).pack(side='left')
        self.show_zone(False)

        # Pilihan kompresi
        head = ctk.CTkFrame(col, fg_color='transparent'); head.pack(fill='x', pady=(28, 10))
        ctk.CTkLabel(head, text='Tingkat kompresi', font=T.font(18, 'bold'), text_color=T.INK).pack(side='left')
        self.est_note = ctk.CTkLabel(head, text='', font=T.font(11), text_color=T.MUTED); self.est_note.pack(side='right')
        grid = ctk.CTkFrame(col, fg_color='transparent'); grid.pack(fill='x')
        for i in range(4): grid.grid_columnconfigure(i, weight=1, uniform='c')
        for i, name in enumerate(PRESETS):
            card = self._card(grid, i, name)
            ctk.CTkLabel(card, text=name, font=T.font(17, 'bold'), text_color=T.INK, anchor='w').pack(anchor='w', padx=18, pady=(16, 2))
            ctk.CTkLabel(card, text=PRESETS[name]['desc'], font=T.font(11), text_color=T.MUTED, wraplength=150, justify='left', anchor='w').pack(anchor='w', padx=18)
            lbl = ctk.CTkLabel(card, text='—', font=T.font(20, 'bold'), text_color=T.INK, anchor='w'); lbl.pack(side='bottom', anchor='w', padx=18, pady=(0, 14))
            ctk.CTkLabel(card, text='Perkiraan hasil', font=T.font(10), text_color=T.MUTED, anchor='w').pack(side='bottom', anchor='w', padx=18)
            self.est_labels[name] = lbl
            self._bind_select(card, name)
        card = self._card(grid, 3, 'Karepe dewe')
        ctk.CTkLabel(card, text='Karepe dewe', font=T.font(17, 'bold'), text_color=T.INK, anchor='w').pack(anchor='w', padx=18, pady=(16, 2))
        self.target_desc = ctk.CTkLabel(card, text='Kejar ukuran akhir tertentu', font=T.font(11), text_color=T.MUTED, wraplength=150, justify='left', anchor='w'); self.target_desc.pack(anchor='w', padx=18)
        line = ctk.CTkFrame(card, fg_color='transparent'); line.pack(side='bottom', anchor='w', padx=18, pady=(0, 14))
        self.target_entry = ctk.CTkEntry(line, textvariable=self.target_var, width=84, height=38, corner_radius=19, border_color=T.LINE, fg_color=T.BG, justify='center', font=T.font(15, 'bold'))
        self.target_entry.pack(side='left')
        ctk.CTkLabel(line, text='MB', font=T.font(13, 'bold'), text_color=T.INK).pack(side='left', padx=8)
        self._bind_select(card, 'Karepe dewe')

        # Aksi
        actions = ctk.CTkFrame(col, fg_color='transparent'); actions.pack(fill='x', pady=(24, 0))
        self.start_btn = T.pill(actions, 'Kompres dokumen', self.on_action, 'primary', height=56, size=15); self.start_btn.pack(fill='x')
        meta = ctk.CTkFrame(actions, fg_color='transparent'); meta.pack(fill='x', pady=(10, 0))
        self.out_lbl = ctk.CTkLabel(meta, text='', font=T.font(11), text_color=T.MUTED); self.out_lbl.pack(side='left')
        self.out_btn = T.pill(meta, 'Ubah', self.pick_output, 'ghost', height=26, width=52, size=11)
        self.status = ctk.CTkLabel(meta, text='', font=T.font(11), text_color=T.MUTED); self.status.pack(side='right')
        self.progress = ctk.CTkProgressBar(actions, height=6, corner_radius=3, fg_color=T.SURFACE, progress_color=T.RED); self.progress.set(0)

        # Hasil
        self.result = ctk.CTkFrame(col, fg_color=T.SURFACE, corner_radius=24)
        rl = ctk.CTkFrame(self.result, fg_color='transparent'); rl.pack(side='left', padx=24, pady=18)
        self.res_title = ctk.CTkLabel(rl, text='', font=T.font(20, 'bold'), text_color=T.INK, anchor='w'); self.res_title.pack(anchor='w')
        self.res_sub = ctk.CTkLabel(rl, text='', font=T.font(12), text_color=T.MUTED, anchor='w', justify='left', wraplength=520); self.res_sub.pack(anchor='w', pady=(2, 0))
        rr = ctk.CTkFrame(self.result, fg_color='transparent'); rr.pack(side='right', padx=20)
        self.show_btn = T.pill(rr, 'Tampilkan file', self.open_folder, 'dark', height=40, width=130); self.show_btn.pack(side='left', padx=4)
        T.pill(rr, '✕', self.hide_result, 'ghost', height=40, width=40).pack(side='left')

    def _card(self, parent, col, name):
        card = ctk.CTkFrame(parent, fg_color=T.SURFACE, corner_radius=24, border_width=2, border_color=T.SURFACE, height=172)
        card.grid(row=0, column=col, sticky='nsew', padx=(0 if col == 0 else 6, 0 if col == 3 else 6)); card.pack_propagate(False)
        self.cards[name] = card
        return card

    def _bind_select(self, w, name):
        try: w.bind('<Button-1>', lambda e, n=name: self.select(n), add='+')
        except Exception: pass
        for c in w.winfo_children(): self._bind_select(c, name)

    @staticmethod
    def _migrate(name):
        name = {'Ringan': 'Meh', 'Seimbang': 'Hihu', 'Maksimal': 'Josjis', 'Target': 'Karepe dewe'}.get(name, name)
        return name if name in (*PRESETS, 'Karepe dewe') else 'Hihu'

    def save_settings(self):
        try: SETTINGS_PATH.write_text(json.dumps({'choice': self.choice, 'target': self.target_var.get(), 'last_dir': self.last_dir, 'ctx_asked': self.ctx_asked, 'mode': self.theme_mode}), encoding='utf-8')
        except Exception: pass

    def select(self, name):
        self.choice = name
        if name == 'Karepe dewe': self.mode_var.set('target')
        else: self.mode_var.set('preset'); self.preset_var.set(name)
        for n, card in self.cards.items():
            on = n == name
            card.configure(fg_color=T.BG if on else T.SURFACE, border_color=T.INK if on else T.SURFACE)
        self.save_settings()

    def show_zone(self, has_file):
        if has_file:
            self.zone_empty.place_forget(); self.zone_file.pack(fill='both', expand=True, padx=26); self.zone.configure(height=124)
        else:
            self.zone_file.pack_forget(); self.zone_empty.place(relx=.5, rely=.5, anchor='center'); self.zone.configure(height=220)

    def refresh_start(self):
        n = len(self.files)
        if self.busy:
            cancelling = self.cancel_ev.is_set()
            self.start_btn.configure(state='disabled' if cancelling else 'normal', fg_color=T.INK, hover_color=T.INK_H, text_color=T.ONINK, text='Membatalkan…' if cancelling else 'Batalkan')
        else:
            self.start_btn.configure(state='normal' if n else 'disabled', fg_color=T.RED if n else T.DISABLED_BG, hover_color=T.RED_H,
                                     text=f'Kompres {n} file' if n > 1 else 'Kompres dokumen')
        if n == 1:
            self.out_lbl.configure(text='Disimpan sebagai  ' + short(Path(self.output_var.get()).name, 52))
            self.out_btn.configure(text='Ubah', width=52, command=self.pick_output); self.out_btn.pack(side='left', padx=4)
        elif n > 1:
            self.out_lbl.configure(text='Disimpan di  ' + (short(self.out_dir, 40) if self.out_dir else 'folder file asal') + '  (akhiran _compressed)')
            self.out_btn.configure(text='Ubah folder', width=92, command=self.pick_folder); self.out_btn.pack(side='left', padx=4)
        else:
            self.out_lbl.configure(text=''); self.out_btn.pack_forget()

    def hide_result(self): self.result.pack_forget()

    def show_result(self, results, cancelled=False):
        done = [r for r in results if r['status'] == 'ok']; skip = [r for r in results if r['status'] == 'skip']; fail = [r for r in results if r['status'] == 'fail']
        old = sum(r['old'] for r in done); new = sum(r['new'] for r in done); head = 'Dibatalkan' if cancelled else 'Selesai'
        lines = []
        if done:
            saved = max(0, old - new); pct = round(saved / old * 100) if old else 0
            title = f'{head} · hemat {human_size(saved)} ({pct}%)'
            lines.append(f'{human_size(old)}  →  {human_size(new)}' + (f'  ·  {len(done)} file' if len(results) > 1 else ''))
            if len(results) == 1: lines.append(done[0]['note'])
        elif cancelled: title = 'Dibatalkan'
        elif skip: title = 'Tidak bisa diperkecil lagi'
        else: title = 'Gagal'
        if skip: lines.append(skip[0]['note'] if len(results) == 1 else f'{len(skip)} file tidak lebih kecil dari aslinya, jadi tidak disimpan.')
        if fail: lines.append(f'{len(fail)} file gagal: ' + ', '.join(short(Path(r['src']).name, 30) for r in fail[:2]) + (f' — {fail[0]["note"]}' if len(fail) == 1 else ''))
        self.last_dst = done[-1]['dst'] if done else ''; self.last_count = len(done)
        self.res_title.configure(text=title); self.res_sub.configure(text='\n'.join(l for l in lines if l))
        if done: self.show_btn.configure(text='Tampilkan file' if len(done) == 1 else 'Buka folder'); self.show_btn.pack(side='left', padx=4, before=self.show_btn.master.winfo_children()[-1])
        else: self.show_btn.pack_forget()
        self.result.pack(fill='x', pady=(18, 0))

    def open_folder(self):
        import subprocess
        if not self.last_dst: return
        d = os.path.normpath(self.last_dst)
        try:
            if os.name == 'nt': subprocess.Popen(['explorer', '/select,', d] if self.last_count == 1 else ['explorer', os.path.dirname(d)])
            else: subprocess.Popen(['xdg-open', os.path.dirname(d)])
        except Exception: pass

    # ── Navigasi / drag & drop ──
    def open_editor(self):
        self.show_page('editor'); self.update_idletasks()
        if len(self.files) == 1 and self.files[0].lower().endswith('.pdf') and os.path.isfile(self.files[0]): self.editor.open_checked(self.files[0])

    def on_close(self):
        if self.editor.confirm_discard(): self.cancel_ev.set(); self.save_settings(); self.destroy()

    def setup_dnd(self):
        if not DND_OK: return
        def reg(w):
            try: w.drop_target_register(DND_FILES); w.dnd_bind('<<Drop>>', self.on_drop)
            except Exception: pass
            for c in w.winfo_children(): reg(c)
        reg(self)

    def expand_paths(self, raw):
        """File langsung + isi folder (satu tingkat; lewati file sementara Office dan hasil _compressed)."""
        files = []
        for p in raw:
            if os.path.isdir(p):
                try:
                    files += sorted(os.path.join(p, x) for x in os.listdir(p) if os.path.isfile(os.path.join(p, x)) and Path(x).suffix.lower() in SUPPORTED
                                    and not Path(x).stem.endswith('_compressed') and not x.startswith('~$'))
                except OSError: pass
            elif os.path.isfile(p): files.append(p)
        return list(dict.fromkeys(files))

    def on_drop(self, event):
        files = self.expand_paths(self.tk.splitlist(event.data))
        if not files: return
        if self.page_key == 'editor': self.editor.handle_drop(files); return
        if self.busy: return
        ok = [f for f in files if Path(f).suffix.lower() in SUPPORTED]
        if not ok: messagebox.showwarning('Format tidak didukung', 'Format yang didukung: ' + ', '.join(sorted(SUPPORTED))); return
        self.load_files(ok)
        if len(ok) < len(files): self.status.configure(text=f'{len(files) - len(ok)} file dilewati (format tidak didukung).')

    # ── Dari Editor / Explorer ke halaman Kompres ──
    def bring_front(self):
        try: self.deiconify(); self.lift(); self.attributes('-topmost', True); self.after(400, lambda: self.attributes('-topmost', False)); self.focus_force()
        except Exception: pass

    def send_to_compress(self, path, note=''):
        """Pindah ke halaman Kompres dengan file ini sebagai objek kompres."""
        self.show_page('compress'); self.load_files([path])
        if note: self.status.configure(text=note)

    def queue_args(self, files, mode):
        """Kumpulkan file dari beberapa proses (Explorer menjalankan satu proses per file), lalu proses sekaligus setelah jeda singkat."""
        self.bring_front()
        if mode == 'combine': self.pend_mode = 'combine'
        for f in files:
            if f not in self.pend_files: self.pend_files.append(f)
        if self.flush_id: self.after_cancel(self.flush_id)
        self.flush_id = self.after(1500 if mode == 'combine' else 300, self.flush_pending)

    def flush_pending(self):
        self.flush_id = None; files, mode = self.pend_files, self.pend_mode; self.pend_files = []; self.pend_mode = 'open'
        if not files: return
        if self.busy: messagebox.showinfo('Sedang memproses', 'Tunggu proses kompresi yang berjalan selesai dulu.'); return
        if mode == 'combine':
            pdfs = sorted([f for f in files if f.lower().endswith('.pdf')], key=natural_key)   # urutan nama (A→Z), seperti tampilan Explorer
            if len(pdfs) < 2:
                if not self.flush_retry:   # proses Explorer lain bisa telat tiba (komputer lambat): tunggu sekali lagi sebelum menyerah
                    self.flush_retry = True; self.pend_files, self.pend_mode = files, 'combine'; self.status.configure(text='Menunggu file PDF lainnya…'); self.flush_id = self.after(3000, self.flush_pending); return
                self.flush_retry = False; self.status.configure(text=''); messagebox.showinfo('Gabung PDF', 'Pilih minimal 2 file PDF untuk digabung.'); return
            self.flush_retry = False; self.combine_and_load(pdfs)
        else: self.show_page('compress'); self.load_files(files)

    def combine_and_load(self, pdfs):
        self.show_page('compress'); self.status.configure(text=f'Menggabungkan {len(pdfs)} PDF…'); first = Path(pdfs[0])
        def work():
            try:
                for folder in (first.parent, Path.home()):   # folder sumber dulu; kalau tidak bisa ditulis, folder pengguna
                    try:
                        dst = unique_path(folder, first.stem + '_gabungan', '.pdf'); pages, skipped = combine_pdfs(pdfs, dst)
                        self.events.put(('combined', str(dst), len(pdfs), pages, skipped, None)); return
                    except OSError: continue
                raise OSError('Tidak bisa menyimpan hasil gabungan.')
            except Exception as e: self.events.put(('combined', '', 0, 0, [], str(e)))
        threading.Thread(target=work, daemon=True).start()

    def ctx_startup(self):
        """Windows: perbarui menu klik kanan bila lokasi aplikasi berubah; tawarkan pemasangan satu kali saja."""
        if os.name != 'nt' or self.pend_files or self.flush_id or self.busy: return
        try:
            if ctx_installed():
                if ctx_current() != ctx_command(): ctx_install()
                return
            if self.ctx_asked: return
            self.ctx_asked = True; self.save_settings()
            r = ask_choice(self, 'Menu klik kanan Explorer', 'Mau ditambahkan menu "Gabung PDF lalu kompres" di klik kanan Explorer?\n\nPilih 2 PDF atau lebih → klik kanan → (Windows 11: Tampilkan opsi lainnya) → Gabung PDF lalu kompres.', [('Pasang', 'yes', 'primary'), ('Nanti saja', None, 'soft')])
            if r == 'yes': ctx_install(); messagebox.showinfo('Menu klik kanan', 'Terpasang. Coba klik kanan 2 file PDF di Explorer.')
        except Exception: pass

    def open_ctx_dialog(self):
        on = ctx_installed()
        msg = ('Menu "Gabung PDF lalu kompres" sudah terpasang di klik kanan Explorer.' if on else 'Pasang menu klik kanan di Explorer.') + (
            '\n\nCara pakai: pilih 2 PDF atau lebih → klik kanan → (Windows 11: Tampilkan opsi lainnya) → Gabung PDF lalu kompres. '
            'PDF digabung urut nama file, lalu langsung siap dikompres.\n\nJangan pindahkan folder aplikasi setelah dipasang; kalau dipindah, pasang ulang.')
        r = ask_choice(self, 'Menu klik kanan Explorer', msg, [('Hapus menu' if on else 'Pasang', 'toggle', 'primary'), ('Tutup', None, 'soft')])
        if r != 'toggle': return
        try:
            (ctx_uninstall if on else ctx_install)()
            messagebox.showinfo('Menu klik kanan', 'Menu dihapus.' if on else 'Terpasang. Coba klik kanan 2 file PDF di Explorer.')
        except Exception as e: messagebox.showerror('Menu klik kanan', f'Gagal: {e}')

    # ── File ──
    def pick_input(self):
        paths = filedialog.askopenfilenames(initialdir=self.last_dir or None, filetypes=[('Dokumen didukung', '*.xlsx *.xlsm *.docx *.pptx *.odt *.ods *.odp *.pdf'), ('Semua file', '*.*')])
        if paths: self.load_files(list(paths))

    def load_files(self, paths):
        paths = [p for p in paths if os.path.isfile(p)]
        if not paths: return
        self.hide_result(); self.status.configure(text=''); self.files = paths; self.out_dir = ''; n = len(paths); self.last_dir = os.path.dirname(paths[0])
        if n == 1:
            p = Path(paths[0]); ext = p.suffix.upper().lstrip('.'); self.output_var.set(str(p.with_name(p.stem + '_compressed' + p.suffix)))
            self.ext_lbl.configure(text=ext[:4]); self.name_lbl.configure(text=short(p.name, 50)); self.size_lbl.configure(text=f'{human_size(os.path.getsize(paths[0]))}  ·  {ext}')
        else:
            exts = sorted({Path(x).suffix.upper().lstrip('.') for x in paths}); self.output_var.set('')
            self.ext_lbl.configure(text=str(n)); self.name_lbl.configure(text=f'{n} file dipilih')
            self.size_lbl.configure(text=f'{human_size(sum(os.path.getsize(x) for x in paths))}  ·  ' + ' / '.join(exts[:4]))
        self.edit_btn.pack_forget()
        if n == 1 and paths[0].lower().endswith('.pdf'): self.edit_btn.pack(side='left', padx=4, before=self.replace_btn)
        self.target_desc.configure(text='Ukuran akhir tiap file' if n > 1 else 'Kejar ukuran akhir tertentu')
        self.show_zone(True)
        for lbl in self.est_labels.values(): lbl.configure(text='Menghitung…')
        self.est_note.configure(text='Menghitung estimasi…')
        self.estimate_token += 1
        threading.Thread(target=self.estimate_many, args=(list(paths), self.estimate_token), daemon=True).start()
        self.refresh_start()

    def estimate_many(self, files, token):
        total = {name: 0 for name in PRESETS}; count = 0; failed = 0
        for f in files:
            if token != self.estimate_token: return
            box = {}; estimate_presets(f, lambda d, c: box.update(d=d, c=c)); d = box.get('d', {'error': 'x'})
            if 'error' in d:
                failed += 1; orig = os.path.getsize(f)
                for name in total: total[name] += orig
            else:
                for name in total: total[name] += d[name]
                count += box.get('c', 0)
        self.events.put(('estimate', token, total, count, failed))

    def clear_input(self):
        if self.busy: return
        self.estimate_token += 1; self.files = []; self.out_dir = ''; self.output_var.set(''); self.hide_result(); self.status.configure(text='')
        self.target_desc.configure(text='Kejar ukuran akhir tertentu')
        for lbl in self.est_labels.values(): lbl.configure(text='—')
        self.est_note.configure(text=''); self.show_zone(False); self.refresh_start()

    def pick_output(self):
        if not self.files: return
        ext = Path(self.files[0]).suffix
        path = filedialog.asksaveasfilename(defaultextension=ext, initialfile=Path(self.output_var.get() or ('hasil' + ext)).name, filetypes=[('File sesuai sumber', f'*{ext}')])
        if path: self.output_var.set(path); self.refresh_start()

    def pick_folder(self):
        d = filedialog.askdirectory(title='Folder untuk menyimpan hasil', initialdir=self.last_dir or None)
        if d: self.out_dir = d; self.refresh_start()

    # ── Proses ──
    def plan_outputs(self, files):
        srcs = {os.path.normcase(os.path.abspath(f)) for f in files}
        if len(files) == 1:
            src = files[0]; dst = self.output_var.get().strip()
            if not dst or os.path.normcase(os.path.abspath(dst)) in srcs: messagebox.showwarning('Output tidak valid', 'Pilih lokasi output yang berbeda dari file sumber.'); return None
            if Path(dst).suffix.lower() != Path(src).suffix.lower(): messagebox.showwarning('Format tidak sesuai', 'Ekstensi output harus sama dengan file sumber.'); return None
            return [(src, dst)]
        plan = []; used = set()
        for src in files:
            p = Path(src); folder = Path(self.out_dir) if self.out_dir else p.parent
            dst = folder / (p.stem + '_compressed' + p.suffix); k = 2
            while os.path.normcase(os.path.abspath(dst)) in used | srcs: dst = folder / f'{p.stem}_compressed ({k}){p.suffix}'; k += 1
            used.add(os.path.normcase(os.path.abspath(dst))); plan.append((src, str(dst)))
        return plan

    def on_action(self):
        if self.busy:
            self.cancel_ev.set(); self.status.configure(text='Membatalkan…'); self.refresh_start()
        else: self.start()

    def start(self):
        if self.busy: return
        files = [f for f in self.files if os.path.isfile(f)]
        if not files: messagebox.showwarning('File belum dipilih', 'Pilih file sumber terlebih dahulu.'); return
        target = 0
        if self.mode_var.get() == 'target':
            try: target = float(self.target_var.get().replace(',', '.'))
            except ValueError: target = 0
            if target <= 0: messagebox.showwarning('Target tidak valid', 'Masukkan target ukuran dalam MB, misalnya 78.'); return
        plan = self.plan_outputs(files)
        if plan is None: return
        existing = [d for _, d in plan if os.path.exists(d)]
        if existing:
            names = '\n'.join('• ' + Path(d).name for d in existing[:5]) + ('\n…' if len(existing) > 5 else '')
            if not messagebox.askyesno('File hasil sudah ada', f'{len(existing)} file berikut akan ditimpa:\n\n{names}\n\nLanjutkan?'): return
        self.save_settings(); self.busy = True; self.cancel_ev.clear(); self.hide_result(); self.refresh_start(); self.progress.set(0); self.progress.pack(fill='x', pady=(12, 0)); self.status.configure(text='Memulai…')
        threading.Thread(target=self.worker, args=(plan, self.mode_var.get(), self.preset_var.get(), target), daemon=True).start()

    def worker(self, plan, mode, preset, target):
        results = []; n = len(plan)
        def callbacks(i):
            tag = f'File {i + 1}/{n} · ' if n > 1 else ''
            def pcb(p, m):
                if self.cancel_ev.is_set(): raise Cancelled()
                self.events.put(('progress', (i + p / 100) / n * 100, tag + m))
            def lcb(m):
                if self.cancel_ev.is_set(): raise Cancelled()
                self.events.put(('log', tag + m))
            return pcb, lcb
        try:
            for i, (src, dst) in enumerate(plan):
                pcb, lcb = callbacks(i)
                try:
                    old, new, note, written = optimize(src, dst, mode, preset, target, pcb, lcb)
                    results.append({'src': src, 'dst': dst, 'old': old, 'new': new, 'note': note, 'status': 'ok' if written else 'skip'})
                except Exception as e:
                    results.append({'src': src, 'dst': dst, 'old': 0, 'new': 0, 'note': str(e), 'status': 'fail'})
            self.events.put(('done', results))
        except Cancelled:
            self.events.put(('cancelled', results))

    def finish(self):
        self.busy = False; self.progress.pack_forget(); self.status.configure(text=''); self.refresh_start()

    def poll(self):
        try:
            while True: m = ipc_inbox.get_nowait(); self.queue_args(m['files'], m['mode'])
        except queue.Empty: pass
        try:
            while True:
                item = self.events.get_nowait()
                if item[0] == 'combined':
                    _, dst, n, pages, skipped, err = item
                    if err: self.status.configure(text=''); messagebox.showerror('Gagal menggabung', err)
                    else: self.send_to_compress(dst, f'Digabung dari {n} PDF · {pages} halaman' + (f' · {len(skipped)} file dilewati' if skipped else '') + '  →  siap dikompres')
                elif item[0] == 'estimate':
                    _, token, data, count, failed = item
                    if token == self.estimate_token:
                        if failed and failed == len(self.files):
                            for lbl in self.est_labels.values(): lbl.configure(text='Gagal')
                            self.est_note.configure(text='Estimasi gagal dihitung')
                        else:
                            for name, lbl in self.est_labels.items(): lbl.configure(text=human_size(data[name]))
                            note = f'{count} gambar ditemukan · estimasi bisa sedikit berbeda' if count else 'Tidak ada gambar yang bisa dikompres'
                            self.est_note.configure(text=note + (f' · {failed} file gagal dihitung' if failed else ''))
                elif item[0] == 'progress':
                    if self.busy: self.progress.set(min(1, item[1] / 100))
                    if self.busy and item[2] and not self.cancel_ev.is_set(): self.status.configure(text=item[2])
                elif item[0] == 'log':
                    if self.busy and not self.cancel_ev.is_set(): self.status.configure(text=item[1])
                elif item[0] == 'done':
                    results = item[1]; self.finish()
                    if len(results) == 1 and results[0]['status'] == 'fail': messagebox.showerror('Kompresi gagal', results[0]['note'])
                    else: self.show_result(results)
                elif item[0] == 'cancelled':
                    self.finish()
                    if item[1]: self.show_result(item[1], cancelled=True)
                    else: self.status.configure(text='Dibatalkan.')
        except queue.Empty: pass
        self.after(200, self.poll)


if __name__ == '__main__':
    _files, _mode = parse_args(sys.argv[1:]); _srv, _forwarded = ipc_start(_files, _mode)
    if _forwarded: sys.exit(0)   # jendela lain sudah berjalan dan menerima file ini
    app = App()
    if _files: app.queue_args(_files, _mode)
    app.mainloop()
