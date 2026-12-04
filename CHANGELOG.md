# Changelog

All notable changes to QCT HEC-RAS Manager.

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
