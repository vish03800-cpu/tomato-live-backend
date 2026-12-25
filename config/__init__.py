import sys

if sys.platform == "win32":
    # Some Windows machines hang on WMI queries (Celery triggers one on import).
    import platform

    def _no_wmi(*args):
        raise OSError("WMI skipped")

    platform._wmi_query = _no_wmi

from .celery import app as celery_app

__all__ = ("celery_app",)
