"""psutil ve sistem komutları için yardımcılar."""
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import psutil

from utils.i18n import tr

C_ENV = dict(os.environ, LC_ALL="C", LANG="C")
NCPU = psutil.cpu_count() or 1
STATUS_KEYS = {"running": "Çalışıyor", "sleeping": "Uyuyor", "idle": "Boşta", "stopped": "Durduruldu",
               "zombie": "Zombi", "disk-sleep": "Disk bekliyor", "tracing-stop": "İzleniyor", "dead": "Ölü"}


def run_cmd(args, timeout=60):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=C_ENV, errors="replace")
        return p.returncode, p.stdout, p.stderr
    except FileNotFoundError:
        return 127, "", f"{args[0]} bulunamadı"
    except subprocess.TimeoutExpired:
        return 124, "", "zaman aşımı"


def has_cmd(name):
    return shutil.which(name) is not None


def human_bytes(n, suffix=""):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            s = f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
            return s.replace(".", ",") + suffix
        n /= 1024
    return ""


def parse_size(text):
    m = re.search(r"([\d.,]+)\s*([kKMGT]i?B|B|bytes?)?", text or "")
    if not m:
        return 0
    num = float(m.group(1).replace(",", "") or 0)
    unit = (m.group(2) or "B").upper()
    mult = {"B": 1, "BYTE": 1, "BYTES": 1, "KB": 1e3, "MB": 1e6, "GB": 1e9, "TB": 1e12,
            "KIB": 1024, "MIB": 1024 ** 2, "GIB": 1024 ** 3, "TIB": 1024 ** 4}.get(unit, 1)
    return int(num * mult)


def _tree_size(path):
    total, stack = 0, [path]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        else:
                            total += e.stat(follow_symlinks=False).st_size
                    except OSError:
                        pass
        except OSError:
            pass
    return total


def dir_size(path, min_age_seconds=None):
    """Klasör boyutu; min_age verilirse yalnızca o kadar eski üst düzey girdiler sayılır."""
    total, now = 0, time.time()
    try:
        entries = list(os.scandir(path))
    except OSError:
        return 0
    for e in entries:
        try:
            st = e.stat(follow_symlinks=False)
            if min_age_seconds and now - st.st_mtime < min_age_seconds:
                continue
            total += _tree_size(e.path) if e.is_dir(follow_symlinks=False) else st.st_size
        except OSError:
            pass
    return total


def path_size(p):
    p = Path(p)
    try:
        return _tree_size(str(p)) if p.is_dir() and not p.is_symlink() else p.lstat().st_size
    except OSError:
        return 0


def distro_name():
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip('"')
    except OSError:
        pass
    return "Linux"


class RateTracker:
    def __init__(self):
        self._t = self._disk = self._net = None

    def sample(self):
        now = time.monotonic()
        disk, net = psutil.disk_io_counters(), psutil.net_io_counters()
        r = {"disk_read": 0.0, "disk_write": 0.0, "net_down": 0.0, "net_up": 0.0}
        if self._t is not None:
            dt = max(now - self._t, 1e-3)
            if disk and self._disk:
                r["disk_read"] = max(0, (disk.read_bytes - self._disk.read_bytes) / dt)
                r["disk_write"] = max(0, (disk.write_bytes - self._disk.write_bytes) / dt)
            if net and self._net:
                r["net_down"] = max(0, (net.bytes_recv - self._net.bytes_recv) / dt)
                r["net_up"] = max(0, (net.bytes_sent - self._net.bytes_sent) / dt)
        r["net_total_down"] = net.bytes_recv if net else 0
        r["net_total_up"] = net.bytes_sent if net else 0
        self._t, self._disk, self._net = now, disk, net
        return r


def cpu_temperature():
    try:
        temps = psutil.sensors_temperatures() or {}
    except (AttributeError, OSError):
        return None
    for key in ("coretemp", "k10temp", "zenpower", "acpitz"):
        for t in temps.get(key, []):
            if key != "coretemp" or "Package" in (t.label or "") or not t.label:
                return t.current
    return None


def gpu_info():
    if not has_cmd("nvidia-smi"):
        return None
    rc, out, _ = run_cmd(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                          "--format=csv,noheader,nounits"], timeout=3)
    if rc != 0 or not out.strip():
        return None
    try:
        name, util, used, total, temp = [x.strip() for x in out.splitlines()[0].split(",")]
        return {"name": name, "util": float(util), "mem_used": float(used) * 1048576,
                "mem_total": float(total) * 1048576, "temp": float(temp)}
    except ValueError:
        return None


def disk_partitions_usage():
    out, seen = [], set()
    for p in psutil.disk_partitions(all=False):
        if p.fstype in ("squashfs", "tmpfs", "devtmpfs", "overlay") or p.mountpoint.startswith("/snap") \
                or p.device in seen:
            continue
        seen.add(p.device)
        try:
            u = psutil.disk_usage(p.mountpoint)
        except OSError:
            continue
        out.append({"mount": p.mountpoint, "total": u.total, "used": u.used, "percent": u.percent})
    return out


def list_processes():
    rows = []
    for p in psutil.process_iter(["pid", "name", "username", "cpu_percent", "memory_percent", "memory_info", "status"]):
        i = p.info
        mem = i["memory_info"].rss if i.get("memory_info") else 0
        rows.append((i["pid"], i["name"] or "?", i["username"] or "", (i["cpu_percent"] or 0.0) / NCPU,
                     i["memory_percent"] or 0.0, mem, tr(STATUS_KEYS.get(i["status"], i["status"] or ""))))
    return rows


def collect_snapshot(tracker):
    vm, sw = psutil.virtual_memory(), psutil.swap_memory()
    per = psutil.cpu_percent(percpu=True)
    freq = psutil.cpu_freq()
    return {
        "cpu_total": sum(per) / len(per) if per else 0.0, "cpu_per": per,
        "cpu_freq": freq.current if freq else None, "cpu_temp": cpu_temperature(),
        "mem_total": vm.total, "mem_used": vm.total - vm.available, "mem_percent": vm.percent,
        "swap_total": sw.total, "swap_used": sw.used, "swap_percent": sw.percent,
        "rates": tracker.sample(), "partitions": disk_partitions_usage(), "gpu": gpu_info(),
        "procs": list_processes(), "uptime": time.time() - psutil.boot_time(), "load": os.getloadavg(),
    }


# ---------- systemd servisleri ----------
def list_services():
    rc, out, err = run_cmd(["systemctl", "list-units", "--type=service", "--all", "--no-legend", "--no-pager", "--plain"])
    if rc != 0 and not out:
        raise RuntimeError(err or "systemctl çalıştırılamadı")
    units = {}
    for line in out.splitlines():
        parts = line.split(None, 4)
        if len(parts) >= 4:
            units[parts[0]] = {"name": parts[0], "active": parts[2], "sub": parts[3],
                               "desc": parts[4] if len(parts) > 4 else "", "enabled": ""}
    _, out, _ = run_cmd(["systemctl", "list-unit-files", "--type=service", "--no-legend", "--no-pager"])
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and not parts[0].endswith("@.service"):
            units.setdefault(parts[0], {"name": parts[0], "active": "inactive", "sub": "dead", "desc": "", "enabled": ""})
            units[parts[0]]["enabled"] = parts[1]
    return sorted(units.values(), key=lambda u: u["name"])


# ---------- Başlangıç uygulamaları ----------
USER_AUTOSTART = Path.home() / ".config" / "autostart"
SYS_AUTOSTART = Path("/etc/xdg/autostart")


def parse_desktop(path):
    data, in_entry = {}, False
    try:
        for line in Path(path).read_text(errors="replace").splitlines():
            s = line.strip()
            if s.startswith("["):
                in_entry = s == "[Desktop Entry]"
            elif in_entry and "=" in s and not s.startswith("#"):
                k, v = s.split("=", 1)
                data.setdefault(k.strip(), v.strip())
    except OSError:
        pass
    return data


def _set_desktop_keys(path, updates):
    lines = Path(path).read_text(errors="replace").splitlines()
    out, in_entry, done, header_idx = [], False, set(), None
    for line in lines:
        s = line.strip()
        if s.startswith("["):
            in_entry = s == "[Desktop Entry]"
            if in_entry:
                header_idx = len(out)
        elif in_entry and "=" in s:
            k = s.split("=", 1)[0].strip()
            if k in updates:
                out.append(f"{k}={updates[k]}")
                done.add(k)
                continue
        out.append(line)
    missing = [f"{k}={v}" for k, v in updates.items() if k not in done]
    if header_idx is None:
        out = ["[Desktop Entry]"] + missing + out
    else:
        out[header_idx + 1:header_idx + 1] = missing
    Path(path).write_text("\n".join(out) + "\n")


def list_startup_apps(show_hidden=False):
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").split(":")
    entries = {}
    for src, folder in (("Sistem", SYS_AUTOSTART), ("Kullanıcı", USER_AUTOSTART)):
        for f in sorted(folder.glob("*.desktop")) if folder.is_dir() else []:
            d = parse_desktop(f)
            e = entries.setdefault(f.name, {"file": f.name, "sys_path": None, "user_path": None})
            e["sys_path" if src == "Sistem" else "user_path"] = str(f)
            e.update(name=d.get("Name", f.stem), exec=d.get("Exec", ""), source=src,
                     enabled=d.get("Hidden", "false").lower() != "true"
                     and d.get("X-GNOME-Autostart-enabled", "true").lower() != "false",
                     nodisplay=d.get("NoDisplay", "false").lower() == "true",
                     only=d.get("OnlyShowIn", ""), notin=d.get("NotShowIn", ""))
    result = []
    for e in entries.values():
        if not show_hidden:
            if e["nodisplay"]:
                continue
            if e["only"] and not any(x and x in e["only"].split(";") for x in desktop):
                continue
            if e["notin"] and any(x and x in e["notin"].split(";") for x in desktop):
                continue
        result.append(e)
    return sorted(result, key=lambda e: e["name"].lower())


def set_startup_enabled(entry, enabled):
    USER_AUTOSTART.mkdir(parents=True, exist_ok=True)
    target = USER_AUTOSTART / entry["file"]
    if not target.exists() and entry.get("sys_path"):
        shutil.copy(entry["sys_path"], target)
    _set_desktop_keys(target, {"X-GNOME-Autostart-enabled": "true" if enabled else "false",
                               "Hidden": "false" if enabled else "true"})


def add_startup_app(name, command, comment=""):
    USER_AUTOSTART.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-").lower() or "uygulama"
    path = USER_AUTOSTART / f"{safe}.desktop"
    path.write_text(f"[Desktop Entry]\nType=Application\nName={name}\nExec={command}\nComment={comment}\n"
                    "X-GNOME-Autostart-enabled=true\nHidden=false\n")
    return path


def remove_startup_app(entry):
    """Kullanıcı dosyasını siler; sistem girdileri yalnızca devre dışı bırakılabilir."""
    if entry.get("sys_path"):
        set_startup_enabled(entry, False)
        return False
    if entry.get("user_path"):
        Path(entry["user_path"]).unlink(missing_ok=True)
    return True
