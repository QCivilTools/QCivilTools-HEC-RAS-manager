"""
qct_suite.py

QCivilTools suite list for the About tab, no widgets: read the current list
of QCivilTools plugins, find the newest build of each on GitHub, compare it
with the installed copy, and install or update it safely (download, check,
stage, swap, reload, roll back). Same approach as the QCivilTools GitHub
Plugin Manager, limited to QCivilTools plugins.
"""
import configparser
import importlib
import json
import os
import re
import shutil
import sys
import traceback
import uuid
import zipfile
from urllib.parse import quote, urljoin, urlparse

import qgis.utils
from qgis.core import Qgis, QgsNetworkAccessManager, QgsSettings
from qgis.PyQt.QtCore import QEventLoop, QUrl, QXmlStreamReader
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

CORE_DIR = os.path.dirname(__file__)
PLUGIN_DIR = os.path.dirname(CORE_DIR)
OWN_FOLDER = os.path.basename(PLUGIN_DIR)
MANAGER_FOLDER = "qct_pluginmanager"
BUNDLED_LIST = os.path.join(CORE_DIR, "qct_suite_library.json")
RAW = "https://raw.githubusercontent.com"
MANAGER_REPO = RAW + "/QCivilTools/QCivilTools-PluginManager/HEAD"
LIST_URL = MANAGER_REPO + "/qct_pluginmanager/qct_pluginmanager_library.json"
FEED_URL = MANAGER_REPO + "/plugins.xml"
API = "https://api.github.com"
QCT_OWNER = "QCivilTools"
TRUSTED_DOMAINS = ("github.com", "githubusercontent.com")
MAX_REDIRECTS = 5
MAX_UNPACKED_BYTES = 500 * 1024 * 1024
ZIP_VERSION = re.compile(r"(\d+)[._](\d+)[._](\d+)\.zip$", re.IGNORECASE)
TEXT_VERSION = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")


class SuiteError(Exception):
    """A problem to show to the user as it is."""


class NotFound(SuiteError):
    """HTTP 404."""


# ---------------------------------------------------------------- versions

def parse_version(text):
    """'v1.2.3' -> (1, 2, 3); None when there is no version."""
    match = TEXT_VERSION.search(text or "")
    return tuple(int(g or 0) for g in match.groups()) if match else None


def version_text(version):
    return ".".join(str(n) for n in version) if version else ""


def parse_metadata(text):
    """Return the [general] section of a metadata.txt as a dict."""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    try:
        parser.read_string(text.lstrip("﻿"))
        return dict(parser["general"])
    except (configparser.Error, KeyError) as e:
        raise SuiteError(f"metadata.txt cannot be read: {e}") from e


def is_test_build(version, metadata=None):
    """A test version: last number above 0, or experimental=True."""
    flag = (metadata or {}).get("experimental", "").strip().lower()
    return version[2] > 0 or flag in ("true", "yes", "1")


def is_compatible(metadata, qgis_int=None):
    """Check qgisMinimumVersion / qgisMaximumVersion like QGIS does."""
    current = (qgis_int or Qgis.QGIS_VERSION_INT) // 100
    low = parse_version(metadata.get("qgisMinimumVersion")) or (3, 0, 0)
    high = parse_version(metadata.get("qgisMaximumVersion")) or (low[0], 99, 0)
    return low[0] * 100 + low[1] <= current <= high[0] * 100 + high[1]


# --------------------------------------------------------- list of plugins

def _valid_entry(entry):
    """Only plugins of the QCivilTools account, with safe names."""
    return (isinstance(entry, dict)
            and entry.get("owner") == QCT_OWNER
            and re.fullmatch(r"[\w.-]+", str(entry.get("repo", "")))
            and re.fullmatch(r"\w[\w.-]*", str(entry.get("folder", "")))
            and isinstance(entry.get("name"), str) and entry["name"].strip())


def _entries(data):
    return [e for e in data.get("plugins", []) if _valid_entry(e)]


def bundled_list():
    with open(BUNDLED_LIST, encoding="utf-8") as f:
        return _entries(json.load(f))


def suite_list():
    """Current list of QCivilTools plugins from GitHub, so tools released
    after this plugin still show up. Falls back to the copy shipped with
    this plugin. Returns (entries, warning or "")."""
    try:
        entries = _entries(json.loads(fetch(LIST_URL).decode("utf-8")))
        if entries:
            return entries, ""
        warning = "the list on GitHub is empty"
    except (SuiteError, ValueError, AttributeError) as e:
        warning = str(e)
    return bundled_list(), warning


# ----------------------------------------------------------------- network

def _send(url, headers):
    """One GET without redirects: (status, headers, body)."""
    request = QNetworkRequest(QUrl.fromEncoded(url.encode("ascii")))
    request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
    request.setAttribute(QNetworkRequest.Attribute.CacheLoadControlAttribute,
                         QNetworkRequest.CacheLoadControl.AlwaysNetwork)
    request.setAttribute(QNetworkRequest.Attribute.CacheSaveControlAttribute,
                         False)
    for key, value in headers.items():
        request.setRawHeader(key.encode(), value.encode())
    reply = QgsNetworkAccessManager.instance().get(request)
    loop = QEventLoop()
    reply.finished.connect(loop.quit)
    if not reply.isFinished():
        loop.exec()
    status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
    failed = reply.error() != QNetworkReply.NetworkError.NoError
    error = reply.errorString()
    received = {bytes(k).decode("latin-1").lower(): bytes(v).decode("latin-1")
                for k, v in reply.rawHeaderPairs()}
    body = bytes(reply.readAll())
    reply.deleteLater()
    if status is None or (failed and int(status) < 300):
        if "ssl" in error.lower() or "certificate" in error.lower():
            host = urlparse(url).hostname
            raise SuiteError(
                f"Your PC does not trust the security certificate of {host}"
                f" ({error}). Open https://{host} once in Edge or Chrome, "
                "then try again.")
        raise SuiteError(f"Network error: {error}")
    return int(status), received, body


def fetch(url, accept=""):
    """GET over HTTPS from GitHub only."""
    for _ in range(MAX_REDIRECTS):
        parts = urlparse(url)
        host = parts.hostname or ""
        if parts.scheme != "https" or not any(
                host == d or host.endswith("." + d) for d in TRUSTED_DOMAINS):
            raise SuiteError(f"Refused address (not HTTPS on GitHub): {url}")
        headers = {}
        if host == "api.github.com":
            headers["Accept"] = accept or "application/vnd.github+json"
        status, received, body = _send(url, headers)
        if status in (301, 302, 303, 307, 308) and received.get("location"):
            url = urljoin(url, received["location"])
            continue
        if status == 200:
            return body
        if status == 404:
            raise NotFound("Not found on GitHub.")
        if status == 429 or (status == 403 and received.get(
                "x-ratelimit-remaining") == "0"):
            raise SuiteError("GitHub hourly limit reached. Try again within "
                             "an hour.")
        raise SuiteError(f"GitHub answered HTTP {status}.")
    raise SuiteError("Too many redirects.")


def fetch_json(url):
    try:
        return json.loads(fetch(url).decode("utf-8"))
    except ValueError as e:
        raise SuiteError(f"Unexpected answer from GitHub: {e}") from e


# ------------------------------------------------------ find newest build

def _file_url(entry, path):
    """Address of one file on the repo's default branch."""
    return f"{RAW}/{entry['owner']}/{entry['repo']}/HEAD/{quote(path)}"


def parse_feed(data):
    """plugins.xml -> {plugin folder: [build, ...]}."""
    feed = {}
    reader = QXmlStreamReader(data)
    reader.readNextStartElement()
    while reader.readNextStartElement():
        item = {}
        while reader.readNextStartElement():
            item[str(reader.name())] = reader.readElementText()
        version = parse_version(item.get("version"))
        if version and item.get("download_url"):
            metadata = {"version": item["version"],
                        "changelog": item.get("changelog", ""),
                        "experimental": item.get("experimental", ""),
                        "qgisMinimumVersion": item.get("qgis_minimum_version"),
                        "qgisMaximumVersion": item.get("qgis_maximum_version")}
            folder = item.get("file_name", "").partition(".")[0]
            feed.setdefault(folder, []).append({
                "version": version, "source": "plugins.xml",
                "test": is_test_build(version, metadata),
                "url": item["download_url"], "metadata": metadata})
    if reader.hasError() or not feed:
        raise SuiteError("The QCivilTools plugin list on GitHub cannot be "
                         "read.")
    return feed


def load_feed():
    """Fetch plugins.xml: one plain download, no GitHub API limit."""
    return parse_feed(fetch(FEED_URL))


def _repo_zips(entry):
    """Plugin ZIPs stored in the repo (one GitHub API request). Used only
    when plugins.xml has not caught up with the repo yet."""
    base = f"{API}/repos/{entry['owner']}/{entry['repo']}"
    try:
        tree = fetch_json(f"{base}/git/trees/HEAD?recursive=1")
    except SuiteError:
        return []
    found = []
    for item in tree.get("tree", []):
        match = ZIP_VERSION.search(item.get("path", ""))
        if item.get("type") == "blob" and match:
            version = tuple(int(n) for n in match.groups())
            found.append({"version": version, "source": "ZIP in repo",
                          "test": is_test_build(version),
                          "url": _file_url(entry, item["path"])})
    return found


def check_plugin(entry, feed):
    """Look up one plugin on GitHub; never raises SuiteError."""
    row = {"entry": entry, "name": entry["name"], "folder": entry["folder"],
           "installed": None, "latest": None, "build": None, "notes": "",
           "status": "", "action": "", "builds": [], "metadata": {},
           "error": ""}
    try:
        builds = list(feed.get(entry["folder"], []))
        metadata = {}
        try:
            metadata = parse_metadata(fetch(_file_url(
                entry, entry["folder"] + "/metadata.txt")).decode(
                    "utf-8", "replace"))
        except NotFound:
            if not builds:
                raise
        newest_source = parse_version(metadata.get("version"))
        if newest_source and not any(b["version"] >= newest_source
                                     for b in builds):
            builds += _repo_zips(entry)
        builds.sort(key=lambda b: b["version"], reverse=True)
        row["builds"], row["metadata"] = builds, metadata
    except SuiteError as e:
        row["error"] = str(e)
    for build in row["builds"]:
        # Released before the current numbering, so not a test version.
        if version_text(build["version"]) == entry.get("released"):
            build["test"] = False
    return row


def compare(row, include_tests=True):
    """Fill in latest, status and action. No network."""
    builds, metadata = row["builds"], row["metadata"]
    row.update(build=None, latest=None, notes="", action="",
               status=row["error"], installed=installed_version(row["folder"]))
    if row["error"]:
        return row
    usable = [b for b in builds if include_tests or not b["test"]]
    if not usable:
        row["status"] = "Test versions only" if builds else "No download yet"
        return row
    build = usable[0]
    row["build"], row["latest"] = build, build["version"]
    same = parse_version(metadata.get("version")) == build["version"]
    own = build.get("metadata") or (metadata if same else {})
    changelog = re.sub(r"\s*\n\s*(?!v?\d+\.\d+(\.\d+)?\s*[-:])", " ",
                       (own or metadata).get("changelog", "").strip())
    row["notes"] = re.sub(r"\s*\n\s*", "\n\n", changelog)
    if own and not is_compatible(own):
        row["status"] = "Not for this QGIS version"
    elif row["installed"] is None:
        row["status"], row["action"] = "Not installed", "Install"
    elif row["installed"] < build["version"]:
        row["status"], row["action"] = "Update available", "Update"
    elif row["installed"] == build["version"]:
        row["status"], row["action"] = "Up to date", "Reinstall"
    else:
        row["status"] = "Installed is newer"
    return row


# --------------------------------------------------------- installed copies

def plugins_dir():
    """The user's python/plugins folder (the name changed in QGIS 4)."""
    path = (getattr(qgis.utils, "HOME_PLUGIN_PATH", None)
            or getattr(qgis.utils, "home_plugin_path", None))
    return os.path.normpath(path)


def backup_dir():
    """Next to python/plugins, so a backup is never loaded as a plugin."""
    return os.path.join(os.path.dirname(plugins_dir()), "qct_plugin_backups")


def read_installed(folder):
    path = os.path.join(plugins_dir(), folder, "metadata.txt")
    if not folder or not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as f:
        try:
            return parse_metadata(f.read())
        except SuiteError:
            return {}


def installed_version(folder):
    metadata = read_installed(folder)
    if metadata is None:
        return None
    return parse_version(metadata.get("version")) or (0, 0, 0)


def find_duplicates(rows):
    """Old copies still installed: the same plugin in another folder, or
    an old plugin that a QCivilTools plugin replaces.
    Returns (installed name, folder, name of the plugin that replaces it)."""
    wanted = {}
    for row in rows:
        wanted[row["name"]] = (row["folder"], row["name"])
        for old in row["entry"].get("replaces", []):
            wanted[old] = ("", row["name"])
    found = []
    if not os.path.isdir(plugins_dir()):
        return found
    for folder in sorted(os.listdir(plugins_dir())):
        name = (read_installed(folder) or {}).get("name")
        if name in wanted and folder.lower() != wanted[name][0].lower():
            found.append((name, folder, wanted[name][1]))
    return found


# ------------------------------------------------------ test-version option

TESTS_SETTING = "qct_suite/include_test_versions"


def include_tests_default():
    """Offer test versions by default only when this plugin is itself a
    test version. An approved release (A.B.0, not experimental) - the kind
    published on plugins.qgis.org - offers approved releases only, unless
    the user ticks "Include test versions"."""
    own = read_installed(OWN_FOLDER) or {}
    version = parse_version(own.get("version"))
    return bool(version) and is_test_build(version, own)


def include_tests():
    """The user's saved choice, else the default above."""
    saved = QgsSettings().value(TESTS_SETTING, None)
    if saved is None:
        return include_tests_default()
    return str(saved).lower() in ("true", "1", "yes")


def set_include_tests(value):
    QgsSettings().setValue(TESTS_SETTING, bool(value))


# ----------------------------------------------------------------- install

def _unpack(zip_path, target, folder):
    """Check the ZIP and unpack only the plugin folder."""
    try:
        with zipfile.ZipFile(zip_path) as archive:
            infos = [i for i in archive.infolist() if not i.is_dir()]
            names = {i.filename for i in infos}
            if sum(i.file_size for i in infos) > MAX_UNPACKED_BYTES:
                raise SuiteError("ZIP is too large.")
            roots = [n[:-len("metadata.txt")] for n in names
                     if n.endswith("/metadata.txt")
                     and n[:-len("metadata.txt")] + "__init__.py" in names]
            matching = [r for r in roots if r.split("/")[-2] == folder]
            if len(matching) != 1:
                raise SuiteError(f"ZIP does not contain the plugin folder "
                                 f"{folder}.")
            root = matching[0]
            base = os.path.realpath(os.path.join(target, folder))
            for info in infos:
                if not info.filename.startswith(root):
                    continue
                relative = info.filename[len(root):]
                path = os.path.realpath(os.path.join(base, relative))
                if not path.startswith(base + os.sep):
                    raise SuiteError(f"Unsafe path in ZIP: {info.filename}")
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with archive.open(info) as src, open(path, "wb") as dst:
                    shutil.copyfileobj(src, dst)
    except (zipfile.BadZipFile, OSError, RuntimeError) as e:
        raise SuiteError(f"ZIP cannot be unpacked: {e}") from e


def _forget_modules(folder):
    """Drop every cached module of a plugin, so Python reads the new
    files."""
    for name in [m for m in sys.modules
                 if m == folder or m.startswith(folder + ".")]:
        del sys.modules[name]
    importlib.invalidate_caches()


def _start(folder):
    """Load and start a plugin. Returns "" or the reason it failed."""
    reasons = []
    show = qgis.utils.showException

    def record(kind, value, tb, *args, **kwargs):
        frames = traceback.extract_tb(tb)
        where = (f" ({os.path.basename(frames[-1].filename)} line "
                 f"{frames[-1].lineno})" if frames else "")
        reasons.append(f"{kind.__name__}: {value}{where}")
        show(kind, value, tb, *args, **kwargs)

    _forget_modules(folder)
    qgis.utils.updateAvailablePlugins()
    qgis.utils.showException = record
    try:
        qgis.utils.loadPlugin(folder)
        if folder not in qgis.utils.active_plugins and not reasons:
            qgis.utils.startPlugin(folder)
    finally:
        qgis.utils.showException = show
    if folder in qgis.utils.active_plugins:
        return ""
    _forget_modules(folder)
    return reasons[-1] if reasons else "QGIS gave no reason."


def _swap(staged, target, backup):
    """Move the old copy to the backup folder and the new one into place,
    or undo."""
    had_old = os.path.isdir(target)
    if had_old:
        os.makedirs(os.path.dirname(backup), exist_ok=True)
        if os.path.isdir(backup):
            shutil.rmtree(backup)
        os.rename(target, backup)
    try:
        os.rename(staged, target)
    except OSError:
        if had_old:
            os.rename(backup, target)
        raise
    return had_old


def needs_restart(folder):
    """This plugin and the Plugin Manager cannot reload themselves while
    their window is open: their update takes effect after a restart."""
    return folder in (OWN_FOLDER, MANAGER_FOLDER)


def install(row):
    """Download, check, swap and reload one plugin. Returns a message."""
    build = row["build"]
    data = fetch(build["url"])
    os.makedirs(plugins_dir(), exist_ok=True)
    # Staged on the same drive as the plugins, so the swap is a rename.
    staging = os.path.join(os.path.dirname(plugins_dir()),
                           f"qct_staging_{uuid.uuid4().hex}")
    os.makedirs(staging)
    try:
        zip_path = os.path.join(staging, "download.zip")
        with open(zip_path, "wb") as f:
            f.write(data)
        folder = row["folder"]
        _unpack(zip_path, os.path.join(staging, "new"), folder)
        return _install_staged(os.path.join(staging, "new", folder), folder,
                               build)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _install_staged(staged, folder, build):
    with open(os.path.join(staged, "metadata.txt"), encoding="utf-8",
              errors="replace") as f:
        metadata = parse_metadata(f.read())
    if parse_version(metadata.get("version")) != build["version"]:
        raise SuiteError(
            f"Download is labelled {version_text(build['version'])} but "
            f"contains {metadata.get('version')}. Nothing was changed.")
    if not is_compatible(metadata):
        raise SuiteError("This version does not support your QGIS version. "
                         "Nothing was changed.")
    target = os.path.join(plugins_dir(), folder)
    if (os.path.realpath(target) != os.path.join(
            os.path.realpath(plugins_dir()), folder)
            or os.path.exists(os.path.join(target, ".git"))):
        raise SuiteError("The installed folder is a link or a git checkout. "
                         "Nothing was changed.")

    restart = needs_restart(folder)
    was_active = folder in qgis.utils.active_plugins
    if was_active and not restart:
        qgis.utils.unloadPlugin(folder)
        if folder in qgis.utils.active_plugins:
            raise SuiteError("QGIS could not unload the plugin. Nothing was "
                             "changed.")
    backup = os.path.join(backup_dir(), folder)
    try:
        had_old = _swap(staged, target, backup)
    except OSError as e:
        if was_active and not restart:
            _start(folder)
        raise SuiteError(f"Files are in use, old version kept: {e}") from e

    done = f"{version_text(build['version'])} installed"
    if restart:
        return done + ". Restart QGIS to use it."
    if had_old and not was_active:
        qgis.utils.updateAvailablePlugins()
        return done + " (the plugin is switched off in QGIS)."
    problem = _start(folder)
    if not problem:
        QgsSettings().setValue("PythonPlugins/" + folder, True)
        return done + "."
    if not had_old:
        raise SuiteError(f"{done}, but it failed to start. {problem}")
    qgis.utils.unloadPlugin(folder)
    try:
        shutil.rmtree(target)
        os.rename(backup, target)
    except OSError as e:
        raise SuiteError(f"The new version failed to start and the old one "
                         f"could not be put back: {e}. Old copy: {backup}"
                         ) from e
    still_off = _start(folder)
    raise SuiteError(
        f"The new version failed to start. {problem}. Old version put back"
        + (f", but it needs a QGIS restart. {still_off}" if still_off
           else "."))
