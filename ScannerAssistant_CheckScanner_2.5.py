# -*- coding: utf-8 -*-
"""
دستیار اسکنر حرفه‌ای | نسخه 2.0.0
نصب: python -m pip install Pillow
اسکن مستقیم ویندوز از طریق WIA و PowerShell انجام می‌شود.
"""
import os
import sys
import sqlite3
import tempfile
import subprocess
import threading
import urllib.request
import json
import re
import traceback
import re
from pathlib import Path
from datetime import datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

try:
    from PIL import Image, ImageTk, ImageOps, ImageEnhance
except ImportError:
    Image = ImageTk = ImageOps = ImageEnhance = None

APP_NAME = "دستیار اسکنر"
APP_VERSION = "2.5.0"
BASE_DIR = Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "DastyarScanner"
SCAN_DIR = BASE_DIR / "Scans"
DB_PATH = BASE_DIR / "archive.db"

BG = "#F3F6FA"
PANEL = "#FFFFFF"
NAVY = "#142D4E"
BLUE = "#2563EB"
TEXT = "#24364B"
MUTED = "#718096"
BORDER = "#E2E8F0"


def db():
    return sqlite3.connect(DB_PATH)


def ensure_storage():
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    SCAN_DIR.mkdir(parents=True, exist_ok=True)
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                file_path TEXT NOT NULL UNIQUE,
                file_type TEXT NOT NULL,
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
        """)
        con.commit()


class ScannerPro:
    def __init__(self, root):
        self.root = root
        self.root.title(f"{APP_NAME} | نسخه {APP_VERSION}")
        self.root.geometry("1200x790")
        self.root.minsize(980, 650)
        self.root.configure(bg=BG)
        self.image = None
        self.image_path = None
        self.preview_ref = None
        self.rotation = 0
        self.preview_zoom = 1.0
        self.preview_offset = [0, 0]
        self.preview_drag_origin = None
        self._style()
        self._layout()
        self.refresh_archive()
        self.refresh_stats()
        self.root.bind("<Control-o>", lambda e: self.import_image())
        self.root.bind("<Control-s>", lambda e: self.archive_current())
        self.root.bind("<Control-p>", lambda e: self.export_pdf())

    def _style(self):
        s = ttk.Style()
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure("TFrame", background=BG)
        s.configure("Panel.TFrame", background=PANEL)
        s.configure("TLabel", background=BG, foreground=TEXT, font=("Tahoma", 9))
        s.configure("Panel.TLabel", background=PANEL, foreground=TEXT, font=("Tahoma", 9))
        s.configure("Heading.TLabel", background=BG, foreground=NAVY, font=("Tahoma", 19, "bold"))
        s.configure("Muted.TLabel", background=BG, foreground=MUTED, font=("Tahoma", 9))
        s.configure("PanelHead.TLabel", background=PANEL, foreground=NAVY, font=("Tahoma", 11, "bold"))
        s.configure("Primary.TButton", font=("Tahoma", 9, "bold"), padding=(13, 9),
                    background=BLUE, foreground="white")
        s.map("Primary.TButton", background=[("active", "#1D4ED8")])
        s.configure("TButton", font=("Tahoma", 9), padding=(10, 8))
        s.configure("Treeview", font=("Tahoma", 9), rowheight=30,
                    background="white", fieldbackground="white")
        s.configure("Treeview.Heading", font=("Tahoma", 9, "bold"), padding=8)
        s.configure("TEntry", padding=7, font=("Tahoma", 9))

    def _layout(self):
        # Header
        header = tk.Frame(self.root, bg=NAVY, height=76)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(header, text="▣", bg=NAVY, fg="#93C5FD",
                 font=("Segoe UI Symbol", 27, "bold")).pack(side="right", padx=(22, 8))
        title_box = tk.Frame(header, bg=NAVY)
        title_box.pack(side="right", pady=13)
        tk.Label(title_box, text=APP_NAME, bg=NAVY, fg="white",
                 font=("Tahoma", 16, "bold")).pack(anchor="e")
        tk.Label(title_box, text="مدیریت، اسکن و بایگانی اسناد", bg=NAVY,
                 fg="#C6D5E8", font=("Tahoma", 9)).pack(anchor="e")
        tk.Label(header, text=f"نسخه {APP_VERSION}", bg=NAVY, fg="#C6D5E8",
                 font=("Tahoma", 9)).pack(side="left", padx=22)

        # Main toolbar
        bar = tk.Frame(self.root, bg=BG, padx=18, pady=13)
        bar.pack(fill="x")
        self._button(bar, "＋  اسکن جدید", self.scan, primary=True).pack(side="right", padx=(0, 7))
        self._button(bar, "▧  افزودن تصویر", self.import_image).pack(side="right", padx=5)
        self._button(bar, "⇩  خروجی PDF", self.export_pdf).pack(side="right", padx=5)
        self._button(bar, "↻  چرخش تصویر", self.rotate_image).pack(side="right", padx=5)
        self._button(bar, "پوشه اسناد", self.open_folder).pack(side="left", padx=5)
        self._button(bar, "بررسی به‌روزرسانی", self.check_for_updates).pack(side="left", padx=5)
        tk.Label(bar, text="مدل دستگاه:", bg=BG, fg=TEXT, font=("Tahoma", 9)).pack(side="left", padx=(12, 4))
        self.model_var = tk.StringVar(value="Panini RDS7000")
        self.model_combo = ttk.Combobox(
            bar, textvariable=self.model_var, state="readonly", width=22, justify="right",
            values=[
                "Panini RDS7000", "Panini Vision X", "Panini MyVision X",
                "Panini I:Deal", "Panini Vision neXt",
                "Digital Check CX30", "Digital Check TS240", "Digital Check TS230",
                "Epson TM-S1000", "Epson TM-S2000", "Canon CR-120", "Canon CR-150",
                "RDM EC7000i", "RDM EC9100i", "SEC (مدل نامشخص)", "سایر / عمومی"
            ])
        self.model_combo.pack(side="left", padx=4)
        tk.Label(bar, text="دستگاه متصل:", bg=BG, fg=TEXT, font=("Tahoma", 9)).pack(side="left", padx=(8, 4))
        self.scanner_var = tk.StringVar()
        self.scanner_combo = ttk.Combobox(bar, textvariable=self.scanner_var, state="readonly", width=20, justify="right")
        self.scanner_combo.pack(side="left", padx=4)
        self._button(bar, "↻", self.refresh_scanners).pack(side="left", padx=2)
        self.scanners = []

        # Stats
        stats = tk.Frame(self.root, bg=BG, padx=18)
        stats.pack(fill="x", pady=(0, 12))
        self.stat_total = self._stat_card(stats, "کل اسناد", "0")
        self.stat_images = self._stat_card(stats, "تصاویر", "0")
        self.stat_pdfs = self._stat_card(stats, "فایل‌های PDF", "0")

        # Work area
        work = tk.Frame(self.root, bg=BG, padx=18)
        work.pack(fill="both", expand=True)
        work.columnconfigure(0, weight=3)
        work.columnconfigure(1, weight=2)
        work.rowconfigure(0, weight=1)

        # Preview panel
        preview_panel = tk.Frame(work, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        preview_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        ph = tk.Frame(preview_panel, bg=PANEL, padx=15, pady=12)
        ph.pack(fill="x")
        tk.Label(ph, text="پیش‌نمایش سند", bg=PANEL, fg=NAVY,
                 font=("Tahoma", 11, "bold")).pack(side="right")
        self.preview_info = tk.Label(ph, text="بدون سند", bg=PANEL, fg=MUTED,
                                     font=("Tahoma", 8))
        self.preview_info.pack(side="left")
        resolution_row = tk.Frame(preview_panel, bg=PANEL, padx=15, pady=5)
        resolution_row.pack(fill="x")
        tk.Label(resolution_row, text="رزولوشن اسکن:", bg=PANEL, fg=TEXT,
                 font=("Tahoma", 9, "bold")).pack(side="right", padx=(0, 8))
        self.resolution_var = tk.StringVar(value="300")
        self.resolution_combo = ttk.Combobox(
            resolution_row, textvariable=self.resolution_var, state="readonly",
            width=9, justify="center", values=["100", "150", "200", "300", "600"])
        self.resolution_combo.pack(side="right")
        tk.Label(resolution_row, text="DPI", bg=PANEL, fg=MUTED,
                 font=("Tahoma", 8)).pack(side="right", padx=5)
        tk.Label(resolution_row, text="کیفیت بالاتر = حجم فایل بیشتر", bg=PANEL,
                 fg=MUTED, font=("Tahoma", 8)).pack(side="left")

        view_tools = tk.Frame(preview_panel, bg=PANEL, padx=10, pady=5)
        view_tools.pack(fill="x")
        self._button(view_tools, "＋ زوم", lambda: self.change_preview_zoom(1.25)).pack(side="right", padx=2)
        self._button(view_tools, "－ زوم", lambda: self.change_preview_zoom(0.8)).pack(side="right", padx=2)
        self._button(view_tools, "۱۰۰٪", self.reset_preview_view).pack(side="right", padx=2)
        tk.Label(view_tools, text="برای جابجایی، تصویر را با ماوس بکشید",
                 bg=PANEL, fg=MUTED, font=("Tahoma", 8)).pack(side="left")

        paper_row = tk.Frame(preview_panel, bg=PANEL, padx=12, pady=4)
        paper_row.pack(fill="x")
        tk.Label(paper_row, text="اندازه سند:", bg=PANEL, fg=TEXT,
                 font=("Tahoma", 9, "bold")).pack(side="right", padx=5)
        self.paper_size_var = tk.StringVar(value="اندازه اصلی")
        self.paper_size_combo = ttk.Combobox(
            paper_row, textvariable=self.paper_size_var, state="readonly",
            width=18, justify="right",
            values=["اندازه اصلی", "A3", "A4", "A5", "A6", "B4", "B5",
                    "Letter", "Legal", "کارت بانکی", "چک", "رسید"])
        self.paper_size_combo.pack(side="right", padx=4)
        self._button(paper_row, "اعمال اندازه", self.apply_paper_size).pack(side="right", padx=4)

        self.preview = tk.Canvas(preview_panel, bg="#F7F9FC", highlightthickness=0,
                                 cursor="fleur")
        self.preview.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.preview.bind("<Configure>", lambda e: self.show_preview())
        self.preview.bind("<ButtonPress-1>", self.preview_pan_start)
        self.preview.bind("<B1-Motion>", self.preview_pan_move)
        self.preview.bind("<MouseWheel>", self.preview_mousewheel)
        self.preview.bind("<Button-4>", lambda e: self.change_preview_zoom(1.15))
        self.preview.bind("<Button-5>", lambda e: self.change_preview_zoom(0.87))

        # Document details panel
        details = tk.Frame(work, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        details.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        tk.Label(details, text="مشخصات و ذخیره سند", bg=PANEL, fg=NAVY,
                 font=("Tahoma", 11, "bold")).pack(anchor="e", padx=15, pady=(14, 13))
        tk.Label(details, text="عنوان سند", bg=PANEL, fg=TEXT,
                 font=("Tahoma", 9, "bold")).pack(anchor="e", padx=15)
        self.title_var = tk.StringVar()
        ttk.Entry(details, textvariable=self.title_var, justify="right").pack(fill="x", padx=15, pady=(5, 13))
        tk.Label(details, text="توضیحات", bg=PANEL, fg=TEXT,
                 font=("Tahoma", 9, "bold")).pack(anchor="e", padx=15)
        self.notes = tk.Text(details, height=5, wrap="word", font=("Tahoma", 9),
                             relief="solid", bd=1, highlightthickness=0,
                             bg="#FBFCFE", fg=TEXT, padx=8, pady=7)
        self.notes.pack(fill="x", padx=15, pady=(5, 13))
        self.file_label = tk.Label(details, text="فایلی انتخاب نشده", bg=PANEL,
                                   fg=MUTED, font=("Tahoma", 8), wraplength=300,
                                   justify="right", anchor="e")
        self.file_label.pack(fill="x", padx=15, pady=(0, 8))
        tk.Label(details, text="ویرایش تصویر", bg=PANEL, fg=NAVY,
                 font=("Tahoma", 9, "bold")).pack(anchor="e", padx=15, pady=(0, 5))
        editrow = tk.Frame(details, bg=PANEL)
        editrow.pack(fill="x", padx=12, pady=2)
        self._button(editrow, "برش تصویر", self.crop_image).pack(side="right", padx=2)
        self._button(editrow, "سیاه‌وسفید", self.grayscale_image).pack(side="right", padx=2)
        self._button(editrow, "روشنایی/کنتراست", self.adjust_image).pack(side="right", padx=2)
        self._button(details, "ذخیره تصویر ویرایش‌شده", self.save_edited_image).pack(fill="x", padx=15, pady=4)
        self._button(details, "ذخیره در بایگانی", self.archive_current,
                     primary=True).pack(fill="x", padx=15, pady=4)
        self._button(details, "پاک کردن سند جاری", self.clear_current).pack(fill="x", padx=15, pady=4)
        tk.Frame(details, bg=BORDER, height=1).pack(fill="x", padx=15, pady=14)
        tk.Label(details, text="میانبرهای صفحه‌کلید", bg=PANEL, fg=NAVY,
                 font=("Tahoma", 9, "bold")).pack(anchor="e", padx=15)
        tk.Label(details, text="Ctrl + O   افزودن تصویر\nCtrl + S   ذخیره در بایگانی\nCtrl + P   خروجی PDF",
                 bg=PANEL, fg=MUTED, font=("Tahoma", 8), justify="right",
                 anchor="e").pack(fill="x", padx=15, pady=7)

        # Archive
        archive = tk.Frame(self.root, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        archive.pack(fill="both", padx=18, pady=(12, 12))
        top = tk.Frame(archive, bg=PANEL, padx=13, pady=10)
        top.pack(fill="x")
        tk.Label(top, text="بایگانی اسناد", bg=PANEL, fg=NAVY,
                 font=("Tahoma", 11, "bold")).pack(side="right")
        self.search_var = tk.StringVar()
        ent = ttk.Entry(top, textvariable=self.search_var, width=28, justify="right")
        ent.pack(side="left", padx=5)
        ent.insert(0, "")
        ent.bind("<KeyRelease>", lambda e: self.refresh_archive())
        tk.Label(top, text="جستجو:", bg=PANEL, fg=MUTED, font=("Tahoma", 8)).pack(side="left")
        cols = ("id", "title", "type", "date", "path")
        self.tree = ttk.Treeview(archive, columns=cols, show="headings", height=5)
        names = {"id": "شناسه", "title": "عنوان سند", "type": "نوع",
                 "date": "تاریخ ثبت", "path": "مسیر فایل"}
        widths = {"id": 55, "title": 190, "type": 75, "date": 145, "path": 400}
        for c in cols:
            self.tree.heading(c, text=names[c], anchor="center")
            self.tree.column(c, width=widths[c], anchor="center")
        self.tree.pack(fill="both", expand=True, padx=10)
        self.tree.bind("<Double-1>", self.open_selected)
        actions = tk.Frame(archive, bg=PANEL, padx=10, pady=8)
        actions.pack(fill="x")
        self._button(actions, "باز کردن سند", self.open_selected).pack(side="right", padx=3)
        self._button(actions, "حذف از بایگانی", self.delete_selected).pack(side="right", padx=3)

        # Status
        self.status_var = tk.StringVar(value="آماده به کار")
        status = tk.Frame(self.root, bg="#E8EEF6", height=27)
        status.pack(fill="x", side="bottom")
        status.pack_propagate(False)
        tk.Label(status, textvariable=self.status_var, bg="#E8EEF6", fg="#52657A",
                 font=("Tahoma", 8), anchor="e").pack(fill="both", padx=12)
        # اسکنرها پس از ساخته‌شدن نوار وضعیت جستجو می‌شوند.
        self.root.after(300, self.refresh_scanners)

    def check_for_updates(self):
        """Check the public GitHub version manifest without blocking the UI."""
        self.status("در حال بررسی نسخه جدید...")
        self._button_update_state = True
        threading.Thread(target=self._check_update_worker, daemon=True).start()

    def _check_update_worker(self):
        manifest_url = (
            "https://raw.githubusercontent.com/"
            "asheghankoohestan-byte/DastyarScanner/main/version.json"
        )
        try:
            request = urllib.request.Request(
                manifest_url, headers={"User-Agent": "DastyarScanner-Updater"}
            )
            with urllib.request.urlopen(request, timeout=20) as response:
                info = json.loads(response.read().decode("utf-8"))
            latest = str(info.get("version", "")).strip()
            download_url = str(info.get("download_url", "")).strip()
            if not latest or not download_url:
                raise ValueError("version.json ناقص است")
            current_tuple = tuple(int(x) for x in re.findall(r"\d+", APP_VERSION))
            latest_tuple = tuple(int(x) for x in re.findall(r"\d+", latest))
            self.root.after(0, lambda: self._update_check_result(
                latest, download_url, latest_tuple > current_tuple
            ))
        except Exception as exc:
            self.root.after(0, lambda err=str(exc): self._update_check_error(err))

    def _update_check_error(self, error):
        self.status("بررسی به‌روزرسانی ناموفق بود")
        messagebox.showerror(
            "خطای به‌روزرسانی",
            "ارتباط با مخزن به‌روزرسانی برقرار نشد. اتصال اینترنت و وجود فایل "
            "version.json در شاخه main را بررسی کنید.\n\n" + error
        )

    def _update_check_result(self, latest, download_url, has_update):
        if not has_update:
            self.status("برنامه به‌روز است")
            messagebox.showinfo(
                "به‌روزرسانی", f"نسخه فعلی ({APP_VERSION}) آخرین نسخه منتشرشده است."
            )
            return
        answer = messagebox.askyesno(
            "نسخه جدید موجود است",
            f"نسخه فعلی: {APP_VERSION}\nنسخه جدید: {latest}\n\n"
            "آیا نسخه جدید دانلود و نصب شود؟"
        )
        if answer:
            self.status("در حال دانلود نسخه جدید...")
            threading.Thread(
                target=self._download_update_worker,
                args=(download_url, latest), daemon=True
            ).start()

    def _download_update_worker(self, download_url, latest):
        try:
            if not getattr(sys, "frozen", False):
                raise RuntimeError(
                    "به‌روزرسانی خودکار فقط در نسخه EXE فعال است. "
                    "برای اجرای نسخه پایتون، سورس جدید را جداگانه دریافت کنید."
                )
            request = urllib.request.Request(
                download_url, headers={"User-Agent": "DastyarScanner-Updater"}
            )
            with urllib.request.urlopen(request, timeout=60) as response:
                data = response.read()
            if len(data) < 100_000:
                raise ValueError("فایل دانلودشده معتبر یا کامل نیست")
            current_exe = Path(sys.executable).resolve()
            update_dir = Path(os.getenv("TEMP", tempfile.gettempdir())) / "DastyarScannerUpdate"
            update_dir.mkdir(parents=True, exist_ok=True)
            new_exe = update_dir / "DastyarScanner_new.exe"
            new_exe.write_bytes(data)
            bat = update_dir / "install_update.bat"
            # Wait until this process exits, then replace the EXE and restart it.
            script = (
                "@echo off\r\n"
                "setlocal\r\n"
                f'set "APP={current_exe}"\r\n'
                f'set "NEW={new_exe}"\r\n'
                f'for /L %%i in (1,1,60) do ('
                f'tasklist /FI "PID eq {os.getpid()}" 2>NUL | find "{os.getpid()}" >NUL'
                f' && timeout /t 1 /nobreak >NUL || goto replace)\r\n'
                ':replace\r\n'
                'timeout /t 2 /nobreak >NUL\r\n'
                'copy /Y "%NEW%" "%APP%" >NUL\r\n'
                'if errorlevel 1 (echo Update failed. & pause & exit /b 1)\r\n'
                'start "" "%APP%"\r\n'
                'del "%NEW%" >NUL 2>&1\r\n'
                'del "%~f0" >NUL 2>&1\r\n'
            )
            bat.write_text(script, encoding="ascii")
            self.root.after(0, lambda: self._launch_update_script(bat, latest))
        except Exception as exc:
            self.root.after(0, lambda err=str(exc): self._update_download_error(err))

    def _update_download_error(self, error):
        self.status("دانلود به‌روزرسانی ناموفق بود")
        messagebox.showerror("خطای دانلود", error)

    def _launch_update_script(self, bat, latest):
        try:
            subprocess.Popen(
                ["cmd.exe", "/c", str(bat)],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
            messagebox.showinfo(
                "به‌روزرسانی",
                f"نسخه {latest} دانلود شد. برنامه بسته می‌شود و نصب نسخه جدید انجام می‌شود."
            )
            self.root.destroy()
        except Exception as exc:
            messagebox.showerror("خطای نصب", str(exc))

    def _button(self, parent, text, command, primary=False):
        if primary:
            return ttk.Button(parent, text=text, command=command, style="Primary.TButton")
        return ttk.Button(parent, text=text, command=command)

    def _stat_card(self, parent, label, value):
        card = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        card.pack(side="right", fill="x", expand=True, padx=(0, 8))
        tk.Label(card, text=label, bg=PANEL, fg=MUTED, font=("Tahoma", 8)).pack(anchor="e", padx=13, pady=(8, 0))
        val = tk.Label(card, text=value, bg=PANEL, fg=NAVY, font=("Tahoma", 16, "bold"))
        val.pack(anchor="e", padx=13, pady=(0, 8))
        return val

    def status(self, msg):
        self.status_var.set(msg)
        self.root.update_idletasks()

    def refresh_stats(self):
        with db() as con:
            total = con.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
            pdfs = con.execute("SELECT COUNT(*) FROM documents WHERE lower(file_type)='.pdf'").fetchone()[0]
        self.stat_total.config(text=str(total))
        self.stat_pdfs.config(text=str(pdfs))
        self.stat_images.config(text=str(total - pdfs))

    def _powershell(self, script, timeout=60):
        return subprocess.run(
            ["powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True, text=True, timeout=timeout
        )

    def refresh_scanners(self):
        if sys.platform != "win32":
            self.scanner_combo["values"] = ["فقط ویندوز / WIA"]
            self.scanner_var.set("فقط ویندوز / WIA")
            return
        script = (
            "$dm=New-Object -ComObject WIA.DeviceManager; "
            "$out=@(); "
            "for($i=1;$i -le $dm.DeviceInfos.Count;$i++){"
            "$d=$dm.DeviceInfos.Item($i); "
            "$name='اسکنر'; "
            "foreach($p in $d.Properties){if($p.Name -eq 'Name'){$name=[string]$p.Value}}; "
            "$out += [pscustomobject]@{Name=$name;Id=[string]$d.DeviceID}"
            "}; "
            "$out | ConvertTo-Json -Compress"
        )
        try:
            result = self._powershell(script)
            if result.returncode != 0:
                raise RuntimeError(result.stderr.strip())
            raw = result.stdout.strip()
            import json
            data = json.loads(raw) if raw else []
            if isinstance(data, dict):
                data = [data]
            self.scanners = data
            names = [f"{i+1}. {d.get('Name','اسکنر')}" for i, d in enumerate(data)]
            self.scanner_combo["values"] = names
            if names:
                self.scanner_combo.current(0)
                self.status(f"{len(names)} دستگاه اسکنر شناسایی شد")
            else:
                self.scanner_var.set("")
                self.status("اسکنری با WIA شناسایی نشد")
        except Exception as e:
            self.scanners = []
            self.scanner_combo["values"] = []
            self.scanner_var.set("")
            self.status("خطا در شناسایی اسکنر")
            messagebox.showwarning("شناسایی اسکنر",
                "فهرست اسکنرها دریافت نشد. درایور WIA را بررسی کنید.\n\n" + str(e))

    def scan(self):
        if sys.platform != "win32":
            messagebox.showerror("اسکن", "اسکن مستقیم فقط در ویندوز پشتیبانی می‌شود.")
            return
        if not self.scanners:
            self.refresh_scanners()
        idx = self.scanner_combo.current()
        if idx < 0 or idx >= len(self.scanners):
            messagebox.showwarning("انتخاب اسکنر", "ابتدا اسکنر را از فهرست انتخاب کنید.")
            return
        temp = Path(tempfile.gettempdir()) / f"wia_{datetime.now():%Y%m%d_%H%M%S_%f}.bmp"
        target = str(temp).replace("'", "''")
        device_id = str(self.scanners[idx].get("Id", "")).replace("'", "''")
        script = (
            "$dm=New-Object -ComObject WIA.DeviceManager; "
            f"$di=$null; for($i=1;$i -le $dm.DeviceInfos.Count;$i++)"
            f"{{$x=$dm.DeviceInfos.Item($i); if([string]$x.DeviceID -eq '{device_id}'){{$di=$x;break}}}}; "
            "if($null -eq $di){throw 'Scanner not found'}; "
            "$dev=$di.Connect(); "
            "$dlg=New-Object -ComObject WIA.CommonDialog; "
            "$item=$dev.Items.Item(1); "
            f"$resolution={int(self.resolution_var.get())}; "
            "foreach($propId in @(6147,6148)){try{$prop=$item.Properties.Item($propId);$prop.Value=$resolution}catch{}}; "
            "$img=$dlg.ShowTransfer($item,'{B96B3CAB-0728-11D3-9D7B-0000F81EF32E}',$false); "
            f"if($null -ne $img){{$img.SaveFile('{target}')}}"
        )
        try:
            selected_model = self.model_var.get()
            self.status(f"رزولوشن {self.resolution_var.get()} DPI | مدل: {selected_model} | دستگاه: " +
                        self.scanners[idx].get("Name", "اسکنر"))
            result = self._powershell(script, timeout=300)
            if result.returncode != 0:
                raise RuntimeError(result.stderr.strip() or "عملیات اسکن انجام نشد.")
            if not temp.exists():
                self.status("عملیات اسکن لغو شد")
                return
            self.load_image(temp, copy=True)
            self.status("اسکن با موفقیت انجام شد")
        except Exception as e:
            self.status("خطا در اسکن")
            messagebox.showerror("خطای اسکن",
                "اسکن انجام نشد. اتصال دستگاه، انتخاب اسکنر و درایور WIA را بررسی کنید.\n\n" + str(e))

    def import_image(self):
        if Image is None:
            messagebox.showerror("کتابخانه لازم است", "دستور زیر را اجرا کنید:\npython -m pip install Pillow")
            return
        p = filedialog.askopenfilename(
            title="انتخاب تصویر سند",
            filetypes=[("تصاویر", "*.png *.jpg *.jpeg *.bmp *.tif *.tiff"), ("همه فایل‌ها", "*.*")]
        )
        if p:
            self.load_image(Path(p), copy=True)

    def load_image(self, path, copy=False):
        if Image is None:
            messagebox.showerror("کتابخانه لازم است", "Pillow نصب نیست:\npython -m pip install Pillow")
            return
        try:
            im = Image.open(path)
            im.load()
            im = ImageOps.exif_transpose(im)
            if copy:
                ext = Path(path).suffix.lower() or ".png"
                dest = SCAN_DIR / f"document_{datetime.now():%Y%m%d_%H%M%S_%f}{ext}"
                im.save(dest)
                path = dest
            self.image = im.copy()
            self.image_path = Path(path)
            self.rotation = 0
            self.title_var.set(self.image_path.stem)
            self.file_label.config(text=str(self.image_path))
            self.show_preview()
            self.status("سند برای ذخیره یا خروجی PDF آماده است")
        except Exception as e:
            messagebox.showerror("خطا", f"تصویر قابل باز شدن نیست:\n{e}")

    def show_preview(self):
        if self.image is None:
            return
        if not isinstance(self.preview, tk.Canvas):
            return
        cw = max(self.preview.winfo_width(), 200)
        ch = max(self.preview.winfo_height(), 160)
        fit = min((cw - 30) / self.image.width, (ch - 30) / self.image.height)
        scale = max(0.02, fit * self.preview_zoom)
        size = (max(1, int(self.image.width * scale)),
                max(1, int(self.image.height * scale)))
        im = self.image.resize(size, Image.Resampling.LANCZOS)
        self.preview_ref = ImageTk.PhotoImage(im)
        self.preview.delete("all")
        x = (cw - size[0]) // 2 + self.preview_offset[0]
        y = (ch - size[1]) // 2 + self.preview_offset[1]
        self.preview.create_image(x, y, image=self.preview_ref, anchor="nw")
        self.preview_info.config(
            text=f"{self.image.width} × {self.image.height} پیکسل | بزرگنمایی {int(self.preview_zoom*100)}٪")

    def change_preview_zoom(self, factor):
        if self.image is None:
            return
        self.preview_zoom = min(8.0, max(0.15, self.preview_zoom * factor))
        self.show_preview()

    def reset_preview_view(self):
        self.preview_zoom = 1.0
        self.preview_offset = [0, 0]
        self.show_preview()

    def preview_pan_start(self, event):
        self.preview_drag_origin = (event.x, event.y, self.preview_offset[0], self.preview_offset[1])

    def preview_pan_move(self, event):
        if self.preview_drag_origin is None:
            return
        x, y, ox, oy = self.preview_drag_origin
        self.preview_offset = [ox + event.x - x, oy + event.y - y]
        self.show_preview()

    def preview_mousewheel(self, event):
        self.change_preview_zoom(1.15 if event.delta > 0 else 0.87)

    def apply_paper_size(self):
        if not self._require_image():
            return
        name = self.paper_size_var.get()
        if name == "اندازه اصلی":
            return
        # Ratios are width / height; portrait orientation is used by default.
        ratios = {
            "A3": 297 / 420, "A4": 210 / 297, "A5": 148 / 210,
            "A6": 105 / 148, "B4": 250 / 353, "B5": 176 / 250,
            "Letter": 8.5 / 11, "Legal": 8.5 / 14,
            "کارت بانکی": 85.60 / 53.98, "چک": 2.2,
            "رسید": 80 / 180
        }
        ratio = ratios.get(name)
        if not ratio:
            return
        im = self.image
        current = im.width / im.height
        if current > ratio:
            new_w = int(im.height * ratio)
            left = (im.width - new_w) // 2
            box = (left, 0, left + new_w, im.height)
        else:
            new_h = int(im.width / ratio)
            top = (im.height - new_h) // 2
            box = (0, top, im.width, top + new_h)
        self.image = im.crop(box)
        self.preview_zoom = 1.0
        self.preview_offset = [0, 0]
        self.show_preview()
        self.status(f"کادر تصویر به نسبت اندازه {name} برش داده شد؛ ابعاد فیزیکی بدون تغییر DPI تعیین نمی‌شود")

    def rotate_image(self):
        if self.image is None:
            messagebox.showinfo("چرخش", "ابتدا یک تصویر وارد یا اسکن کنید.")
            return
        self.image = self.image.rotate(90, expand=True)
        self.show_preview()
        self.status("پیش‌نمایش چرخانده شد؛ برای نگهداری دائمی، خروجی PDF بگیرید یا تصویر را ذخیره کنید")

    def clear_current(self):
        self.image = self.image_path = self.preview_ref = None
        self.preview.delete("all")
        self.preview.create_text(20, 20, anchor="nw",
                                 text="برای شروع، سندی را اسکن یا وارد کنید",
                                 fill=MUTED, font=("Tahoma", 11))
        self.preview_info.config(text="بدون سند")
        self.preview_zoom = 1.0
        self.preview_offset = [0, 0]
        self.title_var.set("")
        self.file_label.config(text="فایلی انتخاب نشده")
        self.notes.delete("1.0", "end")
        self.status("سند جاری پاک شد")

    def _require_image(self):
        if self.image is None:
            messagebox.showinfo("ویرایش تصویر", "ابتدا یک تصویر اسکن یا وارد کنید.")
            return False
        if ImageEnhance is None:
            messagebox.showerror("کتابخانه لازم است", "Pillow را نصب کنید:\npython -m pip install Pillow")
            return False
        return True

    def grayscale_image(self):
        if not self._require_image():
            return
        self.image = ImageOps.grayscale(self.image).convert("RGB")
        self.show_preview()
        self.status("تصویر به حالت سیاه‌وسفید تبدیل شد")

    def adjust_image(self):
        if not self._require_image():
            return
        win = tk.Toplevel(self.root)
        win.title("تنظیم روشنایی و کنتراست")
        win.configure(bg=BG)
        win.resizable(False, False)
        win.transient(self.root)
        base = self.image.copy().convert("RGB")
        bright = tk.DoubleVar(value=1.0)
        contrast = tk.DoubleVar(value=1.0)
        preview = tk.Label(win, bg="white")
        preview.pack(padx=14, pady=12)
        photo = {"ref": None}

        def update(*_):
            im = ImageEnhance.Brightness(base).enhance(bright.get())
            im = ImageEnhance.Contrast(im).enhance(contrast.get())
            show = im.copy()
            show.thumbnail((520, 340))
            photo["ref"] = ImageTk.PhotoImage(show)
            preview.config(image=photo["ref"])

        tk.Label(win, text="روشنایی", bg=BG, fg=TEXT, font=("Tahoma", 9)).pack(anchor="e", padx=16)
        ttk.Scale(win, from_=0.3, to=2.0, variable=bright, command=update).pack(fill="x", padx=16, pady=5)
        tk.Label(win, text="کنتراست", bg=BG, fg=TEXT, font=("Tahoma", 9)).pack(anchor="e", padx=16)
        ttk.Scale(win, from_=0.3, to=2.0, variable=contrast, command=update).pack(fill="x", padx=16, pady=5)

        def apply():
            im = ImageEnhance.Brightness(base).enhance(bright.get())
            self.image = ImageEnhance.Contrast(im).enhance(contrast.get())
            self.show_preview()
            self.status("تنظیمات تصویر اعمال شد")
            win.destroy()

        buttons = tk.Frame(win, bg=BG)
        buttons.pack(fill="x", padx=16, pady=12)
        ttk.Button(buttons, text="اعمال تغییرات", command=apply).pack(side="right", padx=4)
        ttk.Button(buttons, text="انصراف", command=win.destroy).pack(side="right", padx=4)
        update()

    def crop_image(self):
        if not self._require_image():
            return
        win = tk.Toplevel(self.root)
        win.title("برش تصویر - با ماوس محدوده را انتخاب کنید")
        win.configure(bg=BG)
        win.transient(self.root)
        base = self.image.copy()
        display = base.copy()
        display.thumbnail((850, 560))
        scale_x = base.width / display.width
        scale_y = base.height / display.height
        photo = ImageTk.PhotoImage(display)
        canvas = tk.Canvas(win, width=display.width, height=display.height,
                           bg="#202B3A", highlightthickness=0, cursor="crosshair")
        canvas.pack(padx=12, pady=12)
        canvas.create_image(0, 0, image=photo, anchor="nw")
        canvas.image_ref = photo
        selection = {"start": None, "rect": None, "end": None}

        def down(event):
            selection["start"] = (event.x, event.y)
            if selection["rect"]:
                canvas.delete(selection["rect"])
            selection["rect"] = canvas.create_rectangle(event.x, event.y, event.x, event.y,
                                                          outline="#F59E0B", width=2)

        def drag(event):
            if selection["start"] and selection["rect"]:
                x0, y0 = selection["start"]
                canvas.coords(selection["rect"], x0, y0, event.x, event.y)

        def up(event):
            if selection["start"]:
                selection["end"] = (event.x, event.y)

        canvas.bind("<Button-1>", down)
        canvas.bind("<B1-Motion>", drag)
        canvas.bind("<ButtonRelease-1>", up)

        def apply_crop():
            if not selection["start"] or not selection["end"]:
                messagebox.showwarning("برش", "ابتدا محدوده برش را با ماوس انتخاب کنید.", parent=win)
                return
            x0, y0 = selection["start"]
            x1, y1 = selection["end"]
            left, right = sorted((int(x0 * scale_x), int(x1 * scale_x)))
            top, bottom = sorted((int(y0 * scale_y), int(y1 * scale_y)))
            left, top = max(0, left), max(0, top)
            right, bottom = min(base.width, right), min(base.height, bottom)
            if right - left < 10 or bottom - top < 10:
                messagebox.showwarning("برش", "محدوده انتخاب‌شده خیلی کوچک است.", parent=win)
                return
            self.image = base.crop((left, top, right, bottom))
            self.show_preview()
            self.status("برش تصویر اعمال شد")
            win.destroy()

        row = tk.Frame(win, bg=BG)
        row.pack(fill="x", padx=12, pady=(0, 12))
        ttk.Button(row, text="اعمال برش", command=apply_crop).pack(side="right", padx=4)
        ttk.Button(row, text="انصراف", command=win.destroy).pack(side="right", padx=4)

    def save_edited_image(self):
        if not self._require_image():
            return
        initial = (self.title_var.get().strip() or "edited_scan") + ".jpg"
        path = filedialog.asksaveasfilename(
            title="ذخیره تصویر ویرایش‌شده", defaultextension=".jpg",
            initialfile=initial,
            filetypes=[("JPEG", "*.jpg"), ("PNG", "*.png"), ("TIFF", "*.tif")]
        )
        if not path:
            return
        try:
            ext = Path(path).suffix.lower()
            if ext in (".jpg", ".jpeg"):
                self.image.convert("RGB").save(path, quality=95)
            else:
                self.image.save(path)
            self.status("تصویر ویرایش‌شده ذخیره شد")
            messagebox.showinfo("ذخیره تصویر", f"تصویر ذخیره شد:\n{path}")
        except Exception as e:
            messagebox.showerror("خطا در ذخیره", str(e))

    def export_pdf(self):
        if self.image is None:
            messagebox.showwarning("خروجی PDF", "ابتدا یک تصویر اسکن یا وارد کنید.")
            return
        name = (self.title_var.get().strip() or "document") + ".pdf"
        dest = filedialog.asksaveasfilename(
            title="ذخیره سند به PDF", defaultextension=".pdf",
            initialfile=name, filetypes=[("PDF", "*.pdf")]
        )
        if not dest:
            return
        try:
            self.image.convert("RGB").save(dest, "PDF", resolution=200.0)
            self.status("فایل PDF با موفقیت ذخیره شد")
            if messagebox.askyesno("PDF آماده شد", "فایل PDF ذخیره شد.\nآیا آن را به بایگانی اضافه کنم؟"):
                self.add_archive(dest, title=Path(dest).stem)
        except Exception as e:
            messagebox.showerror("خطا در PDF", str(e))

    def archive_current(self):
        if self.image is None or not self.image_path:
            messagebox.showwarning("بایگانی", "ابتدا سندی را اسکن یا وارد کنید.")
            return
        title = self.title_var.get().strip()
        if not title:
            messagebox.showwarning("عنوان لازم است", "عنوان سند را وارد کنید.")
            return
        self.add_archive(self.image_path, title=title,
                         notes=self.notes.get("1.0", "end").strip())

    def add_archive(self, path, title, notes=""):
        path = Path(path)
        if not path.exists():
            messagebox.showerror("فایل پیدا نشد", str(path))
            return
        try:
            with db() as con:
                con.execute("""INSERT OR REPLACE INTO documents
                    (title,file_path,file_type,notes,created_at) VALUES(?,?,?,?,?)""",
                    (title, str(path), path.suffix.lower(), notes,
                     datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                con.commit()
            self.refresh_archive()
            self.refresh_stats()
            self.status("سند در بایگانی ثبت شد")
        except Exception as e:
            messagebox.showerror("خطای بایگانی", str(e))

    def refresh_archive(self):
        if not hasattr(self, "tree"):
            return
        for item in self.tree.get_children():
            self.tree.delete(item)
        term = f"%{self.search_var.get().strip()}%"
        with db() as con:
            rows = con.execute("""SELECT id,title,file_type,created_at,file_path
                FROM documents WHERE title LIKE ? OR notes LIKE ?
                ORDER BY id DESC""", (term, term)).fetchall()
        for row in rows:
            self.tree.insert("", "end", values=row)

    def selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("انتخاب سند", "یک سند از بایگانی انتخاب کنید.")
            return None
        return self.tree.item(sel[0], "values")

    def open_selected(self, event=None):
        row = self.selected()
        if not row:
            return
        p = Path(row[4])
        if not p.exists():
            messagebox.showerror("فایل پیدا نشد", str(p))
            return
        try:
            if sys.platform == "win32":
                os.startfile(str(p))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(p)])
            else:
                subprocess.Popen(["xdg-open", str(p)])
        except Exception as e:
            messagebox.showerror("خطا", str(e))

    def delete_selected(self):
        row = self.selected()
        if not row:
            return
        if not messagebox.askyesno("تأیید حذف",
            f"«{row[1]}» از فهرست بایگانی حذف شود؟\nفایل اصلی حذف نخواهد شد."):
            return
        with db() as con:
            con.execute("DELETE FROM documents WHERE id=?", (row[0],))
            con.commit()
        self.refresh_archive()
        self.refresh_stats()
        self.status("رکورد از بایگانی حذف شد؛ فایل اصلی محفوظ است")

    def open_folder(self):
        SCAN_DIR.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform == "win32":
                os.startfile(str(SCAN_DIR))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(SCAN_DIR)])
            else:
                subprocess.Popen(["xdg-open", str(SCAN_DIR)])
        except Exception as e:
            messagebox.showerror("خطا", str(e))


def main():
    try:
        ensure_storage()
        root = tk.Tk()
        app = ScannerPro(root)
        root.mainloop()
    except Exception as exc:
        details = traceback.format_exc()
        try:
            import tkinter.messagebox as mb
            mb.showerror("خطای اجرای دستیار اسکنر",
                         f"برنامه با خطا روبه‌رو شد:\\n{exc}\\n\\nجزئیات:\\n{details}")
        except Exception:
            print(details, file=sys.stderr)
        raise


if __name__ == "__main__":
    main()
