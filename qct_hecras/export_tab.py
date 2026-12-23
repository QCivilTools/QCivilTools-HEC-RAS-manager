# -*- coding: utf-8 -*-
"""
export_tab.py - the Export tab: choose plans, results, geometry, flow files
and data, and save them as one ZIP file (like HEC-RAS "Archive project").
The file work is in export_core.py.
"""
import os

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QFileDialog, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QProgressBar,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import export_core as xc

_CHECKED = Qt.CheckState.Checked
_UNCHECKED = Qt.CheckState.Unchecked
_USER_FLAGS = Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled


class ExportTabMixin:
    """Methods added to the main dialog."""

    # ── Build ────────────────────────────────────────────────────────────────
    def _build_export_tab(self):
        self._xp_scan = None
        self._xp_busy = False
        self._xp_cancel = False
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)

        self.xp_project_lbl = QLabel("Load a HEC-RAS project on the Project tab first.")
        self.xp_project_lbl.setWordWrap(True)
        lay.addWidget(self.xp_project_lbl)

        # Plans
        pg = QGroupBox("1. Plans and results")
        pl = QVBoxLayout(pg)
        self.xp_plans = QTableWidget(0, 6)
        self.xp_plans.setHorizontalHeaderLabels(
            ["Export", "Plan", "Geometry", "Flow", "Results", "Results size"])
        self._xp_style_table(self.xp_plans, stretch_col=1)
        self.xp_plans.itemChanged.connect(self._xp_plan_item_changed)
        pl.addWidget(self.xp_plans)
        row = QHBoxLayout()
        for text, func in (("All plans", lambda: self._xp_set_plans(True)),
                           ("No plans", lambda: self._xp_set_plans(False)),
                           ("Only plans with results", self._xp_only_with_results)):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _c=False, f=func: f())
            row.addWidget(b)
        row.addStretch(1)
        self.xp_chk_other = QCheckBox("Also include run logs and other plan outputs")
        self.xp_chk_other.toggled.connect(self._xp_update_size)
        row.addWidget(self.xp_chk_other)
        pl.addLayout(row)
        lay.addWidget(pg)

        # Geometry / flow
        fg = QGroupBox("2. Geometry, steady, unsteady flow and quasi-unsteady files")
        fl = QVBoxLayout(fg)
        self.xp_files = QTableWidget(0, 4)
        self.xp_files.setHorizontalHeaderLabels(["Export", "File", "Used by plans", "Size"])
        self._xp_style_table(self.xp_files, stretch_col=2)
        self.xp_files.itemChanged.connect(self._xp_files_item_changed)
        fl.addWidget(self.xp_files)
        self.xp_chk_follow = QCheckBox(
            "Keep this list in step with the selected plans "
            "(tick the files the selected plans use)")
        self.xp_chk_follow.setChecked(True)
        self.xp_chk_follow.toggled.connect(self._xp_follow_plans)
        fl.addWidget(self.xp_chk_follow)
        lay.addWidget(fg)

        # Data
        dg = QGroupBox("3. RAS Mapper project and data folders")
        dl = QVBoxLayout(dg)
        self.xp_chk_rasmap = QCheckBox("RAS Mapper project (.rasmap)")
        self.xp_chk_rasmap.setChecked(True)
        self.xp_chk_rasmap.toggled.connect(self._xp_update_size)
        dl.addWidget(self.xp_chk_rasmap)
        self.xp_folders = QTableWidget(0, 3)
        self.xp_folders.setHorizontalHeaderLabels(["Export", "Folder", "Size"])
        self._xp_style_table(self.xp_folders, stretch_col=1)
        self.xp_folders.setMaximumHeight(130)
        self.xp_folders.itemChanged.connect(self._xp_update_size)
        dl.addWidget(self.xp_folders)
        self.xp_chk_root = QCheckBox("Other files in the project folder (.dss, shapes, images ...)")
        self.xp_chk_root.setChecked(True)
        self.xp_chk_root.toggled.connect(self._xp_update_size)
        dl.addWidget(self.xp_chk_root)
        self.xp_chk_calc = QCheckBox(
            "Computed and pre-processor files (.xNN, .cNN ...), not needed to open the project")
        self.xp_chk_calc.toggled.connect(self._xp_update_size)
        dl.addWidget(self.xp_chk_calc)
        self.xp_chk_skip = QCheckBox("Leave out backup and temporary files (.bak, .tmp ...)")
        self.xp_chk_skip.setChecked(True)
        self.xp_chk_skip.toggled.connect(self._xp_rescan)
        dl.addWidget(self.xp_chk_skip)
        lay.addWidget(dg)

        # Output
        og = QGroupBox("4. Save as ZIP")
        ol = QHBoxLayout(og)
        self.xp_zip = QLineEdit()
        self.xp_zip.setPlaceholderText("Choose where to save the ZIP file...")
        btn_browse = QPushButton("Browse...")
        btn_browse.setAutoDefault(False)
        btn_browse.clicked.connect(self._xp_browse)
        ol.addWidget(self.xp_zip, 1)
        ol.addWidget(btn_browse)
        lay.addWidget(og)

        bar = QHBoxLayout()
        self.xp_summary = QLabel("")
        bar.addWidget(self.xp_summary, 1)
        self.xp_progress = QProgressBar()
        self.xp_progress.setRange(0, 100)
        self.xp_progress.setVisible(False)
        self.xp_progress.setMinimumWidth(200)
        bar.addWidget(self.xp_progress)
        self.btn_xp_export = QPushButton("Export to ZIP")
        self.btn_xp_export.setAutoDefault(False)
        self.btn_xp_export.setEnabled(False)
        self.btn_xp_export.clicked.connect(lambda _c=False: self._xp_export())
        bar.addWidget(self.btn_xp_export)
        self.btn_xp_cancel = QPushButton("Cancel")
        self.btn_xp_cancel.setAutoDefault(False)
        self.btn_xp_cancel.setVisible(False)
        self.btn_xp_cancel.clicked.connect(self._xp_request_cancel)
        bar.addWidget(self.btn_xp_cancel)
        lay.addLayout(bar)

        self.tabs.addTab(w, "Export")

    @staticmethod
    def _xp_style_table(table, stretch_col):
        table.verticalHeader().hide()
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = table.horizontalHeader()
        for col in range(table.columnCount()):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(stretch_col, QHeaderView.ResizeMode.Stretch)

    @staticmethod
    def _xp_item(text, checked=None, tooltip=""):
        item = QTableWidgetItem(text)
        if checked is None:
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        else:
            item.setFlags(_USER_FLAGS)
            item.setCheckState(_CHECKED if checked else _UNCHECKED)
        if tooltip:
            item.setToolTip(tooltip)
        return item

    # ── Fill from the loaded project ─────────────────────────────────────────
    def _xp_project_loaded(self):
        """Called after a project is loaded or cleared."""
        data = self._project_data
        if not data or not data.get("prj_path"):
            self._xp_scan = None
            for t in (self.xp_plans, self.xp_files, self.xp_folders):
                t.setRowCount(0)
            self.xp_project_lbl.setText("Load a HEC-RAS project on the Project tab first.")
            self.btn_xp_export.setEnabled(False)
            self.xp_summary.setText("")
            return
        self.xp_project_lbl.setText(
            f"<b>{data.get('title') or os.path.basename(data['prj_path'])}</b> "
            f"&nbsp; {data['folder']}")
        self._xp_rescan()
        base = os.path.splitext(os.path.basename(data["prj_path"]))[0]
        self.xp_zip.setText(os.path.join(os.path.dirname(data["folder"]) or data["folder"],
                                         base + "_export.zip"))

    def _xp_rescan(self, *_args):
        data = self._project_data
        if not data or not data.get("prj_path"):
            return
        self._busy_begin("Reading project files…")
        try:
            self._xp_scan = xc.scan_project(data, skip_backups=self.xp_chk_skip.isChecked())
            self._xp_fill_tables()
        finally:
            self._busy_end()

    def _xp_fill_tables(self):
        scan = self._xp_scan
        self._xp_loading = True
        try:
            t = self.xp_plans
            t.setRowCount(0)
            t.setRowCount(len(scan["plans"]))
            for r, p in enumerate(scan["plans"]):
                has = bool(p["results"])
                t.setItem(r, 0, self._xp_item("", True))
                t.setItem(r, 1, self._xp_item(f"{p['id']}  {p['title']}"))
                t.setItem(r, 2, self._xp_item(p["geom"]))
                t.setItem(r, 3, self._xp_item(p["flow"]))
                res = self._xp_item("has results" if has else "no results", has)
                if not has:
                    res.setFlags(Qt.ItemFlag.ItemIsEnabled)
                t.setItem(r, 4, res)
                t.setItem(r, 5, self._xp_item(xc.format_size(p["results_size"]) if has else "-"))
            f = self.xp_files
            rows = ([(g, "Geometry") for g in scan["geoms"]]
                    + [(x, "Flow") for x in scan["flows"]])
            f.setRowCount(0)
            f.setRowCount(len(rows))
            for r, (rec, kind) in enumerate(rows):
                f.setItem(r, 0, self._xp_item("", True))
                f.setItem(r, 1, self._xp_item(f"{rec['id']}  ({kind})"))
                f.setItem(r, 2, self._xp_item(""))
                f.setItem(r, 3, self._xp_item(xc.format_size(rec["size"])))
            d = self.xp_folders
            d.setRowCount(0)
            d.setRowCount(len(scan["folders"]))
            for r, (name, paths) in enumerate(sorted(scan["folders"].items())):
                d.setItem(r, 0, self._xp_item("", name.lower() not in ("backup", "backups")))
                d.setItem(r, 1, self._xp_item(name))
                d.setItem(r, 2, self._xp_item(xc.format_size(xc.total_size(paths))))
            for r in range(t.rowCount()):
                t.item(r, 0).setCheckState(_CHECKED)
                if t.item(r, 4).flags() & Qt.ItemFlag.ItemIsUserCheckable:
                    t.item(r, 4).setCheckState(_CHECKED)
        finally:
            self._xp_loading = False
        self._xp_follow_plans()

    # ── Reading the choices ──────────────────────────────────────────────────
    def _xp_selection(self):
        scan = self._xp_scan
        sel = {"plans": [], "results": [], "plan_other": [], "geoms": [], "flows": [],
               "folders": [], "rasmap": self.xp_chk_rasmap.isChecked(),
               "root": self.xp_chk_root.isChecked(),
               "other_ext": self.xp_chk_calc.isChecked()}
        if not scan:
            return sel
        for r, p in enumerate(scan["plans"]):
            if self.xp_plans.item(r, 0).checkState() == _CHECKED:
                sel["plans"].append(p["id"])
                if self.xp_plans.item(r, 4).checkState() == _CHECKED:
                    sel["results"].append(p["id"])
                if self.xp_chk_other.isChecked():
                    sel["plan_other"].append(p["id"])
        n_geom = len(scan["geoms"])
        for r, rec in enumerate(scan["geoms"] + scan["flows"]):
            if self.xp_files.item(r, 0).checkState() == _CHECKED:
                (sel["geoms"] if r < n_geom else sel["flows"]).append(rec["id"])
        for r, name in enumerate(sorted(scan["folders"])):
            if self.xp_folders.item(r, 0).checkState() == _CHECKED:
                sel["folders"].append(name)
        return sel

    def _xp_entries(self):
        return xc.build_entries(self._xp_scan, self._xp_selection())

    # ── Reacting to changes ──────────────────────────────────────────────────
    def _xp_plan_item_changed(self, _item):
        if getattr(self, "_xp_loading", False):
            return
        self._xp_follow_plans()

    def _xp_files_item_changed(self, _item):
        if getattr(self, "_xp_loading", False):
            return
        self._xp_update_size()

    def _xp_follow_plans(self, *_args):
        """Tick the geometry / flow files the selected plans use."""
        scan = self._xp_scan
        if not scan:
            self._xp_update_size()
            return
        used = {}
        for r, p in enumerate(scan["plans"]):
            if self.xp_plans.item(r, 0).checkState() == _CHECKED:
                for key in (p["geom"], p["flow"]):
                    if key:
                        used.setdefault(key.lower(), []).append(p["id"])
        all_ids = [g["id"] for g in scan["geoms"]] + [x["id"] for x in scan["flows"]]
        self._xp_loading = True
        try:
            for r, fid in enumerate(all_ids):
                users = used.get(fid.lower(), [])
                self.xp_files.item(r, 2).setText(", ".join(users) if users else "not used by selected plans")
                if self.xp_chk_follow.isChecked():
                    self.xp_files.item(r, 0).setCheckState(_CHECKED if users else _UNCHECKED)
        finally:
            self._xp_loading = False
        self._xp_update_size()

    def _xp_set_plans(self, on):
        self._xp_loading = True
        try:
            for r in range(self.xp_plans.rowCount()):
                self.xp_plans.item(r, 0).setCheckState(_CHECKED if on else _UNCHECKED)
        finally:
            self._xp_loading = False
        self._xp_follow_plans()

    def _xp_only_with_results(self):
        self._xp_loading = True
        try:
            for r, p in enumerate(self._xp_scan["plans"] if self._xp_scan else []):
                self.xp_plans.item(r, 0).setCheckState(_CHECKED if p["results"] else _UNCHECKED)
        finally:
            self._xp_loading = False
        self._xp_follow_plans()

    def _xp_update_size(self, *_args):
        if getattr(self, "_xp_loading", False):
            return
        if not self._xp_scan:
            self.btn_xp_export.setEnabled(False)
            return
        entries = self._xp_entries()
        size = sum(xc._size(p) for p, _ in entries)
        sel = self._xp_selection()
        self.xp_summary.setText(
            f"{len(sel['plans'])} plan(s), {len(entries) + 2} file(s), "
            f"{xc.format_size(size)} before compression")
        self.btn_xp_export.setEnabled(bool(sel["plans"]) and not self._xp_busy)

    # ── Export ───────────────────────────────────────────────────────────────
    def _xp_browse(self):
        start = self.xp_zip.text().strip() or ""
        path, _ = QFileDialog.getSaveFileName(
            self, "Save project as ZIP", start, "ZIP files (*.zip)")
        if path:
            if not path.lower().endswith(".zip"):
                path += ".zip"
            self.xp_zip.setText(path)

    def _xp_request_cancel(self):
        self._xp_cancel = True

    def _xp_export(self):
        if self._xp_busy or not self._xp_scan:
            return
        zip_path = self.xp_zip.text().strip()
        if not zip_path:
            self._xp_browse()
            zip_path = self.xp_zip.text().strip()
            if not zip_path:
                return
        if not zip_path.lower().endswith(".zip"):
            zip_path += ".zip"
            self.xp_zip.setText(zip_path)
        sel = self._xp_selection()
        if not sel["plans"]:
            QMessageBox.information(self, "Export", "Select at least one plan.")
            return
        inside = os.path.normcase(os.path.abspath(zip_path)).startswith(
            os.path.normcase(os.path.abspath(self._xp_scan["folder"])) + os.sep)
        if inside:
            QMessageBox.warning(
                self, "Export",
                "Save the ZIP outside the project folder, so it is not packed into itself.")
            return
        if os.path.exists(zip_path):
            answer = QMessageBox.question(
                self, "Export", f"{os.path.basename(zip_path)} already exists. Replace it?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._xp_busy = True
        self._xp_cancel = False
        self.btn_xp_export.setEnabled(False)
        self.btn_xp_cancel.setVisible(True)
        self.xp_progress.setValue(0)
        self.xp_progress.setVisible(True)
        self.append_log(
            f"Export: writing {len(sel['plans'])} plan(s) to {zip_path} ...", "INFO")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            count, written, skipped = xc.write_zip(
                zip_path, self._xp_scan, sel, version=self._read_plugin_version(),
                progress=self._xp_progress, cancelled=lambda: self._xp_cancel)
        except xc.ExportError as exc:
            self.append_log(f"Export stopped: {exc}", "WARNING" if self._xp_cancel else "ERROR")
            self.xp_summary.setText(str(exc))
            if not self._xp_cancel:
                QMessageBox.critical(self, "Export", str(exc))
        else:
            for line in skipped:
                self.append_log(f"Export: could not add {line}", "WARNING")
            self.append_log(
                f"Export done: {count} file(s), {xc.format_size(written)} -> {zip_path}", "SUCCESS")
            self.xp_summary.setText(
                f"Saved {count} file(s), {xc.format_size(written)}: {zip_path}")
        finally:
            QApplication.restoreOverrideCursor()
            self._xp_busy = False
            self.btn_xp_cancel.setVisible(False)
            self.xp_progress.setVisible(False)
            self._xp_update_size_after_export()

    def _xp_update_size_after_export(self):
        text = self.xp_summary.text()
        self._xp_update_size()
        self.xp_summary.setText(text)

    def _xp_progress(self, done, total, name):
        self.xp_progress.setValue(int(100.0 * done / max(1, total)))
        self.xp_progress.setFormat(f"{name}")
        QApplication.processEvents()
