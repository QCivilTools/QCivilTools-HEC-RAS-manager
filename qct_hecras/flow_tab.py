# -*- coding: utf-8 -*-
"""
flow_tab.py
"Flow Data" tab: view the unsteady (.uNN) and steady (.fNN) flow files of the project, with a
table and chart of each hydrograph / rating curve / flow, and a copy to a new file (so the
original is never changed). Nothing else is written. Mixed into HecRasDialog.
"""
import os
import time

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QFont
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QComboBox, QDoubleSpinBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QMessageBox,
    QPlainTextEdit, QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget,
    QVBoxLayout, QWidget,
)

from . import flow_file as ff


class FlowTabMixin:
    """Needs from the dialog: _project_data, append_log, _reload_project, tabs, _register_file_in_prj."""

    def _build_flow_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 6, 6, 6)
        top = QHBoxLayout()
        top.addWidget(QLabel("Flow file:"))
        self.fd_combo = QComboBox()
        self.fd_combo.currentIndexChanged.connect(self._fd_on_file_changed)
        top.addWidget(self.fd_combo, 1)
        self.fd_copy_btn = QPushButton("Copy to new flow file…")
        self.fd_copy_btn.setToolTip("Makes a copy with a new number and title; the original is not changed.")
        self.fd_copy_btn.clicked.connect(self._fd_copy)
        self.fd_copy_btn.setEnabled(False)
        top.addWidget(self.fd_copy_btn)
        lay.addLayout(top)
        self.fd_info = QLabel("—")
        self.fd_info.setWordWrap(True)
        lay.addWidget(self.fd_info)

        split = QSplitter(Qt.Orientation.Vertical)
        self.fd_items = QTableWidget(0, 5)
        self.fd_items.setHorizontalHeaderLabels(["#", "Type", "Location", "Points", "Min / Max"])
        self.fd_items.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.fd_items.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.fd_items.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        hh = self.fd_items.horizontalHeader()
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for c in (0, 1, 3, 4):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.fd_items.itemSelectionChanged.connect(self._fd_on_item_changed)
        split.addWidget(self.fd_items)

        self.fd_detail = QTabWidget()
        self.fd_data = QTableWidget(0, 2)
        self.fd_data.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.fd_detail.addTab(self.fd_data, "Data")
        self.fd_chart_host = QWidget()
        self.fd_chart_lay = QVBoxLayout(self.fd_chart_host)
        self.fd_chart_lay.setContentsMargins(0, 0, 0, 0)
        self.fd_detail.addTab(self.fd_chart_host, "Chart")
        self.fd_props = QTableWidget(0, 2)
        self.fd_props.setHorizontalHeaderLabels(["Setting", "Value"])
        self.fd_props.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.fd_props.horizontalHeader().setStretchLastSection(True)
        self.fd_detail.addTab(self.fd_props, "Settings")
        self.fd_text = QPlainTextEdit()
        self.fd_text.setReadOnly(True)
        self.fd_text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.fd_text.setFont(mono)
        self.fd_detail.addTab(self.fd_text, "File text")
        split.addWidget(self.fd_detail)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 2)
        lay.addWidget(split, 1)
        edit = QHBoxLayout()
        edit.addWidget(QLabel("Multiply selected values by:"))
        self.fd_factor = QDoubleSpinBox()
        self.fd_factor.setDecimals(4)
        self.fd_factor.setRange(0.0001, 10000.0)
        self.fd_factor.setValue(1.0)
        edit.addWidget(self.fd_factor)
        self.fd_scale_btn = QPushButton("Apply")
        self.fd_scale_btn.setToolTip("Multiplies the values (second column) of the selected item by the factor.")
        self.fd_scale_btn.clicked.connect(self._fd_scale)
        edit.addWidget(self.fd_scale_btn)
        edit.addStretch()
        self.fd_revert_btn = QPushButton("Revert")
        self.fd_revert_btn.setToolTip("Throw away the changes not yet saved.")
        self.fd_revert_btn.clicked.connect(self._fd_load_current)
        edit.addWidget(self.fd_revert_btn)
        self.fd_save_btn = QPushButton("Save changes")
        self.fd_save_btn.setToolTip("Writes the changed numbers into this flow file. A backup copy is made first.")
        self.fd_save_btn.clicked.connect(self._fd_save)
        edit.addWidget(self.fd_save_btn)
        lay.addLayout(edit)
        self.fd_edit_note = QLabel(
            "Edit the numbers in the Data tab (double-click a cell), or multiply them by a factor. "
            "Only values change: the number of points, times and settings stay. "
            "Results of plans that use this flow file are out of date until they are run again.")
        self.fd_edit_note.setWordWrap(True)
        self.fd_edit_note.setStyleSheet("color: #7f8c8d;")
        lay.addWidget(self.fd_edit_note)
        self._fd_loading = False
        self._fd_parsed = None
        self._fd_set_edit_enabled(False)
        self.fd_data.itemChanged.connect(self._fd_on_cell_edited)
        self.tabs.addTab(w, "Flow Data")

    # ── Filling ───────────────────────────────────────────────────────────────
    def _fd_scan(self):
        """Fill the file combo from the project folder (called after a project is loaded)."""
        self.fd_combo.blockSignals(True)
        self.fd_combo.clear()
        d = getattr(self, "_project_data", None)
        if d:
            base = os.path.splitext(os.path.basename(d["prj_path"]))[0]
            for fid, path, kind in ff.flow_files(d["folder"], base):
                title = self._fd_title(path)
                lbl = f"{fid}  ({'unsteady' if kind == 'unsteady' else 'steady'})" + (f"  {title}" if title else "")
                self.fd_combo.addItem(lbl, {"id": fid, "path": path, "kind": kind})
        self.fd_combo.blockSignals(False)
        self.fd_copy_btn.setEnabled(self.fd_combo.count() > 0)
        if self.fd_combo.count():
            self._fd_shown_idx = 0
            self._fd_load_current()
        else:
            self._fd_clear()
            self.fd_info.setText("No flow files (.uNN / .fNN) in the project folder.")

    @staticmethod
    def _fd_title(path):
        try:
            with open(path, "r", errors="replace") as f:
                for _ in range(10):
                    ln = f.readline()
                    if ln.startswith("Flow Title="):
                        return ln.split("=", 1)[1].strip()
        except OSError:
            pass
        return ""

    def _fd_clear(self):
        self.fd_items.setRowCount(0)
        self.fd_data.setRowCount(0)
        self.fd_props.setRowCount(0)
        self.fd_text.setPlainText("")
        self._fd_parsed = None
        self._fd_clear_chart()
        self._fd_loading = True
        self.fd_data.setRowCount(0)
        self._fd_loading = False

    def _fd_on_file_changed(self, idx):
        if self._fd_any_dirty() and idx != getattr(self, "_fd_shown_idx", idx):
            ans = QMessageBox.question(
                self, "Flow data", "There are unsaved changes in this flow file. Discard them?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if ans != QMessageBox.StandardButton.Yes:
                self.fd_combo.blockSignals(True)
                self.fd_combo.setCurrentIndex(self._fd_shown_idx)
                self.fd_combo.blockSignals(False)
                return
        self._fd_shown_idx = self.fd_combo.currentIndex()
        self._fd_load_current()

    def _fd_load_current(self):
        data = self.fd_combo.currentData()
        self._fd_clear()
        self._fd_update_save_state()
        if not data:
            return
        try:
            text = ff.read_text(data["path"])
        except OSError as e:
            self.fd_info.setText(f"Cannot read this file: {e}")
            return
        self.fd_text.setPlainText(text)
        try:
            parsed = ff.parse_flow_text(text, data["kind"])
        except Exception as e:      # a file layout this viewer does not know
            self.fd_info.setText(f"Could not read the structure ({e}); the file text is shown.")
            return
        self._fd_parsed = parsed
        items = parsed["items"]
        what = "boundary conditions" if parsed["kind"] == "unsteady" else "flow change locations"
        start = f"; start {parsed['start']}" if parsed.get("start") else ""
        self.fd_info.setText(f"{parsed['title'] or data['id']}: {len(items)} {what}{start}")
        self.fd_items.setRowCount(len(items))
        for r, it in enumerate(items):
            ys = it["y"]
            rng = f"{min(ys):.4g} / {max(ys):.4g}" if ys else "—"
            for c, text_ in enumerate((str(r + 1), it["type"], it["location"], str(len(ys)), rng)):
                self.fd_items.setItem(r, c, QTableWidgetItem(text_))
        if items:
            self.fd_items.selectRow(0)

    def _fd_on_item_changed(self):
        rows = self.fd_items.selectionModel().selectedRows() if self.fd_items.selectionModel() else []
        if not rows or not self._fd_parsed:
            return
        it = self._fd_parsed["items"][rows[0].row()]
        names = it.get("names")
        self._fd_loading = True
        self.fd_data.setRowCount(len(it["y"]))
        self.fd_data.setHorizontalHeaderLabels([it["x_label"] or "x", it["y_label"] or "y"])
        editable = bool(it.get("editable"))
        for k, (x, y) in enumerate(zip(it["x"], it["y"])):
            c0 = QTableWidgetItem(names[k] if names else f"{x:g}")
            c1 = QTableWidgetItem(f"{y:g}")
            ro = ~Qt.ItemFlag.ItemIsEditable
            if not (editable and it.get("pairs")):
                c0.setFlags(c0.flags() & ro)           # times / profile names are not edited
            if not editable:
                c1.setFlags(c1.flags() & ro)
            self.fd_data.setItem(k, 0, c0)
            self.fd_data.setItem(k, 1, c1)
        self._fd_loading = False
        ET = QAbstractItemView.EditTrigger
        self.fd_data.setEditTriggers(
            (ET.DoubleClicked | ET.EditKeyPressed | ET.AnyKeyPressed) if editable else ET.NoEditTriggers)
        self._fd_set_edit_enabled(editable)
        props = list(it["props"].items())
        self.fd_props.setRowCount(len(props))
        for k, (key, val) in enumerate(props):
            self.fd_props.setItem(k, 0, QTableWidgetItem(key))
            self.fd_props.setItem(k, 1, QTableWidgetItem(val))
        self._fd_draw(it)

    # ── Editing ───────────────────────────────────────────────────────────────
    def _fd_set_edit_enabled(self, on):
        self.fd_scale_btn.setEnabled(on)
        self.fd_factor.setEnabled(on)
        self._fd_update_save_state()

    def _fd_any_dirty(self):
        return bool(self._fd_parsed and any(i.get("dirty") for i in self._fd_parsed["items"]))

    def _fd_update_save_state(self):
        dirty = self._fd_any_dirty()
        self.fd_save_btn.setEnabled(dirty)
        self.fd_revert_btn.setEnabled(dirty)

    def _fd_current_item(self):
        rows = self.fd_items.selectionModel().selectedRows() if self.fd_items.selectionModel() else []
        if not rows or not self._fd_parsed:
            return None, -1
        r = rows[0].row()
        return self._fd_parsed["items"][r], r

    def _fd_on_cell_edited(self, cell):
        if self._fd_loading:
            return
        it, row = self._fd_current_item()
        if it is None or not it.get("editable"):
            return
        try:
            val = float(cell.text().replace(",", "."))
        except ValueError:
            self._fd_loading = True
            old = (it["x"] if cell.column() == 0 else it["y"])[cell.row()]
            cell.setText(f"{old:g}")
            self._fd_loading = False
            return
        try:
            ff.format_value(val)
        except ValueError:
            QMessageBox.warning(self, "Flow data", "This number is too long for the file (8 characters).")
            self._fd_loading = True
            old = (it["x"] if cell.column() == 0 else it["y"])[cell.row()]
            cell.setText(f"{old:g}")
            self._fd_loading = False
            return
        (it["x"] if cell.column() == 0 else it["y"])[cell.row()] = val
        it["dirty"] = True
        self._fd_refresh_row(row, it)
        self._fd_draw(it)
        self._fd_update_save_state()

    def _fd_refresh_row(self, row, it):
        ys = it["y"]
        self.fd_items.item(row, 4).setText(f"{min(ys):.4g} / {max(ys):.4g}" if ys else "—")
        self.fd_items.item(row, 0).setText(f"{row + 1} *" if it.get("dirty") else str(row + 1))

    def _fd_scale(self):
        it, row = self._fd_current_item()
        if it is None or not it.get("editable"):
            return
        f = self.fd_factor.value()
        try:
            new = [v * f for v in it["y"]]
            for v in new:
                ff.format_value(v)
        except ValueError:
            QMessageBox.warning(self, "Flow data", "A scaled number is too long for the file (8 characters).")
            return
        it["y"] = new
        it["dirty"] = True
        self._fd_refresh_row(row, it)
        self._fd_on_item_changed()
        self._fd_update_save_state()

    def _fd_save(self):
        data = self.fd_combo.currentData()
        if not data or not self._fd_any_dirty():
            return
        path = data["path"]
        try:
            text = ff.read_text(path)
            new_text = ff.apply_edits(text, data["kind"], self._fd_parsed["items"])
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Flow data", f"Nothing was saved: {e}")
            self.append_log(f"Flow file not saved: {e}", "ERROR")
            return
        backup = f"{path}.qct_backup_{time.strftime('%Y%m%d-%H%M%S')}"
        try:
            with open(backup, "w", encoding="utf-8", newline="") as f:
                f.write(text)
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(new_text)
        except OSError as e:
            QMessageBox.warning(self, "Flow data", f"Could not write the file: {e}")
            self.append_log(f"Flow file write failed: {e}", "ERROR")
            return
        n = sum(1 for i in self._fd_parsed["items"] if i.get("dirty"))
        self.append_log(f"Flow file {data['id']} saved ({n} item(s) changed). Backup: {os.path.basename(backup)}",
                        "SUCCESS")
        self._fd_load_current()

    # ── Chart ─────────────────────────────────────────────────────────────────
    def _fd_clear_chart(self):
        while self.fd_chart_lay.count():
            item = self.fd_chart_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _fd_draw(self, it):
        self._fd_clear_chart()
        if not it["y"]:
            self.fd_chart_lay.addWidget(QLabel("No data series in this item (see Settings)."))
            return
        try:
            import matplotlib
            matplotlib.use("QtAgg")
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
            from matplotlib.figure import Figure
        except ImportError:
            self.fd_chart_lay.addWidget(QLabel(
                "matplotlib is not installed (OSGeo4W Setup: python3-matplotlib); the Data tab has the numbers."))
            return
        fig = Figure(figsize=(6, 3.2), tight_layout=True)
        ax = fig.add_subplot(1, 1, 1)
        if it.get("names"):
            ax.bar(range(len(it["y"])), it["y"])
            ax.set_xticks(range(len(it["y"])))
            ax.set_xticklabels(it["names"], rotation=30, ha="right", fontsize=7)
        else:
            ax.plot(it["x"], it["y"], linewidth=1.6)
        ax.set_xlabel(it["x_label"])
        ax.set_ylabel(it["y_label"])
        ax.set_title(f"{it['location']} - {it['type']}", fontsize=9)
        ax.grid(True, linestyle="--", alpha=0.4)
        self.fd_chart_lay.addWidget(FigureCanvas(fig))

    # ── Copy ──────────────────────────────────────────────────────────────────
    def _fd_copy(self):
        data = self.fd_combo.currentData()
        d = getattr(self, "_project_data", None)
        if not data or not d:
            return
        base = os.path.splitext(os.path.basename(d["prj_path"]))[0]
        letter = data["id"][0]
        new_id = ff.next_free_id(d["folder"], base, letter)
        if not new_id:
            QMessageBox.warning(self, "Flow file", "No free flow file number (01-99).")
            return
        old_title = self._fd_title(data["path"]) or data["id"]
        title, ok = QInputDialog.getText(self, "Copy flow file",
                                         f"Title of the new flow file {new_id}:", text=f"{old_title} copy")
        if not ok or not title.strip():
            return
        dest = os.path.join(d["folder"], f"{base}.{new_id}")
        try:
            text = ff.copy_text_with_title(ff.read_text(data["path"]), title.strip())
            with open(dest, "w", encoding="utf-8", newline="") as f:
                f.write(text)
            self._register_file_in_prj(d["prj_path"], "Unsteady File" if letter == "u" else "Flow File", new_id)
        except OSError as e:
            QMessageBox.warning(self, "Flow file", f"Could not copy: {e}")
            return
        self.append_log(f"Flow file {data['id']} copied to {new_id} ('{title.strip()}').", "SUCCESS")
        self._reload_project()
