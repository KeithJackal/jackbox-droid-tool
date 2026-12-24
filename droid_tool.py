#!/usr/bin/env python3
"""Small Tkinter front end for adb and fastboot."""
import os
import queue
import shlex
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

PARTITIONS = ["boot", "init_boot", "vendor_boot", "recovery", "dtbo", "vbmeta",
              "vbmeta_system", "system", "vendor", "product", "super",
              "userdata", "cache", "logo"]
IMAGES = [("Images", "*.img *.bin"), ("All files", "*")]
# background, field, button, hover, text, muted text, accent
LIGHT = ("#f6f7f9", "#ffffff", "#e9ebf0", "#dde0e8", "#1b1f27", "#8a909c", "#4f6bed")
DARK = ("#14161b", "#1d2027", "#282c36", "#343946", "#e8eaf0", "#737a89", "#5b77f5")
FONT = {"nt": "Segoe UI"}.get(os.name, "Helvetica")
# Set only inside a packaged executable
BUNDLED = (os.path.join(sys._MEIPASS, "platform-tools")
           if getattr(sys, "frozen", False) else None)


def child_env(exe):
    """Undo PyInstaller's library path change for adb and fastboot."""
    env = os.environ.copy()
    if BUNDLED and os.name != "nt":
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        env.pop("LD_LIBRARY_PATH", None)
        if original is not None:
            env["LD_LIBRARY_PATH"] = original
        if exe.startswith(BUNDLED):  # libraries unpacked next to the app
            env["LD_LIBRARY_PATH"] = sys._MEIPASS
    return env


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("ADB / Fastboot Tool")
        self.geometry("920x740")
        self.minsize(820, 620)
        self.proc = None
        self.output = queue.Queue()
        self.serial = tk.StringVar()
        self.tools_dir = tk.StringVar()
        self.buttons = []
        self.dark = tk.BooleanVar(value=True)

        head = ttk.Frame(self, padding=(16, 14, 16, 0))
        head.pack(fill="x")
        ttk.Label(head, text="ADB / Fastboot", style="Title.TLabel").pack(side="left")
        ttk.Checkbutton(head, text="Dark mode", variable=self.dark,
                        command=self.apply_theme).pack(side="right")

        top = ttk.Frame(self, padding=(13, 10))
        top.pack(fill="x")
        ttk.Label(top, text="Serial (blank = auto):").pack(side="left")
        ttk.Entry(top, textvariable=self.serial, width=22).pack(side="left", padx=4)
        self.button(top, "adb devices", lambda: self.run("adb", ["devices", "-l"], False))
        self.button(top, "fastboot devices", lambda: self.run("fastboot", ["devices", "-l"], False))
        ttk.Button(top, text="platform-tools folder…", command=self.pick_tools).pack(side="right")

        tabs = ttk.Notebook(self)
        tabs.pack(fill="x", padx=16)
        self.build_fastboot(tabs)
        self.build_adb(tabs)

        custom = ttk.LabelFrame(self, text="Custom arguments", padding=6)
        custom.pack(fill="x", padx=16, pady=10)
        self.tool = tk.StringVar(value="adb")
        ttk.Combobox(custom, textvariable=self.tool, values=["adb", "fastboot"],
                     state="readonly", width=9).pack(side="left")
        self.args = ttk.Entry(custom)
        self.args.pack(side="left", fill="x", expand=True, padx=4)
        self.args.bind("<Return>", lambda e: self.run_custom())
        self.button(custom, "Run", self.run_custom)

        bar = ttk.Frame(self, padding=(16, 0))
        bar.pack(fill="x")
        ttk.Button(bar, text="Stop", command=self.stop).pack(side="left")
        ttk.Button(bar, text="Clear log",
                   command=lambda: self.log.delete("1.0", "end")).pack(side="left", padx=4)
        ttk.Button(bar, text="Export log…", command=self.export_log).pack(side="left")
        self.status = ttk.Label(bar, text="Ready")
        self.status.pack(side="right")

        self.log = scrolledtext.ScrolledText(self, height=10, font="TkFixedFont",
                                             relief="flat", borderwidth=0, padx=10, pady=8)
        self.log.pack(fill="both", expand=True, padx=16, pady=(8, 16))
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.apply_theme()
        self.after(100, self.drain)

    # ---------- theme and export ----------
    def apply_theme(self):
        bg, field, btn, hover, fg, off, accent = DARK if self.dark.get() else LIGHT
        style = ttk.Style(self)
        style.theme_use("clam")  # native themes ignore most color settings
        self.configure(bg=bg)
        style.configure(".", background=bg, foreground=fg, fieldbackground=field,
                        bordercolor=btn, lightcolor=bg, darkcolor=bg,
                        troughcolor=bg, insertcolor=fg, arrowcolor=fg, font=(FONT, 10),
                        selectbackground=accent, selectforeground="#ffffff")
        style.map(".", foreground=[("disabled", off)])
        style.configure("Title.TLabel", font=(FONT, 18, "bold"))
        for name, base, over, text in [("TButton", btn, hover, fg),
                                       ("Accent.TButton", accent, "#3d56c9", "#ffffff"),
                                       ("Danger.TButton", "#c93c4b", "#a82f3c", "#ffffff")]:
            style.configure(name, background=base, foreground=text, borderwidth=0,
                            lightcolor=base, darkcolor=base, bordercolor=base,
                            focuscolor=text, padding=(14, 7))
            style.map(name, background=[("disabled", btn), ("active", over)],
                      foreground=[("disabled", off)],
                      lightcolor=[("disabled", btn), ("active", over)],
                      darkcolor=[("disabled", btn), ("active", over)])
        for name in ("TEntry", "TCombobox"):
            style.configure(name, padding=6, lightcolor=field, darkcolor=field,
                            bordercolor=hover)
            style.map(name, bordercolor=[("focus", accent)])
        style.map("TCombobox", fieldbackground=[("readonly", field)],
                  foreground=[("readonly", fg)], background=[("active", hover)],
                  selectbackground=[("readonly", field)], selectforeground=[("readonly", fg)])
        # tabs become a sidebar
        style.configure("TNotebook", tabposition="wn", borderwidth=0, tabmargins=0)
        style.configure("TNotebook.Tab", background=bg, borderwidth=0, width=11,
                        padding=(14, 10), lightcolor=bg, bordercolor=bg)
        style.map("TNotebook.Tab", background=[("selected", accent), ("active", hover)],
                  foreground=[("selected", "#ffffff")],
                  lightcolor=[("selected", accent)])
        style.configure("TCheckbutton", indicatorbackground=field, indicatorforeground=fg)
        style.map("TCheckbutton", background=[("active", bg)])
        self.log.config(bg=field, fg=fg, insertbackground=fg,
                        selectbackground=accent, selectforeground="#ffffff")
        self.log.vbar.config(bg=btn, activebackground=hover, troughcolor=bg)
        self.theme_dropdowns(self, field, fg, accent)

    def theme_dropdowns(self, widget, field, fg, accent):
        # Combobox drop-down lists are plain Tk widgets that ttk styles miss.
        for child in widget.winfo_children():
            if isinstance(child, ttk.Combobox):
                popdown = self.tk.eval(f"ttk::combobox::PopdownWindow {child}")
                self.tk.call(f"{popdown}.f.l", "configure", "-background", field,
                             "-foreground", fg, "-selectbackground", accent,
                             "-selectforeground", "#ffffff")
            self.theme_dropdowns(child, field, fg, accent)

    def export_log(self):
        text = self.log.get("1.0", "end-1c")
        path = filedialog.asksaveasfilename(
            title="Export log", defaultextension=".txt",
            initialfile=time.strftime("droid-log-%Y%m%d-%H%M%S.txt"),
            filetypes=[("Text files", "*.txt"), ("All files", "*")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        except OSError as e:
            return messagebox.showerror("Export failed", str(e))
        self.output.put(f"Log saved to {path}\n")

    # ---------- layout ----------
    def button(self, parent, text, command, **grid):
        b = ttk.Button(parent, text=text, command=command)
        if grid:
            b.grid(padx=3, pady=3, sticky="ew", **grid)
        else:
            b.pack(side="left", padx=3)
        self.buttons.append(b)
        return b

    def file_row(self, parent, row, label, types):
        var = tk.StringVar()
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w")
        ttk.Entry(parent, textvariable=var).grid(row=row, column=1, columnspan=3, sticky="ew", padx=3)

        def browse():
            path = filedialog.askopenfilename(filetypes=types)
            if path:
                var.set(path)
        ttk.Button(parent, text="Browse…", command=browse).grid(row=row, column=4, padx=3, pady=3)
        return var

    def build_fastboot(self, tabs):
        f = ttk.Frame(tabs, padding=(18, 12))
        tabs.add(f, text="Fastboot")
        f.columnconfigure(1, weight=1)

        self.partition = tk.StringVar()
        self.slot = tk.StringVar(value="current")
        self.no_verity = tk.BooleanVar()
        ttk.Label(f, text="Partition:").grid(row=0, column=0, sticky="w")
        ttk.Combobox(f, textvariable=self.partition, values=PARTITIONS).grid(row=0, column=1, sticky="ew", padx=3)
        ttk.Label(f, text="Slot:").grid(row=0, column=2)
        ttk.Combobox(f, textvariable=self.slot, values=["current", "a", "b", "all"],
                     state="readonly", width=8).grid(row=0, column=3)
        self.image = self.file_row(f, 1, "Image file:", IMAGES)
        ttk.Checkbutton(f, text="--disable-verity --disable-verification (for vbmeta)",
                        variable=self.no_verity).grid(row=2, column=1, columnspan=3, sticky="w")
        self.button(f, "Flash", self.flash, row=3, column=1).configure(style="Accent.TButton")
        self.button(f, "Boot image (no flash)", self.boot, row=3, column=3)
        self.button(f, "Erase partition", self.erase, row=3, column=4).configure(style="Danger.TButton")

        g = ttk.Frame(f)
        g.grid(row=4, column=0, columnspan=5, sticky="w", pady=(8, 0))
        for text, args in [("getvar all", ["getvar", "all"]), ("Reboot", ["reboot"]),
                           ("Reboot bootloader", ["reboot", "bootloader"]),
                           ("Reboot fastbootd", ["reboot", "fastboot"]),
                           ("Reboot recovery", ["reboot", "recovery"])]:
            self.button(g, text, lambda a=args: self.run("fastboot", a))

    def build_adb(self, tabs):
        f = ttk.Frame(tabs, padding=(18, 12))
        tabs.add(f, text="ADB")
        f.columnconfigure(1, weight=1)

        self.local = self.file_row(f, 0, "Local file:", [("All files", "*")])
        ttk.Label(f, text="Device path:").grid(row=1, column=0, sticky="w")
        self.remote = tk.StringVar(value="/sdcard/")
        ttk.Entry(f, textvariable=self.remote).grid(row=1, column=1, columnspan=3, sticky="ew", padx=3)
        self.button(f, "Push", self.push, row=2, column=1)
        self.button(f, "Pull…", self.pull, row=2, column=2)
        self.button(f, "Install APK", lambda: self.with_local(["install", "-r"]), row=2, column=3)
        self.button(f, "Sideload ZIP", lambda: self.with_local(["sideload"]), row=2, column=4)

        g = ttk.Frame(f)
        g.grid(row=3, column=0, columnspan=5, sticky="w", pady=(8, 0))
        for text, args in [("Reboot", ["reboot"]), ("Bootloader", ["reboot", "bootloader"]),
                           ("Fastbootd", ["reboot", "fastboot"]),
                           ("Recovery", ["reboot", "recovery"]),
                           ("Device info", ["shell", "getprop"]), ("Logcat", ["logcat"])]:
            self.button(g, text, lambda a=args: self.run("adb", a))

    # ---------- actions ----------
    def error(self, text):
        messagebox.showerror("Missing input", text)

    def chosen_partition(self):
        name = self.partition.get().strip()
        if not name or name.startswith("-") or len(name.split()) != 1:
            self.error("Enter a single partition name.")
            return None
        return name

    def chosen_image(self):
        path = self.image.get()
        if not os.path.isfile(path):
            self.error("Choose an image file that exists.")
            return None
        return path

    def slot_args(self):
        return [] if self.slot.get() == "current" else [f"--slot={self.slot.get()}"]

    def confirm(self, action):
        return messagebox.askyesno(
            "Confirm", f"{action}\n\nSlot: {self.slot.get()}\n"
            f"Device: {self.serial.get().strip() or 'auto'}\n\n"
            "A wrong image or partition can brick the device. Continue?",
            icon="warning", default="no")

    def flash(self):
        part = self.chosen_partition()
        path = part and self.chosen_image()
        if path and self.confirm(f"Flash {os.path.basename(path)} to '{part}'?"):
            flags = ["--disable-verity", "--disable-verification"] if self.no_verity.get() else []
            self.run("fastboot", self.slot_args() + flags + ["flash", part, path])

    def erase(self):
        part = self.chosen_partition()
        if part and self.confirm(f"Erase '{part}'?"):
            self.run("fastboot", self.slot_args() + ["erase", part])

    def boot(self):
        path = self.chosen_image()
        if path:
            self.run("fastboot", ["boot", path])

    def with_local(self, args):
        path = self.local.get()
        if not os.path.isfile(path):
            return self.error("Choose a local file that exists.")
        self.run("adb", args + [path])

    def push(self):
        path, dest = self.local.get(), self.remote.get()
        if not os.path.isfile(path) or not dest:
            return self.error("Choose a local file and a device path.")
        self.run("adb", ["push", path, dest])

    def pull(self):
        src = self.remote.get()
        if not src:
            return self.error("Enter the device path to pull.")
        folder = filedialog.askdirectory(title="Save to")
        if folder:
            self.run("adb", ["pull", src, folder])

    def run_custom(self):
        windows = os.name == "nt"
        try:
            args = shlex.split(self.args.get(), posix=not windows)
        except ValueError as e:
            return self.error(str(e))
        if windows:
            args = [a.strip('"') for a in args]
        if args:
            self.run(self.tool.get(), args)

    # ---------- process handling ----------
    def pick_tools(self):
        folder = filedialog.askdirectory(title="Folder containing adb and fastboot")
        if folder:
            self.tools_dir.set(folder)
            self.output.put(f"Using tools from {folder}\n")

    def run(self, tool, args, use_serial=True):
        if self.proc:
            return messagebox.showinfo("Busy", "Wait for the current command or press Stop.")
        # chosen folder first, then the bundled copy, then PATH
        folder = self.tools_dir.get() or BUNDLED
        exe = shutil.which(tool, path=folder) if folder else None
        if not exe and not self.tools_dir.get():
            exe = shutil.which(tool)
        if not exe:
            return messagebox.showerror(
                "Not found", f"{tool} not found. Install Android platform-tools "
                "or select its folder.")
        serial = self.serial.get().strip()
        cmd = [exe] + (["-s", serial] if serial and use_serial else []) + args
        self.output.put(f"\n$ {shlex.join([tool] + cmd[1:])}\n")
        try:
            self.proc = subprocess.Popen(
                cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, env=child_env(exe),
                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            return self.output.put(f"{e}\n")
        self.set_busy(True)
        threading.Thread(target=self.reader, args=(self.proc,), daemon=True).start()

    def reader(self, proc):
        for line in proc.stdout:
            self.output.put(line)
        self.output.put(f"[exit code {proc.wait()}]\n")
        self.output.put(None)

    def set_busy(self, busy):
        for b in self.buttons:
            b.state(["disabled" if busy else "!disabled"])
        self.status.config(text="Running…" if busy else "Ready")

    def drain(self):
        for _ in range(500):
            try:
                item = self.output.get_nowait()
            except queue.Empty:
                break
            if item is None:
                self.proc = None
                self.set_busy(False)
            else:
                self.log.insert("end", item)
                self.log.see("end")
        extra = int(self.log.index("end-1c").split(".")[0]) - 5000
        if extra > 0:
            self.log.delete("1.0", f"{extra}.0")
        self.after(100, self.drain)

    def safe_to_kill(self):
        if self.proc and {"flash", "erase", "sideload", "flashall", "update"} & set(self.proc.args):
            return messagebox.askyesno(
                "Interrupt write?", "Stopping a write can leave the device unbootable. "
                "Stop anyway?", icon="warning", default="no")
        return True

    def stop(self):
        if self.proc and self.safe_to_kill() and self.proc:
            self.proc.terminate()

    def close(self):
        if self.safe_to_kill():
            if self.proc:
                self.proc.terminate()
            self.stop_bundled_adb()
            self.destroy()

    def stop_bundled_adb(self):
        # A running adb server would keep the temporary unpack folder locked.
        exe = shutil.which("adb", path=BUNDLED) if BUNDLED else None
        if exe:
            try:
                subprocess.run([exe, "kill-server"], timeout=5, env=child_env(exe),
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, subprocess.TimeoutExpired):
                pass


if __name__ == "__main__":
    App().mainloop()
