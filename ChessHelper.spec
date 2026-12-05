# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller recipe for the portable single-file Chess Helper executable."""

import fnmatch
from pathlib import Path

ROOT = Path(SPECPATH)

# Bundled files the app never loads. Matched (case-insensitively) against the
# path inside the bundle. The app only imports QtCore/QtGui/QtWidgets, reads
# PNG/ICO images, uses cv2 for image processing only (no video), and does its
# HTTPS through requests + Python's own ssl.
DROP = [
    "cv2/opencv_videoio_ffmpeg*.dll",      # FFmpeg for cv2.VideoCapture (41 MB)
    "pyside6/opengl32sw.dll",              # software OpenGL fallback (21 MB)
    "pyside6/qt6quick*.dll",
    "pyside6/qt6qml*.dll",
    "pyside6/qt6pdf*.dll",
    "pyside6/qt6virtualkeyboard*.dll",
    "pyside6/qt6opengl*.dll",
    "pyside6/qt6network.dll",
    "pyside6/qt6svg*.dll",
    "pyside6/translations/*",              # Qt UI translations; the app is English-only
    "pyside6/plugins/platforms/qdirect2d.dll",
    "pyside6/plugins/platforms/qminimal.dll",
    "pyside6/plugins/platforminputcontexts/*",
    "pyside6/plugins/imageformats/q[!i]*.dll",  # keep qico (window icon); PNG is built in
    "pyside6/plugins/iconengines/*",
    "pyside6/plugins/tls/*",
    "pyside6/plugins/networkinformation/*",
    "pyside6/plugins/generic/*",
    "libcrypto-3-x64.dll",                 # second OpenSSL, only for Qt's TLS plugin
    "libssl-3-x64.dll",
]


def _keep(entry):
    name = entry[0].replace("\\", "/").lower()
    return not any(fnmatch.fnmatch(name, pattern) for pattern in DROP)


a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[(str(ROOT / "assets"), "assets")],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "PySide6.Qt3DAnimation",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DExtras",
        "PySide6.Qt3DInput",
        "PySide6.Qt3DLogic",
        "PySide6.Qt3DRender",
        "PySide6.QtBluetooth",
        "PySide6.QtCharts",
        "PySide6.QtDataVisualization",
        "PySide6.QtDesigner",
        "PySide6.QtHelp",
        "PySide6.QtLocation",
        "PySide6.QtMultimedia",
        "PySide6.QtMultimediaWidgets",
        "PySide6.QtNfc",
        "PySide6.QtPdf",
        "PySide6.QtPdfWidgets",
        "PySide6.QtPositioning",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "PySide6.QtQuick3D",
        "PySide6.QtQuickControls2",
        "PySide6.QtQuickWidgets",
        "PySide6.QtRemoteObjects",
        "PySide6.QtScxml",
        "PySide6.QtSensors",
        "PySide6.QtSerialPort",
        "PySide6.QtSpatialAudio",
        "PySide6.QtSql",
        "PySide6.QtStateMachine",
        "PySide6.QtTest",
        "PySide6.QtTextToSpeech",
        "PySide6.QtWebChannel",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineQuick",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebSockets",
        "PySide6.QtXml",
        "PySide6.QtNetwork",
        "PySide6.QtOpenGL",
        "PySide6.QtOpenGLWidgets",
        "PySide6.QtSvg",
        "PySide6.QtSvgWidgets",
        "PySide6.QtPrintSupport",
        "PySide6.QtConcurrent",
        "PySide6.QtDBus",
        # Optional extras that requests/urllib3 or other packages can pull in.
        "cryptography",
        "OpenSSL",
        "bcrypt",
        "yaml",
        "h2",
        "hpack",
        "hyperframe",
        "setuptools",
        "pkg_resources",
        "pydoc_data",
        "tkinter",
    ],
    noarchive=False,
    optimize=1,
)
a.binaries = [entry for entry in a.binaries if _keep(entry)]
a.datas = [entry for entry in a.datas if _keep(entry)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Chess Helper",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "icon.ico"),
    version=str(ROOT / "build" / "version_info.txt"),
)
