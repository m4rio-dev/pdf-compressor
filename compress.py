import os
import sys
import io
import threading
import fitz  # PyMuPDF
from PIL import Image
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
except ImportError:
    DND_FILES = None
    TkinterDnD = None

APP_TITLE = "PDF Compressor — M.4.R.I.O"
OUT_DIR_NAME = "compressed"

# ── Dark theme colors ──
BG_DARK = "#1a1a2e"
BG_CARD = "#16213e"
BG_INPUT = "#0f3460"
FG_PRIMARY = "#e94560"
FG_TEXT = "#eaeaea"
FG_DIM = "#8a8a9a"
FG_ACCENT = "#e94560"
FG_SUCCESS = "#00d68f"
BORDER_COLOR = "#2a2a4a"

LOGO_PATH = None


def human_size(num_bytes: int) -> str:
    for unit in ["B", "KB", "MB", "GB"]:
        if num_bytes < 1024.0:
            return f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} TB"


def ensure_outdir(path: str) -> str:
    base = os.path.dirname(path)
    out_dir = os.path.join(base, OUT_DIR_NAME)
    os.makedirs(out_dir, exist_ok=True)
    return out_dir


def compute_downscale_size(img: Image.Image, max_dpi: int, intrinsic_dpi):
    if intrinsic_dpi and intrinsic_dpi[0] and intrinsic_dpi[1]:
        xdpi, ydpi = intrinsic_dpi
        width_in = img.width / max(xdpi, 1)
        height_in = img.height / max(ydpi, 1)
        target_w = int(max(1, round(width_in * max_dpi)))
        target_h = int(max(1, round(height_in * max_dpi)))
    else:
        long_side = max(img.width, img.height)
        target_long = 3000 if max_dpi >= 300 else 2000 if max_dpi >= 220 else 1500
        if long_side <= target_long:
            return None
        scale = target_long / long_side
        target_w = int(img.width * scale)
        target_h = int(img.height * scale)

    if target_w < img.width or target_h < img.height:
        return (max(1, target_w), max(1, target_h))
    return None


def recompress_image_bytes(orig_bytes: bytes, quality: int, max_dpi: int):
    with Image.open(io.BytesIO(orig_bytes)) as im:
        if im.mode in ("RGBA", "P"):
            im = im.convert("RGB")

        intrinsic_dpi = None
        try:
            dpi = im.info.get("dpi", None)
            if dpi and isinstance(dpi, tuple) and len(dpi) == 2:
                intrinsic_dpi = dpi
        except Exception:
            intrinsic_dpi = None

        new_size = compute_downscale_size(im, max_dpi, intrinsic_dpi)
        if new_size:
            im = im.resize(new_size, Image.LANCZOS)

        out = io.BytesIO()
        im.save(out, format="JPEG", quality=quality, optimize=True, progressive=True)
        return out.getvalue()


def compress_pdf(input_path: str, quality: int = 75, max_dpi: int = 220,
                 fast_mode: bool = False, strip_metadata: bool = True,
                 progress_cb=None) -> tuple[str, int, int]:
    if not os.path.isfile(input_path) or not input_path.lower().endswith(".pdf"):
        raise ValueError("Not a valid PDF file.")

    out_dir = ensure_outdir(input_path)
    base_name = os.path.splitext(os.path.basename(input_path))[0]
    out_path = os.path.join(out_dir, f"{base_name}-compressed.pdf")

    original_size = os.path.getsize(input_path)

    with fitz.open(input_path) as doc:
        if strip_metadata:
            doc.set_metadata({})

        if not fast_mode:
            total_pages = len(doc)
            for page_idx in range(total_pages):
                page = doc[page_idx]
                images = page.get_images(full=True)
                for img in images:
                    xref = img[0]
                    try:
                        img_dict = doc.extract_image(xref)
                        img_bytes = img_dict["image"]
                        if len(img_bytes) < 5_000:
                            continue
                        new_bytes = recompress_image_bytes(img_bytes, quality=quality, max_dpi=max_dpi)
                        if new_bytes and len(new_bytes) < len(img_bytes):
                            page.replace_image(xref, stream=new_bytes)
                    except Exception:
                        continue
                if progress_cb:
                    progress_cb(page_idx + 1, total_pages)

        doc.save(out_path, garbage=4, deflate=True, clean=True)

    new_size = os.path.getsize(out_path)
    return out_path, original_size, new_size


class App:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("900x750")
        self.root.minsize(600, 500)
        self.root.configure(bg=BG_DARK)
        self.compressing = False

        # ── DPI scaling ──
        try:
            from ctypes import windll
            windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                from ctypes import windll
                windll.user32.SetProcessDPIAware()
            except Exception:
                pass

        # Get actual DPI from Windows API
        actual_dpi = 96
        try:
            from ctypes import windll
            hdc = windll.user32.GetDC(0)
            actual_dpi = windll.gdi32.GetDeviceCaps(hdc, 88)  # LOGPIXELSX
            windll.user32.ReleaseDC(0, hdc)
        except Exception:
            try:
                actual_dpi = root.winfo_fpixels('1i')
            except Exception:
                actual_dpi = 96
        self.scale = actual_dpi / 96.0

        # ── Style ──
        self._setup_styles()

        # Base font sizes (for 96 DPI / 100% scaling)
        F_TITLE = self._fs(18)
        F_SUB = self._fs(10)
        F_LABEL = self._fs(11)
        F_VALUE = self._fs(11)
        F_CHECK = self._fs(10)
        F_DROP = self._fs(12)
        F_BTN = self._fs(11)
        F_BTN_BIG = self._fs(12)
        F_MONO = self._fs(10)
        F_CARD_TITLE = self._fs(9)
        F_FOOTER = self._fs(9)
        LOGO_SIZE = self._px(44)

        # Scaled window size
        win_w = self._px(760)
        win_h = self._px(620)
        self.root.geometry(f"{win_w}x{win_h}")

        # ── Main container ──
        main = tk.Frame(root, bg=BG_DARK)
        main.pack(fill="both", expand=True, padx=self._px(16), pady=self._px(10))
        main.columnconfigure(0, weight=1)

        # ── Header ──
        header = tk.Frame(main, bg=BG_DARK)
        header.grid(row=0, column=0, sticky="ew", pady=(0, self._px(10)))

        tk.Label(header, text="PDF Compressor", font=("Segoe UI", F_TITLE, "bold"),
                 fg=FG_TEXT, bg=BG_DARK).pack(anchor="w")
        tk.Label(header, text="Batch PDF optimizer with image recompression",
                 font=("Segoe UI", F_SUB), fg=FG_ACCENT, bg=BG_DARK).pack(anchor="w")

        # ── Separator ──
        tk.Frame(main, bg=BORDER_COLOR, height=1).grid(row=1, column=0, sticky="ew", pady=(0, self._px(10)))

        # ── Compression settings ──
        settings_card = self._card(main, "Compression Settings", F_CARD_TITLE)
        settings_card.grid(row=2, column=0, sticky="ew", pady=(0, self._px(8)))

        self.quality = tk.IntVar(value=75)
        self.max_dpi = tk.IntVar(value=220)
        self.fast_mode = tk.BooleanVar(value=False)
        self.strip_metadata = tk.BooleanVar(value=True)

        # JPEG Quality
        sc = settings_card.content
        row_q = tk.Frame(sc, bg=BG_CARD)
        row_q.pack(fill="x", pady=(0, self._px(6)))
        tk.Label(row_q, text="JPEG Quality", font=("Segoe UI", F_LABEL), fg=FG_DIM, bg=BG_CARD).pack(side="left")
        self.q_val_label = tk.Label(row_q, text="75", font=("Segoe UI", F_VALUE, "bold"),
                                    fg=FG_PRIMARY, bg=BG_CARD, width=4)
        self.q_val_label.pack(side="right")
        self.quality_scale = ttk.Scale(row_q, from_=30, to=95, orient="horizontal",
                                       style="Custom.Horizontal.TScale",
                                       command=self._on_quality_change)
        self.quality_scale.set(75)
        self.quality_scale.pack(side="right", fill="x", expand=True, padx=(self._px(10), self._px(6)))

        # Max DPI
        row_d = tk.Frame(sc, bg=BG_CARD)
        row_d.pack(fill="x", pady=(0, self._px(6)))
        tk.Label(row_d, text="Max DPI", font=("Segoe UI", F_LABEL), fg=FG_DIM, bg=BG_CARD).pack(side="left")
        self.dpi_val_label = tk.Label(row_d, text="220", font=("Segoe UI", F_VALUE, "bold"),
                                      fg=FG_PRIMARY, bg=BG_CARD, width=4)
        self.dpi_val_label.pack(side="right")
        self.dpi_scale = ttk.Scale(row_d, from_=120, to=400, orient="horizontal",
                                   style="Custom.Horizontal.TScale",
                                   command=self._on_dpi_change)
        self.dpi_scale.set(220)
        self.dpi_scale.pack(side="right", fill="x", expand=True, padx=(self._px(10), self._px(6)))

        # Checkboxes
        row_c = tk.Frame(sc, bg=BG_CARD)
        row_c.pack(fill="x")
        tk.Checkbutton(row_c, text="Fast mode (skip image recompression)",
                       variable=self.fast_mode, font=("Segoe UI", F_CHECK),
                       fg=FG_DIM, bg=BG_CARD, selectcolor=BG_INPUT,
                       activebackground=BG_CARD, activeforeground=FG_TEXT
                       ).pack(side="left", padx=(0, self._px(12)))
        tk.Checkbutton(row_c, text="Strip PDF metadata",
                       variable=self.strip_metadata, font=("Segoe UI", F_CHECK),
                       fg=FG_DIM, bg=BG_CARD, selectcolor=BG_INPUT,
                       activebackground=BG_CARD, activeforeground=FG_TEXT
                       ).pack(side="left")

        # ── Drop zone ──
        self.drop_area = tk.Label(
            main, text="Drop PDF files here",
            font=("Segoe UI", F_DROP), fg=FG_DIM, bg=BG_CARD,
            relief="flat", borderwidth=0, height=3, cursor="hand2"
        )
        self.drop_area.grid(row=3, column=0, sticky="ew", pady=(0, self._px(8)), ipady=self._px(10))
        self._round_border(self.drop_area)

        if TkinterDnD and DND_FILES:
            self.drop_area.drop_target_register(DND_FILES)
            self.drop_area.dnd_bind("<<Drop>>", self.on_drop)
        else:
            self.drop_area.config(text="Drop PDF files here or use the button below")

        # ── Buttons ──
        btn_row = tk.Frame(main, bg=BG_DARK)
        btn_row.grid(row=4, column=0, sticky="ew", pady=(0, self._px(8)))

        self.btn_pick = tk.Button(btn_row, text="Browse Files", command=self.pick_files,
                                  font=("Segoe UI", F_BTN), fg=FG_TEXT, bg=BG_INPUT,
                                  activebackground=BG_CARD, activeforeground=FG_TEXT,
                                  relief="flat", padx=self._px(12), pady=self._px(5), cursor="hand2")
        self.btn_pick.pack(side="left")

        self.btn_clear = tk.Button(btn_row, text="Clear", command=self.clear_list,
                                   font=("Segoe UI", F_BTN), fg=FG_DIM, bg=BG_CARD,
                                   activebackground=BG_INPUT, activeforeground=FG_TEXT,
                                   relief="flat", padx=self._px(12), pady=self._px(5), cursor="hand2")
        self.btn_clear.pack(side="left", padx=(self._px(6), 0))

        self.btn_compress = tk.Button(btn_row, text="Compress", command=self.run_compress,
                                      font=("Segoe UI", F_BTN_BIG, "bold"), fg="#fff", bg=FG_PRIMARY,
                                      activebackground="#c73650", activeforeground="#fff",
                                      relief="flat", padx=self._px(16), pady=self._px(5), cursor="hand2")
        self.btn_compress.pack(side="right")

        # ── File list ──
        self.files = []
        list_card = self._card(main, "Files to Compress", F_CARD_TITLE)
        list_card.grid(row=5, column=0, sticky="nsew", pady=(0, self._px(8)))
        main.rowconfigure(5, weight=1)

        self.listbox = tk.Listbox(list_card.content, height=5, font=("Consolas", F_MONO),
                                  bg=BG_INPUT, fg=FG_TEXT, selectbackground=FG_PRIMARY,
                                  selectforeground="#fff", relief="flat", borderwidth=0,
                                  highlightthickness=0)
        self.listbox.pack(fill="both", expand=True)

        # ── Progress bar ──
        self.progress_var = tk.DoubleVar(value=0)
        self.progress = ttk.Progressbar(main, variable=self.progress_var,
                                         style="Custom.Horizontal.TProgressbar", maximum=100)
        self.progress.grid(row=6, column=0, sticky="ew", pady=(0, self._px(8)))

        # ── Log ──
        log_card = self._card(main, "Log", F_CARD_TITLE)
        log_card.grid(row=7, column=0, sticky="nsew")
        main.rowconfigure(7, weight=1)

        self.log = tk.Text(log_card.content, height=6, wrap="word", font=("Consolas", F_MONO),
                           bg=BG_INPUT, fg=FG_TEXT, insertbackground=FG_TEXT,
                           relief="flat", borderwidth=0, highlightthickness=0)
        self.log.pack(fill="both", expand=True)

        # Log color tags
        self.log.tag_configure("ok", foreground=FG_SUCCESS)
        self.log.tag_configure("err", foreground=FG_PRIMARY)
        self.log.tag_configure("info", foreground=FG_DIM)

        # ── Footer ──
        footer = tk.Frame(main, bg=BG_DARK)
        footer.grid(row=8, column=0, sticky="ew", pady=(self._px(6), 0))
        tk.Label(footer, text="M.4.R.I.O", font=("Consolas", F_FOOTER, "bold"),
                 fg=FG_ACCENT, bg=BG_DARK).pack(side="right")

    # ── Helpers UI ──

    def _fs(self, base_size: int) -> int:
        """Scale font size to monitor DPI."""
        return max(8, int(base_size * self.scale))

    def _px(self, base_px: int) -> int:
        """Scale pixels to monitor DPI."""
        return max(1, int(base_px * self.scale))

    def _setup_styles(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("Custom.Horizontal.TScale", background=BG_DARK,
                         troughcolor=BG_INPUT, sliderthickness=14)
        style.configure("Custom.Horizontal.TProgressbar", background=FG_PRIMARY,
                         troughcolor=BG_INPUT, borderwidth=0, thickness=6)

    def _card(self, parent, title: str, font_size: int = 10) -> tk.Frame:
        outer = tk.Frame(parent, bg=BG_DARK)
        tk.Label(outer, text=title.upper(), font=("Segoe UI", font_size, "bold"),
                 fg=FG_DIM, bg=BG_DARK, anchor="w").pack(fill="x", pady=(0, self._px(3)))
        inner = tk.Frame(outer, bg=BG_CARD, padx=self._px(10), pady=self._px(8))
        inner.pack(fill="both", expand=True)
        outer.content = inner
        return outer

    def _round_border(self, widget):
        widget.configure(highlightbackground=BORDER_COLOR, highlightcolor=FG_PRIMARY,
                         highlightthickness=2)

    def _on_quality_change(self, v):
        val = int(float(v))
        self.quality.set(val)
        self.q_val_label.config(text=str(val))

    def _on_dpi_change(self, v):
        val = int(float(v))
        self.max_dpi.set(val)
        self.dpi_val_label.config(text=str(val))

    # ── File handling ──

    def add_files(self, paths):
        added = 0
        for p in paths:
            p = p.strip().strip("{}")
            if os.path.isfile(p) and p.lower().endswith(".pdf"):
                if p not in self.files:
                    self.files.append(p)
                    self.listbox.insert("end", f"  {os.path.basename(p)}  —  {human_size(os.path.getsize(p))}")
                    added += 1
        if added == 0:
            messagebox.showinfo("Info", "No new PDF files added.")

    def on_drop(self, event):
        raw = event.data
        if raw:
            parts = []
            token = ""
            in_brace = False
            for ch in raw:
                if ch == "{":
                    in_brace = True
                    token += ch
                elif ch == "}":
                    in_brace = False
                    token += ch
                    parts.append(token)
                    token = ""
                elif ch in [" ", "\n", "\t"] and not in_brace:
                    if token:
                        parts.append(token)
                        token = ""
                else:
                    token += ch
            if token:
                parts.append(token)
            self.add_files(parts)

    def pick_files(self):
        paths = filedialog.askopenfilenames(title="Select PDF files", filetypes=[("PDF files", "*.pdf")])
        if paths:
            self.add_files(paths)

    def clear_list(self):
        self.files.clear()
        self.listbox.delete(0, "end")
        self.log.delete("1.0", "end")
        self.progress_var.set(0)

    # ── Logging ──

    def append_log(self, text: str, tag: str = ""):
        self.log.insert("end", text + "\n", tag)
        self.log.see("end")

    # ── Compression (threaded) ──

    def run_compress(self):
        if self.compressing:
            return
        if not self.files:
            messagebox.showwarning("No files", "Add PDF files first.")
            return

        self.compressing = True
        self.btn_compress.config(state="disabled", text="Compressing...", bg=FG_DIM)
        self.progress_var.set(0)

        q = self.quality.get()
        dpi = self.max_dpi.get()
        fast = self.fast_mode.get()
        strip = self.strip_metadata.get()
        files_copy = list(self.files)

        self.append_log(f"Start — JPEG q={q}, DPI={dpi}, fast={fast}", "info")

        def worker():
            total_before = 0
            total_after = 0
            num_files = len(files_copy)

            for i, src in enumerate(files_copy):
                fname = os.path.basename(src)

                def page_progress(current, total, _i=i, _n=num_files):
                    file_pct = current / max(total, 1)
                    overall = ((_i + file_pct) / _n) * 100
                    self.root.after(0, lambda v=overall: self.progress_var.set(v))

                self.root.after(0, lambda f=fname: self.append_log(f"  {f}...", "info"))

                try:
                    out_path, orig, new = compress_pdf(
                        src, quality=q, max_dpi=dpi, fast_mode=fast,
                        strip_metadata=strip, progress_cb=page_progress
                    )
                    total_before += orig
                    total_after += new
                    ratio = (1 - new / orig) * 100 if orig > 0 else 0
                    msg = f"  ✓ {fname}: {human_size(orig)} → {human_size(new)}  (−{ratio:.1f}%)"
                    self.root.after(0, lambda m=msg: self.append_log(m, "ok"))
                except Exception as e:
                    self.root.after(0, lambda f=fname, err=e: self.append_log(f"  ✗ {f}: {err}", "err"))

                overall = ((i + 1) / num_files) * 100
                self.root.after(0, lambda v=overall: self.progress_var.set(v))

            def finish():
                self.compressing = False
                self.btn_compress.config(state="normal", text="Compress", bg=FG_PRIMARY)
                if total_before > 0:
                    ratio = (1 - total_after / total_before) * 100
                    self.append_log("─" * 50, "info")
                    self.append_log(
                        f"Total: {human_size(total_before)} → {human_size(total_after)}  (−{ratio:.1f}%)",
                        "ok"
                    )
                else:
                    self.append_log("Failed to process files.", "err")

            self.root.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()


def main():
    if TkinterDnD:
        root = TkinterDnD.Tk()
    else:
        root = tk.Tk()

    root.configure(bg=BG_DARK)
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
