# -*- coding: utf-8 -*-
"""QCT HEC-RAS Manager plugin loader."""

import sys


def _evict_stale_modules():
    """Evict previously imported submodules of this plugin from sys.modules so
    a reinstall or update is picked up without restarting QGIS."""
    prefix = __name__ + "."
    for mod_name in [m for m in sys.modules if m.startswith(prefix)]:
        del sys.modules[mod_name]


def classFactory(iface):
    _evict_stale_modules()
    from .plugin import QCTHECRASPlugin

    return QCTHECRASPlugin(iface)
