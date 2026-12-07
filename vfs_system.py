"""VFS mini: sistem file buatan sendiri di dalam satu file (disk.vfs)."""
import math
import os
import struct

BLOCK, INODES, NDIRECT = 4096, 128, 12   # ukuran blok, jumlah inode, blok per file (maks 48 KB)
MAGIC = b"MINIVFS1"
SB = "<8s5I"         # Superblock: magic, ukuran blok, total blok, jumlah inode, awal inode, awal data
INODE = "<BI12I11x"  # inode 64 byte: tipe, ukuran, 12 nomor blok data
ENTRY = "<I28s"      # entri folder 32 byte: nomor inode + nama (maks 28 byte)
SB_SIZE, INODE_SIZE, ENTRY_SIZE = struct.calcsize(SB), struct.calcsize(INODE), struct.calcsize(ENTRY)
FREE, FILE, DIR = 0, 1, 2   # tipe inode


class VFSError(Exception):
    pass


def format_disk(path, size_mb=10):
    """FORMAT: buat disk baru berisi Superblock, peta blok, tabel inode, dan folder root."""
    total = size_mb * 1024 * 1024 // BLOCK
    in_start = 1 + math.ceil(total / BLOCK)                      # blok 0 = Superblock, lalu peta blok
    data_start = in_start + math.ceil(INODES * INODE_SIZE / BLOCK)
    with open(path, "wb") as f:
        f.truncate(total * BLOCK)
        f.write(struct.pack(SB, MAGIC, BLOCK, total, INODES, in_start, data_start))
        f.seek(BLOCK)
        f.write(b"\1" * data_start + b"\0" * (total - data_start))  # peta blok: 1 = terpakai
    v = VFS(path)
    v._wi(0, {"t": DIR, "size": 0, "b": [0] * NDIRECT})          # inode 0 = root
    return v


class VFS:
    def __init__(self, path):
        if not os.path.exists(path):
            raise VFSError("Disk tidak ditemukan")
        self.f = open(path, "r+b")
        raw = self.f.read(SB_SIZE)
        if len(raw) < SB_SIZE or raw[:8] != MAGIC:
            self.f.close()
            raise VFSError("Bukan disk VFS yang valid")
        _, _, self.total, self.ninodes, self.in_start, self.data_start = struct.unpack(SB, raw)
        self.f.seek(BLOCK)
        self.map = bytearray(self.f.read(self.total))            # peta blok: 1 byte per blok
        self.cwd = "/"                                           # folder aktif

    # ------------------------------------------------ blok, inode, isi data
    def _wi(self, i, n):                                         # tulis inode
        self.f.seek(self.in_start * BLOCK + i * INODE_SIZE)
        self.f.write(struct.pack(INODE, n["t"], n["size"], *n["b"]))
        self.f.flush()

    def _ri(self, i):                                            # baca inode
        self.f.seek(self.in_start * BLOCK + i * INODE_SIZE)
        v = struct.unpack(INODE, self.f.read(INODE_SIZE))
        return {"t": v[0], "size": v[1], "b": list(v[2:])}

    def _newinode(self, t):
        for i in range(self.ninodes):
            if self._ri(i)["t"] == FREE:
                self._wi(i, {"t": t, "size": 0, "b": [0] * NDIRECT})
                return i
        raise VFSError("Inode habis")

    def _getdata(self, i):
        n = self._ri(i)
        blocks = []
        for b in n["b"]:
            if b:
                self.f.seek(b * BLOCK)
                blocks.append(self.f.read(BLOCK))
        return b"".join(blocks)[:n["size"]]

    def _setdata(self, i, data):
        n = self._ri(i)
        need, old = math.ceil(len(data) / BLOCK), [b for b in n["b"] if b]
        if need > NDIRECT:
            raise VFSError(f"File terlalu besar (maks {NDIRECT * BLOCK // 1024} KB)")
        if need > self.map.count(0) + len(old):
            raise VFSError("Disk penuh")
        for b in old:                                            # lepas blok lama
            self.map[b] = 0
        new = []
        for k in range(need):                                    # ambil blok kosong, tulis data
            b = self.map.index(0)
            self.map[b] = 1
            new.append(b)
            self.f.seek(b * BLOCK)
            self.f.write(data[k * BLOCK:(k + 1) * BLOCK].ljust(BLOCK, b"\0"))
        n["b"], n["size"] = new + [0] * (NDIRECT - need), len(data)
        self._wi(i, n)
        self._savemap()

    def _savemap(self):
        self.f.seek(BLOCK)
        self.f.write(self.map)
        self.f.flush()

    def _drop(self, i):                                          # hapus inode + isinya (rekursif)
        n = self._ri(i)
        if n["t"] == DIR:
            for c in self._dir(i).values():
                self._drop(c)
        for b in n["b"]:
            if b:
                self.map[b] = 0
        self._wi(i, {"t": FREE, "size": 0, "b": [0] * NDIRECT})
        self._savemap()

    # ------------------------------------------------------- folder, path
    def _dir(self, i):                                           # isi folder -> {nama: inode}
        d = self._getdata(i)
        es = (struct.unpack(ENTRY, d[k:k + ENTRY_SIZE]) for k in range(0, len(d), ENTRY_SIZE))
        return {nm.rstrip(b"\0").decode(): c for c, nm in es}

    def _putdir(self, i, es):
        self._setdata(i, b"".join(struct.pack(ENTRY, c, nm.encode()) for nm, c in es.items()))

    def _abs(self, path):                                        # teks path -> daftar nama dari root
        parts = [] if path.startswith("/") else [p for p in self.cwd.split("/") if p]
        for p in path.split("/"):
            if p == "..":
                parts = parts[:-1]
            elif p not in ("", "."):
                parts.append(p)
        return parts

    def _find(self, parts):                                      # daftar nama -> nomor inode
        i = 0
        for p in parts:
            es = self._dir(i) if self._ri(i)["t"] == DIR else {}
            if p not in es:
                raise VFSError("Tidak ditemukan: /" + "/".join(parts))
            i = es[p]
        return i

    def _get(self, path):                                        # path -> (nomor inode, inode)
        i = self._find(self._abs(path))
        return i, self._ri(i)

    def _parent(self, path):                                     # path -> (inode folder induk, nama)
        parts = self._abs(path)
        if not parts or len(parts[-1].encode()) > 28:
            raise VFSError("Path/nama tidak valid (nama maks 28 byte)")
        p = self._find(parts[:-1])
        if self._ri(p)["t"] != DIR:
            raise VFSError("Bukan folder")
        return p, parts[-1]

    def _add(self, path, t, data=b""):                           # buat file/folder baru
        p, nm = self._parent(path)
        es = self._dir(p)
        if nm in es:
            raise VFSError(f"'{nm}' sudah ada")
        i = self._newinode(t)
        try:
            self._setdata(i, data)
            es[nm] = i
            self._putdir(p, es)
        except VFSError:
            self._drop(i)
            raise

    # ---------------------------------------------------- fitur wajib
    def mkdir(self, path):
        self._add(path, DIR)

    def create(self, path):
        self._add(path, FILE)

    def write(self, path, data):                                 # buat file baru, atau timpa isinya
        try:
            i, n = self._get(path)
        except VFSError:
            return self._add(path, FILE, data)
        if n["t"] == DIR:
            raise VFSError("Itu folder, bukan file")
        self._setdata(i, data)

    def read(self, path):
        i, n = self._get(path)
        if n["t"] == DIR:
            raise VFSError("Itu folder, bukan file")
        return self._getdata(i)

    def ls(self, path="."):                                      # -> [(nama, tipe, ukuran)]
        i, n = self._get(path)
        if n["t"] != DIR:
            raise VFSError("Bukan folder")
        return [(nm, self._ri(c)["t"], self._ri(c)["size"]) for nm, c in self._dir(i).items()]

    def rm(self, path):
        parts, (p, nm) = self._abs(path), self._parent(path)
        es = self._dir(p)
        if nm not in es:
            raise VFSError("Tidak ditemukan: " + path)
        if self._abs(self.cwd)[:len(parts)] == parts:
            raise VFSError("Folder sedang dipakai")
        i = es.pop(nm)
        self._putdir(p, es)
        self._drop(i)

    def cp(self, src, dst):                                      # salin FILE ke path tujuan (blok baru)
        i, n = self._get(src)
        if n["t"] != FILE:
            raise VFSError("Hanya file yang bisa disalin/dipindah")
        self._add(dst, FILE, self._getdata(i))

    def mv(self, src, dst):                                      # pindah = salin lalu hapus yang lama
        self.cp(src, dst)
        self.rm(src)

    def cd(self, path):
        if self._get(path)[1]["t"] != DIR:
            raise VFSError("Bukan folder")
        self.cwd = "/" + "/".join(self._abs(path))

    def info(self):
        used, free = sum(self._ri(i)["t"] != FREE for i in range(self.ninodes)), self.map.count(0)
        return {"Ukuran blok": f"{BLOCK} byte", "Ruang kosong": f"{free * BLOCK:,} byte",
                "Inode terpakai": f"{used}/{self.ninodes}"}