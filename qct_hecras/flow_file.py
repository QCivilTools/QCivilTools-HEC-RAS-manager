# -*- coding: utf-8 -*-
"""
flow_file.py
Reads HEC-RAS flow files for viewing (no QGIS, no writing):
  .uNN  unsteady flow  - boundary conditions with hydrographs / rating curves
  .fNN  steady flow    - flow change locations with one flow per profile

The reader is tolerant: lines it does not know are ignored (the dialog also shows the
raw text), so an unusual file never stops the viewer.

Result of parse_flow_text():
  {"kind": "unsteady"|"steady", "title": str, "start": str,
   "items": [ {"label", "type", "location", "interval_h", "x", "y", "x_label", "y_label",
               "props": {key: value}} ... ]}
"""
import os
import re

_SERIES = re.compile(r"^\s*((?:[A-Za-z][A-Za-z0-9 /&_\-\.]*?)?(?:Hydrograph|Rating Curve|Time Series|"
                     r"Gate Openings))\s*=\s*(\d+)\s*$", re.IGNORECASE)
_INTERVAL = re.compile(r"^\s*(\d+)\s*(SEC|MIN|HOUR|DAY|WEEK)", re.IGNORECASE)
_HOURS = {"SEC": 1 / 3600.0, "MIN": 1 / 60.0, "HOUR": 1.0, "DAY": 24.0, "WEEK": 168.0}


def flow_files(folder, base):
    """[(id, path, kind)] for every <base>.uNN / <base>.fNN, sorted by id."""
    out = []
    pat = re.compile(r"^" + re.escape(base) + r"\.([uf]\d\d)$", re.IGNORECASE)
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for name in names:
        m = pat.match(name)
        if m:
            fid = m.group(1).lower()
            out.append((fid, os.path.join(folder, name),
                        "unsteady" if fid.startswith("u") else "steady"))
    return sorted(out)


def read_text(path):
    with open(path, "r", errors="replace") as f:
        return f.read()


def _numbers(lines):
    """Numbers of fixed-width (8 characters) data lines; falls back to splitting on spaces."""
    out = []
    for ln in lines:
        ln = ln.rstrip("\r\n")
        chunks = [ln[i:i + 8] for i in range(0, len(ln), 8)]
        try:
            vals = [float(c) for c in chunks if c.strip()]
        except ValueError:
            vals = []
            for tok in ln.replace(",", " ").split():
                try:
                    vals.append(float(tok))
                except ValueError:
                    pass
        out.extend(vals)
    return out


def _take_numbers(lines, i, count):
    """Read data lines from index i until `count` numbers are found. Returns (values, next i)."""
    vals = []
    while i < len(lines) and len(vals) < count:
        if "=" in lines[i]:          # next keyword: data ended early
            break
        vals.extend(_numbers([lines[i]]))
        i += 1
    return vals[:count], i


def _interval_hours(text):
    m = _INTERVAL.match(text or "")
    if not m:
        return None
    return int(m.group(1)) * _HOURS[m.group(2).upper()]


def _location(parts):
    """Readable location from the comma separated 'Boundary Location=' fields."""
    p = [x.strip() for x in parts] + [""] * 8
    river, reach, rs = p[0], p[1], p[2]
    area, bcline = p[5], p[7]
    if bcline or area:
        return f"{area}: {bcline}".strip(": ")
    return " ".join(x for x in (river, reach, rs) if x)


def parse_flow_text(text, kind="unsteady"):
    lines = text.split("\n")
    if kind == "steady":
        return _parse_steady(lines)
    return _parse_unsteady(lines)


def _parse_unsteady(lines):
    res = {"kind": "unsteady", "title": "", "start": "", "items": []}
    cur = None
    i = 0
    while i < len(lines):
        ln = lines[i]
        key, _, val = ln.partition("=")
        key = key.strip()
        if key == "Flow Title":
            res["title"] = val.strip()
        elif key == "Boundary Location":
            cur = {"label": "", "type": "", "location": _location(val.split(",")),
                   "interval_h": None, "x": [], "y": [], "x_label": "", "y_label": "", "props": {}}
            cur["label"] = cur["location"] or "(no location)"
            res["items"].append(cur)
        elif cur is not None:
            m = _SERIES.match(ln)
            if m:
                name, count = m.group(1).strip(), int(m.group(2))
                is_pairs = "rating" in name.lower() or "gate" in name.lower()
                i0 = i + 1
                vals, i = _take_numbers(lines, i0, count * (2 if is_pairs else 1))
                _set_series(cur, name, vals, is_pairs)
                _mark_lines(cur, lines, i0, i, is_pairs)
                continue
            if key == "Interval":
                cur["interval_h"] = _interval_hours(val)
                cur["props"][key] = val.strip()
            elif key and val.strip() and key not in cur["props"]:
                cur["props"][key] = val.strip()
        elif key == "Fixed Start Date/Time" or key == "Use Fixed Start Time":
            res["start"] = val.strip(", ") if key.startswith("Fixed") else res["start"]
        i += 1
    for it in res["items"]:
        if not it["type"]:
            it["type"] = "Normal depth / slope" if any("slope" in k.lower() for k in it["props"]) \
                else "(no data)"
        if "Fixed Start Date/Time" in it["props"] and not res["start"]:
            res["start"] = it["props"]["Fixed Start Date/Time"].strip(", ")
        it["label"] = f"{it['location']}  [{it['type']}]"
    return res


def _mark_lines(item, lines, start, end, is_pairs):
    """Remember where the numbers sit in the file, so they can be written back."""
    first = _numbers([lines[start]]) if start < len(lines) else []
    item["line_start"], item["line_end"] = start, end
    item["per_line"] = len(first) if len(first) > 1 else 10
    item["pairs"] = is_pairs
    item["editable"] = end > start
    item["dirty"] = False


def _set_series(item, name, vals, is_pairs):
    item["type"] = name
    low = name.lower()
    if is_pairs:
        item["x"], item["y"] = vals[0::2], vals[1::2]
        item["x_label"] = "Stage / input"
        item["y_label"] = "Flow / output"
        return
    ih = item.get("interval_h")
    item["x"] = [k * ih for k in range(len(vals))] if ih else list(range(len(vals)))
    item["x_label"] = "Time (hours)" if ih else "Index"
    item["y"] = vals
    if "stage" in low:
        item["y_label"] = "Stage"
    elif "flow" in low or "lateral" in low:
        item["y_label"] = "Flow"
    elif "precip" in low:
        item["y_label"] = "Precipitation"
    else:
        item["y_label"] = "Value"


def _parse_steady(lines):
    res = {"kind": "steady", "title": "", "start": "", "items": [], "profiles": []}
    i = 0
    while i < len(lines):
        ln = lines[i]
        key, _, val = ln.partition("=")
        key = key.strip()
        if key == "Flow Title":
            res["title"] = val.strip()
        elif key == "Profile Names":
            res["profiles"] = [v.strip() for v in val.split(",") if v.strip()]
        elif key == "Number of Profiles":
            try:
                res["n_profiles"] = int(val.strip())
            except ValueError:
                pass
        elif key == "River Rch & RM":
            loc = " ".join(x.strip() for x in val.split(",")[:3])
            n = len(res["profiles"]) or res.get("n_profiles", 0)
            i0 = i + 1
            vals, i = _take_numbers(lines, i0, n)
            names = res["profiles"] or [f"Profile {k + 1}" for k in range(len(vals))]
            res["items"].append({
                "label": loc, "type": "Flow change location", "location": loc,
                "interval_h": None, "x": list(range(1, len(vals) + 1)), "y": vals,
                "x_label": "Profile", "y_label": "Flow", "props": {}, "names": names[:len(vals)]})
            _mark_lines(res["items"][-1], lines, i0, i, False)
            continue
        i += 1
    return res


def next_free_id(folder, base, letter):
    """Next unused 'u02' / 'f03' style id for <base>.<letter>NN."""
    used = set()
    try:
        for name in os.listdir(folder):
            m = re.match(r"^" + re.escape(base) + r"\.(" + letter + r"\d\d)$", name, re.IGNORECASE)
            if m:
                used.add(m.group(1).lower())
    except OSError:
        pass
    for n in range(1, 100):
        cand = f"{letter}{n:02d}"
        if cand not in used:
            return cand
    return None


def copy_text_with_title(text, new_title):
    """The file text with its 'Flow Title=' replaced (added when the file has none)."""
    out, done = [], False
    for ln in text.splitlines(keepends=True):
        if not done and ln.startswith("Flow Title="):
            out.append("Flow Title=" + new_title + ("\r\n" if ln.endswith("\r\n") else "\n"))
            done = True
        else:
            out.append(ln)
    if not done:
        out.insert(0, "Flow Title=" + new_title + "\n")
    return "".join(out)


# ── Writing values back ───────────────────────────────────────────────────────
def format_value(v):
    """A number as an 8 character field (the HEC-RAS flow file column width)."""
    v = float(v)
    for prec in range(6, -1, -1):
        txt = f"{v:.{prec}f}"
        if "." in txt:
            txt = txt.rstrip("0").rstrip(".")
        if txt in ("-0", ""):
            txt = "0"
        if len(txt) <= 8:
            return txt.rjust(8)
    for prec in (2, 1, 0):
        txt = f"{v:.{prec}E}"
        if len(txt) <= 8:
            return txt.rjust(8)
    raise ValueError(f"{v} does not fit in 8 characters")


def item_values(item):
    """The numbers of an item in file order (pairs interleaved)."""
    if item.get("pairs"):
        out = []
        for a, b in zip(item["x"], item["y"]):
            out.extend((a, b))
        return out
    return list(item["y"])


def replace_values(text, item):
    """Text with the number lines of `item` rewritten from its current values. The rest of the
    file is untouched. Same number of values, same line ending."""
    lines = text.split("\n")
    a, b = item["line_start"], item["line_end"]
    vals = item_values(item)
    per = max(1, int(item.get("per_line") or 10))
    cr = "\r" if a < len(lines) and lines[a].endswith("\r") else ""
    new = []
    for k in range(0, len(vals), per):
        new.append("".join(format_value(v) for v in vals[k:k + per]) + cr)
    lines[a:b] = new
    return "\n".join(lines)


def apply_edits(text, kind, items):
    """Write every dirty item into the text (last item first, so line numbers stay valid) and
    check the result: it must re-read to the same structure and values. Raises ValueError."""
    dirty = [it for it in items if it.get("dirty")]
    out = text
    for it in sorted(dirty, key=lambda x: x["line_start"], reverse=True):
        out = replace_values(out, it)
    check = parse_flow_text(out, kind)
    if len(check["items"]) != len(items):
        raise ValueError("the edited file would have a different number of items")
    for old, new in zip(items, check["items"]):
        want = [float(format_value(v)) for v in item_values(old)]
        got = item_values(new)
        if len(want) != len(got) or any(abs(a - b) > 1e-9 * max(1.0, abs(a)) for a, b in zip(want, got)):
            raise ValueError(f"values of '{old['label']}' did not read back the same")
    return out
