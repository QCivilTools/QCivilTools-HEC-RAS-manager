# Changelog

All notable changes to QCT HEC-RAS Manager.

## 1.1.1 (test version)
- New **Export** tab after Project: choose plans, results, geometry, flow files, RAS Mapper project and data folders and save them as one ZIP; the exported `.prj` lists only what was exported.
- New **About** tab: QCivilTools introduction and list of tools with Install / Update (asks first, GitHub over HTTPS only, backup kept).
- Fix: two QCivilTools menus in the menu bar when several QCivilTools plugins are installed (shared menu helper).
- Help panel can be hidden with a tick box and has help for every tab; Log has levels and a Copy button; messages shown in status lines are also written to the Log.
- Window has minimise and maximise buttons and a default size that fits the screen; on close you choose to keep or remove the layers the window added, and the next open starts fresh.
- Standard QCivilTools logo icon (RAS). Licence changed to GPL-3.0-or-later.
- Run Manager: no plan is ticked when a project opens, so nothing runs without a deliberate choice.
- Opening another project clears everything from the previous one: export file name, plan lists, plots, locations, plan editor and result lists.
- Export: the exported RAS Mapper project (`.rasmap`) now lists only the plan results and geometries that were exported. Before, it was copied unchanged, so RAS Mapper still showed the plans you had not chosen.
- Run Manager: the **RAS Executable engine is removed**. It started `Ras.exe` directly, which opened an empty HEC-RAS window (error 380 or no progress) and could not run plans in parallel. Plans now run with **RAS Commander** (default, supports parallel runs) or the older RAS Controller (COM, HEC-RAS 6 and older).
- Run Manager: RAS Commander needs the `psutil` package, which its basic install leaves out, so every plan failed with an "OptionalDependencyError". The plugin now checks for it and, when it is missing, tells you to run `pip install psutil` in the OSGeo4W Shell of your QGIS version and runs nothing. **Test engines** reports psutil too. The RAS Controller (COM) error says HEC-RAS 7 has no COM controller.
- The Test button (now **Test engines**) checks Ras.exe, RAS Commander and the RAS Controller separately; before, it only tested the older RAS Controller (COM) and reported "No RAS Controller" even when RAS Commander was installed.

## 1.1.0
- Progress bar: a busy/progress indicator (wait cursor, tabs locked) is shown while anything slow runs: project load, HDF scans, result and terrain loading, plot data extraction (with percentage on large meshes), CSV export.
- Qt6/QGIS 4: remaining enums scoped (`QgsRasterBandStats.Stats.All`, `QgsColorRampShader.Type.Discrete/Interpolated`).
- Security scan clean: silent `except: pass` blocks now write to the debug log; subprocess calls reviewed (list arguments, no shell).
- Help tab, README and changelog updated to v1.1.0.

## 1.0.11
- Postprocess: Combined (single multi-axis chart) option, cursor read-out with map marker on profiles, WSE & terrain axis label, drawn sections / picked points auto-added to Name / location and Profile section lists.

## 1.0.10
- Postprocess: Time series (section or point; flow, velocity, depth, WSE with mean/max) and Profile (variable selection, terrain added to every plot, max envelope or time step).
- Terrain = bed level (Cells Minimum Elevation); labels and CSV follow plan units (ft / m); CSV export.

## 1.0.9
- Postprocess: plot velocity, WSE vs terrain, depth or a section profile (chainage) for a cross-section; CSV export for all.

## 1.0.8
- Postprocess: cross-section can be a polyline (multi-vertex), drawn or from a line layer.

## 1.0.7
- Fix HDF CRS detection without RAS Commander (module-level h5py/numpy were undefined).

## 1.0.6
- Fix result colour classification and legend on QGIS 4 (`Qt.PenStyle.NoPen`, `Qgis.MarkerShape`).

## 1.0.5
- Installation guide: h5py via OSGeo4W Setup for QGIS 3.x and 4.x (pip wheel causes DLL conflict).

## 1.0.4
- Show the real h5py import error and Python path in the Info label.

## 1.0.3
- h5py lookup also checks vendor folders; clearer message when h5py is missing for the running QGIS version.

## 1.0.2
- Fix remaining Qt6 enums (`QTextCursor.MoveOperation`, `MouseButton`); `QAction` imported from QtGui.

## 1.0.1
- QGIS 4.x / Qt6 support: scoped Qt enums, `Qgis.GeometryType`, `QMetaType` fields, QtAgg matplotlib backend. Fixes crash on QGIS 4.2.

## 1.0.0
- Initial release: project browser, plan editor, run manager, result viewer, animation, flow hydrograph extraction, log.
