# -*- coding: utf-8 -*-
"""
geometry_hdf.py
Reads the geometry of a HEC-RAS geometry HDF (<project>.gNN.hdf) with h5py and numpy only.
No QGIS imports: every reader returns plain Python data, the dialog turns it into layers.

A feature is (kind, coordinates, attributes):
  kind "point"   coordinates (x, y)
  kind "line"    coordinates [ [(x, y), ...], ... ]            (one list per part)
  kind "polygon" coordinates [ [(x, y), ...], ... ]            (first ring outer, others holes)
"""
import os
import re

import numpy as np

AREAS = "Geometry/2D Flow Areas"
BREAKLINES = "Geometry/2D Flow Area Break Lines"
BC_LINES = "Geometry/Boundary Condition Lines"
REFINEMENT = "Geometry/2D Flow Area Refinement Regions"

# The separate things that can be loaded (key, tick box text).
OPTIONS = (
    ("mesh", "Mesh cells (polygons with minimum elevation)"),
    ("centres", "Cell centres (points with minimum elevation)"),
    ("facepoints", "Face points"),
    ("perimeter", "2D flow area perimeter"),
    ("breaklines", "Breaklines"),
    ("bclines", "Boundary condition lines"),
    ("refinement", "Refinement regions"),
)


def geometry_files(folder, base):
    """[(g01, path)] for every <base>.gNN.hdf in the project folder, sorted."""
    out = []
    pat = re.compile(r"^" + re.escape(base) + r"\.(g\d\d)\.hdf$", re.IGNORECASE)
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for name in names:
        m = pat.match(name)
        if m:
            out.append((m.group(1).lower(), os.path.join(folder, name)))
    return sorted(out)


def _text(v):
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace").strip("\x00 ")
    if isinstance(v, np.generic):
        v = v.item()
        if isinstance(v, bytes):
            return v.decode("utf-8", "replace").strip("\x00 ")
    return v


def _records(ds):
    """Rows of an Attributes dataset as list of dicts (empty list when not a table)."""
    if ds is None:
        return []
    arr = ds[()]
    names = arr.dtype.names
    if not names:
        return []
    return [{n: _text(row[n]) for n in names} for row in arr]


def area_names(hf):
    """Names of the 2D flow areas that have a mesh."""
    g = hf.get(AREAS)
    if g is None:
        return []
    names = []
    for k in g.keys():
        obj = g[k]
        if hasattr(obj, "keys") and "Cells Center Coordinate" in obj:   # a group, not a table
            names.append(k)
    return names


def projection(hf):
    """CRS WKT of the file, or ''."""
    for getter in (lambda: hf.attrs.get("Projection"),
                   lambda: (hf[f"{AREAS}/{area_names(hf)[0]}"].attrs.get("Projection"))):
        try:
            v = getter()
        except (IndexError, KeyError, TypeError):
            continue
        if v is None:
            continue
        if isinstance(v, np.ndarray):
            v = v.tobytes()
        v = _text(v)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def summary(hdf_path, h5py):
    """Short facts for the dialog: dict(areas=[(name, cells)], breaklines, bclines, refinement)."""
    out = {"areas": [], "breaklines": 0, "bclines": 0, "refinement": 0}
    with h5py.File(hdf_path, "r") as hf:
        for name in area_names(hf):
            out["areas"].append((name, _cell_count(hf, name)))
        out["breaklines"] = _count(hf, BREAKLINES, "Polyline Info")
        out["bclines"] = _count(hf, BC_LINES, "Polyline Info")
        out["refinement"] = _count(hf, REFINEMENT, "Polygon Info")
    return out


def _count(hf, group, info):
    ds = hf.get(f"{group}/{info}")
    return int(ds.shape[0]) if ds is not None else 0


def _cell_count(hf, area):
    """Number of real cells: 'Cell Count' attribute when present (the arrays can also hold
    ghost cells after the real ones), else the length of Cells Minimum Elevation."""
    g = hf[f"{AREAS}/{area}"]
    n = None
    attrs = hf.get(f"{AREAS}/Attributes")
    if attrs is not None and attrs.dtype.names:
        for row in _records(attrs):
            if row.get("Name") == area:
                for key in ("Cell Count", "Cell Count "):
                    if key in row:
                        try:
                            n = int(row[key])
                        except (TypeError, ValueError):
                            n = None
    if n is None:
        ds = g.get("Cells Minimum Elevation")
        n = int(ds.shape[0]) if ds is not None else int(g["Cells Center Coordinate"].shape[0])
    return n


# ── Mesh ──────────────────────────────────────────────────────────────────────
def read_centres(hf, area):
    """Cell centre features: [("point", (x, y), {"cell_id": i, "min_elev": z})]."""
    g = hf[f"{AREAS}/{area}"]
    n = _cell_count(hf, area)
    xy = np.asarray(g["Cells Center Coordinate"][:n], dtype=np.float64)
    zmin = _min_elev(g, n)
    return [("point", (float(xy[i, 0]), float(xy[i, 1])),
             {"cell_id": i, "min_elev": zmin[i]}) for i in range(len(xy))]


def read_facepoints(hf, area):
    g = hf[f"{AREAS}/{area}"]
    ds = g.get("FacePoints Coordinate")
    if ds is None:
        return []
    xy = np.asarray(ds[()], dtype=np.float64)
    return [("point", (float(xy[i, 0]), float(xy[i, 1])), {"fp_id": i}) for i in range(len(xy))]


def _min_elev(g, n):
    ds = g.get("Cells Minimum Elevation")
    if ds is None:
        return [None] * n
    z = np.asarray(ds[:n], dtype=np.float64)
    return [None if not np.isfinite(v) else float(v) for v in z]


def read_cell_polygons(hf, area):
    """Mesh cell polygons built from the cell faces, each ring closed.

    Uses 'Cells Face and Orientation Info/Values' (faces of every cell) and
    'Faces FacePoint Indexes' (two face points per face). The faces of a cell are chained
    end to end. Returns (features, skipped) - skipped = cells whose faces do not close."""
    g = hf[f"{AREAS}/{area}"]
    n = _cell_count(hf, area)
    fpc = np.asarray(g["FacePoints Coordinate"][()], dtype=np.float64)
    zmin = _min_elev(g, n)
    feats, skipped = [], 0

    if "Cells Face and Orientation Info" in g and "Faces FacePoint Indexes" in g:
        info = np.asarray(g["Cells Face and Orientation Info"][:n])
        vals = np.asarray(g["Cells Face and Orientation Values"][()])[:, 0]
        faces = np.asarray(g["Faces FacePoint Indexes"][()])
        for i in range(n):
            start, cnt = int(info[i, 0]), int(info[i, 1])
            segs = [(int(faces[f, 0]), int(faces[f, 1])) for f in vals[start:start + cnt]]
            ring = _chain(segs)
            if ring is None:
                skipped += 1
                continue
            pts = [(float(fpc[k, 0]), float(fpc[k, 1])) for k in ring]
            feats.append(("polygon", [pts], {"cell_id": i, "min_elev": zmin[i]}))
        return feats, skipped

    ds = g.get("Cells FacePoint Indexes")      # older layout: facepoints already in order
    if ds is None:
        raise KeyError("this geometry has no cell face data (Cells Face and Orientation Info)")
    idx = np.asarray(ds[:n])
    for i in range(n):
        ring = [int(k) for k in idx[i] if int(k) >= 0]
        if len(ring) < 3:
            skipped += 1
            continue
        ring.append(ring[0])
        pts = [(float(fpc[k, 0]), float(fpc[k, 1])) for k in ring]
        feats.append(("polygon", [pts], {"cell_id": i, "min_elev": zmin[i]}))
    return feats, skipped


def _chain(segs):
    """Join (a, b) segments into one closed ring of point ids; None when they do not close."""
    if len(segs) < 3:
        return None
    left = list(segs[1:])
    ring = [segs[0][0], segs[0][1]]
    while left:
        end = ring[-1]
        for j, (a, b) in enumerate(left):
            if a == end:
                ring.append(b)
                break
            if b == end:
                ring.append(a)
                break
        else:
            return None
        del left[j]
    if ring[-1] != ring[0]:
        return None
    return ring


# ── Perimeter, breaklines, BC lines, refinement regions ──────────────────────
def _poly_features(hf, group, kind, info_name, pts_name, parts_name, attrs_name="Attributes"):
    """Features of an HEC-RAS polyline / polygon table (Info, Points, Parts, Attributes)."""
    info = hf.get(f"{group}/{info_name}")
    pts = hf.get(f"{group}/{pts_name}")
    if info is None or pts is None:
        return []
    info = np.asarray(info[()])
    pts = np.asarray(pts[()], dtype=np.float64)
    parts_ds = hf.get(f"{group}/{parts_name}")
    parts = np.asarray(parts_ds[()]) if parts_ds is not None else None
    recs = _records(hf.get(f"{group}/{attrs_name}"))
    out = []
    for i in range(info.shape[0]):
        p0, pn, q0, qn = (int(v) for v in info[i][:4])
        coords = pts[p0:p0 + pn]
        if parts is not None and qn > 1:
            rings = []
            for ps, pc in parts[q0:q0 + qn]:
                rings.append([(float(x), float(y)) for x, y in coords[int(ps):int(ps) + int(pc)]])
        else:
            rings = [[(float(x), float(y)) for x, y in coords]]
        attrs = dict(recs[i]) if i < len(recs) else {}
        attrs["id"] = i
        out.append((kind, rings, attrs))
    return out


def read_perimeters(hf):
    """2D flow area perimeters (polygons)."""
    feats = _poly_features(hf, AREAS, "polygon", "Polygon Info", "Polygon Points", "Polygon Parts")
    if feats:
        return feats
    return []


def read_breaklines(hf):
    return _poly_features(hf, BREAKLINES, "line", "Polyline Info", "Polyline Points", "Polyline Parts")


def read_bc_lines(hf):
    return _poly_features(hf, BC_LINES, "line", "Polyline Info", "Polyline Points", "Polyline Parts")


def read_refinement(hf):
    return _poly_features(hf, REFINEMENT, "polygon", "Polygon Info", "Polygon Points", "Polygon Parts")


def read_layers(hdf_path, wanted, h5py, areas=None, progress=None):
    """Read the wanted layers.

    wanted: iterable of keys from OPTIONS. areas: names of the 2D areas (None = all).
    Returns (layers, crs_wkt, notes): layers is a list of dicts
    {"key", "name", "kind", "features", "fields"}; notes are warnings for the Log."""
    wanted = set(wanted)
    layers, notes = [], []
    with h5py.File(hdf_path, "r") as hf:
        crs = projection(hf)
        names = [a for a in area_names(hf) if areas is None or a in areas]

        def _step(text):
            if progress:
                progress(text)

        per_area = (("mesh", "Mesh cells"), ("centres", "Cell centres"),
                    ("facepoints", "Face points"))
        for key, label in per_area:
            if key not in wanted:
                continue
            for area in names:
                _step(f"{label} - {area}")
                try:
                    if key == "mesh":
                        feats, skipped = read_cell_polygons(hf, area)
                        if skipped:
                            notes.append(f"{area}: {skipped} cell(s) left out (faces do not close).")
                    elif key == "centres":
                        feats = read_centres(hf, area)
                    else:
                        feats = read_facepoints(hf, area)
                except KeyError as e:
                    notes.append(f"{area}: {label} not available ({e}).")
                    continue
                kind = "polygon" if key == "mesh" else "point"
                fields = [("cell_id", "int"), ("min_elev", "float")] if key != "facepoints" \
                    else [("fp_id", "int")]
                layers.append({"key": key, "name": f"{label} [{area}]", "kind": kind,
                               "features": feats, "fields": fields})
        singles = (("perimeter", "2D area perimeter", read_perimeters, "polygon"),
                   ("breaklines", "Breaklines", read_breaklines, "line"),
                   ("bclines", "Boundary condition lines", read_bc_lines, "line"),
                   ("refinement", "Refinement regions", read_refinement, "polygon"))
        for key, label, fn, kind in singles:
            if key not in wanted:
                continue
            _step(label)
            feats = fn(hf)
            if not feats:
                notes.append(f"{label}: none in this geometry.")
                continue
            layers.append({"key": key, "name": label, "kind": kind, "features": feats,
                           "fields": _fields_of(feats)})
    return layers, crs, notes


def _fields_of(feats):
    """[(name, 'int'|'float'|'text')] for the attribute keys of a feature list."""
    seen = {}
    for _k, _c, attrs in feats:
        for key, v in attrs.items():
            kind = "text"
            if isinstance(v, bool):
                kind = "int"
            elif isinstance(v, (int, np.integer)):
                kind = "int"
            elif isinstance(v, (float, np.floating)):
                kind = "float"
            if key not in seen or (seen[key] != kind and kind == "text"):
                seen[key] = kind
    return list(seen.items())
