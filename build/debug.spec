# -*- mode: python ; coding: utf-8 -*-
"""澶ч哺鍗庣珷 PyInstaller 鎵撳寘閰嶇疆锛坥ne-dir锛?
- 涓嶆崋缁?playwright 娴忚鍣紙杩愯鏃剁敤绯荤粺 Edge/Chrome锛?- 鏁版嵁锛歸eb 鍓嶇璧勬簮 / assets / knowledge / LICENSE / NOTICE锛堢増鏉冩枃浠跺繀椤婚殢鍖呭垎鍙戯級
"""
import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))  # 椤圭洰鏍癸紙launcher.py 鎵€鍦級

hiddenimports = []
for pkg in (
    "uvicorn",
    "litellm",
    "crewai",
    "crewai_tools",
    "apscheduler",
    "playwright",
    "websockets",
    "anyio",
    "djwriter",
    "jaraco",
):
    try:
        hiddenimports += collect_submodules(pkg)
    except Exception:
        pass

hiddenimports += [
    "src.djwriter.web.app",
    "src.djwriter.crew_main",
    "src.djwriter.core.batch_manager",
    "src.djwriter.core.unattended",
    "src.djwriter.core.article_images",
    "src.djwriter.core.blacklist",
    "src.djwriter.core.publisher",
    "src.djwriter.core.radar",
    "src.djwriter.core.topic_suggest",
    "src.djwriter.core.paste_pack",
    "src.djwriter.core.deai",
    "src.djwriter.core.dashboard",
    "src.djwriter.core.llm_client",
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.protocols.websockets.wsproto_impl",
    "uvicorn.lifespan.on",
    "multiprocessing",
    "multiprocessing.spawn",
    "multiprocessing.resource_tracker",
    "tomlkit",
    "markdown",
    "bs4",
    "yaml",
    "requests",
    "PIL._tkinter_finder",
    "jaraco.text",
    "jaraco.functools",
    "jaraco.context",
    "more_itertools",
    "packaging",
    "platformdirs",
]

datas = [
    (os.path.join(ROOT, "src", "djwriter", "web"), "web"),
    (os.path.join(ROOT, "src", "djwriter", "web"), "src/djwriter/web"),
    (os.path.join(ROOT, "src", "djwriter", "assets"), "src/djwriter/assets"),
    (os.path.join(ROOT, "LICENSE"), "."),
    (os.path.join(ROOT, "NOTICE"), "."),
    (os.path.join(ROOT, "README.md"), "."),
]
if os.path.exists(os.path.join(ROOT, "src", "djwriter", "knowledge", "templates")):
    datas.append((os.path.join(ROOT, "src", "djwriter", "knowledge", "templates"), "templates"))
    datas.append((os.path.join(ROOT, "src", "djwriter", "knowledge"), "src/djwriter/knowledge"))

datas += collect_data_files("playwright")
datas += collect_data_files("litellm", include_py_files=False)
try:
    datas += collect_data_files("crewai")
    datas += collect_data_files("crewai_tools")
except Exception:
    pass
hiddenimports += collect_submodules("tiktoken_ext")
datas += collect_data_files("tiktoken_ext")

a = Analysis(
    [os.path.join(ROOT, "launcher.py")],
    pathex=[ROOT, os.path.join(SPECPATH, "stubs")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "torch",
        "torchvision",
        "matplotlib",
        "jupyter",
        "pytest",
        "aiforge_gui",
        "aiforge_web",
        "pkg_resources",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="DaJingHuaZhangDebug",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    icon=os.path.join(ROOT, "src", "djwriter", "assets", "UI", "icon.ico"),
    version=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="DaJingHuaZhangDebug",
)
