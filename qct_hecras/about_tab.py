# -*- coding: utf-8 -*-
"""
about_tab.py - the About tab: a short introduction to QCivilTools and the
current list of QCivilTools tools, each with its installed and newest version
and an Install / Update button. The list logic is in core/qct_suite.py.
"""
import configparser
import os

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QHBoxLayout, QLabel, QMessageBox, QPushButton, QSplitter, QTableWidget,
    QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget,
)


class AboutTabMixin:
    """Methods added to the main dialog."""

    def _read_plugin_version(self):
        """The version in metadata.txt (the only place it is written)."""
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read(os.path.join(os.path.dirname(__file__), "metadata.txt"),
                        encoding="utf-8")
            return parser.get("general", "version")
        except (configparser.Error, OSError):
            return ""

    def _build_about_tab(self):
        """About: a short introduction to QCivilTools and the current list
        of QCivilTools tools, each with its installed and newest version and
        an Install / Update button."""
        import html as _html
        from qgis.PyQt.QtWidgets import (
            QAbstractItemView,
            QCheckBox,
            QHeaderView,
        )

        from .core import qct_suite

        self._suite = qct_suite
        self._suite_rows = []
        self._suite_busy = False
        self._suite_checked = False
        own = qct_suite.read_installed(qct_suite.OWN_FOLDER) or {}
        author = _html.escape(own.get("author", ""))
        email = _html.escape(own.get("email", ""))
        tool_name = _html.escape(own.get("name", "QCT HEC-RAS Manager"))

        w = QWidget()
        v = QVBoxLayout(w)

        intro = QLabel(
            f"<b>QCivilTools (QCT)</b> is a free, open-source suite of QGIS "
            f"plugins for civil and hydraulic engineering design: roads, "
            f"surfaces, drainage and flood modelling, survey data and CAD "
            f"exchange. Each tool adds itself to the <b>QCivilTools</b> menu."
            f"<br>Made by <b>{author}</b>, based on everyday civil design "
            f"work. Contact: <a href='mailto:{email}'>{email}</a> &middot; "
            f"Source code and issues: <a href='https://github.com/"
            f"QCivilTools'>github.com/QCivilTools</a><br>"
            f"This tool: <b>{tool_name}</b> "
            f"{_html.escape(self._read_plugin_version())}. Licence: "
            f"GPL-3.0-or-later."
        )
        intro.setWordWrap(True)
        intro.setOpenExternalLinks(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(intro)

        columns = ["Tool", "What it does", "Installed", "Latest", "Status", ""]
        self.suite_table = QTableWidget(0, len(columns))
        self.suite_table.setHorizontalHeaderLabels(columns)
        self.suite_table.verticalHeader().hide()
        self.suite_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self.suite_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self.suite_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.suite_table.horizontalHeader()
        for column in range(len(columns)):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.suite_table.itemSelectionChanged.connect(self._suite_show_notes)

        self.suite_notes = QTextBrowser()
        self.suite_notes.setMaximumHeight(110)
        self.suite_notes.setPlaceholderText(
            "Select a tool to see what changed in its newest version.")

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.suite_table)
        splitter.addWidget(self.suite_notes)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        v.addWidget(splitter, 1)

        bar = QHBoxLayout()
        self.btn_suite_check = QPushButton("Check for updates")
        self.btn_suite_check.setAutoDefault(False)
        self.btn_suite_check.clicked.connect(
            lambda _checked=False: self._suite_check())
        bar.addWidget(self.btn_suite_check)
        self.btn_suite_update_all = QPushButton("Update all")
        self.btn_suite_update_all.setAutoDefault(False)
        self.btn_suite_update_all.setEnabled(False)
        self.btn_suite_update_all.clicked.connect(
            lambda _checked=False: self._suite_update_all())
        bar.addWidget(self.btn_suite_update_all)
        self.chk_suite_tests = QCheckBox("Include test versions")
        self.chk_suite_tests.setToolTip(
            "Also offer test versions: newer, but still being checked. "
            "Your choice is remembered for all QCivilTools tools.")
        self.chk_suite_tests.setChecked(qct_suite.include_tests())
        self.chk_suite_tests.toggled.connect(qct_suite.set_include_tests)
        self.chk_suite_tests.toggled.connect(self._suite_compare_all)
        bar.addWidget(self.chk_suite_tests)
        bar.addStretch(1)
        self.lbl_suite_status = QLabel(
            "Click Check for updates to see the newest versions.")
        bar.addWidget(self.lbl_suite_status)
        v.addLayout(bar)

        note = QLabel(
            "Install and Update download the tool from its QCivilTools page "
            "on GitHub, check it, and swap it in; the copy it replaces is "
            "kept in the qct_plugin_backups folder next to your QGIS plugins "
            "folder. Updating this tool (or the Plugin Manager) takes effect "
            "after restarting QGIS.")
        note.setWordWrap(True)
        note.setStyleSheet("color: gray;")
        v.addWidget(note)
        return w

    def _about_tab_changed(self, index):
        """Check for updates the first time the About tab is opened."""
        if (getattr(self, "about_tab", None) is not None
                and self.tabs.widget(index) is self.about_tab
                and not self._suite_checked):
            self._suite_check()

    def _suite_set_busy(self, busy, text=""):
        from qgis.PyQt.QtWidgets import QApplication

        self._suite_busy = busy
        self.btn_suite_check.setEnabled(not busy)
        self.btn_suite_update_all.setEnabled(
            not busy and any(r["action"] == "Update"
                             for r in self._suite_rows))
        self.suite_table.setEnabled(not busy)
        if text:
            self.lbl_suite_status.setText(text)
        if busy:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        else:
            QApplication.restoreOverrideCursor()
        QApplication.processEvents()

    def _suite_check(self):
        if self._suite_busy:
            return
        from qgis.PyQt.QtWidgets import QApplication

        suite = self._suite
        self._suite_checked = True
        self._suite_set_busy(True, "Reading the QCivilTools list...")
        try:
            entries, warning = suite.suite_list()
            if warning:
                self.append_log(
                    f"Could not read the current QCivilTools list from "
                    f"GitHub ({warning}); showing the list that came "
                    f"with this tool.", level="WARNING")
            feed = {}
            try:
                feed = suite.load_feed()
            except suite.SuiteError as e:
                self.append_log(
                    f"Could not read the QCivilTools versions list: {e} "
                    f"Versions may be out of date.", level="WARNING")
            rows = []
            for k, entry in enumerate(entries, 1):
                self.lbl_suite_status.setText(
                    f"Checking {entry['name']} ({k}/{len(entries)})...")
                QApplication.processEvents()
                rows.append(suite.check_plugin(entry, feed))
            self._suite_rows = rows
            self._suite_compare_all()
            updates = sum(r["action"] == "Update" for r in rows)
            for name, folder, by in suite.find_duplicates(rows):
                what = ("is also installed" if name == by
                        else f"is replaced by {by} but is still installed")
                self.append_log(
                    f"{name} {what} in the folder '{folder}'. "
                    f"Uninstall that copy in Plugins > Manage and "
                    f"Install Plugins.", level="WARNING")
            status = (f"{len(rows)} tools, {updates} update(s) available."
                      if rows else "No tools found.")
        finally:
            self._suite_set_busy(False)
        self.lbl_suite_status.setText(status)

    def _suite_compare_all(self, *_args):
        include_tests = self.chk_suite_tests.isChecked()
        for row in self._suite_rows:
            self._suite.compare(row, include_tests=include_tests)
        self._suite_fill_table()

    def _suite_fill_table(self):
        suite = self._suite
        table = self.suite_table
        selected = table.currentRow()
        table.setRowCount(0)
        table.setRowCount(len(self._suite_rows))
        for index, row in enumerate(self._suite_rows):
            latest = suite.version_text(row["latest"])
            if latest and row["build"]["test"]:
                latest += " (test)"
            values = [row["name"], row["entry"].get("purpose", ""),
                      suite.version_text(row["installed"]) or "-",
                      latest or "-", row["status"]]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if row["action"] == "Update":
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                table.setItem(index, column, item)
            if row["action"]:
                button = QPushButton(row["action"])
                button.setAutoDefault(False)
                button.clicked.connect(
                    lambda _checked=False, r=row: self._suite_install([r]))
                table.setCellWidget(index, 5, button)
        table.resizeRowsToContents()
        if 0 <= selected < len(self._suite_rows):
            table.selectRow(selected)
        self.btn_suite_update_all.setEnabled(
            not self._suite_busy
            and any(r["action"] == "Update" for r in self._suite_rows))
        self._suite_show_notes()

    def _suite_show_notes(self):
        index = self.suite_table.currentRow()
        if not 0 <= index < len(self._suite_rows):
            self.suite_notes.clear()
            return
        row = self._suite_rows[index]
        link = (f"https://github.com/{row['entry']['owner']}/"
                f"{row['entry']['repo']}")
        text = row["notes"] or "No change notes."
        self.suite_notes.setPlainText(f"{row['name']} - {link}\n\n{text}")

    def _suite_update_all(self):
        # This tool and the Plugin Manager go last: they need a restart.
        rows = [r for r in self._suite_rows if r["action"] == "Update"]
        self._suite_install(sorted(
            rows, key=lambda r: self._suite.needs_restart(r["folder"])))

    def _suite_install(self, rows):
        if self._suite_busy or not rows:
            return
        suite = self._suite
        lines = []
        for r in rows:
            verb = "Install" if r["installed"] is None else r["action"]
            test = " (test version)" if r["build"]["test"] else ""
            lines.append(f"{verb} {r['name']} "
                         f"{suite.version_text(r['latest'])}{test}")
            if r["installed"] and r["entry"].get("update_note"):
                lines.append(f"    {r['entry']['update_note']}")
            if suite.needs_restart(r["folder"]):
                lines.append("    Takes effect after restarting QGIS.")
        answer = QMessageBox.question(
            self, "QCivilTools", "\n".join(lines) + "\n\nContinue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._suite_set_busy(True)
        try:
            for r in rows:
                self.lbl_suite_status.setText(f"Installing {r['name']}...")
                from qgis.PyQt.QtWidgets import QApplication

                QApplication.processEvents()
                try:
                    message = suite.install(r)
                    self.append_log(f"{r['name']}: {message}", level="SUCCESS")
                except suite.SuiteError as e:
                    self.append_log(f"{r['name']}: {e}", level="ERROR")
        finally:
            self._suite_set_busy(False)
        self._suite_compare_all()
        self.lbl_suite_status.setText("Done - see the Log tab for details.")
