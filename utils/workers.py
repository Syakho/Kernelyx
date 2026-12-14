"""Arka plan iş parçacıkları: sinyalleri her zaman ana iş parçacığına güvenle iletir."""
import traceback

from PyQt6.QtCore import QObject, QThread, pyqtSignal

_ACTIVE = set()


class _Relay(QObject):
    """Ana iş parçacığında yaşayan aracı; kuyruklu bağlantı garantisi sağlar."""

    def __init__(self, cb):
        super().__init__()
        self._cb = cb

    def call(self, *args):
        try:
            self._cb(*args)
        except Exception:
            traceback.print_exc()


def connect_main(owner, signal, cb):
    relay = _Relay(cb)
    if not hasattr(owner, "_relays"):
        owner._relays = []
    owner._relays.append(relay)
    signal.connect(relay.call)


def keep_alive(worker):
    _ACTIVE.add(worker)

    def _done():
        worker.wait(2000)
        _ACTIVE.discard(worker)

    connect_main(worker, worker.finished, _done)


def active_count():
    return len(_ACTIVE)


class FunctionWorker(QThread):
    result = pyqtSignal(object)
    error = pyqtSignal(str)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs

    def run(self):
        try:
            self.result.emit(self.fn(*self.args, **self.kwargs))
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            self.error.emit(str(exc))


def run_async(fn, *args, on_result=None, on_error=None, **kwargs):
    w = FunctionWorker(fn, *args, **kwargs)
    if on_result:
        connect_main(w, w.result, on_result)
    if on_error:
        connect_main(w, w.error, on_error)
    keep_alive(w)
    w.start()
    return w
