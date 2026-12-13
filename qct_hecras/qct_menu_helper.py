"""
qct_menu_helper.py

Each QCivilTools plugin copies this small helper to register itself
under the shared "QCivilTools" top-level menu without depending on a
common package (QGIS plugins are independent ZIPs).
"""

from qgis.PyQt.QtWidgets import QMenu

MENU_OBJECT_NAME = "QCivilToolsMenu"
MENU_TITLE = "QCivilTools"


def get_or_create_qct_menu(iface):
    """Return the QCivilTools QMenu, creating it in the menu bar if absent."""
    existing = find_qct_menu(iface)
    if existing:
        return existing
    menu = QMenu(MENU_TITLE, iface.mainWindow().menuBar())
    menu.setObjectName(MENU_OBJECT_NAME)
    menu_bar = iface.mainWindow().menuBar()
    help_action = None
    for action in menu_bar.actions():
        if action.text().replace("&", "").lower() == "help":
            help_action = action
            break
    if help_action:
        menu_bar.insertMenu(help_action, menu)
    else:
        menu_bar.addMenu(menu)
    return menu


def find_qct_menu(iface):
    """Return the existing QCivilTools QMenu or None.

    Looks for the object name first, then for a menu titled "QCivilTools"
    (made by a plugin that did not set the object name) and gives that menu
    the object name, so every later plugin finds the same one."""
    menu_bar = iface.mainWindow().menuBar()
    for action in menu_bar.actions():
        if action.menu() and action.menu().objectName() == MENU_OBJECT_NAME:
            return action.menu()
    for action in menu_bar.actions():
        if action.menu() and action.text().replace("&", "").strip() == MENU_TITLE:
            action.menu().setObjectName(MENU_OBJECT_NAME)
            return action.menu()
    return None


def remove_action_from_qct_menu(iface, action):
    """Remove an action; also remove the menu itself if it becomes empty."""
    menu = find_qct_menu(iface)
    if menu:
        menu.removeAction(action)
        if menu.isEmpty():
            iface.mainWindow().menuBar().removeAction(menu.menuAction())
