def classFactory(iface):
    # Nuke __pycache__ so stale .pyc files never mask updated code
    import logging
    import os
    import shutil
    _dir = os.path.dirname(__file__)
    for _root, _dirs, _files in os.walk(_dir):
        for _d in _dirs:
            if _d == "__pycache__":
                try:
                    shutil.rmtree(os.path.join(_root, _d))
                except OSError:
                    logging.getLogger(__name__).debug("Ignored error", exc_info=True)
    from .plugin import QCTHECRASPlugin
    return QCTHECRASPlugin(iface)
