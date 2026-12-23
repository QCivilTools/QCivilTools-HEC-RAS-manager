# -*- coding: utf-8 -*-
"""
export_core.py - no widgets: scan a HEC-RAS project folder and write the
chosen plans, geometry, flow files, results and data to one ZIP file.

The ZIP holds a single top-level folder named after the project folder, with
the original file names and sub-folders. The .prj written into the ZIP lists
only the plans, geometry, flow and unsteady files that were exported, so the
exported project opens in HEC-RAS without "file not found" entries.
"""
import os
import re
import xml.etree.ElementTree as ET  # nosec B405 - reads the user's own project file
import zipfile
from datetime import datetime

# <base>.<kind><NN><rest>   e.g. .p01  .p01.hdf  .g02.hdf  .u01  .x01  .c01
_EXT = re.compile(r"^([a-z])(\d\d)(.*)$", re.IGNORECASE)
_IC_O = re.compile(r"^ic\.o\d\d", re.IGNORECASE)
_SKIP_SUFFIX = (".bak", ".tmp", ".temp", ".lock", ".~lock")
_SKIP_NAMES = ("thumbs.db", ".ds_store", "desktop.ini")
# "tmp.hdf" scratch files written by HEC-RAS next to the real ones
_SKIP_TMP_HDF = re.compile(r"\.tmp\.hdf$", re.IGNORECASE)
# Files RAS Mapper keeps for its own cache; not needed to open the project
_ROOT = "(project folder)"


class ExportError(Exception):
    pass


def is_skippable(name):
    low = name.lower()
    return (low.endswith(_SKIP_SUFFIX) or low in _SKIP_NAMES
            or low.startswith("~$") or bool(_SKIP_TMP_HDF.search(low)))


def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _walk(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            yield os.path.join(dirpath, name)


def scan_project(project, skip_backups=True):
    """Describe everything in the project folder that can be exported.

    project: the dict from hecras_reader.parse_prj().
    Returns a dict:
      base, folder, prj_path
      plans   [{id, title, geom, flow, plan_file, results: [paths],
                results_size, other: [paths], other_size}]
      geoms   [{id, files: [paths], size}]
      flows   [{id, files: [paths], size}]      (fNN, uNN, qNN ...)
      rasmap  [paths]                            (<base>.rasmap and kin)
      folders {top-level folder name: [paths]}   (Terrain, Land Cover ...)
      root    [paths]                            (other files in the root)
      other_ext [paths]                          (xNN, cNN ... computed files)
    """
    folder = project["folder"]
    prj_path = project["prj_path"]
    base = os.path.splitext(os.path.basename(prj_path))[0]
    out = {"base": base, "folder": folder, "prj_path": prj_path, "plans": [],
           "geoms": [], "flows": [], "rasmap": [], "folders": {},
           "root": [], "other_ext": []}

    plans = {p["short_id"].lower(): {
        "id": p["short_id"], "title": p.get("title") or p.get("short_plan_id", ""),
        "geom": p.get("geom_file", ""), "flow": p.get("flow_file", ""),
        "plan_file": p["file"], "results": [], "other": [],
        "results_size": 0, "other_size": 0} for p in project["plans"]}
    geoms = {g["id"].lower(): {"id": g["id"], "files": [], "size": 0}
             for g in project["geom_files"]}
    flows = {}
    for entry in list(project["flow_files"]) + list(project["unsteady_files"]):
        flows[entry["id"].lower()] = {"id": entry["id"], "files": [], "size": 0}

    base_low = base.lower()
    for path in _walk(folder):
        name = os.path.basename(path)
        if skip_backups and is_skippable(name):
            continue
        rel = os.path.relpath(path, folder)
        parts = rel.split(os.sep)
        if len(parts) > 1:
            out["folders"].setdefault(parts[0], []).append(path)
            continue
        if path == prj_path:
            continue
        low = name.lower()
        if not low.startswith(base_low + "."):
            out["root"].append(path)
            continue
        suffix = name[len(base) + 1:]
        if suffix.lower().startswith("rasmap"):
            out["rasmap"].append(path)
            continue
        if _IC_O.match(suffix):
            out["other_ext"].append(path)       # .ic.oNN initial conditions output
            continue
        m = _EXT.match(suffix)
        if not m:
            out["root"].append(path)
            continue
        kind, num, rest = m.group(1).lower(), m.group(2), m.group(3)
        ident = (kind + num).lower()
        if kind == "p" and ident in plans:
            rec = plans[ident]
            if rest == "":
                continue            # the plan file itself, always exported
            if rest.lower() == ".hdf":
                rec["results"].append(path)
                rec["results_size"] += _size(path)
            else:
                rec["other"].append(path)
                rec["other_size"] += _size(path)
        elif kind == "g" and ident in geoms:
            geoms[ident]["files"].append(path)
            geoms[ident]["size"] += _size(path)
        elif ident in flows:
            flows[ident]["files"].append(path)
            flows[ident]["size"] += _size(path)
        else:
            out["other_ext"].append(path)

    out["plans"] = list(plans.values())
    out["geoms"] = list(geoms.values())
    out["flows"] = list(flows.values())
    return out


def total_size(paths):
    return sum(_size(p) for p in paths)


def format_size(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} GB"


def rewrite_prj(prj_path, keep_plans, keep_geoms, keep_flows):
    """Return the .prj text with only the kept Plan/Geom/Flow/Unsteady entries.

    keep_*: sets of lower-case ids ("p01", "g01", "u01" ...). "Current Plan"
    is moved to the first kept plan when its plan is not exported.
    """
    with open(prj_path, "r", errors="replace") as handle:
        lines = handle.read().splitlines()
    kept_plans = [pid for pid in keep_plans]
    out = []
    for line in lines:
        s = line.strip()
        low = s.lower()
        if low.startswith("plan file="):
            if s.split("=", 1)[1].strip().lower() not in keep_plans:
                continue
        elif low.startswith("geom file="):
            if s.split("=", 1)[1].strip().lower() not in keep_geoms:
                continue
        elif low.startswith(("flow file=", "unsteady file=",
                             "steady file=", "quasi file=")):
            if s.split("=", 1)[1].strip().lower() not in keep_flows:
                continue
        elif low.startswith("current plan="):
            cur = s.split("=", 1)[1].strip().lower()
            if cur not in keep_plans:
                if not kept_plans:
                    continue
                line = "Current Plan=" + sorted(kept_plans)[0]
        out.append(line)
    return "\n".join(out) + "\n"


_PLAN_HDF = re.compile(r"\.(p\d{2})\.hdf\s*$", re.I)
_GEOM_HDF = re.compile(r"\.(g\d{2})(?:\.hdf)?\s*$", re.I)


def rewrite_rasmap(rasmap_path, keep_results, keep_geoms):
    """Return the .rasmap text without layers of plans / geometries not exported.

    RAS Mapper lists every plan result and geometry in the .rasmap. Layers whose
    file is not in the export (results .pNN.hdf, geometry .gNN) are removed,
    with everything below them, so they do not show in RAS Mapper.
    """
    tree = ET.parse(rasmap_path)  # nosec B314 - the user's own project file
    root = tree.getroot()
    parents = {child: parent for parent in root.iter() for child in parent}
    drop = []
    for el in root.iter("Layer"):
        name = el.get("Filename") or ""
        m = _PLAN_HDF.search(name)
        if m and m.group(1).lower() not in keep_results:
            drop.append(el)
            continue
        m = _GEOM_HDF.search(name)
        if m and m.group(1).lower() not in keep_geoms:
            drop.append(el)
    for el in drop:
        parent = parents.get(el)
        if parent is not None:
            parent.remove(el)
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def build_entries(scan, selection):
    """List the files to write: [(absolute path, path inside the ZIP folder)].

    selection:
      plans         ids of plans to export (plan file always included)
      results       ids of plans whose results (.pNN.hdf) are included
      plan_other    ids of plans whose other outputs (logs ...) are included
      geoms, flows  ids of geometry / flow / unsteady sets to include
      rasmap        bool, folders  list of top-level folder names,
      root          bool, other_ext bool
    """
    folder = scan["folder"]
    entries = []

    def add(path):
        entries.append((path, os.path.relpath(path, folder)))

    plans = {p["id"].lower(): p for p in scan["plans"]}
    for pid in selection.get("plans", []):
        rec = plans.get(pid.lower())
        if rec and os.path.isfile(rec["plan_file"]):
            add(rec["plan_file"])
    for pid in selection.get("results", []):
        rec = plans.get(pid.lower())
        if rec:
            for path in rec["results"]:
                add(path)
    for pid in selection.get("plan_other", []):
        rec = plans.get(pid.lower())
        if rec:
            for path in rec["other"]:
                add(path)
    wanted = {i.lower() for i in selection.get("geoms", [])}
    for rec in scan["geoms"]:
        if rec["id"].lower() in wanted:
            for path in rec["files"]:
                add(path)
    wanted = {i.lower() for i in selection.get("flows", [])}
    for rec in scan["flows"]:
        if rec["id"].lower() in wanted:
            for path in rec["files"]:
                add(path)
    if selection.get("rasmap"):
        for path in scan["rasmap"]:
            add(path)
    for name in selection.get("folders", []):
        for path in scan["folders"].get(name, []):
            add(path)
    if selection.get("root"):
        for path in scan["root"]:
            add(path)
    if selection.get("other_ext"):
        for path in scan["other_ext"]:
            add(path)
    return entries


def info_text(scan, selection, entries, version=""):
    """A short plain-text record of what the ZIP contains."""
    lines = ["QCT HEC-RAS Manager export " + version,
             "Exported: " + datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
             "Project: " + scan["base"],
             "Plans: " + (", ".join(selection.get("plans", [])) or "none"),
             "Results included for: " + (", ".join(selection.get("results", [])) or "none"),
             "Geometry: " + (", ".join(selection.get("geoms", [])) or "none"),
             "Flow / unsteady: " + (", ".join(selection.get("flows", [])) or "none"),
             "RAS Mapper project: " + ("yes" if selection.get("rasmap") else "no"),
             "Data folders: " + (", ".join(selection.get("folders", [])) or "none"),
             "Files: %d" % (len(entries) + 1), "", "Files:"]
    lines += ["  " + arc for _p, arc in entries]
    return "\n".join(lines) + "\n"


def write_zip(zip_path, scan, selection, version="",
              progress=None, cancelled=None):
    """Write the ZIP. Returns (file count, bytes written, skipped list).

    progress(done, total, name) is called after each file;
    cancelled() returns True to stop (the partial ZIP is removed).
    """
    keep_plans = {p.lower() for p in selection.get("plans", [])}
    if not keep_plans:
        raise ExportError("Select at least one plan.")
    entries = build_entries(scan, selection)
    prj_text = rewrite_prj(
        scan["prj_path"], keep_plans,
        {g.lower() for g in selection.get("geoms", [])},
        {f.lower() for f in selection.get("flows", [])})
    top = os.path.basename(os.path.normpath(scan["folder"])) or scan["base"]
    skipped = []
    total = len(entries) + 2
    done = 0
    target_dir = os.path.dirname(os.path.abspath(zip_path))
    if not os.path.isdir(target_dir):
        raise ExportError(f"Folder does not exist: {target_dir}")
    try:
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED,
                             compresslevel=6, allowZip64=True) as zf:
            prj_name = os.path.basename(scan["prj_path"])
            zf.writestr(top + "/" + prj_name, prj_text)
            done += 1
            if progress:
                progress(done, total, prj_name)
            keep_results = {p.lower() for p in selection.get("results", [])}
            keep_geoms = {g.lower() for g in selection.get("geoms", [])}
            for path, rel in entries:
                if cancelled and cancelled():
                    raise ExportError("Export cancelled.")
                try:
                    arc = top + "/" + rel.replace(os.sep, "/")
                    if path.lower().endswith(".rasmap"):
                        try:
                            zf.writestr(arc, rewrite_rasmap(path, keep_results, keep_geoms))
                        except (ET.ParseError, OSError):
                            zf.write(path, arc)   # unreadable: keep the original
                    else:
                        zf.write(path, arc)
                except OSError as exc:
                    skipped.append(f"{rel}: {exc}")
                done += 1
                if progress:
                    progress(done, total, os.path.basename(path))
            zf.writestr(top + "/export_info.txt",
                        info_text(scan, selection, entries, version))
            done += 1
            if progress:
                progress(done, total, "export_info.txt")
        written = os.path.getsize(zip_path)
    except (ExportError, OSError, zipfile.BadZipFile) as exc:
        try:
            if os.path.isfile(zip_path):
                os.remove(zip_path)
        except OSError:
            pass
        if isinstance(exc, ExportError):
            raise
        raise ExportError(str(exc)) from exc
    return len(entries) + 2, written, skipped
