"""Sekme 2: Kaldırıcı — apt, Flatpak ve Snap paketlerini artıklarıyla birlikte kaldırır."""
import glob
import os
import shlex
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QHBoxLayout, QHeaderView,
                             QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QTableWidget,
                             QVBoxLayout, QWidget)

from utils import system_info as si
from utils.i18n import tr
from utils.sudo_helper import Cmd, run_commands
from utils.widgets import LogView, SortItem, label, make_button
from utils.workers import run_async

PROTECTED = {"dconf", "gtk-2.0", "gtk-3.0", "gtk-4.0", "autostart", "systemd", "pulse", "pipewire", "wireplumber",
             "fontconfig", "fonts", "ibus", "menus", "applications", "icons", "themes", "trash", "keyrings",
             "gnome-shell", "gnome-session", "gvfs-metadata", "nautilus", "tracker", "tracker3", "mime",
             "mimeapps.list", "user-dirs.dirs", "user-dirs.locale", "kernelyx", "linux-manager", "python", "pip", "git", "ssh",
             "gnupg", "flatpak", "snap", "sounds", "backgrounds", "zorin", "goa-1.0", "environment.d",
             "xdg-desktop-portal", "dbus-1", "bash", "evolution", "gnome-control-center", "recently-used.xbel"}
CRITICAL = ("ubuntu-desktop", "zorin-os-desktop", "gnome-shell", "xorg", "sudo", "systemd", "linux-image",
            "network-manager", "gdm3", "apt", "dpkg", "libc6", "python3")


def load_packages():
    pkgs = []
    if si.has_cmd("dpkg-query"):
        desktop_names = {}
        files = glob.glob("/usr/share/applications/*.desktop")
        if files:
            _, out, _ = si.run_cmd(["dpkg-query", "-S"] + files)
            for line in out.splitlines():
                if ": " in line:
                    owners, path = line.split(": ", 1)
                    nm = si.parse_desktop(path).get("Name")
                    for o in owners.split(", "):
                        desktop_names.setdefault(o.split(":")[0], nm)
        _, manual, _ = si.run_cmd(["apt-mark", "showmanual"])
        manual = set(manual.split())
        _, out, _ = si.run_cmd(["dpkg-query", "-W", "-f",
                                "${db:Status-Abbrev}\t${Package}\t${Version}\t${Installed-Size}\t${binary:Summary}\n"])
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) < 5 or not parts[0].startswith("ii"):
                continue
            name = parts[1]
            pkgs.append({"type": "apt", "id": name, "name": desktop_names.get(name) or name, "version": parts[2],
                         "size": int(parts[3] or 0) * 1024, "desc": parts[4],
                         "app": name in desktop_names or (name in manual and not name.startswith("lib"))})
    if si.has_cmd("flatpak"):
        _, out, _ = si.run_cmd(["flatpak", "list", "--app", "--columns=application,name,version,size,installation"])
        for line in out.splitlines():
            p = line.split("\t")
            if len(p) >= 5:
                pkgs.append({"type": "flatpak", "id": p[0], "name": p[1], "version": p[2], "size": si.parse_size(p[3]),
                             "desc": f"Flatpak ({p[4]})", "installation": p[4], "app": True})
    if si.has_cmd("snap"):
        _, out, _ = si.run_cmd(["snap", "list"])
        for line in out.splitlines()[1:]:
            p = line.split()
            if len(p) >= 3:
                core = any(k in (p[-1] if len(p) >= 6 else "") for k in ("base", "core", "snapd"))
                size = si.path_size(f"/var/lib/snapd/snaps/{p[0]}_{p[2]}.snap")
                pkgs.append({"type": "snap", "id": p[0], "name": p[0], "version": p[1], "size": size,
                             "desc": "Snap paketi" + (" (çekirdek)" if core else ""), "app": not core})
    return pkgs


def prepare_removal(items):
    plan = {"items": items, "extra": [], "freed": "", "leftovers": [], "critical": []}
    apt_names = [i["id"] for i in items if i["type"] == "apt"]
    if apt_names:
        _, out, _ = si.run_cmd(["apt-get", "-s", "purge"] + apt_names)
        removed = [ln.split()[1] for ln in out.splitlines() if ln.startswith(("Purg ", "Remv "))]
        plan["extra"] = [r for r in removed if r not in apt_names]
        plan["critical"] = [r for r in removed if r.startswith(CRITICAL)]
        for ln in out.splitlines():
            if "disk space will be freed" in ln:
                plan["freed"] = ln.split("After this operation, ")[-1].split(" disk")[0]
    home = Path.home()
    bases = [home / ".config", home / ".local/share", home / ".cache", home / ".local/state"]
    index = {}
    for b in bases:
        try:
            for e in os.scandir(b):
                index.setdefault(e.name.lower(), []).append(e.path)
        except OSError:
            pass
    found = []
    for it in items:
        names = {it["id"], it["name"]}
        if it["type"] == "flatpak":
            names.add(it["id"].split(".")[-1])
            found.append(str(home / ".var/app" / it["id"]))
        if it["type"] == "snap":
            found.append(str(home / "snap" / it["id"]))
        for n in names:
            n = (n or "").lower()
            if len(n) >= 3 and n not in PROTECTED:
                found += index.get(n, []) + index.get(n.replace(" ", ""), [])
    seen = set()
    for f in found:
        if f not in seen and os.path.exists(f):
            seen.add(f)
            plan["leftovers"].append((f, si.path_size(f)))
    return plan


class ConfirmDialog(QDialog):
    def __init__(self, plan, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Kaldırma Onayı"))
        self.setMinimumSize(560, 520)
        lay = QVBoxLayout(self)
        lay.addWidget(label(tr("Aşağıdaki uygulamalar tamamen kaldırılacak:"), "sectionTitle"))
        lst = QListWidget()
        for i in plan["items"]:
            lst.addItem(f"{i['name']}  ({i['type']} • {i['id']})")
        lay.addWidget(lst)
        if plan["extra"]:
            lay.addWidget(label(tr("⚠️ Bağımlılık nedeniyle ayrıca kaldırılacak {n} paket:").format(n=len(plan["extra"]))
                                + " " + ", ".join(plan["extra"][:30]) + (" ..." if len(plan["extra"]) > 30 else ""), "warnText", True))
        if plan["critical"]:
            lay.addWidget(label(tr("🛑 DİKKAT: Kritik sistem paketleri etkileniyor:") + " " + ", ".join(plan["critical"])
                                + "\n" + tr("Bu işlem masaüstünüzü bozabilir!"), "dangerText", True))
        if plan["freed"]:
            lay.addWidget(label(tr("Boşalacak alan (APT):") + f" {plan['freed']}", "muted"))
        lay.addWidget(label(tr("Artık yapılandırma / veri dosyaları (silinecekleri işaretleyin):"), "sectionTitle"))
        self.left = QListWidget()
        for path, size in plan["leftovers"]:
            it = QListWidgetItem(f"{path}  ({si.human_bytes(size)})")
            it.setData(Qt.ItemDataRole.UserRole, path)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked)
            self.left.addItem(it)
        if not plan["leftovers"]:
            self.left.addItem(tr("Artık dosya bulunamadı."))
        lay.addWidget(self.left)
        self.autoremove = QCheckBox(tr("Kullanılmayan bağımlılıkları da temizle (apt autoremove)"))
        self.autoremove.setChecked(True)
        lay.addWidget(self.autoremove)
        btns = QHBoxLayout()
        btns.addStretch()
        cancel, ok = make_button(tr("İptal")), make_button(tr("🗑 Tamamen Kaldır"), "danger")
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self.accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        lay.addLayout(btns)

    def selected_leftovers(self):
        out = []
        for i in range(self.left.count()):
            it = self.left.item(i)
            if it.data(Qt.ItemDataRole.UserRole) and it.checkState() == Qt.CheckState.Checked:
                out.append(it.data(Qt.ItemDataRole.UserRole))
        return out


class UninstallerTab(QWidget):
    status_message = pyqtSignal(str)
    @staticmethod
    def cols():
        return [tr("Ad"), tr("Paket / Kimlik"), tr("Sürüm"), tr("Boyut"), tr("Tür"), tr("Açıklama")]

    def __init__(self):
        super().__init__()
        self.pkgs, self.busy = [], False
        lay = QVBoxLayout(self)
        head = QHBoxLayout()
        head.addWidget(label(tr("🗑️ Yüklü Uygulamalar"), "sectionTitle"))
        self.count = label("", "muted")
        head.addWidget(self.count)
        head.addStretch()
        self.search = QLineEdit(placeholderText=tr("🔍 Uygulama ara..."))
        self.search.setMinimumWidth(260)
        self.type = QComboBox()
        self.type.addItems([tr("Tüm Türler"), "APT", "Flatpak", "Snap"])
        self.show_all = QCheckBox(tr("Tüm sistem paketlerini göster (gelişmiş)"))
        self.btn_refresh = make_button(tr("🔄 Yenile"))
        for w in (self.search, self.type, self.show_all, self.btn_refresh):
            head.addWidget(w)
        lay.addLayout(head)
        self.table = QTableWidget(0, len(self.cols()))
        self.table.setHorizontalHeaderLabels(self.cols())
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.table, 3)
        bottom = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedHeight(8)
        self.progress.hide()
        self.info = label(tr("Kaldırmak istediğiniz uygulamaları seçin (Ctrl ile çoklu seçim)."), "muted")
        self.btn_remove = make_button(tr("🗑 Seçilenleri Tamamen Kaldır"), "danger")
        bottom.addWidget(self.info)
        bottom.addWidget(self.progress, 1)
        bottom.addWidget(self.btn_remove)
        lay.addLayout(bottom)
        self.log = LogView()
        self.log.setMaximumHeight(160)
        lay.addWidget(self.log, 1)
        self._timer = QTimer(self, singleShot=True, interval=250)
        self._timer.timeout.connect(self.populate)
        self.search.textChanged.connect(self._timer.start)
        self.type.currentIndexChanged.connect(self.populate)
        self.show_all.toggled.connect(self.populate)
        self.btn_refresh.clicked.connect(self.load)
        self.btn_remove.clicked.connect(self._remove)
        self.load()

    def _set_busy(self, busy, msg=""):
        self.busy = busy
        self.progress.setVisible(busy)
        self.btn_remove.setEnabled(not busy)
        self.btn_refresh.setEnabled(not busy)
        if msg:
            self.info.setText(msg)
            self.status_message.emit(msg)

    def load(self):
        self._set_busy(True, tr("Yüklü paketler taranıyor..."))
        run_async(load_packages, on_result=self._loaded, on_error=self._error)

    def _loaded(self, pkgs):
        self.pkgs = pkgs
        self._set_busy(False, tr("{n} paket bulundu.").format(n=len(pkgs)))
        self.populate()

    def _error(self, msg):
        self._set_busy(False, tr("Hata oluştu."))
        QMessageBox.warning(self, tr("Hata"), msg)

    def populate(self):
        q = self.search.text().lower().strip()
        t = ["", "apt", "flatpak", "snap"][self.type.currentIndex()]
        rows = [p for p in self.pkgs if (not t or p["type"] == t) and (self.show_all.isChecked() or p["app"])
                and (not q or q in p["name"].lower() or q in p["id"].lower() or q in p["desc"].lower())]
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for i, p in enumerate(rows):
            vals = [SortItem(p["name"]), SortItem(p["id"]), SortItem(p["version"]),
                    SortItem(si.human_bytes(p["size"]) if p["size"] else "—", p["size"]),
                    SortItem(p["type"].upper()), SortItem(p["desc"])]
            vals[0].setData(Qt.ItemDataRole.UserRole, p)
            for c, it in enumerate(vals):
                self.table.setItem(i, c, it)
        self.table.setSortingEnabled(True)
        self.table.resizeColumnsToContents()
        self.count.setText(tr("{n} gösteriliyor").format(n=len(rows)))

    def _remove(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        items = [self.table.item(r, 0).data(Qt.ItemDataRole.UserRole) for r in rows]
        if not items:
            QMessageBox.information(self, tr("Seçim Yok"), tr("Lütfen kaldırılacak en az bir uygulama seçin."))
            return
        self._set_busy(True, tr("Kaldırma ön kontrolü yapılıyor..."))
        run_async(prepare_removal, items, on_result=self._confirm, on_error=self._error)

    def _confirm(self, plan):
        self._set_busy(False, tr("Onay bekleniyor."))
        dlg = ConfirmDialog(plan, self)
        if not dlg.exec():
            self.info.setText(tr("Kaldırma iptal edildi."))
            return
        cmds, items = [], plan["items"]
        apt = [i["id"] for i in items if i["type"] == "apt"]
        if apt:
            cmds.append(Cmd("apt-get purge -y " + " ".join(map(shlex.quote, apt)), True, tr("APT paketleri kaldırılıyor (purge)")))
            if dlg.autoremove.isChecked():
                cmds.append(Cmd("apt-get autoremove --purge -y", True, tr("Kullanılmayan bağımlılıklar temizleniyor"), allow_fail=True))
        flats = [i for i in items if i["type"] == "flatpak"]
        for f in flats:
            user = f.get("installation") == "user"
            cmds.append(Cmd(f"flatpak uninstall {'--user ' if user else ''}-y --noninteractive --delete-data {shlex.quote(f['id'])}",
                            not user, f"{f['name']} (Flatpak) kaldırılıyor"))
        if flats:
            cmds.append(Cmd("flatpak uninstall --unused -y --noninteractive", True, tr("Kullanılmayan Flatpak çalışma zamanları"), allow_fail=True))
        for s in (i for i in items if i["type"] == "snap"):
            cmds.append(Cmd(f"snap remove --purge {shlex.quote(s['id'])}", True, f"{s['name']} (Snap) kaldırılıyor"))
        left = dlg.selected_leftovers()
        if left:
            cmds.append(Cmd("rm -rf -- " + " ".join(map(shlex.quote, left)), False, tr("Artık dosyalar siliniyor"), allow_fail=True))
        self.log.clear()
        w = run_commands(self, cmds, reason=tr("Seçili uygulamalar kaldırılacak."), on_output=self.log.append_line,
                         on_done=self._done)
        if w:
            self._set_busy(True, tr("Kaldırma işlemi sürüyor..."))

    def _done(self, ok, failed):
        self._set_busy(False, tr("✅ Kaldırma tamamlandı.") if ok
                       else tr("⚠️ Kaldırma {n} hatayla bitti.").format(n=failed))
        if not ok:
            QMessageBox.warning(self, tr("Uyarı"), tr("Bazı adımlar başarısız oldu. Ayrıntılar için günlüğe bakın."))
        self.load()
