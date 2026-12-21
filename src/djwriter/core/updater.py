# -*- coding: utf-8 -*-
"""静默升级：检查版本 → 后台下载安装包 → 提示重启升级 / 下次启动升级"""
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from src.djwriter.utils.path_manager import PathManager

BACKEND = os.environ.get("DJ_BACKEND", "https://backend.example.com/dj-api")
DL_DIR = PathManager.get_article_dir().parent / "update"
_state = {"checking": False, "available": None, "downloading": False, "progress": 0, "pkg_path": "", "error": ""}


def _app_ver() -> str:
    try:
        vfile = Path(__file__).resolve().parents[1] / "VERSION"
        return vfile.read_text(encoding="utf-8").strip()
    except Exception:
        return "dev"


def check_update() -> dict:
    """检查新版本"""
    if _state["checking"]:
        return {"checking": True}
    _state["checking"] = True
    try:
        import urllib.request

        with urllib.request.urlopen(BACKEND + f"/api/update/check?ver={_app_ver()}", timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if data.get("update"):
            _state["available"] = data
            return {"available": True, "latest": data.get("latest"), "current": _app_ver(), "changelog": data.get("changelog", ""), "force": data.get("force", False)}
        _state["available"] = None
        return {"available": False, "latest": data.get("latest", _app_ver()), "current": _app_ver()}
    except Exception as e:
        _state["error"] = str(e)[:80]
        return {"available": False, "current": _app_ver(), "error": str(e)[:80]}
    finally:
        _state["checking"] = False


def download_progress() -> dict:
    return {"downloading": _state["downloading"], "progress": _state["progress"], "pkg_path": _state["pkg_path"], "error": _state["error"]}


def start_download() -> dict:
    """后台静默下载升级包"""
    if _state["downloading"]:
        return {"status": "already_downloading"}
    info = _state.get("available")
    if not info:
        check = check_update()
        info = _state.get("available")
        if not info:
            return {"status": "no_update"}
    fname = info.get("url", "").rsplit("/", 1)[-1] or f"setup-{info.get('latest')}.exe"

    def _dl():
        _state["downloading"] = True
        _state["progress"] = 0
        _state["error"] = ""
        try:
            import urllib.request

            DL_DIR.mkdir(parents=True, exist_ok=True)
            dest = DL_DIR / fname
            url = BACKEND + info["url"].replace(BACKEND, "") if info["url"].startswith("http") else info["url"]
            url = BACKEND + "/api/update/download/" + fname
            req = urllib.request.Request(url)
            with urllib.request.urlopen(req, timeout=60) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                chunk = 256 * 1024
                done = 0
                with open(dest, "wb") as f:
                    while True:
                        blob = resp.read(chunk)
                        if not blob:
                            break
                        f.write(blob)
                        done += len(blob)
                        if total:
                            _state["progress"] = min(99, int(done * 100 / total))
            _state["progress"] = 100
            _state["pkg_path"] = str(dest)
            _state["total"] = int(total)
        except Exception as e:
            _state["error"] = str(e)[:100]
        finally:
            _state["downloading"] = False

    threading.Thread(target=_dl, daemon=True, name="update-download").start()
    return {"status": "downloading_started"}


def _install_dir() -> str:
    """当前安装目录（冻结版 exe 所在目录）"""
    return os.path.dirname(sys.executable)


def _write_upgrade_bat(pkg: str, install_dir: str) -> str:
    """升级编排（非管理员安装器无 Restart Manager，须显式杀进程）：
    taskkill 强杀应用 → 固定缓冲等文件锁释放 → 静默安装到当前目录 → 自动重启新版本。
    安装包先复制到纯 ASCII 路径（cmd 按 ANSI 解析 UTF-8 中文路径会乱码）；bat 以 GBK 写。"""
    import shutil

    bat = DL_DIR / "upgrade.bat"
    local_pkg = DL_DIR / "upgrade-pkg.exe"
    try:
        if os.path.abspath(pkg).lower() != os.path.abspath(str(local_pkg)).lower():
            shutil.copyfile(pkg, str(local_pkg))
        pkg = str(local_pkg)
    except Exception:
        pass
    q = chr(34)
    nl = chr(13) + chr(10)
    exe = install_dir + chr(92) + "DaJingHuaZhang.exe"
    lines = [
        "@echo off",
        "taskkill /IM DaJingHuaZhang.exe /F >nul 2>&1",
        "ping -n 4 127.0.0.1 >nul",
        q + pkg + q + " /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR=" + q + install_dir + q,
        "if exist " + q + exe + q + " start " + q + q + " " + q + exe + q,
        "del " + q + "%~f0" + q,
    ]
    try:
        with open(bat, "w", encoding="gbk", newline="") as _f:
            _f.write(nl.join(lines) + nl)
    except Exception:
        with open(bat, "w", encoding="ascii", errors="replace", newline="") as _f:
            _f.write(nl.join(lines) + nl)
    return str(bat)


def apply_upgrade() -> dict:
    """静默升级编排：校验包完整性 → 写升级脚本（杀进程/等退出/静默安装/自动重启新版本）→ 脱离运行"""
    pkg = _state.get("pkg_path")
    if not pkg or not Path(pkg).exists():
        return {"status": "error", "msg": "升级包未就绪，请重新下载"}
    # 包完整性校验：实际大小 == 下载时 Content-Length，且不小于 10MB
    size = Path(pkg).stat().st_size
    total = _state.get("total") or 0
    if total and size != int(total):
        return {"status": "error", "msg": "升级包不完整（%d/%d 字节），请重新下载" % (size, total)}
    if size < 10 * 1024 * 1024:
        return {"status": "error", "msg": "升级包异常（仅 %d 字节），请重新下载" % size}
    if not getattr(sys, "frozen", False):
        return {"status": "error", "msg": "开发模式不执行升级"}
    install_dir = _install_dir()
    if not install_dir:
        return {"status": "error", "msg": "无法定位安装目录"}
    try:
        bat = _write_upgrade_bat(pkg, install_dir)
        subprocess.Popen(
            ["cmd", "/c", bat],
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW,
            close_fds=True,
            cwd=str(DL_DIR),
        )
        # 延迟退出当前应用（bat 会先 taskkill，双保险）
        def _exit():
            time.sleep(2)
            os._exit(0)

        threading.Thread(target=_exit, daemon=True).start()
        return {"status": "upgrading", "msg": "正在升级，软件将自动关闭并在完成后重新打开新版本"}
    except Exception as e:
        return {"status": "error", "msg": str(e)[:100]}


def mark_next_startup() -> dict:
    """下次启动时升级：写标记文件，launcher 启动时检查执行"""
    pkg = _state.get("pkg_path")
    if not pkg or not Path(pkg).exists():
        return {"status": "error", "msg": "升级包未就绪"}
    try:
        flag = DL_DIR / "upgrade-next-startup.json"
        DL_DIR.mkdir(parents=True, exist_ok=True)
        flag.write_text(json.dumps({"pkg": pkg, "time": time.time()}), encoding="utf-8")
        return {"status": "success", "msg": "已设置：下次启动时自动升级"}
    except Exception as e:
        return {"status": "error", "msg": str(e)[:100]}


def pending_startup_upgrade() -> dict:
    """launcher 最早期调用（同步阻塞）：发现待升级标记 → 静默安装到当前目录 → 返回后继续正常启动"""
    try:
        flag = DL_DIR / "upgrade-next-startup.json"
        if not flag.exists():
            return {"pending": False}
        d = json.loads(flag.read_text(encoding="utf-8"))
        pkg = d.get("pkg", "")
        launched = False
        if pkg and Path(pkg).exists() and getattr(sys, "frozen", False):
            install_dir = _install_dir()
            subprocess.run(
                [pkg, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/DIR=" + install_dir],
                timeout=600,
                creationflags=subprocess.CREATE_NO_WINDOW,
                check=False,
            )
            launched = True
        flag.unlink()
        return {"pending": True, "launched": launched}
    except Exception as e:
        try:
            (DL_DIR / "upgrade-next-startup.json").unlink()
        except Exception:
            pass
        return {"pending": False, "error": str(e)[:80]}
