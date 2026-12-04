# Document Image Compressor

Aplikasi desktop Windows untuk **memperkecil ukuran dokumen** (XLSX, XLSM, DOCX, PPTX, ODT/ODS/ODP, PDF) dengan mengompres gambar di dalamnya — teks dan tata letak tetap utuh — dilengkapi **Editor PDF** sederhana.

## Unduh & pakai (tanpa Python)
1. Buka halaman **[Releases](../../releases/latest)** di repo ini.
2. Di bagian **Assets**, unduh `DocumentImageCompressor_portable.zip`.
3. Ekstrak zip, lalu jalankan `DocumentImageCompressor.exe`.

> Windows SmartScreen/antivirus kadang memberi peringatan untuk aplikasi tanpa tanda tangan digital: pilih *More info* → *Run anyway*.
> Tombol hijau **Code → Download ZIP** di repo ini hanya berisi kode sumber, bukan aplikasi siap pakai.

## Fitur
**Kompres**
- Seret satu atau banyak file (atau satu folder); pilih Ringan / Seimbang / Maksimal, atau **Target** ukuran (MB).
- Perkiraan ukuran hasil ditampilkan sebelum memproses; ada tombol **Batal**; konfirmasi sebelum menimpa file.
- PDF dikompres berdasarkan **DPI** (gambar JPEG dan PNG, transparansi tetap utuh).

**Editor PDF**
- Edit teks, tambah teks (font **Arial**) dan gambar/tanda tangan yang bisa **digeser dan diubah ukurannya**, sorot, hapus area, coret.
- **Cari teks** (Ctrl+F), **ekstrak / pisah halaman**, putar, geser, tambah, gabung, dan hapus halaman; Undo (Ctrl+Z).

**Gabung PDF**
- Seret 2+ PDF ke jendela → *Gabung?* / *Eh salah*; setelah digabung ditampilkan ukuran akhir dan tawaran kompres (*Gas?* / *Gak perlu!*).
- Seret PDF ke Editor yang belum disimpan → *Jadi disimpan gak?* / *Mo gabung?* / *Buang aja*.
- Menu klik kanan Explorer **Gabung PDF lalu kompres** (pasang lewat tombol *Menu klik kanan*).
- Dialog susun halaman: klik kanan = perbesar (zoom scroll halus, geser, Esc untuk keluar).

## Menjalankan dari kode sumber
```
py -m pip install -r requirements.txt
py Document_Image_Compressor.pyw
```
(atau jalankan `INSTALL_DEPENDENCIES.bat` lalu `RUN_APP.bat`). Butuh Python 3.10+.

## Membuat rilis baru
Buat **Release** baru dengan tag `v*` (mis. `v8.3`). Workflow `Build Windows EXE` membangun EXE di server GitHub dan melampirkan zip-nya otomatis ke Release tersebut.
