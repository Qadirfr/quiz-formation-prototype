"""Server-side hand-ins even after a tab closes.

Streamlit service: one watchdog per running process. On an autosleep host also
schedule 'python -m utils.qcm80_expiry' with the same DB environment. Neither
worker depends on a browser, a trainer login or a candidate-side timestamp.
"""
import logging
from threading import Lock, Thread, Event

from utils import qcm80, quiz_progress

_lock = Lock()
_worker = None


def _loop():
    while True:
        try:
            if not (qcm80.enabled() and quiz_progress.enabled()):
                return
            qcm80.expire_due()
        except Exception:
            logging.getLogger(__name__).warning("Échéances QCM : nouvel essai dans 30 secondes.")
        Event().wait(30)


def start():
    global _worker
    with _lock:
        if _worker is None or not _worker.is_alive():
            _worker = Thread(target=_loop, daemon=True, name="qcm80-expiry")
            _worker.start()


if __name__ == "__main__":
    if not (quiz_progress.enabled() and qcm80.enabled()):
        raise SystemExit("Vérifier QUIZ_RESUME_ENABLED et QCM80_ENABLED.")
    print("Tentatives traitées :", qcm80.expire_due())
