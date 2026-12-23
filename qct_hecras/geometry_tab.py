# -*- coding: utf-8 -*-
"""
geometry_tab.py
Result Viewer section "Geometry file": loads the geometry of a .gNN.hdf (no results needed).
Each kind of data has its own tick box and becomes its own QGIS layer.
Mixed into HecRasDialog; the reading itself is in geometry_hdf.py (no QGIS there).
"""
import os

from qgis.PyQt.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton,
    QSizePolicy, QVBoxLayout,
)

from . import geometry_hdf as gh

_STYLE = {   # layer key -> colour
    "mesh": "#606060", "centres": "#2c7fb8", "facepoints": "#7b3294", "perimeter": "#000000",
    "breaklines": "#d95f02", "bclines": "#1b9e77", "refinement": "#e7298a",
}


def _wkt_coords(pts):
    return ", ".join("%.12g %.12g" % (x, y) for x, y in pts)


def feature_wkt(kind, coords):
    """WKT text of one feature (see geometry_hdf for the shapes of coords)."""
    if kind == "point":
        return "POINT(%.12g %.12g)" % coords
    if kind == "line":
        return "MULTILINESTRING(" + ", ".join("(" + _wkt_coords(p) + ")" for p in coords) + ")"
    return "POLYGON(" + ", ".join("(" + _wkt_coords(r) + ")" for r in coords) + ")"


class GeometryTabMixin:
    """Needs from the dialog: _project_data, append_log, _qct_track_layer, iface."""

    @staticmethod
    def _gv_h5py():
        from .hecras_dialog import _get_h5py      # late import: hecras_dialog imports this module
        return _get_h5py()

    # ── UI ────────────────────────────────────────────────────────────────────
    def _build_geometry_group(self):
        gb = QGroupBox("Geometry file (view only, no results needed)")
        lay = QVBoxLayout(gb)
        form = QFormLayout()
        self.gv_geom_combo = QComboBox()
        self.gv_geom_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.gv_geom_combo.currentIndexChanged.connect(self._gv_on_geom_changed)
        form.addRow("Geometry:", self.gv_geom_combo)
        self.gv_area_combo = QComboBox()
        self.gv_area_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        form.addRow("2D Flow Area:", self.gv_area_combo)
        self.gv_info_lbl = QLabel("—")
        self.gv_info_lbl.setWordWrap(True)
        form.addRow("Info:", self.gv_info_lbl)
        lay.addLayout(form)
        self.gv_checks = {}
        for key, text in gh.OPTIONS:
            cb = QCheckBox(text)
            cb.setChecked(key == "mesh")
            self.gv_checks[key] = cb
            lay.addWidget(cb)
        row = QHBoxLayout()
        self.gv_load_btn = QPushButton("Load geometry layers")
        self.gv_load_btn.setEnabled(False)
        self.gv_load_btn.clicked.connect(self._gv_load_busy)
        row.addWidget(self.gv_load_btn)
        row.addStretch()
        lay.addLayout(row)
        self.gv_status = QLabel("")
        self.gv_status.setWordWrap(True)
        lay.addWidget(self.gv_status)
        return gb

    def _gv_scan(self):
        """Fill the geometry combo from the project folder."""
        self.gv_geom_combo.blockSignals(True)
        self.gv_geom_combo.clear()
        d = getattr(self, "_project_data", None)
        if d:
            base = os.path.splitext(os.path.basename(d["prj_path"]))[0]
            for gid, path in gh.geometry_files(d["folder"], base):
                mb = os.path.getsize(path) / (1024 * 1024)
                self.gv_geom_combo.addItem(f"{gid}  ({mb:.0f} MB)", {"id": gid, "path": path})
        self.gv_geom_combo.blockSignals(False)
        has = self.gv_geom_combo.count() > 0
        self.gv_load_btn.setEnabled(has)
        if has:
            self._gv_on_geom_changed(0)
        else:
            self.gv_area_combo.clear()
            self.gv_info_lbl.setText("No geometry .hdf in the project folder "
                                     "(run a plan, or open the geometry in RAS Mapper once).")

    def _gv_on_geom_changed(self, _idx):
        data = self.gv_geom_combo.currentData()
        self.gv_area_combo.clear()
        if not data:
            return
        h5py = self._gv_h5py()
        if not h5py:
            self.gv_info_lbl.setText("h5py is not installed (see the Log tab).")
            return
        try:
            info = gh.summary(data["path"], h5py)
        except Exception as e:   # damaged or unreadable file
            self.gv_info_lbl.setText(f"Cannot read this geometry: {e}")
            return
        self.gv_area_combo.addItem("All areas", None)
        for name, n in info["areas"]:
            self.gv_area_combo.addItem(f"{name}  ({n:,} cells)", name)
        areas = ", ".join(f"{n} ({c:,} cells)" for n, c in info["areas"]) or "no 2D flow areas"
        self.gv_info_lbl.setText(
            f"{areas}; breaklines {info['breaklines']}, BC lines {info['bclines']}, "
            f"refinement regions {info['refinement']}")

    # ── Load ──────────────────────────────────────────────────────────────────
    def _gv_load_busy(self, *_):
        raise NotImplementedError   # replaced in HecRasDialog with the busy-bar wrapper

    def _gv_load(self):
        data = self.gv_geom_combo.currentData()
        if not data:
            return
        wanted = [k for k, cb in self.gv_checks.items() if cb.isChecked()]
        if not wanted:
            self.gv_status.setText("⚠ Tick at least one item.")
            return
        h5py = self._gv_h5py()
        if not h5py:
            self.gv_status.setText("❌ h5py is not installed (see the Log tab).")
            return
        area = self.gv_area_combo.currentData()
        areas = [area] if area else None
        gid = data["id"]
        self.append_log(f"Loading geometry {gid}: {', '.join(wanted)}", "STEP")
        try:
            layers, crs_wkt, notes = gh.read_layers(
                data["path"], wanted, h5py, areas=areas,
                progress=lambda t: self.append_log(f"  {t}…", "INFO"))
        except Exception as e:
            self.gv_status.setText(f"❌ {e}")
            self.append_log(f"Geometry load failed: {e}", "ERROR")
            return
        for n in notes:
            self.append_log(n, "WARNING")
        made = 0
        for spec in layers:
            lyr = self._gv_make_layer(f"{gid} {spec['name']}", spec, crs_wkt, spec["key"])
            if lyr is not None:
                made += 1
        self.gv_status.setText(f"✅ {made} layer(s) loaded from {gid}." if made
                               else "⚠ Nothing was loaded (see the Log tab).")
        if self.iface and made:
            self.iface.mapCanvas().refresh()

    def _gv_make_layer(self, name, spec, crs_wkt, key):
        """Memory layer from a spec of geometry_hdf.read_layers; added to the project."""
        from qgis.core import (QgsCoordinateReferenceSystem, QgsFeature, QgsField, QgsGeometry,
                               QgsProject, QgsVectorLayer)
        from qgis.PyQt.QtCore import QMetaType
        kinds = {"point": "Point", "line": "MultiLineString", "polygon": "Polygon"}
        types = {"int": QMetaType.Type.Int, "float": QMetaType.Type.Double,
                 "text": QMetaType.Type.QString}
        lyr = QgsVectorLayer(kinds[spec["kind"]], name, "memory")
        if not lyr.isValid():
            self.append_log(f"Could not create layer {name}", "ERROR")
            return None
        crs = QgsCoordinateReferenceSystem()
        if crs_wkt:
            crs.createFromWkt(crs_wkt)
        if crs.isValid():
            lyr.setCrs(crs)
        else:
            self.append_log(f"{name}: CRS not found in the file; set it on the layer.", "WARNING")
        pr = lyr.dataProvider()
        fields = spec["fields"]
        pr.addAttributes([QgsField(n, types[t]) for n, t in fields])
        lyr.updateFields()
        batch = []
        for kind, coords, attrs in spec["features"]:
            f = QgsFeature()
            f.setGeometry(QgsGeometry.fromWkt(feature_wkt(kind, coords)))
            f.setAttributes([self._gv_value(attrs.get(n), t) for n, t in fields])
            batch.append(f)
            if len(batch) >= 5000:
                pr.addFeatures(batch)
                batch = []
        if batch:
            pr.addFeatures(batch)
        lyr.updateExtents()
        QgsProject.instance().addMapLayer(lyr)
        self._qct_track_layer(lyr)
        self._gv_style(lyr, key, spec["kind"])
        self.append_log(f"Layer: {name} ({lyr.featureCount():,} features)", "SUCCESS")
        return lyr

    @staticmethod
    def _gv_value(v, kind):
        if v is None:
            return None
        try:
            if kind == "int":
                return int(v)
            if kind == "float":
                return float(v)
        except (TypeError, ValueError):
            return None
        return str(v)

    @staticmethod
    def _gv_style(lyr, key, kind):
        """Plain, readable symbols (outline only for polygons). Style problems never stop a load."""
        colour = _STYLE.get(key, "#606060")
        try:
            from qgis.core import QgsFillSymbol, QgsLineSymbol, QgsMarkerSymbol
            if kind == "polygon":
                width = "0.5" if key in ("perimeter", "refinement") else "0.1"
                sym = QgsFillSymbol.createSimple({
                    "color": "0,0,0,0", "outline_color": colour, "outline_width": width})
            elif kind == "line":
                sym = QgsLineSymbol.createSimple({"line_color": colour, "line_width": "0.6"})
            else:
                sym = QgsMarkerSymbol.createSimple({
                    "name": "circle", "size": "1.2", "color": colour, "outline_style": "no"})
            lyr.renderer().setSymbol(sym)
            lyr.triggerRepaint()
        except Exception:
            pass   # nosec B110 - styling only
