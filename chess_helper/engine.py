from __future__ import annotations

import ctypes
import hashlib
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Optional

import chess
import chess.engine
from PySide6.QtCore import QObject, Signal

from . import builtin_engine
from .config import APP_VERSION, EngineConfig, appdata_dir, resource_path

log = logging.getLogger(__name__)

USER_AGENT = f"ChessHelper/{APP_VERSION}"
_MIN_EXE_SIZE = 100_000


def _avx2_available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        # PF_AVX2_INSTRUCTIONS_AVAILABLE = 40
        return bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(40))
    except Exception:
        return False


def _stockfish_exes(folder: Path, newest_first: bool = False) -> list[Path]:
    """Executables in ``folder`` whose name looks like Stockfish."""
    try:
        found = [p for p in folder.rglob("*.exe") if "stockfish" in p.name.lower()]
    except OSError:
        return []
    if newest_first:
        def mtime(p: Path) -> float:
            try:
                return p.stat().st_mtime
            except OSError:
                return 0.0

        return sorted(found, key=mtime, reverse=True)
    return sorted(found)


def stockfish_candidates(hint: str = "") -> list[Path]:
    paths: list[Path] = []
    hint = (hint or "").strip().strip('"')
    if hint:
        hinted = Path(os.path.expandvars(hint))
        if hinted.is_dir():
            paths.extend(_stockfish_exes(hinted))
        else:
            paths.append(hinted)
    env = os.environ.get("STOCKFISH_PATH")
    if env:
        paths.append(Path(env))
    which = shutil.which("stockfish")
    if which:
        paths.append(Path(which))
    base = appdata_dir() / "stockfish"
    if base.exists():
        # Several downloads may exist; prefer the most recent one.
        paths.extend(_stockfish_exes(base, newest_first=True))
    bundled = resource_path("stockfish")
    if bundled.exists():
        paths.extend(_stockfish_exes(bundled))
    for folder in (
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Stockfish",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Stockfish",
        Path("C:/Stockfish"),
    ):
        if folder.exists():
            paths.extend(_stockfish_exes(folder))
    return paths


def _usable(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > _MIN_EXE_SIZE
    except OSError:
        return False


_find_cache: dict[str, tuple[float, str]] = {}
_find_lock = threading.Lock()
_NEGATIVE_TTL = 15.0


def clear_stockfish_cache() -> None:
    with _find_lock:
        _find_cache.clear()


def find_stockfish(hint: str = "", refresh: bool = False) -> str:
    """Return a usable Stockfish path, or "".

    Scanning folders is relatively slow, so results are cached. A cached hit is
    re-validated with a cheap ``is_file`` check; a miss is retried after a few
    seconds so a freshly installed engine is picked up.
    """
    key = (hint or "").strip()
    now = time.monotonic()
    with _find_lock:
        cached = _find_cache.get(key)
    if cached and not refresh:
        stamp, value = cached
        if value and _usable(Path(value)):
            return value
        if not value and now - stamp < _NEGATIVE_TTL:
            return ""
    result = ""
    for path in stockfish_candidates(key):
        if _usable(path):
            result = str(path)
            break
    with _find_lock:
        _find_cache[key] = (now, result)
    return result


def stockfish_hint_problem(hint: str) -> str:
    """Explain why a user-supplied Stockfish path cannot be used ("" if fine)."""
    hint = (hint or "").strip().strip('"')
    if not hint:
        return ""
    path = Path(os.path.expandvars(hint))
    if path.is_dir():
        return "" if _stockfish_exes(path) else "That folder does not contain a Stockfish .exe."
    if not path.exists():
        return "The chosen Stockfish file does not exist."
    if not _usable(path):
        return "The chosen file does not look like a Stockfish executable."
    return ""


class DownloadCancelled(Exception):
    pass


class StockfishDownloader(QObject):
    """Downloads the official Stockfish release on a worker thread.

    Create it without a parent and keep a reference; signals are queued to the
    GUI thread. ``cancel()`` stops at the next chunk.
    """

    progress = Signal(int, str)
    finished = Signal(str)
    failed = Signal(str)

    # Running downloads keep themselves alive so closing the dialog that
    # started one can never delete the QObject under the worker thread.
    _running: set["StockfishDownloader"] = set()

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._cancel = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        StockfishDownloader._running.add(self)
        self._thread = threading.Thread(target=self._run, name="stockfish-download", daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        self._cancel.set()

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _emit(self, signal, *args) -> None:
        try:
            signal.emit(*args)
        except RuntimeError:
            # The receiving dialog was destroyed; nothing left to tell.
            pass

    def _check_cancel(self) -> None:
        if self._cancel.is_set():
            raise DownloadCancelled()

    def _run(self) -> None:
        archive: Optional[Path] = None
        try:
            import requests

            self._emit(self.progress, 2, "Looking up the latest Stockfish release…")
            api = "https://api.github.com/repos/official-stockfish/Stockfish/releases/latest"
            headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
            response = requests.get(api, headers=headers, timeout=20)
            response.raise_for_status()
            release = response.json()
            assets = release.get("assets", [])
            tag = str(release.get("tag_name", "latest")).lstrip("v")
            tag = "".join(ch for ch in tag if ch.isalnum() or ch in "._-") or "latest"
            self._check_cancel()

            wanted_avx2 = _avx2_available()
            names = [
                "stockfish-windows-x86-64-avx2.zip" if wanted_avx2 else "stockfish-windows-x86-64-sse41-popcnt.zip",
                "stockfish-windows-x86-64-sse41-popcnt.zip",
                "stockfish-windows-x86-64.zip",
            ]
            chosen = None
            for wanted in names:
                chosen = next((a for a in assets if a.get("name", "").lower() == wanted), None)
                if chosen:
                    break
            if chosen is None:
                chosen = next(
                    (
                        a
                        for a in assets
                        if "windows" in a.get("name", "").lower()
                        and a.get("name", "").lower().endswith(".zip")
                        and "avx512" not in a.get("name", "").lower()
                    ),
                    None,
                )
            if chosen is None:
                raise RuntimeError("No Windows Stockfish download found in the latest release.")

            root = appdata_dir() / "stockfish"
            target_dir = root / tag
            existing = _stockfish_exes(target_dir) if target_dir.exists() else []
            existing = [p for p in existing if _usable(p)]
            if existing:
                self._emit(self.progress, 100, f"Stockfish {tag} is already installed")
                clear_stockfish_cache()
                self._emit(self.finished, str(existing[0]))
                return

            url = chosen["browser_download_url"]
            total = int(chosen.get("size", 0))
            digest = str(chosen.get("digest") or "")
            root.mkdir(parents=True, exist_ok=True)
            archive = root / f"stockfish-{tag}.zip.part"
            sha = hashlib.sha256()
            self._emit(self.progress, 5, "Downloading Stockfish…")
            with requests.get(url, headers={"User-Agent": USER_AGENT}, stream=True, timeout=60) as r:
                r.raise_for_status()
                received = 0
                with open(archive, "wb") as fh:
                    for chunk in r.iter_content(chunk_size=1024 * 256):
                        self._check_cancel()
                        if not chunk:
                            continue
                        fh.write(chunk)
                        sha.update(chunk)
                        received += len(chunk)
                        pct = min(85, 5 + int(received / max(1, total) * 80))
                        mb = received / (1024 * 1024)
                        total_mb = total / (1024 * 1024)
                        text = f"Downloading Stockfish… {mb:.1f} / {total_mb:.1f} MB" if total else "Downloading Stockfish…"
                        self._emit(self.progress, pct, text)
            if total and received != total:
                raise RuntimeError("The download was incomplete. Please try again.")

            self._emit(self.progress, 87, "Verifying…")
            if digest.lower().startswith("sha256:"):
                expected = digest.split(":", 1)[1].strip().lower()
                if sha.hexdigest().lower() != expected:
                    raise RuntimeError("Checksum mismatch: the download is corrupt or was tampered with.")
            with zipfile.ZipFile(archive) as zf:
                bad = zf.testzip()
                if bad is not None:
                    raise RuntimeError(f"The archive is damaged ({bad}).")
                self._check_cancel()
                self._emit(self.progress, 90, "Extracting…")
                staging = root / f".{tag}.extracting"
                if staging.exists():
                    shutil.rmtree(staging, ignore_errors=True)
                zf.extractall(staging)
            if target_dir.exists():
                shutil.rmtree(target_dir, ignore_errors=True)
            staging.replace(target_dir)

            exe = next((p for p in _stockfish_exes(target_dir) if _usable(p)), None)
            if exe is None:
                raise RuntimeError("The downloaded archive did not contain Stockfish.")
            clear_stockfish_cache()
            self._emit(self.progress, 100, "Stockfish ready")
            self._emit(self.finished, str(exe))
        except DownloadCancelled:
            self._emit(self.failed, "Download cancelled.")
        except Exception as exc:
            log.warning("Stockfish download failed: %s", exc)
            self._emit(self.failed, str(exc))
        finally:
            if archive is not None:
                try:
                    archive.unlink(missing_ok=True)
                except OSError:
                    pass
            StockfishDownloader._running.discard(self)


def _popen_args() -> dict:
    if sys.platform == "win32":
        # Stockfish is a console program; without this a windowed build would
        # flash a console window every time the engine starts.
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    return {}


class EngineBridge(QObject):
    """Runs analysis on a worker thread and reports through Qt signals.

    Every payload carries the ``fen`` it was computed for so the GUI can drop
    results that belong to an older position. A single Stockfish process is
    kept alive between analyses; it is restarted when the path changes or the
    process dies.
    """

    info = Signal(dict)
    finished = Signal(dict)
    failed = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._generation = 0
        self._cancel = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_engine = ""
        self._engine_lock = threading.Lock()  # one analysis uses the process at a time
        self._engine: Optional[chess.engine.SimpleEngine] = None
        self._engine_path = ""
        self._engine_options: dict = {}
        self._engine_name = "Stockfish"
        self._analysis_lock = threading.Lock()
        self._analysis: Optional[chess.engine.SimpleAnalysisResult] = None
        self._closed = False

    @property
    def last_engine(self) -> str:
        return self._last_engine

    def stop(self) -> None:
        self._generation += 1
        self._cancel.set()
        with self._analysis_lock:
            analysis = self._analysis
        if analysis is not None:
            try:
                analysis.stop()
            except Exception:
                pass

    def analyze(self, fen: str, cfg: EngineConfig) -> None:
        if self._closed:
            return
        self.stop()
        self._cancel = threading.Event()
        gen = self._generation
        cancel = self._cancel
        path = "" if cfg.kind == "builtin" else find_stockfish(cfg.stockfish_path)
        kind = "stockfish" if path else "builtin"
        # Snapshot the limits so a settings change mid-search cannot race.
        limits = EngineConfig(**vars(cfg))
        self._thread = threading.Thread(
            target=self._run,
            args=(gen, cancel, fen, limits, path, kind),
            name="engine-analysis",
            daemon=True,
        )
        self._thread.start()

    def shutdown(self, timeout: float = 2.0) -> None:
        """Stop analysis and close the engine process (call on quit)."""
        self._closed = True
        self.stop()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout)
        if self._engine_lock.acquire(timeout=timeout):
            try:
                self._close_engine()
            finally:
                self._engine_lock.release()
        else:
            self._close_engine()

    def _active(self, gen: int, cancel: threading.Event) -> bool:
        return gen == self._generation and not cancel.is_set() and not self._closed

    def _run(self, gen: int, cancel: threading.Event, fen: str, cfg: EngineConfig, path: str, kind: str) -> None:
        if kind == "stockfish":
            try:
                self._run_stockfish(gen, cancel, fen, cfg, path)
                return
            except Exception as exc:
                log.warning("Stockfish analysis failed: %s", exc)
                if not self._active(gen, cancel):
                    return
                self.failed.emit(f"Stockfish failed ({exc or type(exc).__name__}). Using the built-in engine.")
        try:
            self._run_builtin(gen, cancel, fen, cfg)
        except Exception as exc:
            log.exception("Built-in analysis failed")
            if self._active(gen, cancel):
                self.failed.emit(f"Analysis failed: {exc}")

    # ---- Stockfish ------------------------------------------------------
    def _close_engine(self) -> None:
        engine, self._engine = self._engine, None
        self._engine_path = ""
        self._engine_options = {}
        if engine is None:
            return
        try:
            engine.close()
        except Exception:
            pass

    def _ensure_engine(self, path: str, cfg: EngineConfig) -> chess.engine.SimpleEngine:
        if self._engine is not None and self._engine_path != path:
            self._close_engine()
        if self._engine is None:
            self._engine = chess.engine.SimpleEngine.popen_uci(path, timeout=15.0, **_popen_args())
            self._engine_path = path
            self._engine_options = {}
            name = str(self._engine.id.get("name", "") or "Stockfish")
            self._engine_name = name.split(" by ")[0].strip() or "Stockfish"
        wanted = {}
        options = self._engine.options
        if "Threads" in options:
            wanted["Threads"] = max(options["Threads"].min or 1, min(options["Threads"].max or 1, cfg.threads))
        if "Hash" in options:
            wanted["Hash"] = max(options["Hash"].min or 1, min(options["Hash"].max or 1, cfg.hash_mb))
        changed = {k: v for k, v in wanted.items() if self._engine_options.get(k) != v}
        if changed:
            self._engine.configure(changed)
            self._engine_options.update(changed)
        return self._engine

    def _run_stockfish(self, gen: int, cancel: threading.Event, fen: str, cfg: EngineConfig, path: str) -> None:
        board = chess.Board(fen)
        limit = chess.engine.Limit(
            depth=max(1, cfg.depth),
            time=max(0.1, cfg.movetime_ms / 1000.0),
        )
        multipv = max(1, min(cfg.multipv, board.legal_moves.count() or 1))
        lines: dict[int, dict] = {}
        last_emit = 0.0
        with self._engine_lock:
            if not self._active(gen, cancel):
                return
            for attempt in (1, 2):
                try:
                    engine = self._ensure_engine(path, cfg)
                    self._last_engine = self._engine_name
                    with engine.analysis(board, limit, multipv=multipv) as analysis:
                        with self._analysis_lock:
                            self._analysis = analysis
                        try:
                            if not self._active(gen, cancel):
                                analysis.stop()
                            for raw in analysis:
                                if not self._active(gen, cancel):
                                    analysis.stop()
                                    break
                                info = self._parse_info(raw, self._engine_name)
                                if info is None:
                                    continue
                                lines[info["multipv"]] = info
                                now = time.monotonic()
                                if now - last_emit >= 0.09:
                                    last_emit = now
                                    payload = self._payload(lines, fen)
                                    if payload:
                                        self.info.emit(payload)
                        finally:
                            with self._analysis_lock:
                                self._analysis = None
                    break
                except (chess.engine.EngineTerminatedError, chess.engine.EngineError, OSError):
                    # The process died or misbehaved; start a fresh one once.
                    self._close_engine()
                    if attempt == 2 or not self._active(gen, cancel):
                        raise
                    lines.clear()
        if not self._active(gen, cancel):
            return
        payload = self._payload(lines, fen)
        if payload is None:
            raise RuntimeError("Stockfish returned no analysis")
        payload["final"] = True
        self.finished.emit(payload)

    @staticmethod
    def _parse_info(raw: dict, engine_name: str) -> Optional[dict]:
        pv = raw.get("pv") or []
        if not pv:
            return None
        score = raw.get("score")
        cp = None
        mate = None
        if score is not None:
            white = score.white()
            if white.is_mate():
                mate = white.mate()
            else:
                cp = white.score()
        return {
            "multipv": int(raw.get("multipv", 1)),
            "best_move": pv[0].uci(),
            "score_cp": cp,
            "mate": mate,
            "depth": int(raw.get("depth", 0)),
            "seldepth": int(raw.get("seldepth", raw.get("depth", 0))),
            "nodes": int(raw.get("nodes", 0)),
            "pv": [m.uci() for m in pv],
            "engine": engine_name,
            "final": False,
        }

    @staticmethod
    def _payload(lines: dict[int, dict], fen: str) -> Optional[dict]:
        if not lines:
            return None
        ordered = [lines[i] for i in sorted(lines)]
        top = dict(ordered[0])
        top["lines"] = ordered
        top["final"] = False
        top["fen"] = fen
        return top

    # ---- built-in -------------------------------------------------------
    def _run_builtin(self, gen: int, cancel: threading.Event, fen: str, cfg: EngineConfig) -> None:
        self._last_engine = "Built-in engine"
        last: dict = {}

        def callback(info: dict) -> None:
            nonlocal last
            if not self._active(gen, cancel):
                return
            last = dict(info)
            payload = dict(info)
            payload["engine"] = "Built-in engine"
            payload["multipv"] = 1
            payload["lines"] = [dict(line) for line in info.get("lines") or [info]]
            payload["final"] = False
            payload["fen"] = fen
            self.info.emit(payload)

        result = builtin_engine.analyze(
            fen,
            max(1, cfg.builtin_depth),
            cfg.builtin_movetime_ms,
            cancel,
            callback,
            max(1, min(3, cfg.multipv)),
        )
        if not self._active(gen, cancel):
            return
        result = dict(result)
        # Prefer the deepest completed iteration if the final call timed out.
        if last.get("best_move") and int(result.get("depth", 0) or 0) < int(last.get("depth", 0) or 0):
            for key in ("best_move", "score_cp", "mate", "depth", "pv", "lines"):
                if key in last:
                    result[key] = last.get(key)
        if not result.get("best_move"):
            raise RuntimeError("No legal move found")
        result["engine"] = "Built-in engine"
        result["multipv"] = 1
        lines = result.get("lines") or []
        if not lines or lines[0].get("best_move") != result["best_move"]:
            lines = [dict(result)]
        result["lines"] = [dict(line) for line in lines]
        result["final"] = True
        result["fen"] = fen
        self.finished.emit(result)
