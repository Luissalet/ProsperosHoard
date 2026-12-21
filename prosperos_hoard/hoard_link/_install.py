"""Which app this copy of the package works for."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

MANIFEST = "faustus-plugin.json"


def app_folder(module_file: str = __file__) -> Optional[Path]:
    """The folder of the app that uses this package: the one that vendors it, or the one the Hub's app host loaded with
    the Hub's copy (``host_worker.py`` marks the package). None outside an app."""
    hosted = getattr(sys.modules.get(__package__), "__app_dir__", None)
    if hosted:
        return Path(hosted)
    for parent in list(Path(module_file).resolve().parents)[1:5]:
        if (parent / MANIFEST).is_file():
            return parent
    return None
