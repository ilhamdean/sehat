"""Cleanup candidates: what takes space, whether it regenerates, and the exact command.

Only regenerable things get an action (caches, build output, Docker build cache).
Anything that may hold data (Docker volumes, Downloads, model caches) is listed
for information and never deleted by this tool.
"""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .util import du_bytes, has, run

HOME = Path.home()
DEFAULT_DEV_DIRS = ("Dev", "Project", "Projects", "projects", "code", "src", "repos", "workspace")


def dev_roots() -> list[Path]:
    """Where to look for Rust target/ dirs: $SEHAT_DEV_ROOTS (colon-separated) or common folders in ~."""
    env = os.environ.get("SEHAT_DEV_ROOTS")
    if env:
        return [Path(p).expanduser() for p in env.split(":") if p]
    return [HOME / d for d in DEFAULT_DEV_DIRS]
SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", ".cache", "vendor", "dist"}


@dataclass
class Item:
    key: str
    label: str
    size: int | None
    kind: str  # cache | build | docker | info | sudo
    command: list[str] | None = None  # None = info only
    note: str = ""
    sudo: bool = False
    paths: list[str] = field(default_factory=list)
    delete_paths: bool = False  # action = remove `paths` (after an in-use check)

    @property
    def actionable(self) -> bool:
        return self.command is not None or self.delete_paths


def _cache(key, label, path, cmd, note="", tool=None) -> Item | None:
    p = Path(path)
    if not p.exists():
        return None
    if tool and not has(tool):
        cmd = None
    return Item(key, label, du_bytes(p), "cache", cmd, note, paths=[str(p)])


def scan_caches() -> list[Item]:
    items: list[Item | None] = []
    gocache = None
    if has("go"):
        _, out = run(["go", "env", "GOCACHE"], timeout=10)
        gocache = out.strip() or None
    items.append(_cache("go", "Cache build Go", gocache or HOME / ".cache/go-build", ["go", "clean", "-cache"],
                        "Dibuat ulang otomatis saat build.", "go"))
    items.append(_cache("npm", "Cache npm", HOME / ".npm/_cacache", ["npm", "cache", "clean", "--force"],
                        "Paket di-download ulang saat dibutuhkan.", "npm"))
    items.append(_cache("pnpm", "Store pnpm (paket tak terpakai)", HOME / ".local/share/pnpm/store",
                        ["pnpm", "store", "prune"], "Hanya membuang paket yang tidak dipakai proyek mana pun.", "pnpm"))
    items.append(_cache("pip", "Cache pip", HOME / ".cache/pip", ["python3", "-m", "pip", "cache", "purge"],
                        "Wheel di-download ulang saat dibutuhkan."))
    conda = HOME / "miniconda3"
    if (conda / "bin/conda").exists():
        items.append(_cache("conda", "Paket conda tak terpakai", conda / "pkgs",
                            [str(conda / "bin/conda"), "clean", "-a", "-y"], "Env yang ada tidak tersentuh."))
    items.append(_cache("thumbs", "Thumbnail gambar", HOME / ".cache/thumbnails", None,
                        "Dibuat ulang otomatis oleh file manager."))
    if items[-1]:
        items[-1].delete_paths = True
    trash = HOME / ".local/share/Trash"
    if trash.exists():
        items.append(Item("trash", "Tempat sampah", du_bytes(trash), "cache",
                          ["gio", "trash", "--empty"] if has("gio") else None,
                          "Isi Trash dihapus permanen.", paths=[str(trash)]))
    return [i for i in items if i]


def scan_info() -> list[Item]:
    """Big things worth knowing about, never deleted by the tool."""
    items = []
    for key, label, path, note in [
        ("hf", "Model HuggingFace", HOME / ".cache/huggingface", "Model AI; download ulang bisa besar."),
        ("playwright", "Browser Playwright", HOME / ".cache/ms-playwright", "Dipakai tes e2e."),
        ("flatpak", "Flatpak (user)", HOME / ".local/share/flatpak", "Coba: flatpak uninstall --unused"),
        ("steam", "Steam", HOME / ".steam/steam/steamapps", "Game & Proton; hapus lewat Steam."),
    ]:
        if path.exists():
            items.append(Item(key, label, du_bytes(path), "info", None, note, paths=[str(path)]))
    dl = HOME / "Downloads"
    if dl.exists():
        big = sorted((p for p in dl.iterdir() if p.is_file() and p.stat().st_size > 500 * 2**20),
                     key=lambda p: -p.stat().st_size)
        for p in big[:8]:
            items.append(Item(f"dl:{p.name}", f"Downloads: {p.name}", p.stat().st_size, "info", None,
                              "File besar di Downloads; hapus manual kalau tidak perlu.", paths=[str(p)]))
    return items


def scan_journal() -> Item | None:
    rc, out = run(["journalctl", "--disk-usage"], timeout=10)
    m = re.search(r"take up ([\d.]+)([KMGT]?)", out)
    if not m:
        return None
    size = float(m.group(1)) * {"": 1, "K": 2**10, "M": 2**20, "G": 2**30, "T": 2**40}[m.group(2)]
    return Item("journal", "Log sistem (journal)", int(size), "sudo",
                ["journalctl", "--vacuum-size=200M"], "Dipangkas ke 200 MB.", sudo=True)


def scan_docker(d: dict) -> list[Item]:
    if not d or not d.get("present") or d.get("error"):
        return []
    out = []
    bc = d.get("build_cache") or {}
    if bc.get("reclaimable"):
        out.append(Item("docker-build", "Docker build cache", int(bc["reclaimable"]), "docker",
                        ["docker", "builder", "prune", "-a", "-f"], "Build berikutnya lebih lama sekali."))
    im = d.get("images") or {}
    if im.get("reclaimable"):
        out.append(Item("docker-images", "Docker image tak terpakai", int(im["reclaimable"]), "docker",
                        ["docker", "image", "prune", "-a", "-f"],
                        "Image yang tidak dipakai container mana pun; di-pull/build ulang saat perlu."))
    ct = d.get("containers") or {}
    if ct.get("reclaimable"):
        out.append(Item("docker-containers", f"Container berhenti ({ct.get('count', 0) - ct.get('active', 0)})",
                        int(ct["reclaimable"]), "info", None,
                        "Tidak dihapus otomatis: stack dev yang berhenti ikut terhapus. "
                        "Cek: docker ps -a --filter status=exited"))
    vol = d.get("volumes") or {}
    if vol.get("reclaimable"):
        out.append(Item("docker-volumes", "Volume Docker tak terpakai", int(vol["reclaimable"]), "info", None,
                        "Bisa berisi database proyek lama: jangan hapus massal. Cek: docker volume ls -f dangling=true"))
    return out


def _cargo_targets(root: Path, max_depth: int = 5) -> list[Path]:
    found = []
    if not root.exists():
        return found
    for dirpath, dirnames, _ in os.walk(root):
        depth = len(Path(dirpath).relative_to(root).parts)
        if "target" in dirnames and (Path(dirpath) / "Cargo.toml").exists():
            found.append(Path(dirpath) / "target")
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and d != "target" and not d.startswith(".")]
        if depth >= max_depth:
            dirnames[:] = []
    return found


def scan_builds(roots: list[Path] | None = None) -> list[Item]:
    items, seen = [], set()
    for root in roots or dev_roots():
        for t in _cargo_targets(root):
            real = t.resolve()
            if real in seen:  # overlapping roots or symlinks
                continue
            seen.add(real)
            size = du_bytes(t)
            if not size or size < 200 * 2**20:
                continue
            rel = str(t.parent).replace(str(HOME), "~")
            items.append(Item(f"target:{t}", f"Build Rust: {rel}", size, "build", None,
                              "Hasil compile; build berikutnya di sini mulai dari nol.",
                              paths=[str(t)], delete_paths=True))
    items.sort(key=lambda i: -(i.size or 0))
    return items


def in_use(path: str) -> list[str]:
    """Processes whose working directory sits inside the project that owns `path`."""
    project = str(Path(path).parent)
    users = []
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            cwd = os.readlink(proc / "cwd")
        except OSError:
            continue
        if cwd == project or cwd.startswith(project + "/"):
            try:
                users.append((proc / "comm").read_text().strip())
            except OSError:
                users.append(proc.name)
    return users


def delete_paths(item: Item) -> str:
    """Remove an item's paths after checking nothing runs inside them. Returns a message."""
    for p in item.paths:
        users = in_use(p)
        if users:
            return f"Dibatalkan: {p} sedang dipakai ({', '.join(sorted(set(users))[:5])})."
    for p in item.paths:
        path = Path(p)
        if not path.is_absolute() or str(path) in ("/", str(HOME)):
            return f"Dibatalkan: path tidak aman ({p})."
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        elif path.exists():
            path.unlink()
    return "Selesai."


def scan_all(docker: dict | None = None) -> list[Item]:
    items = scan_caches() + scan_builds() + scan_docker(docker or {})
    j = scan_journal()
    if j:
        items.append(j)
    items += scan_info()
    return items
