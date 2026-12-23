# -*- coding: utf-8 -*-
"""
hecras_runner.py  —  QCT HEC-RAS Runner
Runs HEC-RAS plans via two engines:
  1. RAS Commander (ras_commander package) — recommended, supports parallel runs
  2. RAS Controller (win32com) — legacy COM interface (HEC-RAS 6 and older)
Author: Dat Vu | https://github.com/datmast-cmd
"""
import logging
import os
import re
import sys
import time
import shutil
import tempfile
import threading

from qgis.PyQt.QtCore import QObject, pyqtSignal, QThread

_LOG = logging.getLogger(__name__)

COM_VERSIONS = (
    "701", "700", "70", "66", "65", "641", "631", "630", "60",
    "541", "535", "507", "506", "503", "500", "41")

# Ensure bundled ras_commander is importable
# Try qct_hecras bundle first, then qct_ras_results bundle
_PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
if _PLUGIN_DIR not in sys.path:
    sys.path.insert(0, _PLUGIN_DIR)


def _init_rc(prj_folder, ras_exe, ras_obj):
    """Call init_ras_project handling different API versions of ras_commander."""
    from ras_commander import init_ras_project
    import inspect
    sig = inspect.signature(init_ras_project)
    kwargs = {"ras_object": ras_obj}
    # suppress_logging only exists in some versions
    if "suppress_logging" in sig.parameters:
        kwargs["suppress_logging"] = True
    # ras_object vs ras_instance naming difference
    if "ras_object" not in sig.parameters and "ras_instance" in sig.parameters:
        kwargs = {"ras_instance": ras_obj}
        if "suppress_logging" in sig.parameters:
            kwargs["suppress_logging"] = True
    init_ras_project(prj_folder, ras_exe, **kwargs)


def apply_ras_exe(ras_obj, ras_exe, log):
    """Make RAS Commander start the Ras.exe set in Settings.

    RAS Commander can fall back to a bare "Ras.exe" that Windows cannot find, so
    the run ends in a fraction of a second with no message. The full path from
    Settings is set on the project object and written to the log.
    """
    if ras_exe and os.path.isfile(ras_exe):
        full = os.path.normpath(ras_exe)
        try:
            ras_obj.ras_exe_path = full
        except (AttributeError, TypeError):
            log("Could not set Ras.exe on RAS Commander.")
        log(f"Ras.exe used: {getattr(ras_obj, 'ras_exe_path', full)}")
        return True
    log("ERROR: the HEC-RAS Ras.exe path is not set or the file was not found: "
        f"{ras_exe or '(blank)'}. Set it in Project + Settings (Browse or Auto-find).")
    return False


def psutil_available():
    """RAS Commander needs psutil to supervise runs; its core install omits it."""
    try:
        import psutil  # noqa: F401
        return True
    except ImportError:
        return False


PSUTIL_HELP = (
    "RAS Commander needs the 'psutil' package, which is not installed for this QGIS. "
    "Open the OSGeo4W Shell of this QGIS version and run:  pip install psutil  "
    "then restart QGIS. Nothing was run.")


def _setup_rc_path():
    """Add ras_commander to sys.path from qct_ras_results if not already importable."""
    try:
        import ras_commander  # noqa: F401
        return True
    except ImportError:
        pass
    # Try qct_ras_results plugin directory
    try:
        import importlib.util
        spec = importlib.util.find_spec("qct_ras_results")
        if spec:
            plugin_dir = os.path.dirname(spec.origin)
            if plugin_dir and plugin_dir not in sys.path:
                sys.path.insert(0, plugin_dir)
            import ras_commander  # noqa: F401,F811
            return True
    except Exception:
        _LOG.debug("Ignored error", exc_info=True)
    # Try scanning QGIS plugin paths
    try:
        from qgis.core import QgsApplication
        plugin_paths = [
            os.path.join(p, "qct_ras_results")
            for p in QgsApplication.pluginPath().split(";")
            if p
        ]
        for pp in plugin_paths:
            if os.path.isdir(pp) and pp not in sys.path:
                sys.path.insert(0, pp)
                try:
                    import ras_commander  # noqa: F401,F811
                    return True
                except ImportError:
                    sys.path.remove(pp)
    except Exception:
        _LOG.debug("Ignored error", exc_info=True)
    return False


_RC_AVAILABLE = _setup_rc_path()


# ── Single plan runner ─────────────────────────────────────────────────────────
class _RunLogHandler(logging.Handler):
    """Copies RAS Commander's own log messages into the Run log."""

    def __init__(self, emit):
        super().__init__(logging.INFO)
        self._emit = emit

    def emit(self, record):
        try:
            self._emit("RAS Commander log: " + record.getMessage())
        except Exception:
            _LOG.debug("log handler failed", exc_info=True)


class PlanRunner(QThread):
    """
    Runs one HEC-RAS plan in a temporary folder, then moves results back.
    Emits log_line(plan_title, message) and finished(plan_title, success, elapsed).
    """
    log_line = pyqtSignal(str, str)    # (plan_title, message)
    finished = pyqtSignal(str, bool, float)

    def __init__(self, plan_info, prj_path,
                 ras_exe="", use_controller=True, progid_override="",
                 use_ras_commander=True, num_cores=None):
        super().__init__()
        self.plan_info = plan_info
        self.prj_path = prj_path
        self.ras_exe = ras_exe
        self.use_controller = use_controller
        self.progid_override = progid_override
        self.use_ras_commander = use_ras_commander
        self.num_cores = num_cores
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def emit_log(self, msg):
        title = self.plan_info.get("title") or self.plan_info["short_id"]
        self.log_line.emit(title, msg)

    def run(self):
        title = self.plan_info.get("title") or self.plan_info["short_id"]
        t0 = time.time()
        success = False
        tmp_dir = None

        try:
            if not self.use_controller:
                # RAS Commander
                success = self._run_via_ras_commander()
                if success is None:   # not available: say so, nothing was run
                    success = False
                elapsed = round(time.time() - t0, 1)
                self.emit_log(f"{'Completed' if success else 'Failed'} in {elapsed}s")
                self.finished.emit(title, success, elapsed)
                return

            # ── RAS Controller: temp folder approach ─────────────────────────
            self.emit_log("Setting up temporary run folder...")
            run_prj, tmp_dir = self._setup_temp_folder()

            if self._cancelled:
                self.emit_log("Cancelled before compute started.")
                self.finished.emit(title, False, 0.0)
                return

            success = self._run_via_controller(run_prj)

            if success:
                self.emit_log("Collecting results → original project folder...")
                moved, skipped = self._collect_results(tmp_dir)
                self.emit_log(
                    f"Results collected: {moved} file(s) moved to project, "
                    f"{skipped} skipped (unchanged).")
            elif self._cancelled:
                self.emit_log("Run cancelled - results NOT moved. Removing the temp folder.")
            else:
                self.emit_log(
                    f"Run failed — results NOT moved. "
                    f"Temp folder kept for inspection: {tmp_dir}")
                tmp_dir = None

        except Exception as e:
            import traceback
            self.emit_log(f"ERROR: {e}")
            self.emit_log(traceback.format_exc())
            success = False

        finally:
            if tmp_dir and os.path.exists(tmp_dir):
                removed = False
                for _attempt in range(4):
                    try:
                        shutil.rmtree(tmp_dir)
                        self.emit_log("Temp folder removed.")
                        removed = True
                        break
                    except Exception:
                        time.sleep(0.5)
                if not removed:
                    try:
                        shutil.rmtree(tmp_dir, ignore_errors=True)
                        self.emit_log("Temp folder removed (ignore_errors).")
                    except Exception as e:
                        self.emit_log(f"Warning: could not remove temp folder: {e}")

        elapsed = round(time.time() - t0, 1)
        self.emit_log(f"{'Completed' if success else 'Failed'} in {elapsed}s")
        self.finished.emit(title, success, elapsed)

    # ── Engine 1: RAS Commander ───────────────────────────────────────────────
    def _run_via_ras_commander(self):
        """
        Run via bundled RAS Commander. Returns True/False on success/failure,
        or None if RAS Commander is not available.
        """
        if not _setup_rc_path():
            self.emit_log("RAS Commander is not installed for this QGIS. Run  pip install ras-commander  "
                          "in its OSGeo4W Shell, then restart QGIS.")
            return None
        if not psutil_available():
            self.emit_log(PSUTIL_HELP)
            return None
        try:
            from ras_commander import init_ras_project, RasCmdr, RasPrj  # noqa: F401,F811
        except ImportError as e:
            self.emit_log(f"RAS Commander import failed ({e}).")
            return None

        sid = self.plan_info["short_id"]   # e.g. "p01"
        # RC expects plan number like "01", not "p01"
        plan_num = sid.lstrip("p") if sid.startswith("p") else sid

        prj_folder = os.path.dirname(self.prj_path)
        ras_exe = self.ras_exe or "Ras.exe"

        t_init = time.time()
        self.emit_log(f"RAS Commander: init_ras_project({prj_folder})")
        try:
            ras_obj = RasPrj()
            _init_rc(prj_folder, ras_exe, ras_obj)
        except Exception as e:
            self.emit_log(f"RAS Commander init failed: {e}")
            return None
        self.emit_log(f"RAS Commander: project read in {time.time() - t_init:.1f}s")
        if not apply_ras_exe(ras_obj, self.ras_exe, self.emit_log):
            return False

        self.emit_log(f"RAS Commander: compute_plan({plan_num}) started; HEC-RAS loads the geometry and "
                      "terrain before its window shows...")

        def _stream(msg):
            if msg and str(msg).strip():
                self.emit_log(str(msg).strip())

        try:
            import inspect as _inspect
            _sig = _inspect.signature(RasCmdr.compute_plan)
            _kw = dict(
                ras_object=ras_obj,
                dest_folder=None,
                force_rerun=True,
                num_cores=self.num_cores,
                stream_callback=None,
            )
            # dialog_watchdog=True handles any other popups via RC's watchdog
            if "dialog_watchdog" in _sig.parameters:
                _kw["dialog_watchdog"] = True
            rc_log = logging.getLogger("ras_commander")
            handler = _RunLogHandler(self.emit_log)
            old_level = rc_log.level
            rc_log.addHandler(handler)
            if old_level == logging.NOTSET or old_level > logging.INFO:
                rc_log.setLevel(logging.INFO)
            stop_watch = threading.Event()
            watcher = threading.Thread(
                target=self._watch_run, args=(prj_folder, sid, stop_watch), daemon=True)
            watcher.start()
            try:
                result = RasCmdr.compute_plan(plan_num, **_kw)
            finally:
                stop_watch.set()
                rc_log.removeHandler(handler)
                rc_log.setLevel(old_level)
            if self._cancelled:
                self.emit_log("Run cancelled. HEC-RAS was stopped.")
                return False
            # ComputeResult is truthy on success
            success = bool(result)
            self.emit_log(f"RAS Commander: {'success' if success else 'failed'}.")
            if not success:
                for line in self._failure_details(prj_folder, sid, result):
                    self.emit_log(line)
            return success
        except Exception as e:
            self.emit_log(f"RAS Commander compute_plan error: {e}")
            import traceback
            self.emit_log(traceback.format_exc())
            return False

    @staticmethod
    def _failure_details(prj_folder, sid, result):
        """Why a plan failed: what RAS Commander returned and HEC-RAS's own message files."""
        out = [f"RAS Commander returned: {result!r} ({type(result).__name__})"]
        for attr in ("message", "error", "errors", "messages", "return_code", "returncode", "status"):
            val = getattr(result, attr, None)
            if val not in (None, "", [], ()):
                out.append(f"RAS Commander {attr}: {val}")
        tag = "." + sid.lower() + "."
        try:
            for name in sorted(os.listdir(prj_folder)):
                low = name.lower()
                if tag in low and (low.endswith("data_errors.txt") or low.endswith("computemsgs.txt")):
                    with open(os.path.join(prj_folder, name), "r", errors="replace") as handle:
                        rows = [x.rstrip() for x in handle.read().splitlines() if x.strip()]
                    out.append(f"--- {name} (last lines) ---")
                    out.extend(rows[-12:])
        except OSError:
            _LOG.debug("could not read message files", exc_info=True)
        if len(out) == 1:
            out.append("No reason was returned and no HEC-RAS message file was found for this plan. "
                       "See the RAS Commander lines above.")
        return out

    def _watch_run(self, prj_folder, sid, stop):
        """While RAS Commander blocks: log progress every 30 s and handle Cancel."""
        t0 = time.time()
        killed = False
        while not stop.wait(5):
            if self._cancelled and not killed:
                killed = True
                self.emit_log("Cancel requested - stopping HEC-RAS...")
                self._kill_ras(prj_folder)
            elapsed = time.time() - t0
            if int(elapsed) % 30 < 5 and not killed:
                self.emit_log(self._heartbeat(prj_folder, sid, elapsed))

    @staticmethod
    def _heartbeat(prj_folder, sid, elapsed):
        """One progress line: time, newest file of this plan, last compute message."""
        msg = f"Still running - {int(elapsed // 60)}:{int(elapsed % 60):02d}"
        try:
            tag = "." + sid.lower()
            newest, newest_t, msgs = None, 0.0, None
            for name in os.listdir(prj_folder):
                low = name.lower()
                if tag + "." not in low and not low.endswith(tag):
                    continue
                fp = os.path.join(prj_folder, name)
                mt = os.path.getmtime(fp)
                if mt > newest_t:
                    newest, newest_t = fp, mt
                if low.endswith("computemsgs.txt"):
                    msgs = fp
            if newest:
                msg += (f"; last file activity {int(time.time() - newest_t)} s ago "
                        f"({os.path.basename(newest)})")
            if msgs:
                with open(msgs, "r", errors="replace") as handle:
                    rows = [x.strip() for x in handle.read().splitlines() if x.strip()]
                if rows:
                    msg += f"; compute: {rows[-1][:120]}"
        except OSError:
            _LOG.debug("heartbeat failed", exc_info=True)
        return msg

    def _kill_ras(self, prj_folder):
        """Stop the Ras.exe that is running this project, and what it started."""
        try:
            import psutil
        except ImportError:
            self.emit_log("Cannot stop HEC-RAS without psutil.")
            return
        key = os.path.normcase(os.path.normpath(prj_folder))
        found = 0
        for proc in psutil.process_iter(["name", "cmdline"]):
            try:
                name = (proc.info["name"] or "").lower()
                cmd = " ".join(proc.info["cmdline"] or [])
                if name.startswith("ras") and key in os.path.normcase(os.path.normpath(cmd)):
                    for child in proc.children(recursive=True):
                        child.kill()
                    proc.kill()
                    found += 1
            except (psutil.Error, OSError):
                _LOG.debug("Could not stop a process", exc_info=True)
        if not found:
            self.emit_log("No running HEC-RAS process was found for this project.")

    # ── RAS Controller (COM) ───────────────────────────────────────
    def _run_via_controller(self, run_prj):
        try:
            import win32com.client
        except ImportError:
            self.emit_log("ERROR: pywin32 not installed. Use RAS Commander.")
            return False

        progid = self.progid_override
        if not progid:
            for ver in COM_VERSIONS:
                try:
                    win32com.client.Dispatch(f"RAS{ver}.HECRASController")
                    progid = f"RAS{ver}.HECRASController"
                    break
                except Exception:
                    _LOG.debug("Ignored error", exc_info=True)
        if not progid:
            self.emit_log(
                "ERROR: No RAS Controller COM object found for this HEC-RAS install. "
                "Choose the RAS Commander engine, or set the ProgID in Settings.")
            return False

        self.emit_log(f"RAS Controller connected via: {progid}")
        try:
            ras = win32com.client.Dispatch(progid)
            self.emit_log(f"Opening project via RAS Controller ({progid})...")
            ras.Project_Open(run_prj)
            sid = self.plan_info["short_id"]
            plan_file = os.path.join(
                os.path.dirname(run_prj),
                os.path.splitext(os.path.basename(run_prj))[0] + f".{sid}")
            ras.Plan_SetCurrent(plan_file)
            self.emit_log(f"Plan set: {self.plan_info.get('title') or sid}")
            self.emit_log("Computing...")
            nmsg, msgs, _, _, _ = ras.Compute_CurrentPlan(None, None, True)
            for i in range(nmsg):
                try:
                    m = str(msgs[i]).strip()
                    if m:
                        self.emit_log(m)
                except Exception:
                    _LOG.debug("Ignored error", exc_info=True)
            ras.Project_Close()
            self.emit_log("RAS Controller finished.")
            return True
        except Exception as e:
            self.emit_log(f"RAS Controller error: {e}")
            try:
                ras.Project_Close()
            except Exception:
                _LOG.debug("Ignored error", exc_info=True)
            return False

    # ── Temp folder helpers ───────────────────────────────────────────────────
    def _setup_temp_folder(self):
        sid = self.plan_info["short_id"]
        title = (self.plan_info.get("title") or sid).replace(" ", "_").replace("/", "_")
        prefix = f"QCT_HEC_{title[:30]}_"
        t_copy = time.time()
        tmp_dir = tempfile.mkdtemp(prefix=prefix)
        self.emit_log(f"Temp folder: {tmp_dir} (copying the project files)")
        src = os.path.dirname(self.prj_path)
        base = os.path.splitext(os.path.basename(self.prj_path))[0].lower()
        keep_plan = sid.lower()
        skipped = [0, 0]

        def _unneeded(name):
            """Files HEC-RAS does not need to start a run: other plans' results, old run output, backups."""
            low = name.lower()
            if low.endswith((".bak", ".tmp", ".temp", ".lock", ".log")):
                return True
            if low.endswith(("data_errors.txt", "computemsgs.txt")):
                return True
            if not low.startswith(base + "."):
                return False
            suffix = low[len(base) + 1:]
            if re.match(r"^ic\.o\d\d", suffix) or re.match(r"^bco\d\d", suffix):
                return True
            m = re.match(r"^p(\d\d)\.hdf$", suffix)       # a plan result file
            return bool(m) and ("p" + m.group(1)) != keep_plan

        def _ignore(folder, names):
            out = []
            for n in names:
                full = os.path.join(folder, n)
                if os.path.isdir(full):
                    if folder == src and n.lower() in ("backup", "backups"):
                        out.append(n)
                        skipped[1] += 1
                elif _unneeded(n):
                    out.append(n)
                    skipped[0] += 1
            return out

        for item in os.listdir(src):
            if item in _ignore(src, [item]):
                continue
            s = os.path.join(src, item)
            d = os.path.join(tmp_dir, item)
            try:
                if os.path.isfile(s):
                    shutil.copy2(s, d)
                elif os.path.isdir(s):
                    shutil.copytree(s, d, ignore=_ignore)
            except Exception:
                _LOG.debug("Ignored error", exc_info=True)
        if skipped[0] or skipped[1]:
            self.emit_log(f"Not copied (not needed for the run): {skipped[0]} old result/log files, "
                          f"{skipped[1]} Backup folder(s)")
        prj_name = os.path.basename(self.prj_path)
        run_prj = os.path.join(tmp_dir, prj_name)
        self.emit_log(f"Project copied to temp ({os.path.basename(tmp_dir)}) in {time.time() - t_copy:.1f}s")
        return run_prj, tmp_dir

    RESULT_EXTS = {
        ".hdf", ".dss", ".log", ".blf", ".bco", ".rst", ".O01", ".sdf",
        ".tif", ".tiff", ".xml", ".rasmap", ".prj.hdf",
    }

    def _collect_results(self, tmp_dir):
        src_folder = os.path.dirname(self.prj_path)
        moved = skipped = 0
        for root, dirs, files in os.walk(tmp_dir):
            rel = os.path.relpath(root, tmp_dir)
            dst_dir = os.path.join(src_folder, rel) if rel != "." else src_folder
            os.makedirs(dst_dir, exist_ok=True)
            for fname in files:
                if any(fname.lower().endswith(e) for e in self.RESULT_EXTS):
                    src_f = os.path.join(root, fname)
                    dst_f = os.path.join(dst_dir, fname)
                    try:
                        # Always overwrite result files — skip only unchanged input files
                        force_exts = {".hdf", ".log", ".blf", ".bco", ".O01", ".dss"}
                        force = any(fname.lower().endswith(e) for e in force_exts)
                        if not force and os.path.isfile(dst_f):
                            src_m = os.path.getmtime(src_f)
                            dst_m = os.path.getmtime(dst_f)
                            if src_m <= dst_m + 1:
                                skipped += 1
                                continue
                        shutil.copy2(src_f, dst_f)
                        moved += 1
                    except Exception:
                        skipped += 1
        return moved, skipped


# ── Multi-plan manager ─────────────────────────────────────────────────────────
class MultiPlanRunManager(QObject):
    """
    Manages sequential or parallel execution of multiple plans.
    Signals:
      log_line(plan_title, message)
      plan_finished(title, success, elapsed)
      all_finished(list of (title, success, elapsed))
    """
    log_line = pyqtSignal(str, str)
    plan_finished = pyqtSignal(str, bool, float)
    all_finished = pyqtSignal(list)

    def __init__(self, plans, prj_path, run_dir,
                 parallel=False, max_workers=2, progid_override="",
                 ras_exe="", use_controller=True,
                 use_ras_commander=True, num_cores=None):
        super().__init__()
        self.plans = plans
        self.prj_path = prj_path
        self.run_dir = run_dir
        self.parallel = parallel
        self.max_workers = max_workers
        self.progid_override = progid_override
        self.ras_exe = ras_exe
        self.use_controller = use_controller
        self.use_ras_commander = use_ras_commander
        self.num_cores = num_cores
        self._results = []
        self._threads = []
        self._runners = []
        self._pending = []
        self._active = 0
        self._lock = threading.Lock()

    def cancel(self):
        for r in self._runners:
            r.cancel()

    def start(self):
        if self.run_dir:
            os.makedirs(self.run_dir, exist_ok=True)
        self._results = []

        if self.use_ras_commander and not self.use_controller and not psutil_available():
            self.log_line.emit("all", PSUTIL_HELP)
            for plan in self.plans:
                title = plan.get("title") or plan["short_id"]
                self._results.append((title, False, 0.0))
                self.plan_finished.emit(title, False, 0.0)
            self.all_finished.emit(self._results)
            return
        # If using RAS Commander parallel — let RC handle it natively
        if self.use_ras_commander and self.parallel and len(self.plans) > 1:
            self._run_rc_parallel()
        elif self.parallel:
            self._run_parallel()
        else:
            self._run_sequential()

    def _make_runner(self, plan):
        return PlanRunner(
            plan_info=plan,
            prj_path=self.prj_path,
            ras_exe=self.ras_exe,
            use_controller=self.use_controller,
            progid_override=self.progid_override,
            use_ras_commander=self.use_ras_commander,
            num_cores=self.num_cores,
        )

    # ── RC native parallel ────────────────────────────────────────────────────
    def _run_rc_parallel(self):
        """Use RAS Commander compute_parallel — handles worker folders natively."""
        class _RCParallelThread(QThread):
            done = pyqtSignal(list)

            def __init__(self, plans, prj_path, ras_exe, max_workers, num_cores, log_fn):
                super().__init__()
                self.plans = plans
                self.prj_path = prj_path
                self.ras_exe = ras_exe
                self.max_workers = max_workers
                self.num_cores = num_cores
                self.log_fn = log_fn

            def run(self):
                results = []
                try:
                    from ras_commander import init_ras_project, RasCmdr, RasPrj  # noqa: F401,F811
                    prj_folder = os.path.dirname(self.prj_path)
                    ras_obj = RasPrj()
                    _init_rc(prj_folder, self.ras_exe or "Ras.exe", ras_obj)
                    if not apply_ras_exe(ras_obj, self.ras_exe, lambda m: self.log_fn("all", m)):
                        self.done.emit([(p.get("title") or p["short_id"], False, 0.0)
                                        for p in self.plans])
                        return
                    plan_nums = []
                    for p in self.plans:
                        sid = p["short_id"]
                        plan_nums.append(sid.lstrip("p") if sid.startswith("p") else sid)
                    self.log_fn("all", f"RAS Commander: compute_parallel({plan_nums}, "
                                f"max_workers={self.max_workers})")
                    rc_results = RasCmdr.compute_parallel(
                        plan_number=plan_nums,
                        max_workers=self.max_workers,
                        num_cores=self.num_cores or 2,
                        dest_folder=None,
                        force_rerun=True,
                        ras_object=ras_obj,
                    )
                    for p in self.plans:
                        sid = p["short_id"]
                        num = sid.lstrip("p") if sid.startswith("p") else sid
                        ok = bool(rc_results.get(num, False))
                        title = p.get("title") or sid
                        self.log_fn(title, f"{'✅ Complete' if ok else '❌ Failed'}")
                        results.append((title, ok, 0.0))
                except Exception as e:
                    import traceback
                    self.log_fn("all", f"RAS Commander parallel error: {e}\n{traceback.format_exc()}")
                    for p in self.plans:
                        results.append((p.get("title") or p["short_id"], False, 0.0))
                self.done.emit(results)

        self._rc_thread = _RCParallelThread(
            self.plans, self.prj_path, self.ras_exe,
            self.max_workers, self.num_cores,
            lambda title, msg: self.log_line.emit(title, msg))

        def _on_done(results):
            self._results = results
            for title, ok, elapsed in results:
                self.plan_finished.emit(title, ok, elapsed)
            self.all_finished.emit(self._results)

        self._rc_thread.done.connect(_on_done)
        self._rc_thread.start()

    # ── Sequential ────────────────────────────────────────────────────────────
    def _run_sequential(self):
        self._pending = list(self.plans)
        self._launch_next_sequential()

    def _launch_next_sequential(self):
        if not self._pending:
            self.all_finished.emit(self._results)
            return
        plan = self._pending.pop(0)
        runner = self._make_runner(plan)
        self._runners.append(runner)
        runner.log_line.connect(self.log_line)
        runner.finished.connect(self._on_sequential_done)
        runner.start()

    def _on_sequential_done(self, title, success, elapsed):
        self._results.append((title, success, elapsed))
        self.plan_finished.emit(title, success, elapsed)
        self._launch_next_sequential()

    # ── Parallel (non-RC) ─────────────────────────────────────────────────────
    def _run_parallel(self):
        self._pending = list(self.plans)
        self._active = 0
        self._launch_batch()

    def _launch_batch(self):
        while self._pending and self._active < self.max_workers:
            plan = self._pending.pop(0)
            self._launch_one(plan, on_done=self._on_parallel_done)
            self._active += 1

    def _launch_one(self, plan, on_done):
        runner = self._make_runner(plan)
        self._runners.append(runner)
        runner.log_line.connect(self.log_line)
        runner.finished.connect(on_done)
        runner.start()

    def _on_parallel_done(self, title, success, elapsed):
        with self._lock:
            self._results.append((title, success, elapsed))
            self._active -= 1
        self.plan_finished.emit(title, success, elapsed)
        if self._pending:
            self._launch_batch()
        elif self._active == 0:
            self.all_finished.emit(self._results)
