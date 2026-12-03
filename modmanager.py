import os
import shutil
import json
import hashlib
import zipfile
import tempfile
import subprocess
import sys
import threading
import ctypes
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

# Enable crisp High-DPI rendering on Windows
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

try:
    import py7zr
except ImportError:
    py7zr = None

try:
    import rarfile  # only used to LIST .rar contents; extraction goes through 7-Zip
except ImportError:
    rarfile = None


def find_7zip():
    """Locate 7-Zip: the copy bundled inside the .exe first, then a system install."""
    bundle_dir = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    candidates = [
        os.path.join(bundle_dir, "7zip", "7z.exe"),
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "7-Zip", "7z.exe"),
        os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "7-Zip", "7z.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "7-Zip", "7z.exe"),
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    for name in ("7z", "7zz", "7za"):
        found = shutil.which(name)
        if found:
            return found
    return None


APP_DATA_DIR = os.path.join(os.getenv("LOCALAPPDATA", os.path.expanduser("~")), "MHWModManager")
DATA_FILE = os.path.join(APP_DATA_DIR, "modmanager_data.json")
LEGACY_CONFIG_FILE = "config.json"
LEGACY_MANIFEST_FILE = "installed_manifest.json"
SUPPORTED_ARCHIVES = (".zip", ".7z", ".rar")

# Modern Dark Palette
THEME = {
    "bg_dark": "#14151e",
    "bg_card": "#1d1f2b",
    "bg_input": "#262938",
    "bg_hover": "#2f3346",
    "border": "#32364a",
    "text_main": "#e4e7f5",
    "text_muted": "#727894",
    "accent_blue": "#5c9cf5",
    "accent_blue_hover": "#74acfa",
    "accent_green": "#3fb97c",
    "accent_green_hover": "#4fd190",
    "accent_red": "#e05a6d",
    "accent_red_hover": "#ed7283",
    "status_installed": "#4fd190",
    "status_partial": "#f0a848",
    "status_uninstalled": "#7a8099",
    "row_even": "#1d1f2b",
    "selection": "#33476b",
}


def compute_file_md5(filepath):
    hasher = hashlib.md5()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def file_signature(path):
    """Cheap change-detector (size + mtime in ns); no file contents are read."""
    try:
        st = os.stat(path)
        return [st.st_size, st.st_mtime_ns]
    except OSError:
        return None


class ModernButton(tk.Button):
    """Flat, modern button with hover state transitions."""

    def __init__(self, parent, text, command=None, bg_color=THEME["bg_input"],
                 hover_color=THEME["bg_hover"], fg_color=THEME["text_main"],
                 font=("Segoe UI", 9, "bold"), padx=14, pady=6, **kwargs):
        super().__init__(
            parent,
            text=text,
            command=command,
            bg=bg_color,
            fg=fg_color,
            activebackground=hover_color,
            activeforeground=fg_color,
            relief="flat",
            bd=0,
            cursor="hand2",
            font=font,
            padx=padx,
            pady=pady,
            **kwargs
        )
        self.default_bg = bg_color
        self.hover_bg = hover_color
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)

    def _on_enter(self, _):
        if str(self["state"]) != "disabled":
            self.config(bg=self.hover_bg)

    def _on_leave(self, _):
        if str(self["state"]) != "disabled":
            self.config(bg=self.default_bg)


def apply_dark_styles(root):
    style = ttk.Style(root)
    style.theme_use("clam")

    root.configure(bg=THEME["bg_dark"])
    style.configure(".", background=THEME["bg_dark"], foreground=THEME["text_main"], font=("Segoe UI", 9))

    # Treeview
    style.configure(
        "Treeview",
        background=THEME["row_even"],
        foreground=THEME["text_main"],
        fieldbackground=THEME["row_even"],
        borderwidth=0,
        rowheight=32,
        font=("Segoe UI", 9),
    )
    style.configure(
        "Treeview.Heading",
        background=THEME["bg_input"],
        foreground=THEME["text_muted"],
        borderwidth=0,
        padding=[10, 8],
        font=("Segoe UI", 9, "bold"),
    )
    style.map(
        "Treeview.Heading",
        background=[("active", THEME["bg_hover"])],
        foreground=[("active", THEME["text_main"])],
    )
    style.map(
        "Treeview",
        background=[("selected", THEME["selection"])],
        foreground=[("selected", "#ffffff")],
    )

    # Scrollbar
    style.configure(
        "Vertical.TScrollbar",
        background=THEME["bg_input"],
        troughcolor=THEME["bg_card"],
        borderwidth=0,
        arrowsize=12,
    )
    style.map("Vertical.TScrollbar", background=[("active", THEME["bg_hover"])])

    # Progressbar
    style.configure(
        "Modern.Horizontal.TProgressbar",
        troughcolor=THEME["bg_input"],
        background=THEME["accent_blue"],
        borderwidth=0,
        thickness=10,
    )


class ProgressPopup:
    def __init__(self, parent, title, total_files):
        self.top = tk.Toplevel(parent)
        self.top.title(title)
        self.top.geometry("480x155")
        self.top.resizable(False, False)
        self.top.configure(bg=THEME["bg_card"])
        self.top.transient(parent)
        self.top.grab_set()
        self.top.protocol("WM_DELETE_WINDOW", lambda: None)

        parent.update_idletasks()
        x = parent.winfo_x() + (parent.winfo_width() // 2) - 240
        y = parent.winfo_y() + (parent.winfo_height() // 2) - 77
        self.top.geometry(f"+{x}+{y}")

        container = tk.Frame(self.top, bg=THEME["bg_card"], padx=20, pady=18)
        container.pack(fill="both", expand=True)

        self.status_label = tk.Label(
            container, text="Preparing files...", bg=THEME["bg_card"],
            fg=THEME["text_main"], font=("Segoe UI", 10, "bold"), anchor="w"
        )
        self.status_label.pack(fill="x", pady=(0, 4))

        self.file_label = tk.Label(
            container, text="", bg=THEME["bg_card"],
            fg=THEME["text_muted"], font=("Segoe UI", 8), anchor="w"
        )
        self.file_label.pack(fill="x", pady=(0, 14))

        self.progress = ttk.Progressbar(
            container,
            style="Modern.Horizontal.TProgressbar",
            orient="horizontal",
            length=440,
            mode="determinate",
            maximum=max(total_files, 1),
        )
        self.progress.pack(fill="x")

    def update_progress(self, current, total, current_file):
        self.progress["value"] = current
        self.status_label.config(text=f"Processing file {current} of {total}...")
        display_name = current_file if len(current_file) <= 60 else "..." + current_file[-57:]
        self.file_label.config(text=display_name)

    def close(self):
        self.top.grab_release()
        self.top.destroy()


class ConflictResolutionDialog:
    def __init__(self, parent, conflicts, conflicting_mods):
        self.result_mode = "cancel"
        self.file_decisions = {c["rel_path"]: "new" for c in conflicts}

        self.top = tk.Toplevel(parent)
        self.top.title("File Conflict Detected")
        self.top.minsize(820, 560)
        self.top.configure(bg=THEME["bg_dark"])
        self.top.transient(parent)
        self.top.grab_set()
        self.top.protocol("WM_DELETE_WINDOW", self.on_cancel)

        parent.update_idletasks()
        w, h = 920, 640
        x = max(parent.winfo_x() + (parent.winfo_width() - w) // 2, 0)
        y = max(parent.winfo_y() + (parent.winfo_height() - h) // 2, 0)
        self.top.geometry(f"{w}x{h}+{x}+{y}")

        # Footer is packed FIRST (anchored to the bottom) so it can never be
        # pushed off-screen or clipped by the expanding table.
        footer_card = tk.Frame(self.top, bg=THEME["bg_card"], padx=16, pady=14)
        footer_card.pack(side="bottom", fill="x", padx=16, pady=(6, 14))

        # 1. Header Card
        header_card = tk.Frame(self.top, bg=THEME["bg_card"], padx=18, pady=12)
        header_card.pack(fill="x", padx=16, pady=(14, 8))

        tk.Label(
            header_card,
            text=f"⚠  {len(conflicts)} Conflicting File(s) Found",
            bg=THEME["bg_card"],
            fg=THEME["status_partial"],
            font=("Segoe UI", 11, "bold"),
            anchor="w",
        ).pack(fill="x")

        mods_str = ", ".join(sorted(conflicting_mods)) if conflicting_mods else "Untracked Files"
        msg = (
            f"Already installed by: {mods_str}\n"
            "• To completely replace the old mod(s), click the red button at the bottom.\n"
            "• To mix files (Expert Mode), double-click any row below to toggle between 'Install New' and 'Keep Existing', then click the green button."
        )
        tk.Label(
            header_card,
            text=msg,
            bg=THEME["bg_card"],
            fg=THEME["text_muted"],
            font=("Segoe UI", 9),
            justify="left",
            wraplength=840,
            anchor="w",
        ).pack(fill="x", pady=(4, 0))

        # 2. Quick Toggle Toolbar
        quick_bar = tk.Frame(self.top, bg=THEME["bg_dark"], pady=4)
        quick_bar.pack(fill="x", padx=16)

        def _group_label(text, padx):
            tk.Label(
                quick_bar, text=text, bg=THEME["bg_dark"], fg=THEME["text_muted"],
                font=("Segoe UI", 8, "bold")
            ).pack(side="left", padx=padx)

        def _quick_btn(text, choice, handler, last=False):
            ModernButton(
                quick_bar, text=text, command=lambda: handler(choice),
                bg_color=THEME["bg_input"], hover_color=THEME["bg_hover"],
                fg_color=THEME["status_installed"] if choice == "new" else THEME["accent_blue"],
                padx=14, pady=5, font=("Segoe UI", 9, "bold"), width=13,
            ).pack(side="left", padx=(0, 14 if last else 6))

        _group_label("All files:", (0, 8))
        _quick_btn("Install New", "new", self.set_all_action)
        _quick_btn("Keep Existing", "keep", self.set_all_action, last=True)

        tk.Frame(quick_bar, bg=THEME["border"], width=1).pack(side="left", fill="y", pady=2, padx=(0, 14))

        _group_label("Selected files:", (0, 8))
        _quick_btn("Install New", "new", self.set_selected_action)
        _quick_btn("Keep Existing", "keep", self.set_selected_action, last=True)

        # 3. Conflict Table
        table_card = tk.Frame(self.top, bg=THEME["bg_card"], padx=1, pady=1)
        table_card.pack(fill="both", expand=True, padx=16, pady=6)

        cols = ("file", "existing", "incoming", "action")
        self.tree = ttk.Treeview(table_card, columns=cols, show="headings", selectmode="extended")
        self.tree.heading("file", text="Conflicting File Path")
        self.tree.heading("existing", text="Currently Owned By")
        self.tree.heading("incoming", text="Incoming Mod")
        self.tree.heading("action", text="Per-File Decision")

        self.tree.column("file", width=340, anchor="w")
        self.tree.column("existing", width=175, anchor="center")
        self.tree.column("incoming", width=175, anchor="center")
        self.tree.column("action", width=130, anchor="center")

        sb = ttk.Scrollbar(table_card, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        self.tree.tag_configure("use_new", foreground=THEME["status_installed"])
        self.tree.tag_configure("keep_old", foreground=THEME["accent_blue"])

        self.item_to_rel = {}
        for c in conflicts:
            item_id = self.tree.insert(
                "", "end",
                values=(c["rel_path"], c["existing_mod"], c["new_mod"], "Install New"),
                tags=("use_new",),
            )
            self.item_to_rel[item_id] = c["rel_path"]

        self.tree.bind("<Double-1>", self.toggle_selected_rows)

        # 4. Bottom Action Footer (footer_card was created and packed above)
        btn_font = ("Segoe UI", 9, "bold")

        ModernButton(
            footer_card,
            text="Replace Old Mod(s) Completely",
            command=self.on_overwrite,
            bg_color=THEME["accent_red"],
            hover_color=THEME["accent_red_hover"],
            fg_color="#ffffff",
            font=btn_font, padx=20, pady=9,
        ).pack(side="left", padx=(0, 10))

        ModernButton(
            footer_card,
            text="Install Using Per-File Decisions",
            command=self.on_expert,
            bg_color=THEME["accent_green"],
            hover_color=THEME["accent_green_hover"],
            fg_color="#0f1a14",
            font=btn_font, padx=20, pady=9,
        ).pack(side="left")

        ModernButton(
            footer_card,
            text="Cancel",
            command=self.on_cancel,
            font=btn_font, padx=24, pady=9,
        ).pack(side="right")

    def _apply_row_visual(self, item_id, choice):
        vals = list(self.tree.item(item_id, "values"))
        vals[3] = "Install New" if choice == "new" else "Keep Existing"
        tag = "use_new" if choice == "new" else "keep_old"
        self.tree.item(item_id, values=vals, tags=(tag,))

    def toggle_selected_rows(self, _event=None):
        for item_id in self.tree.selection():
            rel = self.item_to_rel[item_id]
            new_choice = "keep" if self.file_decisions[rel] == "new" else "new"
            self.file_decisions[rel] = new_choice
            self._apply_row_visual(item_id, new_choice)

    def set_selected_action(self, choice):
        for item_id in self.tree.selection():
            rel = self.item_to_rel[item_id]
            self.file_decisions[rel] = choice
            self._apply_row_visual(item_id, choice)

    def set_all_action(self, choice):
        for item_id, rel in self.item_to_rel.items():
            self.file_decisions[rel] = choice
            self._apply_row_visual(item_id, choice)

    def on_overwrite(self):
        self.result_mode = "overwrite"
        self.close()

    def on_expert(self):
        self.result_mode = "expert"
        self.close()

    def on_cancel(self):
        self.result_mode = "cancel"
        self.close()

    def close(self):
        self.top.grab_release()
        self.top.destroy()


class MHWModManagerGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Monster Hunter World — NativePC Mod Manager")
        self.root.geometry("960x680")
        self.root.minsize(800, 560)

        apply_dark_styles(root)

        self.app_data = self.load_unified_data()
        self.config = self.app_data.setdefault("settings", {})
        self.manifest = self.app_data.setdefault("manifest", {})

        self.mods_data = []
        self.invalid_items = []
        self.invalid_row_ids = set()  # tree rows for mods that can't be installed

        # --- HEADER BAR ---
        header = tk.Frame(root, bg=THEME["bg_dark"], padx=20, pady=14)
        header.pack(fill="x")

        title_col = tk.Frame(header, bg=THEME["bg_dark"])
        title_col.pack(side="left")

        tk.Label(
            title_col,
            text="MHW NativePC Mod Manager",
            bg=THEME["bg_dark"],
            fg=THEME["text_main"],
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w")

        tk.Label(
            title_col,
            text="Manage folder & archive mods with conflict detection and file ownership tracking",
            bg=THEME["bg_dark"],
            fg=THEME["text_muted"],
            font=("Segoe UI", 9),
        ).pack(anchor="w")

        self.stats_badge = tk.Label(
            header,
            text="0 / 0 Installed",
            bg=THEME["bg_card"],
            fg=THEME["accent_blue"],
            font=("Segoe UI", 9, "bold"),
            padx=14,
            pady=6,
        )
        self.stats_badge.pack(side="right", anchor="center")

        # --- DIRECTORY CONFIGURATION CARD ---
        path_card = tk.Frame(root, bg=THEME["bg_card"], padx=16, pady=12)
        path_card.pack(fill="x", padx=20, pady=(0, 12))

        self.mods_dir_var = tk.StringVar(value=self.config.get("mods_dir", ""))
        self.game_dir_var = tk.StringVar(
            value=self.config.get("game_dir", "")
        )

        self._build_path_row(path_card, 0, "Mods Library Folder", self.mods_dir_var, self.browse_mods_dir)
        self._build_path_row(path_card, 1, "Game nativePC Folder", self.game_dir_var, self.browse_game_dir)
        path_card.columnconfigure(1, weight=1)

        # --- SEARCH & FILTER TOOLBAR ---
        toolbar = tk.Frame(root, bg=THEME["bg_dark"])
        toolbar.pack(fill="x", padx=20, pady=(0, 10))

        search_box = tk.Frame(toolbar, bg=THEME["bg_input"], padx=10, pady=4)
        search_box.pack(side="left", fill="x", expand=True, padx=(0, 12))

        tk.Label(search_box, text="Search:", bg=THEME["bg_input"], fg=THEME["text_muted"], font=("Segoe UI", 9)).pack(
            side="left", padx=(0, 6)
        )
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.apply_filters())

        search_entry = tk.Entry(
            search_box,
            textvariable=self.search_var,
            bg=THEME["bg_input"],
            fg=THEME["text_main"],
            insertbackground=THEME["text_main"],
            relief="flat",
            bd=0,
            font=("Segoe UI", 9),
        )
        search_entry.pack(side="left", fill="x", expand=True)

        self.filter_mode = tk.StringVar(value="all")
        filter_group = tk.Frame(toolbar, bg=THEME["bg_dark"])
        filter_group.pack(side="right")

        self.filter_buttons = {}
        for key, label in [("all", "All"), ("installed", "Installed"), ("not_installed", "Not Installed")]:
            btn = ModernButton(
                filter_group,
                text=label,
                command=lambda k=key: self.set_filter_mode(k),
                padx=12,
                pady=5,
                font=("Segoe UI", 8, "bold"),
            )
            btn.pack(side="left", padx=2)
            self.filter_buttons[key] = btn
        self._highlight_active_filter()

        # --- MOD LIST (valid mods + mods with a bad structure, in one list) ---
        self.content_holder = tk.Frame(root, bg=THEME["bg_card"], padx=1, pady=1)
        self.content_holder.pack(fill="both", expand=True, padx=20, pady=(8, 4))

        columns = ("name", "type", "status")
        self.tree_valid = ttk.Treeview(self.content_holder, columns=columns, show="headings", selectmode="extended")
        self.tree_valid.heading("name", text="Mod Name")
        self.tree_valid.heading("type", text="Format")
        self.tree_valid.heading("status", text="Installation Status")
        self.tree_valid.column("name", width=520, anchor="w")
        self.tree_valid.column("type", width=80, anchor="center")
        self.tree_valid.column("status", width=250, anchor="center")

        scrollbar_v = ttk.Scrollbar(self.content_holder, orient="vertical", command=self.tree_valid.yview)
        self.tree_valid.configure(yscrollcommand=scrollbar_v.set)
        self.tree_valid.pack(side="left", fill="both", expand=True)
        scrollbar_v.pack(side="right", fill="y")

        self.tree_valid.tag_configure("installed", foreground=THEME["status_installed"])
        self.tree_valid.tag_configure("not_installed", foreground=THEME["status_uninstalled"])
        self.tree_valid.tag_configure("partial", foreground=THEME["status_partial"])
        self.tree_valid.tag_configure("invalid", foreground=THEME["status_partial"])

        # --- BOTTOM ACTION BAR ---
        footer = tk.Frame(root, bg=THEME["bg_dark"], padx=20, pady=14)
        footer.pack(fill="x")

        self.btn_refresh = ModernButton(footer, text="↻  Refresh List", command=self.refresh_mods)
        self.btn_refresh.pack(side="left")

        self.btn_select_all = ModernButton(footer, text="☑  Select All", command=self.toggle_select_all)
        self.btn_select_all.pack(side="left", padx=(8, 0))
        self.tree_valid.bind("<Control-a>", lambda e: (self.select_all_mods(), "break")[1])
        self.tree_valid.bind("<Control-A>", lambda e: (self.select_all_mods(), "break")[1])

        self.selection_label = tk.Label(
            footer,
            text="Tip: Hold Ctrl or Shift to select multiple mods",
            bg=THEME["bg_dark"],
            fg=THEME["text_muted"],
            font=("Segoe UI", 8),
        )
        self.selection_label.pack(side="left", padx=14)

        self.tree_valid.bind("<<TreeviewSelect>>", self._on_selection_change)

        self.btn_uninstall = ModernButton(
            footer,
            text="Uninstall Selected",
            command=self.uninstall_selected_mods,
            bg_color=THEME["accent_red"],
            hover_color=THEME["accent_red_hover"],
            fg_color="#ffffff",
        )
        self.btn_uninstall.pack(side="right", padx=(8, 0))

        self.btn_install = ModernButton(
            footer,
            text="Install Selected",
            command=self.install_selected_mods,
            bg_color=THEME["accent_green"],
            hover_color=THEME["accent_green_hover"],
            fg_color="#0f1a14",
        )
        self.btn_install.pack(side="right")

        self.refresh_mods()
        self.root.after(200, self._first_run_setup)

    def load_json_file(self, path, default):
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return default

    def load_unified_data(self):
        """Loads unified data from %LOCALAPPDATA%\\MHWModManager\\modmanager_data.json, migrating legacy files if present."""
        data = self.load_json_file(DATA_FILE, {"settings": {}, "manifest": {}})
        if not isinstance(data, dict):
            data = {"settings": {}, "manifest": {}}

        settings = data.setdefault("settings", {})
        manifest = data.setdefault("manifest", {})

        migrated = False
        if not settings and os.path.exists(LEGACY_CONFIG_FILE):
            old_cfg = self.load_json_file(LEGACY_CONFIG_FILE, {})
            if isinstance(old_cfg, dict) and old_cfg:
                settings.update(old_cfg)
                migrated = True

        if not manifest and os.path.exists(LEGACY_MANIFEST_FILE):
            old_man = self.load_json_file(LEGACY_MANIFEST_FILE, {})
            if isinstance(old_man, dict) and old_man:
                manifest.update(old_man)
                migrated = True

        if migrated or not os.path.exists(DATA_FILE):
            self.save_unified_data(data)

        return data

    def save_unified_data(self, data=None):
        if data is None:
            data = self.app_data
        try:
            os.makedirs(APP_DATA_DIR, exist_ok=True)
            with open(DATA_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4)
        except Exception as e:
            print(f"Error saving {DATA_FILE}: {e}")

    def save_config(self):
        self.app_data["settings"] = {
            "mods_dir": self.mods_dir_var.get(),
            "game_dir": self.game_dir_var.get(),
        }
        self.config = self.app_data["settings"]
        self.save_unified_data()

    def save_manifest(self):
        self.app_data["manifest"] = self.manifest
        self.save_unified_data()

    def _build_path_row(self, parent, row, label_text, var, browse_cmd):
        pady = (0, 8) if row == 0 else (0, 0)
        tk.Label(
            parent,
            text=label_text,
            bg=THEME["bg_card"],
            fg=THEME["text_muted"],
            font=("Segoe UI", 9, "bold"),
            width=20,
            anchor="w",
        ).grid(row=row, column=0, sticky="w", pady=pady)

        entry_wrap = tk.Frame(parent, bg=THEME["bg_input"], padx=8, pady=5)
        entry_wrap.grid(row=row, column=1, sticky="ew", padx=(8, 8), pady=pady)

        entry = tk.Entry(
            entry_wrap,
            textvariable=var,
            bg=THEME["bg_input"],
            fg=THEME["text_main"],
            insertbackground=THEME["text_main"],
            relief="flat",
            bd=0,
            font=("Segoe UI", 9),
        )
        entry.pack(fill="x")

        ModernButton(
            parent, text="Browse", command=browse_cmd, padx=12, pady=4, font=("Segoe UI", 8, "bold")
        ).grid(row=row, column=2, pady=pady)

    def _selectable_ids(self):
        """Rows that can actually be installed (everything except invalid-structure rows)."""
        return [i for i in self.tree_valid.get_children() if i not in self.invalid_row_ids]

    def select_all_mods(self):
        ids = self._selectable_ids()
        if ids:
            self.tree_valid.selection_set(ids)

    def toggle_select_all(self):
        ids = self._selectable_ids()
        if ids and set(self.tree_valid.selection()) >= set(ids):
            self.tree_valid.selection_remove(self.tree_valid.selection())
        else:
            self.select_all_mods()

    def _on_selection_change(self, _event=None):
        # Rows with a bad structure can't be installed, so never keep them selected.
        bad = [i for i in self.tree_valid.selection() if i in self.invalid_row_ids]
        if bad:
            self.tree_valid.selection_remove(bad)
            return  # selection_remove fires this handler again

        selected = self.tree_valid.selection()
        count = len(selected)
        if count == 0:
            self.selection_label.config(text="Tip: Hold Ctrl or Shift to select multiple mods")
        else:
            self.selection_label.config(text=f"{count} mod(s) selected")

        ids = self._selectable_ids()
        all_selected = bool(ids) and set(selected) >= set(ids)
        self.btn_select_all.config(text="☐  Deselect All" if all_selected else "☑  Select All")

    def set_filter_mode(self, mode):
        self.filter_mode.set(mode)
        self._highlight_active_filter()
        self.apply_filters()

    def _highlight_active_filter(self):
        active = self.filter_mode.get()
        for key, btn in self.filter_buttons.items():
            if key == active:
                btn.default_bg = THEME["accent_blue"]
                btn.hover_bg = THEME["accent_blue_hover"]
                btn.config(bg=THEME["accent_blue"], fg="#ffffff")
            else:
                btn.default_bg = THEME["bg_input"]
                btn.hover_bg = THEME["bg_hover"]
                btn.config(bg=THEME["bg_input"], fg=THEME["text_muted"])

    def browse_mods_dir(self):
        folder = filedialog.askdirectory(title="Select Mods Directory")
        if folder:
            self.mods_dir_var.set(folder)
            self.save_config()
            self.mods_data.clear()
            self.invalid_items.clear()
            self.apply_filters()
            self.refresh_mods()

    @staticmethod
    def _normalize_game_dir(folder):
        """If the user picked the game's root folder, use its nativePC subfolder."""
        sub = os.path.join(folder, "nativePC")
        if os.path.basename(os.path.normpath(folder)).lower() != "nativepc" and os.path.isdir(sub):
            return sub
        return folder

    def browse_game_dir(self):
        folder = filedialog.askdirectory(title="Select Game nativePC Directory")
        if folder:
            self.game_dir_var.set(self._normalize_game_dir(folder))
            self.save_config()
            self.refresh_mods()

    def _first_run_setup(self):
        """On first launch (no saved paths), explain what is needed and ask for both folders."""
        need_mods = not self.mods_dir_var.get().strip()
        need_game = not self.game_dir_var.get().strip()
        if not (need_mods or need_game):
            return

        messagebox.showinfo(
            "Welcome to the MHW Mod Manager",
            "Before you start, please select two folders:\n\n"
            "1. Mods Library folder - where you keep your downloaded mods "
            "(folders containing 'nativePC', or .zip / .7z / .rar archives).\n\n"
            "2. Game nativePC folder - the 'nativePC' folder inside your "
            "Monster Hunter World installation.\n\n"
            "You can change them any time with the Browse buttons.",
            parent=self.root,
        )

        if need_mods:
            folder = filedialog.askdirectory(parent=self.root, title="Step 1/2 - Select your Mods Library folder")
            if folder:
                self.mods_dir_var.set(folder)
        if need_game:
            folder = filedialog.askdirectory(
                parent=self.root, title="Step 2/2 - Select the Monster Hunter World 'nativePC' folder"
            )
            if folder:
                self.game_dir_var.set(self._normalize_game_dir(folder))

        self.save_config()
        self.refresh_mods()

    def inspect_archive(self, archive_path):
        """Cached wrapper: an archive's listing is only re-read if the file changed."""
        cache = self.app_data.setdefault("scan_cache", {}).setdefault("archives", {})
        sig = file_signature(archive_path)
        entry = cache.get(archive_path)
        if entry and sig is not None and entry.get("sig") == sig:
            return entry["valid"], entry["rel_paths"], entry["prefix"], entry["reason"]

        result = self._inspect_archive_uncached(archive_path)
        if sig is not None:
            valid, rel_paths, prefix, reason = result
            # Don't cache failures caused by a missing optional library.
            if valid or not reason.startswith("Install '"):
                cache[archive_path] = {
                    "sig": sig, "valid": valid, "rel_paths": rel_paths,
                    "prefix": prefix, "reason": reason,
                }
        return result

    def _inspect_archive_uncached(self, archive_path):
        ext = os.path.splitext(archive_path)[1].lower()
        entries = []

        try:
            if ext == ".zip":
                with zipfile.ZipFile(archive_path, "r") as zf:
                    entries = [info.filename for info in zf.infolist() if not info.is_dir()]
            elif ext == ".7z":
                if py7zr is None:
                    return False, [], "", "Install 'py7zr' to read .7z"
                with py7zr.SevenZipFile(archive_path, "r") as szf:
                    entries = [f.filename for f in szf.list() if not f.is_directory]
            elif ext == ".rar":
                if rarfile is None:
                    return False, [], "", "Install 'rarfile' to read .rar"
                with rarfile.RarFile(archive_path, "r") as rf:
                    entries = [info.filename for info in rf.infolist() if not info.is_dir()]
        except Exception as e:
            return False, [], "", f"Archive read error: {e}"

        if not entries:
            return False, [], "", "Empty archive"

        normalized = [e.replace("\\", "/").lstrip("/") for e in entries]

        direct_idx = [i for i, p in enumerate(normalized) if p.lower().startswith("nativepc/")]
        if direct_idx:
            prefix = normalized[direct_idx[0]].split("/")[0] + "/"
            rel_paths = [os.path.normpath(p[len(prefix):]) for p in normalized if p.startswith(prefix) and p[len(prefix):]]
            return True, rel_paths, prefix, ""

        top_levels = {p.split("/")[0] for p in normalized if "/" in p}
        if len(top_levels) == 1:
            wrapper = next(iter(top_levels))
            sub_prefix_lower = f"{wrapper.lower()}/nativepc/"
            matching = [p for p in normalized if p.lower().startswith(sub_prefix_lower)]
            if matching:
                exact_parts = matching[0].split("/")
                prefix = f"{exact_parts[0]}/{exact_parts[1]}/"
                rel_paths = [os.path.normpath(p[len(prefix):]) for p in matching if p[len(prefix):]]
                return True, rel_paths, prefix, ""

        return False, [], "", "Missing nativePC folder structure"

    def reconcile_untracked_files(self, scanned_mods, game_dir, report=None):
        """Adopt files already in the game folder into the manifest.
        Returns True if the manifest changed (caller saves it).
        Expensive work (hashing, archive extraction) is cached by file signature,
        so only the first scan after something changes is slow."""
        if not os.path.exists(game_dir):
            return False

        cache = self.app_data.setdefault("scan_cache", {})
        hash_cache = cache.setdefault("disk_hashes", {})
        recon_cache = cache.setdefault("reconciled", {})

        stale_keys = [
            rel for rel in self.manifest
            if not os.path.exists(os.path.join(game_dir, rel))
        ]
        manifest_changed = bool(stale_keys)
        for k in stale_keys:
            del self.manifest[k]

        candidate_rel_paths = set()
        for mod in scanned_mods:
            for rel in mod["rel_paths"]:
                norm_rel = os.path.normpath(rel)
                if norm_rel not in self.manifest and os.path.exists(os.path.join(game_dir, norm_rel)):
                    candidate_rel_paths.add(norm_rel)

        if not candidate_rel_paths:
            return manifest_changed

        def disk_hash(rel):
            full = os.path.join(game_dir, rel)
            sig = file_signature(full)
            if sig is None:
                return None
            key = full
            entry = hash_cache.get(key)
            if entry and entry.get("sig") == sig:
                return entry["md5"]
            try:
                md5 = compute_file_md5(full)
            except Exception:
                return None
            hash_cache[key] = {"sig": sig, "md5": md5}
            return md5

        disk_hashes = {}
        total = len(candidate_rel_paths)
        for i, rel in enumerate(sorted(candidate_rel_paths), 1):
            h = disk_hash(rel)
            if h:
                disk_hashes[rel] = h
            if report and i % 25 == 0:
                report(f"Checking game files {i}/{total}…")

        for mod in scanned_mods:
            if mod["kind"] != "folder":
                continue
            for rel in mod["rel_paths"]:
                norm_rel = os.path.normpath(rel)
                if norm_rel in disk_hashes and norm_rel not in self.manifest:
                    src_file = os.path.join(mod["source_path"], norm_rel)
                    try:
                        if os.path.getsize(src_file) == os.path.getsize(os.path.join(game_dir, norm_rel)):
                            if compute_file_md5(src_file) == disk_hashes[norm_rel]:
                                self.manifest[norm_rel] = mod["name"]
                                manifest_changed = True
                    except Exception:
                        pass

        remaining = {r for r in disk_hashes if r not in self.manifest}
        if remaining:
            for mod in scanned_mods:
                if mod["kind"] != "archive":
                    continue
                mod_set = {os.path.normpath(r) for r in mod["rel_paths"]}
                overlap = remaining & mod_set
                if not overlap:
                    continue

                # Skip the (slow) extraction if this exact archive was already
                # compared against these exact game files and nothing matched.
                sig_parts = [file_signature(mod["source_path"])]
                for r in sorted(overlap):
                    sig_parts.append([r, file_signature(os.path.join(game_dir, r))])
                recon_key = f"{mod['source_path']}|{game_dir}"
                if recon_cache.get(recon_key) == sig_parts:
                    continue

                if report:
                    report(f"Comparing {mod['name']}…")
                try:
                    with tempfile.TemporaryDirectory() as temp_dir:
                        self.extract_archive_to_temp(mod["source_path"], temp_dir)
                        extracted_nativepc = os.path.join(temp_dir, os.path.normpath(mod["prefix"]))
                        for norm_rel in list(overlap):
                            src_file = os.path.join(extracted_nativepc, norm_rel)
                            if os.path.exists(src_file) and compute_file_md5(src_file) == disk_hashes[norm_rel]:
                                self.manifest[norm_rel] = mod["name"]
                                remaining.discard(norm_rel)
                                manifest_changed = True
                    recon_cache[recon_key] = sig_parts
                except Exception:
                    pass

        return manifest_changed

    def evaluate_mod_status(self, mod_name, rel_paths, game_nativepc_path):
        if not os.path.exists(game_nativepc_path):
            return "Game Folder Missing", "not_installed"
        if not rel_paths:
            return "Empty Mod", "not_installed"

        total_files = len(rel_paths)
        owned_and_present = 0

        for rel in rel_paths:
            norm_rel = os.path.normpath(rel)
            if self.manifest.get(norm_rel) == mod_name and os.path.exists(os.path.join(game_nativepc_path, norm_rel)):
                owned_and_present += 1

        if owned_and_present == total_files:
            return "Installed", "installed"
        elif owned_and_present > 0:
            return f"Partially Installed ({owned_and_present}/{total_files})", "partial"
        else:
            return "Not Installed", "not_installed"

    def refresh_mods(self):
        """Kick off a background scan so the window never freezes."""
        if getattr(self, "_scanning", False):
            self._rescan_pending = True
            return
        self._scanning = True
        self._rescan_pending = False

        mods_dir = self.mods_dir_var.get()
        game_dir = self.game_dir_var.get()

        self.set_controls_state("disabled")
        self.stats_badge.config(text="Scanning…")

        def report(msg):
            self.root.after(0, lambda: self.stats_badge.config(text=msg))

        def worker():
            result, error = None, None
            try:
                result = self._scan_mods(mods_dir, game_dir, report)
            except Exception as e:
                error = e
            self.root.after(0, lambda: self._finish_refresh(result, error, game_dir))

        threading.Thread(target=worker, daemon=True).start()

    def _scan_mods(self, mods_dir, game_dir, report):
        """Runs on a worker thread. Must not touch any tkinter widgets."""
        scanned_mods, invalid_items = [], []
        if not os.path.exists(mods_dir):
            return scanned_mods, invalid_items, False

        entries = sorted(os.listdir(mods_dir))
        total = len(entries)
        for idx, entry in enumerate(entries, 1):
            full_path = os.path.join(mods_dir, entry)

            if os.path.isdir(full_path):
                nativepc_path = os.path.join(full_path, "nativePC")
                if os.path.isdir(nativepc_path):
                    rel_paths = []
                    for root, _, files in os.walk(nativepc_path):
                        for file in files:
                            rel_paths.append(os.path.normpath(os.path.relpath(os.path.join(root, file), nativepc_path)))
                    scanned_mods.append({
                        "name": entry, "fmt": "Folder", "kind": "folder",
                        "source_path": nativepc_path, "rel_paths": rel_paths, "prefix": ""
                    })
                else:
                    invalid_items.append((entry, "Folder", "Missing nativePC folder structure"))

            elif os.path.isfile(full_path) and entry.lower().endswith(SUPPORTED_ARCHIVES):
                ext_label = os.path.splitext(entry)[1].upper().lstrip(".")
                is_valid, rel_paths, prefix, reason = self.inspect_archive(full_path)
                if is_valid:
                    scanned_mods.append({
                        "name": entry, "fmt": ext_label, "kind": "archive",
                        "source_path": full_path, "rel_paths": rel_paths, "prefix": prefix
                    })
                else:
                    invalid_items.append((entry, ext_label, reason))

            if idx % 5 == 0:
                report(f"Scanning {idx}/{total}…")

        # Drop cache entries for archives that no longer exist
        cache = self.app_data.setdefault("scan_cache", {})
        arch_cache = cache.setdefault("archives", {})
        for path in [p for p in arch_cache if not os.path.exists(p)]:
            del arch_cache[path]

        manifest_changed = self.reconcile_untracked_files(scanned_mods, game_dir, report)
        return scanned_mods, invalid_items, manifest_changed

    def _finish_refresh(self, result, error, game_dir):
        """Runs on the UI thread once the background scan completes."""
        self._scanning = False
        self.set_controls_state("normal")

        if error is not None:
            messagebox.showerror("Scan Failed", f"Could not scan the mods folder:\n{error}")
        elif result is not None:
            scanned_mods, invalid_items, manifest_changed = result
            self.mods_data.clear()
            self.invalid_items[:] = invalid_items

            installed_count = 0
            for mod in scanned_mods:
                status_str, tag = self.evaluate_mod_status(mod["name"], mod["rel_paths"], game_dir)
                if tag == "installed":
                    installed_count += 1
                mod["status_str"] = status_str
                mod["tag"] = tag
                self.mods_data.append(mod)

            self.app_data["manifest"] = self.manifest
            self.save_unified_data()  # persists manifest + scan cache

            self.stats_badge.config(text=f"{installed_count} / {len(self.mods_data)} Installed")
            self.apply_filters()

        if self._rescan_pending:
            self.refresh_mods()

    def apply_filters(self):
        for item in self.tree_valid.get_children():
            self.tree_valid.delete(item)
        self.invalid_row_ids = set()

        query = self.search_var.get().strip().lower()
        mode = self.filter_mode.get()

        for mod in self.mods_data:
            mod["id"] = None
            if query and query not in mod["name"].lower():
                continue
            if mode == "installed" and mod["tag"] not in ("installed", "partial"):
                continue
            if mode == "not_installed" and mod["tag"] != "not_installed":
                continue

            item_id = self.tree_valid.insert(
                "", "end",
                values=(mod["name"], mod["fmt"], mod["status_str"]),
                tags=(mod["tag"],)
            )
            mod["id"] = item_id

        # Mods that can't be installed are listed at the bottom with a warning
        # (only under the "All" filter, since they're neither installed nor installable).
        if mode == "all":
            for name, fmt, reason in self.invalid_items:
                if query and query not in name.lower():
                    continue
                if "nativepc" in reason.lower():
                    status = "⚠ Missing nativePC structure"
                else:
                    status = "⚠ " + (reason if len(reason) <= 34 else reason[:31] + "…")
                item_id = self.tree_valid.insert("", "end", values=(name, fmt, status), tags=("invalid",))
                self.invalid_row_ids.add(item_id)

        self._on_selection_change()

    def get_selected_mods(self):
        selected_items = self.tree_valid.selection()
        if not selected_items:
            messagebox.showwarning("No Selection", "Please select one or more mods from the list.")
            return []

        selected_mods = []
        for item_id in selected_items:
            for mod in self.mods_data:
                if mod.get("id") == item_id:
                    selected_mods.append(mod)
                    break
        return selected_mods

    def set_controls_state(self, state):
        self.btn_refresh.config(state=state)
        self.btn_select_all.config(state=state)
        self.btn_install.config(state=state)
        self.btn_uninstall.config(state=state)

    def extract_archive_to_temp(self, archive_path, temp_dir):
        ext = os.path.splitext(archive_path)[1].lower()
        if ext == ".zip":
            with zipfile.ZipFile(archive_path, "r") as zf:
                zf.extractall(temp_dir)
        elif ext == ".7z":
            with py7zr.SevenZipFile(archive_path, "r") as szf:
                szf.extractall(path=temp_dir)
        elif ext == ".rar":
            exe = find_7zip()
            if exe:
                # rarfile can't drive 7z.exe as an "unrar" tool (that caused
                # "Failed the read enough data"), so call 7-Zip directly.
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                proc = subprocess.run(
                    [exe, "x", archive_path, f"-o{temp_dir}", "-y", "-aoa"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    stdin=subprocess.DEVNULL, creationflags=flags,
                )
                if proc.returncode not in (0, 1):  # 1 = warnings only
                    msg = (proc.stderr or proc.stdout).decode("utf-8", "replace").strip()
                    raise RuntimeError(f"7-Zip failed to extract the .rar (code {proc.returncode}):\n{msg[-400:]}")
            else:
                if rarfile is None:
                    raise RuntimeError("Install 'rarfile' and 7-Zip (or UnRAR) to extract .rar files")
                try:
                    with rarfile.RarFile(archive_path, "r") as rf:
                        rf.extractall(path=temp_dir)
                except rarfile.RarCannotExec:
                    raise RuntimeError(
                        "No tool found to extract .rar files. Install 7-Zip (https://7-zip.org) "
                        "and try again."
                    )

    def detect_conflicts(self, selected_mods, game_dir):
        selected_names = {m["name"] for m in selected_mods}
        conflicts = []
        conflicting_mods = set()
        seen_paths = {}

        for mod in selected_mods:
            for rel in mod["rel_paths"]:
                norm_rel = os.path.normpath(rel)
                dest_path = os.path.join(game_dir, norm_rel)

                if norm_rel in seen_paths and seen_paths[norm_rel] != mod["name"]:
                    conflicts.append({
                        "rel_path": norm_rel,
                        "new_mod": mod["name"],
                        "existing_mod": f"{seen_paths[norm_rel]} (Selected)"
                    })
                    continue

                seen_paths[norm_rel] = mod["name"]

                if os.path.exists(dest_path):
                    owner = self.manifest.get(norm_rel)
                    if owner and owner not in selected_names:
                        conflicts.append({
                            "rel_path": norm_rel,
                            "new_mod": mod["name"],
                            "existing_mod": owner
                        })
                        conflicting_mods.add(owner)
                    elif owner is None:
                        conflicts.append({
                            "rel_path": norm_rel,
                            "new_mod": mod["name"],
                            "existing_mod": "Untracked Existing File"
                        })

        return conflicts, conflicting_mods

    def cleanup_empty_dirs(self, base_dir):
        for root_dir, dirs, _ in os.walk(base_dir, topdown=False):
            for d in dirs:
                dir_path = os.path.join(root_dir, d)
                if not os.listdir(dir_path):
                    try:
                        os.rmdir(dir_path)
                    except Exception:
                        pass

    def install_selected_mods(self):
        mods = self.get_selected_mods()
        if not mods:
            return

        game_dir = self.game_dir_var.get().strip()
        if not game_dir:
            messagebox.showwarning("Game Folder Missing", "Please select your Game nativePC folder first.")
            return
        if not os.path.exists(game_dir):
            try:
                os.makedirs(game_dir)
            except Exception as e:
                messagebox.showerror("Error", f"Failed to create game nativePC folder:\n{e}")
                return

        conflicts, conflicting_mod_names = self.detect_conflicts(mods, game_dir)
        mods_to_uninstall_first = []
        file_decisions = {}

        if conflicts:
            dialog = ConflictResolutionDialog(self.root, conflicts, conflicting_mod_names)
            self.root.wait_window(dialog.top)

            if dialog.result_mode == "cancel":
                return
            elif dialog.result_mode == "overwrite":
                mods_to_uninstall_first = [
                    m for m in self.mods_data if m["name"] in conflicting_mod_names
                ]
                file_decisions = {c["rel_path"]: "new" for c in conflicts}
            elif dialog.result_mode == "expert":
                file_decisions = dialog.file_decisions

        install_plan = []
        total_steps = sum(len(old_mod["rel_paths"]) for old_mod in mods_to_uninstall_first)

        for mod in mods:
            allowed_files = [
                os.path.normpath(rel)
                for rel in mod["rel_paths"]
                if file_decisions.get(os.path.normpath(rel), "new") == "new"
            ]
            install_plan.append((mod, allowed_files))
            total_steps += len(allowed_files)

        self.set_controls_state("disabled")
        popup = ProgressPopup(self.root, "Installing Mods...", total_steps)

        def worker():
            copied = 0
            current_idx = 0
            error_msg = None

            try:
                for old_mod in mods_to_uninstall_first:
                    for norm_rel in old_mod["rel_paths"]:
                        current_idx += 1
                        self.root.after(0, popup.update_progress, current_idx, total_steps, f"Removing old: {norm_rel}")
                        if self.manifest.get(norm_rel) == old_mod["name"]:
                            dest_file = os.path.join(game_dir, norm_rel)
                            if os.path.exists(dest_file):
                                os.remove(dest_file)
                            del self.manifest[norm_rel]

                for mod, allowed_files in install_plan:
                    if not allowed_files:
                        continue

                    if mod["kind"] == "folder":
                        src_base = mod["source_path"]
                        for norm_rel in allowed_files:
                            current_idx += 1
                            self.root.after(0, popup.update_progress, current_idx, total_steps, norm_rel)
                            src_file = os.path.join(src_base, norm_rel)
                            dest_file = os.path.join(game_dir, norm_rel)
                            os.makedirs(os.path.dirname(dest_file), exist_ok=True)
                            shutil.copy2(src_file, dest_file)
                            self.manifest[norm_rel] = mod["name"]
                            copied += 1

                    elif mod["kind"] == "archive":
                        self.root.after(0, popup.update_progress, current_idx, total_steps, f"Extracting {mod['name']}...")
                        with tempfile.TemporaryDirectory() as temp_dir:
                            self.extract_archive_to_temp(mod["source_path"], temp_dir)
                            extracted_nativepc = os.path.join(temp_dir, os.path.normpath(mod["prefix"]))
                            for norm_rel in allowed_files:
                                current_idx += 1
                                self.root.after(0, popup.update_progress, current_idx, total_steps, norm_rel)
                                src_file = os.path.join(extracted_nativepc, norm_rel)
                                dest_file = os.path.join(game_dir, norm_rel)
                                if os.path.exists(src_file):
                                    os.makedirs(os.path.dirname(dest_file), exist_ok=True)
                                    shutil.copy2(src_file, dest_file)
                                    self.manifest[norm_rel] = mod["name"]
                                    copied += 1

                if mods_to_uninstall_first:
                    self.cleanup_empty_dirs(game_dir)

                self.save_manifest()

            except Exception as e:
                error_msg = str(e)

            def on_complete():
                popup.close()
                self.set_controls_state("normal")
                if error_msg:
                    messagebox.showerror("Error", f"An error occurred during installation:\n{error_msg}")
                else:
                    msg = f"Installed {len(mods)} mod(s) ({copied} files copied)."
                    if mods_to_uninstall_first:
                        msg += f"\nUninstalled {len(mods_to_uninstall_first)} conflicting mod(s)."
                    messagebox.showinfo("Success", msg)
                self.refresh_mods()

            self.root.after(0, on_complete)

        threading.Thread(target=worker, daemon=True).start()

    def uninstall_selected_mods(self):
        mods = self.get_selected_mods()
        if not mods:
            return

        game_dir = self.game_dir_var.get().strip()
        if not game_dir or not os.path.exists(game_dir):
            messagebox.showwarning("Warning", "Please select an existing Game nativePC folder first.")
            return

        total_files = sum(len(mod["rel_paths"]) for mod in mods)
        self.set_controls_state("disabled")
        popup = ProgressPopup(self.root, "Uninstalling Mods...", total_files)

        def worker():
            deleted = 0
            skipped_shared = 0
            current_idx = 0
            error_msg = None

            try:
                for mod in mods:
                    for rel in mod["rel_paths"]:
                        norm_rel = os.path.normpath(rel)
                        current_idx += 1
                        self.root.after(0, popup.update_progress, current_idx, total_files, norm_rel)
                        dest_file = os.path.join(game_dir, norm_rel)

                        owner = self.manifest.get(norm_rel)
                        if owner is None or owner == mod["name"]:
                            if os.path.exists(dest_file):
                                os.remove(dest_file)
                                deleted += 1
                            if norm_rel in self.manifest:
                                del self.manifest[norm_rel]
                        else:
                            skipped_shared += 1

                self.cleanup_empty_dirs(game_dir)
                self.save_manifest()

            except Exception as e:
                error_msg = str(e)

            def on_complete():
                popup.close()
                self.set_controls_state("normal")
                if error_msg:
                    messagebox.showerror("Error", f"An error occurred during uninstallation:\n{error_msg}")
                else:
                    msg = f"Uninstalled {len(mods)} mod(s) ({deleted} files removed)."
                    if skipped_shared > 0:
                        msg += f"\nPreserved {skipped_shared} shared file(s) owned by other active mods."
                    messagebox.showinfo("Success", msg)
                self.refresh_mods()

            self.root.after(0, on_complete)

        threading.Thread(target=worker, daemon=True).start()


if __name__ == "__main__":
    root = tk.Tk()
    app = MHWModManagerGUI(root)
    root.mainloop()