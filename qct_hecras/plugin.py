# -*- coding: utf-8 -*-
import os
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction, QToolBar

from .qct_menu_helper import (
    get_or_create_qct_menu,
    remove_action_from_qct_menu,
)

PLUGIN_DIR = os.path.dirname(__file__)
QCT_TOOLBAR_TITLE = "QCivilTools"
QCT_TOOLBAR_OBJECT_NAME = "QCivilToolsToolBar"


def _get_or_create_qct_toolbar(iface):
    """Return the shared QCivilTools toolbar (by object name, then title),
    creating it only if no QCT plugin has made it yet."""
    main_window = iface.mainWindow()
    for tb in main_window.findChildren(QToolBar):
        if tb.objectName() == QCT_TOOLBAR_OBJECT_NAME:
            return tb
    for tb in main_window.findChildren(QToolBar):
        if tb.windowTitle().replace("&", "") == QCT_TOOLBAR_TITLE:
            return tb
    toolbar = iface.addToolBar(QCT_TOOLBAR_TITLE)
    toolbar.setObjectName(QCT_TOOLBAR_OBJECT_NAME)
    return toolbar


class QCTHECRASPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.dialog = None
        self.action = None
        self._toolbar = None

    def initGui(self):
        icon = QIcon(os.path.join(PLUGIN_DIR, "icon.png"))
        self.action = QAction(icon, "HEC-RAS Manager", self.iface.mainWindow())
        self.action.triggered.connect(self.run)
        get_or_create_qct_menu(self.iface).addAction(self.action)
        self._toolbar = _get_or_create_qct_toolbar(self.iface)
        self._toolbar.addAction(self.action)

    def unload(self):
        remove_action_from_qct_menu(self.iface, self.action)
        if self._toolbar is not None:
            self._toolbar.removeAction(self.action)
        if self.dialog is not None:
            self.dialog.close()
            self.dialog = None

    def _dialog_closed(self, *_args):
        self.dialog = None

    def run(self):
        if self.dialog is None:
            from .hecras_dialog import HECRASDialog
            self.dialog = HECRASDialog(self.iface, self.iface.mainWindow())
            # The window deletes itself on close, so the next open is a fresh
            # window with every input at its default.
            self.dialog.destroyed.connect(self._dialog_closed)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()
