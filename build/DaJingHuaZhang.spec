# -*- mode: python ; coding: utf-8 -*-
"""大鲸华章 PyInstaller 打包配置（one-dir）

- 不捆绑 playwright 浏览器（运行时用系统 Edge/Chrome）
- 数据：web 前端资源 / assets / knowledge
"""
import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))  # 项目根（launcher.py 所在）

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
    (os.path.join(ROOT, "src", "djwriter", "agents_official"), "src/djwriter/agents_official"),
    (os.path.join(ROOT, "src", "djwriter", "VERSION"), "src/djwriter"),
    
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

# pywebview 内嵌窗口（Windows: edgechromium/WebView2）
try:
    hiddenimports += collect_submodules("webview")
    datas += collect_data_files("webview")
    hiddenimports += ["pythonnet", "clr_loader", "clr", "bottle"]
    datas += collect_data_files("pythonnet")
    datas += collect_data_files("clr_loader")
except Exception:
    pass
# 新机 WebView2 运行时缺失时的静默安装引导器
datas.append((os.path.join(ROOT, "src", "djwriter", "assets", "webview2", "MicrosoftEdgeWebview2Setup.exe"), "webview2"))

# 托盘图标（关闭最小化到托盘）
try:
    hiddenimports += collect_submodules("pystray")
    datas += collect_data_files("pystray")
except Exception:
    pass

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
    name="DaJingHuaZhang",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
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
    name="DaJingHuaZhang",
)
