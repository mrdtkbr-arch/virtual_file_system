import os
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from vfs_system import DIR, VFS, VFSError, format_disk

BG, PANEL, BTN, SEL = "#0b1020", "#121a33", "#1a2447", "#26336a"
TXT, MUTED, ACC, RED = "#dfe6ff", "#8a94b8", "#7aa2ff", "#ff7a90"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Virtual File System")
        self.geometry("900x520")
        self.configure(bg=BG)
        for k, c in (("Background", BG), ("Foreground", TXT), ("Button.Background", BTN),
                     ("Entry.Background", PANEL), ("insertBackground", ACC)):
            self.option_add("*" + k, c)
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure("TButton", background=BTN, foreground=TXT, borderwidth=0, padding=(4, 8), focuscolor=BTN)
        s.map("TButton", background=[("active", SEL)], foreground=[("active", ACC)])
        s.configure("Red.TButton", foreground=RED)
        s.map("Red.TButton", foreground=[("active", RED)])
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TXT, rowheight=28, borderwidth=0)
        s.map("Treeview", background=[("selected", SEL)], foreground=[("selected", ACC)])
        s.configure("Treeview.Heading", background=BTN, foreground=ACC, relief="flat")

        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", padx=10, pady=10)
        items = [("Disk…", self.pick_disk), ("⬆ Naik", self.act, "cd", ".."), ("Folder Baru", self.make, "mkdir"),
                 ("File Baru", self.make, "create"), ("Buka", self.open_sel), ("Salin", self.transfer, "cp"),
                 ("Pindah", self.transfer, "mv"), ("Hapus", self.delete)]
        for i, (text, fn, *args) in enumerate(items):
            bar.columnconfigure(i, weight=1, uniform="b")
            cmd = fn if fn == self.pick_disk else (lambda f=fn, a=args: self.guard(f, *a))
            ttk.Button(bar, text=text, command=cmd, style="Red.TButton" if text == "Hapus" else "TButton"
                       ).grid(row=0, column=i, sticky="ew", padx=2)
        self.path, self.status = tk.StringVar(), tk.StringVar()
        tk.Label(self, textvariable=self.path, bg=BG, fg=ACC, anchor="w", font=("Consolas", 12, "bold")).pack(fill="x", padx=14)
        tk.Label(self, textvariable=self.status, bg=PANEL, fg=MUTED, anchor="w", padx=12, pady=7).pack(fill="x", side="bottom")
        self.tree = ttk.Treeview(self, columns=("tipe", "ukuran"), selectmode="browse")
        for col, text, w, anc in (("#0", "Nama", 440, "w"), ("tipe", "Tipe", 100, "center"), ("ukuran", "Ukuran (byte)", 140, "e")):
            self.tree.heading(col, text=text, anchor=anc)
            self.tree.column(col, width=w, anchor=anc)
        self.tree.pack(fill="both", expand=True, padx=10, pady=8)
        self.tree.bind("<Double-1>", lambda e: self.guard(self.open_sel))
        try:
            self.v = VFS("disk.vfs")
        except VFSError:
            self.v = None
        self.refresh()

    def guard(self, fn, *args):
        """Jalankan operasi: tolak kalau belum ada disk, tampilkan error VFS, lalu segarkan tabel."""
        if not self.v:
            return messagebox.showinfo("Info", "Klik tombol Disk… dulu.")
        try:
            fn(*args)
        except (VFSError, OSError) as e:
            messagebox.showerror("Error", str(e))
        self.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        if not self.v:
            self.path.set("Belum ada disk. Klik tombol Disk…")
            return self.status.set("")
        self.path.set("❯ " + self.v.cwd)
        for nm, t, size in sorted(self.v.ls(), key=lambda x: (x[1] != DIR, x[0])):
            self.tree.insert("", "end", iid=nm, text=("📁  " if t == DIR else "📄  ") + nm,
                             values=("Folder" if t == DIR else "File", "-" if t == DIR else f"{size:,}"))
        self.status.set("   │   ".join(f"{k}: {x}" for k, x in self.v.info().items())) 

    def sel(self):
        if not self.tree.selection():
            raise VFSError("Pilih file/folder dulu.")
        return self.tree.selection()[0]

    def act(self, op, *args):
        getattr(self.v, op)(*args)

    def pick_disk(self):
        p = filedialog.asksaveasfilename(defaultextension=".vfs", initialfile="disk.vfs",
                                         filetypes=[("Disk VFS", "*.vfs")], confirmoverwrite=False)
        if not p:
            return
        try:
            if os.path.exists(p):
                self.v = VFS(p)
            else:
                mb = simpledialog.askinteger("Disk baru", "Ukuran (MB):", initialvalue=10, minvalue=1, maxvalue=100)
                if mb:
                    self.v = format_disk(p, mb)
        except (VFSError, OSError) as e:
            messagebox.showerror("Error", str(e))
        self.refresh()

    def make(self, op):                             
        nm = simpledialog.askstring("Baru", "Nama folder:" if op == "mkdir" else "Nama file:")
        if nm:
            getattr(self.v, op)(nm)
            if op == "create":
                self.edit(nm)

    def transfer(self, op):                            
        nm = self.sel()
        dst = simpledialog.askstring("Salin" if op == "cp" else "Pindah", f"'{nm}' ke path tujuan (contoh /docs/{nm}):")
        if dst:
            getattr(self.v, op)(nm, dst)

    def delete(self):
        nm = self.sel()
        if messagebox.askyesno("Hapus", f"Hapus '{nm}'?"):
            self.v.rm(nm)

    def open_sel(self):
        nm = self.sel()
        if {n: t for n, t, _ in self.v.ls()}[nm] == DIR:
            self.v.cd(nm)
        else:
            self.edit(nm)

    def edit(self, nm):                             
        path = self.v.cwd.rstrip("/") + "/" + nm
        win = tk.Toplevel(self)
        win.title(path)
        win.configure(bg=BG)
        t = tk.Text(win, width=70, height=18, bg=PANEL, fg=TXT, insertbackground=ACC, relief="flat")
        t.pack(padx=10, pady=10)
        t.insert("1.0", self.v.read(path).decode(errors="replace"))

        def save():
            try:
                self.v.write(path, t.get("1.0", "end-1c").encode())
                self.refresh()
            except VFSError as e:
                messagebox.showerror("Error", str(e), parent=win)

        ttk.Button(win, text="Simpan", command=save).pack(pady=(0, 10))


if __name__ == "__main__":
    App().mainloop()