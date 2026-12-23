<div align="center">
  <img src="qct_hecras/icons/full_logo_256.png" alt="QCT HEC-RAS Manager" width="160"/>

  # QCT HEC-RAS Manager
  **A complete HEC-RAS 2D workflow plugin for QGIS**

  [![QGIS](https://img.shields.io/badge/QGIS-3.38%E2%80%934.x-green)](https://qgis.org)
  [![HEC-RAS](https://img.shields.io/badge/HEC--RAS-6.x%20%2F%207.x-blue)](https://www.hec.usace.army.mil/software/hec-ras/)
  [![Python](https://img.shields.io/badge/Python-3.12-blue)](https://python.org)
  [![License](https://img.shields.io/badge/License-GPL--3.0--or--later-blue)](LICENSE)
  [![Version](https://img.shields.io/badge/Version-1.1.4-orange)](https://github.com/QCivilTools/QCivilTools-HEC-RAS-manager/releases)
</div>

---

Browse projects, edit plans, run simulations, load flood results, extract flow hydrographs, and animate time steps — all inside QGIS, without opening HEC-RAS.

## Features

> **v1.1.2 (test version)** – new **Export** tab: save chosen plans, results, geometry, flow files and data as one ZIP. New **About** tab with the list of QCivilTools tools. Shared QCivilTools menu fix, Help panel tick box, Log levels and Copy, keep/remove layers on close. See [CHANGELOG.md](CHANGELOG.md).

| Tab | Name | What it does |
|-----|------|-------------|
| 1 | **Project + Settings** | Load `.prj` projects, auto-detect result HDFs, auto-sync QGIS CRS to model CRS |
| 2 | **Export** | Choose plans, results, geometry, flow files, RAS Mapper project and data folders, and save them as one ZIP (like HEC-RAS *Archive project*); the exported `.prj` lists only what was exported |
| 3 | **Plan Editor** | Edit raw `.pXX` plan files; configure HDF5 output variables via a checklist mirroring HEC-RAS's *Output Control Options → HDF5 Write Parameters* dialog |
| 4 | **Run Manager** | Sequential or parallel runs via RAS Commander; per-plan core-count control |
| 5 | **Result Viewer** | Load Depth, WSE, Velocity, or Bed Level as point or cell-mesh QGIS layers; load terrain from `.rasmap`; launch RAS Mapper |
| 6 | **Animate** | Step through all timesteps live on the QGIS canvas with colour-ramped cell-mesh layer |
| 7 | **Postprocess** | Time series (section or point: flow, velocity, depth, WSE with mean/max) and longitudinal profile (terrain, max WSE, max depth, max flow); save PNG/CSV |
| 8 | **Log** | Time-stamped activity log (INFO, SUCCESS, WARNING, ERROR) with Clear, Copy and Save |
| 9 | **About** | Introduction to QCivilTools and the list of QCivilTools tools with Install / Update |

### Export tab

1. Load a project, open **Export**.
2. Tick the plans; tick **Results** per plan to include its `.hdf` (leave unticked for a small, setup-only export).
3. The geometry and flow files used by the ticked plans are ticked for you (or choose them yourself).
4. Tick the `.rasmap` and the data folders (Terrain, Land Cover, ...).
5. Choose the ZIP name and click **Export to ZIP**. Cancel removes the partial ZIP.

### Result Viewer
- **Variables**: Depth (WSE − terrain), Water Surface Elevation, Velocity (face-averaged), Bed Level (static terrain)
- **Output types**: 3D point layer per cell centroid (fast), or exact HDF cell boundary polygon mesh
- **Colour ramps**: Blues 0–3 m (depth); RdYlBu 0–10 m/s (velocity); both use explicit class breaks for accurate colour rendering
- **Dry-cell masking**: default 0.003 m threshold matching HEC-RAS's own Cell Volume Tolerance
- **Terrain loading**: reads `<Terrains>` node from `.rasmap`, automatically substitutes `.hdf` index files with their GDAL-readable `.vrt` sibling

### Flow Hydrograph (Postprocess tab)
Matches RAS Mapper's own *Profile Line → Plot Flow* calculation:

1. **Priority 1 — Direct sum**: `Q = ΣQ_face` if `Face Flow` is stored in the HDF (most accurate, no calculation)
2. **Priority 2 — Official method**: `Q = Σ(V_face × A_face)` using HEC-RAS's own precomputed Face Area hydraulic property table evaluated at `Face Water Surface` — the same method RAS Mapper uses internally
3. **Priority 3 — Fallback approximation**: `Q = Σ(V_f × h_f × W_f)` using adjacent-cell WSE; only used if the Face Area table or Face Water Surface is absent from the HDF; clearly flagged in the log

**Cross-section shape**: a straight line or a multi-vertex polyline (left-click vertices, right-click to finish; "Use existing layer" uses every vertex). Each mesh face is counted once, even at a bend.

### Time series and Profile
The Postprocess tab has two sub-tabs.

**⏱ Time series** — pick a location, tick variables, plot (one panel per variable on a shared time axis):

| Location | Flow | Velocity / Depth / WSE |
|----------|------|------------------------|
| Section (drawn polyline or line layer) | Total Q | Mean and/or Max across wet faces (tick *Mean* / *Max*); WSE panel also shows mean terrain |
| Point (click on map) | Unit discharge q = V×depth (m²/s) | Nearest cell: WSE, depth, mean \|V\| of the cell's faces |
| Reference line / SA-2D connection / Face Flow | Q | — |

Mean velocity is weighted by flow area (depth × face width) using \|Face Velocity\|; mean depth and WSE by face width.

**📏 Profile** — along a drawn / layer section, against chainage. Tick the variables (**Flow** per face, **Velocity**, **Depth**, **WSE**): each gets its own panel. **Terrain** adds the bed level to every panel. *Time step* 0 = maximum envelope of the whole run; 1, 2, … = that output step.

**Terrain / bed level** = `Cells Minimum Elevation` (same source as the Result Viewer's *Bed Level*), averaged over the cells next to each face; depth = WSE − bed level.

**Combined** puts every ticked variable in one chart with its own y axis; unticked gives one panel per variable (terrain added to each on the Profile tab). **Hover** over a plot to read values under the cursor — on a profile a red marker follows the cursor along your section on the QGIS map. Drawn sections and picked points are added to the *Name / location* and *Section* lists automatically.

**CSV export** works for both (**Save data as CSV**). Units follow the plan (SI: m, m/s, m³/s; US Customary: ft, ft/s, ft³/s) — values are plotted as HEC-RAS stored them. Wet = depth ≥ 3 mm (0.01 ft in US units). Needs `Face Velocity`, `Cells Minimum Elevation` and a water surface (`Face Water Surface`, or cell Water Surface as a fallback); enable *Face Water Surface* in the Plan Editor for best accuracy.

**Sign convention**: positive flow passes left-to-right looking in the direction you drew the line (first vertex → last vertex) (matching HEC-RAS official convention).

> **Note**: All velocity calculations use `Face Velocity` (normal-to-face component, always present in standard 2D output). The optional `Face Point (Node) Velocities*` dataset is deliberately not used — per the HEC-RAS 2D Reference Manual it is unreliable at wet-dry boundaries (e.g. dry levee-crest nodes report the higher of adjacent cells' velocities rather than a true average) and is not used by RAS Mapper for any mapping.

### Animation
- Loads all timesteps for a variable into a GeoPackage-backed cell-mesh polygon layer
- Live per-frame attribute update using `QgsRuleBasedRenderer` (evaluates filter expressions per render call — correctly updates colour ramps during animation unlike a graduated renderer)
- Timestamps parsed from HDF in multiple formats; falls back to hour-offset computation from simulation start date
- Frame rate and timestep step-size controls

### Plan Editor — HDF5 Output Variables
A checklist mirroring HEC-RAS's *Output Control Options → HDF5 Write Parameters* dialog, grouped into Cell / Face / Advanced categories. Confirmed key syntax from real `.pXX` files:

```
HDF Additional Output Variable=Face Flow
HDF Additional Output Variable=Face Area
HDF Additional Output Variable=Face Water Surface
```

Each checked variable is its own line; unchecked variables are simply absent (no bitmask). Variables relevant to this plugin are annotated directly in the checklist. **These settings have zero effect on the computed hydraulics** — they only control which additional derived quantities are written to the output HDF for post-processing.

---

## Requirements

| Component | Version | Notes |
|-----------|---------|-------|
| QGIS | 3.38+ and 4.x (Qt5 and Qt6) | Windows; QGIS 4.2 supported since v1.0.1 |
| Python | 3.12 | Bundled with QGIS |
| h5py | any | **Must install** via OSGeo4W Setup — see below |
| HEC-RAS | 6.x / 7.x 64-bit | Only needed to *run* simulations; result viewing works without it |
| RAS Commander | latest | Optional — needed for parallel runs only |

### Install dependencies

This plugin is one build for **QGIS 3.38+ and QGIS 4.x**. QGIS 3.x and 4.x each have their own Python environment, so install `h5py` **once for every QGIS version you use**.

**Required — h5py (HDF5 reading), via OSGeo4W Setup**

1. Run the OSGeo4W installer (`osgeo4w-setup.exe`) that belongs to your QGIS version.
2. Choose **Advanced Install** → keep the defaults until **Select Packages**.
3. Search `h5py`, set the Python h5py package (Lib / Python section) to the latest version.
4. Finish the install and **restart QGIS**.
5. Repeat with the other QGIS version's installer if you use both.

> ⚠ Do **not** use `pip install h5py` in QGIS. The pip wheel bundles its own HDF5 DLLs that clash with QGIS's, giving *"ImportError: DLL load failed while importing _errors"*. If you already did, run `pip uninstall h5py` (or delete the `h5py` folders in `%APPDATA%\Python\Python312\site-packages`) first, then use OSGeo4W Setup.

**Optional — RAS Commander (parallel plan runs)**, in the OSGeo4W Shell of your QGIS version:

```bash
pip install ras-commander
```

NumPy and SciPy are bundled with QGIS and need no separate install.

---

## Installation

### From ZIP (recommended)

1. Download `QCT-HEC-RAS-Manager-1_1_4.zip` from [Releases](https://github.com/QCivilTools/QCivilTools-HEC-RAS-manager/releases)
2. In QGIS: **Plugins ▸ Manage and Install Plugins… ▸ Install from ZIP**
3. Browse to the downloaded ZIP → **Install Plugin**
4. The plugin appears under **QCivilTools ▸ HEC-RAS Manager** and as a 🌊 toolbar button

### Manual install

Copy the `qct_hecras` folder to:

```
%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\qct_hecras\
```

> ⚠ Do **not** install into `Program Files\QGIS\` — admin rights block updates. Use the per-user path above.

### Reinstalling / updating

When reinstalling a new version, QGIS may run stale `.pyc` bytecode. To force a clean load:

1. **Plugins ▸ Manage and Install Plugins** → find *QCT HEC-RAS Manager* → **Uninstall**
2. Close QGIS completely
3. Reopen QGIS → Install from ZIP again

The plugin also clears its cached modules on every load to prevent this automatically.

---

## Quick Start

```
1. Project  → Browse to a .prj file or folder → project loads and CRS auto-syncs
2. Export   → (optional) Save chosen plans and results as a ZIP
3. Plan Editor → (optional) Configure HDF5 output variables for next run
4. Run Manager → Tick plans → Run Selected Plans
5. Result Viewer → Select plan → Variable → Time step → Load to QGIS
6. Animate  → Load variable → Play to animate over time
7. Postprocess → Select plan/area → Time series (section or point) or Profile → 📊 Plot
```

---

## HEC-RAS Compatibility

| Feature | HEC-RAS 6.x | HEC-RAS 7.x |
|---------|------------|------------|
| Project / plan browsing | ✅ | ✅ |
| Result Viewer (Depth, WSE, Velocity) | ✅ | ✅ |
| Animation | ✅ | ✅ |
| Flow Hydrograph — Priority 1 (Face Flow) | If enabled in Output Options | If enabled in Output Options |
| Flow Hydrograph — Priority 2 (V×A table) | ✅ | ✅ |
| Plan runner via RAS Commander | ✅ | ✅ |
| Plan runner via RAS Commander | ✅ | ✅ |

---

## New Zealand context

The QCT suite targets civil engineering and surveying workflows in New Zealand:

- **CRS**: NZTM2000 (EPSG:2193) and local NZ Circuit systems (e.g. Mount Eden 2000, EPSG:2105) both supported; model CRS is auto-detected from the HDF's `Projection` attribute and synced to the QGIS project on load
- **Coordinate magnitudes**: the bbox mismatch diagnostic includes coordinate-range hints to help identify NZTM2000 vs local circuit CRS mismatches
- **Units**: SI or US Customary detected from the plan HDF; plot labels and CSV headers follow it

---

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| *"h5py not available"* | Install h5py with OSGeo4W Setup (Advanced Install → h5py) for the QGIS version you run, then restart QGIS |
| *"DLL load failed"* on h5py | A pip-installed h5py conflicts with QGIS — `pip uninstall h5py`, then install via OSGeo4W Setup |
| Run fails exit code 1 | HEC-RAS path wrong — use Auto-find or paste full path to 64-bit `Ras.exe` |
| Blank / empty result layer | Lower dry threshold or untick *Remove dry cells* |
| RAS Controller cannot connect | Check the HEC-RAS install with **Test engines**, or use the **RAS Commander** engine |
| Cross-section bbox mismatch | CRS mismatch — plugin auto-syncs project CRS on load; check Log tab for coordinate-magnitude hints |
| Flow hydrograph shows only Priority 3 | Enable `Face Flow`, `Face Area`, and `Face Water Surface` in Plan Editor → HDF5 Output Variables, then re-run the plan |
| Terrain loads as blank | `.vrt` sibling not found next to `Terrain.hdf` — open RAS Mapper once to regenerate it, or load source GeoTIFF manually |
| Stale code after reinstall | Disable → re-enable in Plugin Manager; or manually delete `__pycache__` in the plugin folder |
| RAS Commander "Verifying SciChart" dialog | One-time DLL licence check — select any writable folder and click OK; won't reappear |

---

## Project structure

```
qct_hecras/
├── __init__.py            # Plugin entry point; clears cached modules on every load
├── plugin.py              # Registers menu/toolbar actions
├── qct_menu_helper.py     # Shared QCivilTools menu
├── hecras_dialog.py       # Main dialog and most tabs
├── export_tab.py          # Export tab (screen)
├── export_core.py         # Export tab (scan project, write ZIP)
├── about_tab.py           # About tab (screen)
├── core/qct_suite.py      # QCivilTools tool list, install and update
├── plan_hdf_raster.py     # HDF → QGIS layer conversion (point, cell mesh, raster)
├── hecras_reader.py       # .prj / .pXX parser
├── hecras_runner.py       # Plan execution (RAS Commander / RAS Controller)
├── rasmap_reader.py       # .rasmap XML parser (stored maps, terrains)
├── postprocessing_reader.py # Post-processing HDF reader
├── ras_hdf_reader.py      # Low-level HDF5 utilities
├── icon.png               # Plugin icon (32 px)
├── qct_hecras_icon_*.png  # Icon sizes 24 to 256 px; qct_hecras_badge.svg is the source
└── metadata.txt           # QGIS plugin metadata
```

---

## Related QCivilTools plugins

| Plugin | Description |
|--------|-------------|
| **QCT 3D Civil Engineering Tool** | Surfaces (TIN/GeoTIFF), alignments, earthworks volume calculations |
| **QCT RGB Object Detector** | Classify rasters by RGB colour; detect features as polygon/polyline |
| **QCT Coordinate Converter** | NZGD49 → NZTM2000/NZVD2016 with NZGeoid2016 grid |
| **QCT PENZD Exporter** | Export point layers to PENZD survey CSV |

---

## Acknowledgements

- [HEC-RAS](https://www.hec.usace.army.mil/software/hec-ras/) — US Army Corps of Engineers Hydrologic Engineering Center
- [RAS Commander](https://github.com/billk-FM/HEC-Commander) — Python orchestration library for HEC-RAS
- [h5py](https://www.h5py.org/) — HDF5 for Python
- [QGIS](https://qgis.org) — Open-source GIS platform

---

## License

GPL-3.0-or-later — see [LICENSE](LICENSE) for details.

---

<div align="center">
  <sub>Part of the <a href="https://github.com/QCivilTools">QCivilTools</a> suite for QGIS · Built for civil and hydraulic engineering in New Zealand</sub>
</div>
