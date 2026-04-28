#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════╗
║        Background Screenshot Daemon          ║
║     Auto-setup · Multi-distro Linux          ║
╚══════════════════════════════════════════════╝

Captures screenshots silently in the background.
- Auto-detects OS & installs missing dependencies
- Saves images to ~/.sysfiles/  (auto-created)

Usage:
    python3 screenshot_daemon.py
"""

# ══════════════════════════════════════════════════════════════════════════════
#  BOOTSTRAP  —  runs before anything else; safe to use only stdlib here
# ══════════════════════════════════════════════════════════════════════════════

import os
import sys
import shutil
import subprocess
import platform
from pathlib import Path


# ─── ANSI (defined early so bootstrap can use colours) ────────────────────────

class C:
    RESET  = "\033[0m"
    BOLD   = "\033[1m"
    DIM    = "\033[2m"
    RED    = "\033[91m"
    GREEN  = "\033[92m"
    YELLOW = "\033[93m"
    BLUE   = "\033[94m"
    CYAN   = "\033[96m"
    WHITE  = "\033[97m"
    GREY   = "\033[90m"

def _ok(m):   print(f"  {C.GREEN}✔{C.RESET}  {m}")
def _err(m):  print(f"  {C.RED}✘{C.RESET}  {m}")
def _info(m): print(f"  {C.CYAN}•{C.RESET}  {m}")
def _warn(m): print(f"  {C.YELLOW}⚠{C.RESET}  {m}")
def _dim(m):  print(f"     {C.GREY}{m}{C.RESET}")
def _hdr(m):  print(f"\n{C.BOLD}{C.WHITE}{m}{C.RESET}")


# ─── OS Detection ─────────────────────────────────────────────────────────────

def detect_os() -> dict:
    """
    Read /etc/os-release and return a dict with:
      id        → e.g. 'ubuntu', 'arch', 'fedora'
      id_like   → e.g. 'debian', 'rhel'
      name      → human name
      family    → 'debian' | 'arch' | 'rhel' | 'suse' | 'unknown'
      pkg_mgr   → 'apt' | 'pacman' | 'dnf' | 'yum' | 'zypper' | None
    """
    info = {
        "id": "", "id_like": "",
        "name": platform.system(),
        "family": "unknown",
        "pkg_mgr": None,
    }

    os_release = Path("/etc/os-release")
    if os_release.exists():
        for line in os_release.read_text().splitlines():
            if "=" in line:
                k, _, v = line.partition("=")
                info[k.lower()] = v.strip().strip('"').lower()

    ident  = info.get("id", "")
    like   = info.get("id_like", "")
    merged = f"{ident} {like}"

    if any(x in merged for x in (
        "ubuntu", "debian", "mint", "pop", "kali", "zorin", "elementary", "raspbian"
    )):
        info["family"]  = "debian"
        info["pkg_mgr"] = "apt"
    elif "arch" in merged or ident in ("arch", "manjaro", "endeavouros", "garuda", "artix"):
        info["family"]  = "arch"
        info["pkg_mgr"] = "pacman"
    elif any(x in merged for x in ("fedora", "rhel", "centos", "rocky", "alma", "nobara")):
        info["family"]  = "rhel"
        info["pkg_mgr"] = "dnf" if shutil.which("dnf") else "yum"
    elif "opensuse" in merged or "suse" in merged:
        info["family"]  = "suse"
        info["pkg_mgr"] = "zypper"

    return info


# ─── Install helpers ──────────────────────────────────────────────────────────

def _run_cmd(cmd: list, use_sudo: bool = True) -> bool:
    """Run a system command, prepend sudo if not root. Returns True on success."""
    if use_sudo and os.geteuid() != 0:
        cmd = ["sudo"] + cmd
    print(f"  {C.DIM}$ {' '.join(cmd)}{C.RESET}")
    return subprocess.run(cmd).returncode == 0


def pip_install(package: str) -> bool:
    """
    Install a Python package via pip.
    Always uses --break-system-packages (required on modern distros
    that use externally-managed Python environments).
    """
    cmd = [
        sys.executable, "-m", "pip", "install",
        package,
        "--break-system-packages",
        "-q",
    ]
    print(f"  {C.DIM}$ {' '.join(cmd)}{C.RESET}")
    return subprocess.run(cmd).returncode == 0


def sys_install(packages: list, pkg_mgr: str) -> bool:
    """Install system packages using the distro's native package manager."""
    cmds = {
        "apt":    ["apt-get", "install", "-y", "--no-install-recommends"] + packages,
        "pacman": ["pacman", "-S", "--noconfirm", "--needed"] + packages,
        "dnf":    ["dnf", "install", "-y"] + packages,
        "yum":    ["yum", "install", "-y"] + packages,
        "zypper": ["zypper", "install", "-y"] + packages,
    }
    cmd = cmds.get(pkg_mgr)
    if not cmd:
        _warn(f"Package manager '{pkg_mgr}' tidak didukung.")
        return False

    # apt: update cache first
    if pkg_mgr == "apt":
        _run_cmd(["apt-get", "update", "-qq"])

    return _run_cmd(cmd)


# ─── Display server detection ─────────────────────────────────────────────────

def detect_display_server() -> str:
    """
    Detect whether the current session is Wayland or X11.
    Returns: 'wayland' | 'x11' | 'unknown'

    Detection order:
      1. $WAYLAND_DISPLAY  → set by compositor on Wayland sessions
      2. $XDG_SESSION_TYPE → explicit session type ('wayland' or 'x11')
      3. $DISPLAY          → if set without Wayland vars → X11
    """
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    session_type = os.environ.get("XDG_SESSION_TYPE", "").lower()
    if session_type == "wayland":
        return "wayland"
    if session_type == "x11":
        return "x11"
    if os.environ.get("DISPLAY"):
        return "x11"
    return "unknown"


# ─── Availability checks ──────────────────────────────────────────────────────

def _mss_ok() -> bool:
    try:
        import mss  # noqa: F401
        return True
    except ImportError:
        return False

# ── Wayland backends ──────────────────────────────────────────────────────────
def _grim_ok()       -> bool: return bool(shutil.which("grim"))
def _spectacle_ok()  -> bool: return bool(shutil.which("spectacle"))
def _wayshot_ok()    -> bool: return bool(shutil.which("wayshot"))

# ── X11 backends ──────────────────────────────────────────────────────────────
def _scrot_ok()        -> bool: return bool(shutil.which("scrot"))
def _gnome_ss_ok()     -> bool: return bool(shutil.which("gnome-screenshot"))
def _imagemagick_ok()  -> bool: return bool(shutil.which("import"))


# ─── System package names per distro ──────────────────────────────────────────

# grim = Wayland screenshot tool for wlroots compositors (Hyprland, Sway, river)
_GRIM_SYS_PKG = {
    "debian": ["grim"],
    "arch":   ["grim"],
    "rhel":   ["grim"],
    "suse":   ["grim"],
}

# scrot = X11 screenshot tool
_SCROT_SYS_PKG = {
    "debian": ["scrot"],
    "arch":   ["scrot"],
    "rhel":   ["scrot"],
    "suse":   ["scrot"],
}


# ─── Bootstrap ────────────────────────────────────────────────────────────────

def bootstrap() -> tuple:
    """
    1. Detect OS + display server (Wayland / X11)
    2. Route to the correct backend priority list
    3. Auto-install any missing dependencies
    Returns (backend_name, display_server) or ('none', ds) if all failed.

    Wayland priority : grim → spectacle → wayshot
    X11 priority     : mss  → scrot → gnome-screenshot → import
    """
    _hdr("  ◉  Pengecekan & Setup Dependensi")
    print()

    # ── OS info ──────────────────────────────────────────────────────────────
    osinfo = detect_os()
    pretty = (osinfo.get("pretty_name") or osinfo.get("name") or "Linux").title()
    family = osinfo["family"]
    mgr    = osinfo["pkg_mgr"]

    # ── Display server ────────────────────────────────────────────────────────
    ds = detect_display_server()
    ds_label = {
        "wayland": f"{C.CYAN}Wayland{C.RESET}",
        "x11":     f"{C.CYAN}X11{C.RESET}",
        "unknown": f"{C.YELLOW}Unknown{C.RESET}",
    }[ds]

    _info(f"Sistem  : {C.WHITE}{pretty}{C.RESET}  "
          f"(family={C.CYAN}{family}{C.RESET}, "
          f"pkg_mgr={C.CYAN}{mgr or 'tidak diketahui'}{C.RESET})")
    _info(f"Display : {ds_label}  "
          f"(WAYLAND_DISPLAY={C.GREY}{os.environ.get('WAYLAND_DISPLAY', '-')}{C.RESET}, "
          f"DISPLAY={C.GREY}{os.environ.get('DISPLAY', '-')}{C.RESET})")
    _info(f"Python  : {C.WHITE}{sys.version.split()[0]}{C.RESET}  "
          f"({C.GREY}{sys.executable}{C.RESET})")
    print()

    # ══════════════════════════════════════════════════════════════════════════
    #  WAYLAND path
    # ══════════════════════════════════════════════════════════════════════════
    if ds == "wayland":
        _info(f"Sesi Wayland terdeteksi → menggunakan backend Wayland-native")
        _dim("(mss/scrot tidak bisa capture di Wayland — akan menghasilkan layar hitam)")
        print()

        # ── W1: grim (wlroots: Hyprland, Sway, river, labwc) ─────────────────
        if _grim_ok():
            _ok(f"grim        {C.GREY}[Wayland/wlroots]{C.RESET}  sudah tersedia")
            return "grim", ds

        _warn("grim belum terinstall → install via sistem ...")
        pkgs = _GRIM_SYS_PKG.get(family)
        if mgr and pkgs:
            if sys_install(pkgs, mgr):
                if _grim_ok():
                    _ok(f"grim berhasil diinstall via {mgr}")
                    return "grim", ds
                _err("Install selesai tapi grim tidak ditemukan di PATH")
            else:
                _err(f"Install grim via {mgr} gagal")
        else:
            _warn("Tidak ada resep install grim untuk distro ini")

        # ── W2: spectacle (KDE Plasma Wayland) ───────────────────────────────
        if _spectacle_ok():
            _ok(f"spectacle   {C.GREY}[KDE Plasma]{C.RESET}  tersedia")
            return "spectacle", ds

        # ── W3: wayshot (alternatif wlroots) ─────────────────────────────────
        if _wayshot_ok():
            _ok(f"wayshot     {C.GREY}[Wayland/wlroots]{C.RESET}  tersedia")
            return "wayshot", ds

        # ── W4: gnome-screenshot dengan portal (GNOME Wayland) ───────────────
        if _gnome_ss_ok():
            _ok(f"gnome-screenshot  {C.GREY}[GNOME Wayland via portal]{C.RESET}  tersedia")
            return "gnome-screenshot", ds

        _err("Tidak ada backend Wayland yang tersedia.")
        _dim("Install manual:  sudo pacman -S grim   (Arch/CachyOS)")
        _dim("                 sudo apt install grim  (Debian/Ubuntu)")
        return "none", ds

    # ══════════════════════════════════════════════════════════════════════════
    #  X11 path  (juga digunakan jika display server unknown sebagai fallback)
    # ══════════════════════════════════════════════════════════════════════════
    if ds == "unknown":
        _warn("Display server tidak dikenali → mencoba backend X11 sebagai fallback")
        print()

    # ── X1: mss (Python, no root, fastest) ───────────────────────────────────
    if _mss_ok():
        _ok(f"mss         {C.GREY}[Python/X11]{C.RESET}  sudah tersedia")
        return "mss", ds

    _warn("mss belum terinstall → install via pip ...")
    if pip_install("mss"):
        if _mss_ok():
            _ok("mss berhasil diinstall via pip  (--break-system-packages)")
            return "mss", ds
        _warn("pip selesai tapi import masih gagal (coba restart terminal)")
    else:
        _err("pip install mss gagal")

    # ── X2: scrot ────────────────────────────────────────────────────────────
    if _scrot_ok():
        _ok(f"scrot       {C.GREY}[X11 CLI]{C.RESET}  sudah tersedia")
        return "scrot", ds

    _warn("scrot belum terinstall → install via sistem ...")
    pkgs = _SCROT_SYS_PKG.get(family)
    if mgr and pkgs:
        if sys_install(pkgs, mgr):
            if _scrot_ok():
                _ok(f"scrot berhasil diinstall via {mgr}")
                return "scrot", ds
            _err("Install selesai tapi scrot tidak ditemukan di PATH")
        else:
            _err(f"Install scrot via {mgr} gagal")
    else:
        _warn("Tidak ada resep install scrot untuk distro ini")

    # ── X3: gnome-screenshot ─────────────────────────────────────────────────
    if _gnome_ss_ok():
        _ok(f"gnome-screenshot  {C.GREY}[X11]{C.RESET}  tersedia")
        return "gnome-screenshot", ds

    # ── X4: ImageMagick import ────────────────────────────────────────────────
    if _imagemagick_ok():
        _ok(f"ImageMagick import  {C.GREY}[X11]{C.RESET}  tersedia")
        return "import", ds

    _err("Semua backend X11 gagal.")
    return "none", ds


# ══════════════════════════════════════════════════════════════════════════════
#  MAIN PROGRAM
# ══════════════════════════════════════════════════════════════════════════════

import time
import signal
import threading
from datetime import datetime


# ─── Config ───────────────────────────────────────────────────────────────────

SAVE_DIR         = Path.home() / ".sysfiles"
DEFAULT_INTERVAL = 5           # seconds between captures
DATE_FORMAT      = "%Y-%m-%d_%H-%M-%S"
MAX_SCREENSHOTS  = 500         # auto-prune oldest when limit reached


# ─── Pretty-print helpers (public alias) ──────────────────────────────────────

ok   = _ok
err  = _err
info = _info
warn = _warn
dim  = _dim


# ─── Capture functions ────────────────────────────────────────────────────────

# ── Wayland backends ──────────────────────────────────────────────────────────

def capture_grim(path: Path):
    """grim: standard screenshot tool for wlroots compositors (Hyprland, Sway)."""
    r = subprocess.run(["grim", str(path)], capture_output=True, timeout=10)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode().strip() or "grim gagal")


def capture_spectacle(path: Path):
    """spectacle: KDE screenshot tool — -b (background) -n (no notification) -o (output)."""
    r = subprocess.run(
        ["spectacle", "-b", "-n", "-o", str(path)],
        capture_output=True, timeout=15
    )
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode().strip() or "spectacle gagal")


def capture_wayshot(path: Path):
    """wayshot: Wayland screenshot tool, alternative to grim."""
    r = subprocess.run(["wayshot", "-f", str(path)], capture_output=True, timeout=10)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode().strip() or "wayshot gagal")


# ── X11 backends ──────────────────────────────────────────────────────────────

def capture_mss(path: Path):
    """mss: pure-Python, fastest, X11 only."""
    import mss, mss.tools
    with mss.mss() as sct:
        img = sct.grab(sct.monitors[0])   # monitors[0] = all screens combined
        mss.tools.to_png(img.rgb, img.size, output=str(path))


def capture_scrot(path: Path):
    r = subprocess.run(["scrot", str(path)], capture_output=True, timeout=10)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode().strip() or "scrot gagal")


def capture_gnome(path: Path):
    r = subprocess.run(
        ["gnome-screenshot", "-f", str(path)], capture_output=True, timeout=10
    )
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode().strip() or "gnome-screenshot gagal")


def capture_imagemagick(path: Path):
    r = subprocess.run(
        ["import", "-window", "root", str(path)], capture_output=True, timeout=10
    )
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode().strip() or "ImageMagick import gagal")


BACKENDS = {
    # Wayland
    "grim":             capture_grim,
    "spectacle":        capture_spectacle,
    "wayshot":          capture_wayshot,
    # X11
    "mss":              capture_mss,
    "scrot":            capture_scrot,
    "gnome-screenshot": capture_gnome,
    "import":           capture_imagemagick,
}


def take_screenshot(backend: str) -> Path:
    SAVE_DIR.mkdir(parents=True, exist_ok=True)
    path = SAVE_DIR / f"screen_{datetime.now().strftime(DATE_FORMAT)}.png"
    fn = BACKENDS.get(backend)
    if fn is None:
        raise RuntimeError(f"Backend tidak dikenal: {backend}")
    fn(path)
    return path


# ─── Auto-prune ───────────────────────────────────────────────────────────────

def prune_old():
    files = sorted(SAVE_DIR.glob("screen_*.png"), key=lambda f: f.stat().st_mtime)
    for f in files[:max(0, len(files) - MAX_SCREENSHOTS)]:
        try:
            f.unlink()
        except OSError:
            pass


# ─── Daemon ───────────────────────────────────────────────────────────────────

class ScreenshotDaemon:
    def __init__(self, backend: str, display_server: str = "unknown"):
        self.backend        = backend
        self.display_server = display_server
        self.interval  = DEFAULT_INTERVAL
        self.running   = False
        self._stop_evt = threading.Event()
        self._thread   = None
        self.count     = 0
        self.last_path = None
        self.last_err  = None

    # ── Control ──────────────────────────────────────────────────────────────

    def start(self):
        if self.running:
            warn("Daemon sudah berjalan.")
            return
        if self.backend == "none":
            err("Tidak ada backend. Jalankan ulang program untuk re-setup.")
            return
        self._stop_evt.clear()
        self.running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        ok(f"Daemon dimulai  "
           f"[{C.CYAN}{self.backend}{C.RESET}]  "
           f"interval={C.YELLOW}{self.interval}s{C.RESET}  "
           f"folder={C.GREY}{SAVE_DIR}{C.RESET}")

    def stop(self):
        if not self.running:
            warn("Daemon tidak sedang berjalan.")
            return
        self._stop_evt.set()
        self.running = False
        ok("Daemon dihentikan.")

    # ── Loop ─────────────────────────────────────────────────────────────────

    def _loop(self):
        while not self._stop_evt.is_set():
            try:
                path = take_screenshot(self.backend)
                self.last_path = path
                self.last_err  = None
                self.count    += 1
                prune_old()
            except Exception as exc:
                self.last_err = str(exc)
            self._stop_evt.wait(timeout=self.interval)

    # ── Commands ─────────────────────────────────────────────────────────────

    def set_interval(self, seconds: float):
        if seconds < 1:
            warn("Interval minimum 1 detik.")
            return
        self.interval = seconds
        ok(f"Interval diubah ke {C.YELLOW}{seconds}s{C.RESET}")

    def snap(self):
        if self.backend == "none":
            err("Tidak ada backend.")
            return
        try:
            path = take_screenshot(self.backend)
            self.count += 1
            ok(f"Screenshot disimpan → {C.DIM}{path}{C.RESET}")
        except Exception as exc:
            err(f"Capture gagal: {exc}")

    def status(self):
        state = f"{C.GREEN}BERJALAN{C.RESET}" if self.running else f"{C.RED}BERHENTI{C.RESET}"
        print(f"\n  {C.BOLD}Status{C.RESET}      {state}")
        print(f"  Backend     {C.CYAN}{self.backend}{C.RESET}")
        print(f"  Display     {C.CYAN}{self.display_server}{C.RESET}")
        print(f"  Interval    {C.YELLOW}{self.interval}s{C.RESET}")
        print(f"  Tersimpan   {C.WHITE}{self.count}{C.RESET} screenshot")
        print(f"  Folder      {C.GREY}{SAVE_DIR}{C.RESET}")
        if self.last_path:
            ok(f"File terakhir  : {C.DIM}{self.last_path.name}{C.RESET}")
        if self.last_err:
            err(f"Error terakhir : {self.last_err}")
        print(f"  Di disk     {_dir_stats()}\n")

    def list_files(self, n: int = 10):
        files = sorted(
            SAVE_DIR.glob("screen_*.png"),
            key=lambda f: f.stat().st_mtime, reverse=True
        )
        if not files:
            warn("Belum ada screenshot.")
            return
        print(f"\n  {C.BOLD}{min(n, len(files))} screenshot terbaru{C.RESET}  "
              f"(total: {len(files)})\n")
        for i, f in enumerate(files[:n], 1):
            kb    = f.stat().st_size // 1024
            mtime = datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            print(f"  {C.GREY}{i:>3}.{C.RESET} {f.name}  {C.DIM}{kb:>5} KB  {mtime}{C.RESET}")
        if len(files) > n:
            dim(f"… dan {len(files) - n} lainnya")

    def clear_all(self):
        files = list(SAVE_DIR.glob("screen_*.png"))
        if not files:
            info("Tidak ada file untuk dihapus.")
            return
        ans = input(
            f"  {C.YELLOW}Hapus {len(files)} screenshot? [y/N]{C.RESET} "
        ).strip().lower()
        if ans == "y":
            for f in files:
                f.unlink(missing_ok=True)
            ok(f"{len(files)} file dihapus.")
        else:
            info("Dibatalkan.")


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _dir_stats() -> str:
    files = list(SAVE_DIR.glob("screen_*.png"))
    if not files:
        return f"{C.GREY}0 file{C.RESET}"
    kb = sum(f.stat().st_size for f in files) // 1024
    return f"{C.WHITE}{len(files)}{C.RESET} file, {C.WHITE}{kb} KB{C.RESET}"


# ─── UI text ──────────────────────────────────────────────────────────────────

BANNER = f"""
{C.BOLD}{C.CYAN}╔══════════════════════════════════════════╗
║      Background Screenshot Daemon       ║
║  Auto-setup · Wayland & X11 Support     ║
╚══════════════════════════════════════════╝{C.RESET}"""

HELP = f"""
{C.BOLD}  Perintah yang tersedia{C.RESET}
  ──────────────────────────────────────────────
  {C.GREEN}start{C.RESET}          Mulai capture background
  {C.RED}stop{C.RESET}           Hentikan capture
  {C.YELLOW}snap{C.RESET}           Ambil satu screenshot sekarang
  {C.CYAN}status{C.RESET}         Tampilkan status daemon
  {C.CYAN}list{C.RESET} [n]       Daftar n screenshot terbaru (default 10)
  {C.CYAN}interval{C.RESET}       Ubah jeda antar capture (detik)
  {C.CYAN}clear{C.RESET}          Hapus semua screenshot tersimpan
  {C.WHITE}help{C.RESET}           Tampilkan bantuan ini
  {C.WHITE}exit{C.RESET}           Keluar (daemon dihentikan otomatis)
"""


# ─── Entry point ──────────────────────────────────────────────────────────────

def main():
    print(BANNER)

    # ── Auto-setup ────────────────────────────────────────────────────────────
    print()
    backend, display_server = bootstrap()
    print()

    if backend == "none":
        _err("Program tidak dapat berjalan tanpa backend screenshot.")
        if display_server == "wayland":
            _err("Wayland terdeteksi. Install grim:")
            _dim("  sudo pacman -S grim      (Arch / CachyOS / Manjaro)")
            _dim("  sudo apt install grim    (Debian / Ubuntu)")
        else:
            _err("Coba jalankan manual:  pip install mss --break-system-packages")
        sys.exit(1)

    # ── Inisialisasi ──────────────────────────────────────────────────────────
    SAVE_DIR.mkdir(parents=True, exist_ok=True)
    daemon = ScreenshotDaemon(backend, display_server)

    def _sig(sig, frame):
        print()
        daemon.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT,  _sig)
    signal.signal(signal.SIGTERM, _sig)

    _ok(f"Siap!  Display={C.CYAN}{display_server}{C.RESET}  |  "
        f"Backend={C.CYAN}{backend}{C.RESET}  |  "
        f"Folder={C.GREY}{SAVE_DIR}{C.RESET}")
    print(HELP)

    # ── REPL ──────────────────────────────────────────────────────────────────
    while True:
        try:
            raw = input(f"{C.BOLD}{C.BLUE}screenshot{C.RESET} › ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not raw:
            continue

        parts = raw.lower().split()
        cmd   = parts[0]

        if cmd == "start":
            daemon.start()
        elif cmd == "stop":
            daemon.stop()
        elif cmd == "snap":
            daemon.snap()
        elif cmd == "status":
            daemon.status()
        elif cmd in ("list", "ls"):
            n = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 10
            daemon.list_files(n)
        elif cmd == "interval":
            try:
                val = input(
                    f"  Interval baru (detik) [{daemon.interval}]: "
                ).strip()
                if val:
                    daemon.set_interval(float(val))
            except ValueError:
                err("Angka tidak valid.")
        elif cmd == "clear":
            daemon.clear_all()
        elif cmd in ("help", "?", "h"):
            print(HELP)
        elif cmd in ("exit", "quit", "q"):
            daemon.stop()
            ok("Sampai jumpa!")
            break
        else:
            err(f"Perintah tidak dikenal: '{raw}'  "
                f"(ketik {C.WHITE}help{C.RESET} untuk bantuan)")


if __name__ == "__main__":
    main()
