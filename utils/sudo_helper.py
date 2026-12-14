"""Yetkili komutları arka planda çalıştırır; şifreyi oturum boyunca yalnızca bir kez sorar."""
import getpass
import os
import shutil
import subprocess
from dataclasses import dataclass

from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtWidgets import QInputDialog, QLineEdit, QMessageBox

from utils.i18n import tr
from utils.workers import connect_main, keep_alive

IS_ROOT = os.geteuid() == 0
# stdin'i kapatır: şifre satırı hiçbir zaman komutun kendisine ulaşmaz.
SCRIPT_PREFIX = "exec </dev/null; export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a; "

# Oturum boyunca saklanan şifre: aynı çalıştırmada yalnızca bir kez sorulur.
_SESSION_PASSWORD = None


def session_password():
    return _SESSION_PASSWORD


def set_session_password(pw):
    global _SESSION_PASSWORD
    _SESSION_PASSWORD = pw or None


def clear_session_password():
    global _SESSION_PASSWORD
    _SESSION_PASSWORD = None


@dataclass
class Cmd:
    cmd: str
    sudo: bool = False
    desc: str = ""
    tag: str = ""
    allow_fail: bool = False


def verify_password(password):
    if IS_ROOT:
        return True
    try:
        p = subprocess.run(["sudo", "-S", "-p", "", "-v"], input=password + "\n",
                           capture_output=True, text=True, timeout=20)
        return p.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


class CommandWorker(QThread):
    output = pyqtSignal(str)
    step_started = pyqtSignal(int, int, str, str)
    step_finished = pyqtSignal(int, bool, str)
    auth_failed = pyqtSignal()
    all_done = pyqtSignal(bool, int)

    def __init__(self, commands, password=None):
        super().__init__()
        self.commands = list(commands)
        self.password = password
        self.env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")

    def run(self):
        total = len(self.commands)
        if any(c.sudo for c in self.commands) and not IS_ROOT:
            self.output.emit(tr("🔐 Yönetici şifresi doğrulanıyor..."))
            if not self.password or not verify_password(self.password):
                self.output.emit(tr("❌ Şifre doğrulanamadı. İşlem iptal edildi."))
                self.auth_failed.emit()
                self.all_done.emit(False, total)
                return
        failed = 0
        for i, c in enumerate(self.commands):
            self.step_started.emit(i, total, c.desc or c.cmd, c.tag)
            self.output.emit("")
            if c.desc:
                self.output.emit(f"▶ {c.desc}")
            self.output.emit(f"$ {'sudo ' if c.sudo else ''}{c.cmd}")
            ok = self._run_one(c)
            if not ok and not c.allow_fail:
                failed += 1
            self.step_finished.emit(i, ok, c.tag)
        self.password = None
        self.all_done.emit(failed == 0, failed)

    def _run_one(self, c):
        script = SCRIPT_PREFIX + c.cmd
        use_sudo = c.sudo and not IS_ROOT
        args = ["sudo", "-S", "-p", "", "bash", "-c", script] if use_sudo else ["bash", "-c", script]
        try:
            proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, bufsize=1,
                                    errors="replace", env=self.env)
        except OSError as exc:
            self.output.emit(tr("✖ Komut başlatılamadı:") + f" {exc}")
            return False
        try:
            if use_sudo:
                proc.stdin.write(self.password + "\n")
                proc.stdin.flush()
        except (BrokenPipeError, OSError):
            pass
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass
        for line in proc.stdout:
            line = line.rstrip()
            if line:
                self.output.emit(line)
        rc = proc.wait()
        self.output.emit(tr("✔ Tamamlandı") if rc == 0 else tr("✖ Hata (çıkış kodu {n})").format(n=rc))
        return rc == 0


def ask_password(parent, reason=""):
    """Şifreyi oturum boyunca yalnızca bir kez sorar; önbellekte varsa doğrudan döner."""
    if IS_ROOT:
        return ""
    if _SESSION_PASSWORD:
        return _SESSION_PASSWORD
    text = (reason + "\n\n" if reason else "") + \
        tr("Bu işlem yönetici (sudo) yetkisi gerektiriyor.") + f"\n'{getpass.getuser()}' " + tr("kullanıcısının şifresini girin:")
    while True:
        pw, ok = QInputDialog.getText(parent, tr("🔐 Yönetici Yetkisi Gerekli"), text, QLineEdit.EchoMode.Password)
        if not ok:
            return None
        if pw:
            return pw
        QMessageBox.warning(parent, tr("Şifre Gerekli"), tr("Şifre boş bırakılamaz."))


def run_commands(parent, commands, reason="", on_output=None, on_step_started=None,
                 on_step_finished=None, on_done=None):
    if not commands:
        return None
    password = None
    if any(c.sudo for c in commands) and not IS_ROOT:
        if not shutil.which("sudo"):
            QMessageBox.critical(parent, tr("Hata"), tr("Sistemde 'sudo' bulunamadı."))
            return None
        password = ask_password(parent, reason)
        if password is None:
            return None
        set_session_password(password)
    w = CommandWorker(commands, password)
    for sig, cb in ((w.output, on_output), (w.step_started, on_step_started),
                    (w.step_finished, on_step_finished), (w.all_done, on_done)):
        if cb:
            connect_main(w, sig, cb)
    connect_main(w, w.auth_failed, lambda: (clear_session_password(), QMessageBox.critical(
        parent, tr("Kimlik Doğrulama Başarısız"), tr("Girilen şifre hatalı. İşlem iptal edildi."))))
    keep_alive(w)
    w.start()
    return w
