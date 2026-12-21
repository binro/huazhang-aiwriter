# -*- coding: utf-8 -*-
"""大鲸华章 桌面版启动器（PyInstaller 入口）

- freeze_support 必须最先调用（crew 多进程在冻结环境依赖它）
- 双击图标 → 闪屏立即反馈「正在启动」→ 服务就绪 → 内嵌 WebView2 主窗口
- 关闭窗口 → 最小化到右下角托盘（托盘左键恢复 / 菜单退出）
- WebView2 不可用时：自动静默安装捆绑引导器；仍失败回退旧行为（系统浏览器 + 控制小窗）
"""
import multiprocessing
import os
import subprocess
import sys
import threading
import time
import webbrowser

_port = 27020


def _res_path(rel: str) -> str:
    """冻结/开发双模式资源定位"""
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(sys.executable))
    if not os.path.exists(os.path.join(base, rel)):
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, rel)


def _pick_port() -> int:
    global _port
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a == "--port" and i + 1 < len(argv):
            try:
                _port = int(argv[i + 1])
            except ValueError:
                pass
    return _port


def _start_server(port: int):
    import uvicorn

    from src.djwriter.web.app import app

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True, name="uvicorn-server").start()
    return server


def _setup_stdout_log():
    """窗口模式（console=False）下 stdout/stderr 为 None，任何 print 都会炸线程"""
    global _logfh
    try:
        appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
        log_dir = os.path.join(appdata, "DaJingHuaZhang", "logs")
        os.makedirs(log_dir, exist_ok=True)
        _logfh = open(os.path.join(log_dir, "app_runtime.log"), "a", buffering=1, encoding="utf-8", errors="replace")
        if sys.stdout is None:
            sys.stdout = _logfh
        if sys.stderr is None:
            sys.stderr = _logfh
    except Exception:
        pass


_logfh = None


def _log(msg: str):
    line = "[launcher] " + msg
    try:
        print(line)
    except Exception:
        pass
    try:
        if _logfh:
            _logfh.write(line + "\n")
    except Exception:
        pass


def _webview2_runtime_ok() -> bool:
    try:
        import winreg

        keys = (
            r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
            r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
        )
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for path in keys:
                try:
                    winreg.OpenKey(root, path)
                    return True
                except OSError:
                    continue
        return False
    except Exception:
        return False


def _ensure_webview2() -> bool:
    """确保 WebView2 运行时可用；缺失时用捆绑引导器静默安装"""
    if _webview2_runtime_ok():
        return True
    boot = _res_path(os.path.join("webview2", "MicrosoftEdgeWebview2Setup.exe"))
    if os.path.exists(boot):
        _log("WebView2 缺失，静默安装引导器…")
        try:
            subprocess.run(
                [boot, "/silent", "/install"],
                timeout=300,
                creationflags=0x08000000,
                check=False,
            )
        except Exception as e:
            _log("引导器安装异常: %s" % e)
    return _webview2_runtime_ok()


def _quit_app(server) -> None:
    try:
        server.should_exit = True
    except Exception:
        pass
    time.sleep(0.4)
    os._exit(0)


def _splash(text: str):
    """无边框置顶闪屏（启动反馈）"""
    import tkinter as tk

    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    w, h = 340, 156
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry("%dx%d+%d+%d" % (w, h, (sw - w) // 2, (sh - h) // 2))
    root.configure(bg="#1a73e8")
    try:
        root.iconbitmap(default=_res_path(os.path.join("src", "djwriter", "assets", "UI", "icon.ico")))
    except Exception:
        pass
    tk.Label(root, text="🐳 大鲸华章", font=("Microsoft YaHei", 20, "bold"), bg="#1a73e8", fg="white").pack(pady=(36, 4))
    lbl = tk.Label(root, text=text, font=("Microsoft YaHei", 10), bg="#1a73e8", fg="#dbe7ff")
    lbl.pack()
    root.update()
    return root, lbl


def _wait_health_with_splash(port: int, splash, splash_lbl, timeout_s: int = 45) -> bool:
    """健康检查 + 闪屏动画（单线程 tkinter 用 update 喂事件）"""
    import urllib.request

    url = "http://127.0.0.1:%d/health" % port
    deadline = time.time() + timeout_s
    dots = 0
    while time.time() < deadline:
        try:
            urllib.request.urlopen(url, timeout=2)
            return True
        except Exception:
            dots = (dots % 3) + 1
            try:
                splash_lbl.config(text="正在启动服务" + "." * dots)
                splash.update()
            except Exception:
                pass
            time.sleep(0.4)
    return False


def _setup_tray(window, server) -> bool:
    """托盘：关闭窗口→隐藏；左键→恢复；菜单：打开界面/退出。失败返回 False（退回直接退出）"""
    try:
        import pystray
        from PIL import Image

        image = Image.open(_res_path(os.path.join("src", "djwriter", "assets", "UI", "icon.ico")))

        def on_open(icon=None, item=None):
            try:
                window.show()
            except Exception:
                pass

        def on_quit(icon=None, item=None):
            try:
                icon.stop()
            except Exception:
                pass
            _quit_app(server)

        def on_closing():
            # 返回 False 取消关闭 → 隐藏到托盘
            try:
                window.hide()
            except Exception:
                return True
            _log("窗口已隐藏到托盘")
            return False

        menu = pystray.Menu(
            pystray.MenuItem("打开界面", on_open, default=True),
            pystray.MenuItem("退出", on_quit),
        )
        icon = pystray.Icon("DaJingHuaZhang", image, "大鲸华章", menu)
        threading.Thread(target=icon.run, daemon=True, name="tray-icon").start()
        window.events.closing += on_closing
        _log("托盘已启用")
        return True
    except Exception as e:
        _log("托盘初始化失败（关闭将直接退出）: %s" % e)
        return False


def _fallback_gui(url: str, server) -> None:
    """回退旧行为：系统浏览器 + 控制小窗"""
    _log("回退系统浏览器模式")
    webbrowser.open(url)
    import tkinter as tk

    root = tk.Tk()
    root.title("大鲸华章")
    root.geometry("380x190")
    root.resizable(False, False)
    try:
        root.iconbitmap(default=_res_path(os.path.join("src", "djwriter", "assets", "UI", "icon.ico")))
    except Exception:
        pass

    tk.Label(root, text="大鲸华章 · 智能内容创作平台", font=("Microsoft YaHei", 13, "bold")).pack(pady=(18, 2))
    tk.Label(root, text=f"本机服务 http://127.0.0.1:{_port}", font=("Microsoft YaHei", 9), fg="#6b7280").pack()
    tk.Label(root, text="界面已在浏览器打开（内嵌窗口不可用）", font=("Microsoft YaHei", 9), fg="#27ae60").pack(pady=(2, 10))

    def open_ui():
        webbrowser.open(url)

    btns = tk.Frame(root)
    btns.pack()
    tk.Button(btns, text="打开界面", width=12, command=open_ui, font=("Microsoft YaHei", 10)).pack(side="left", padx=8)
    tk.Button(btns, text="退出", width=12, command=lambda: _quit_app(server), font=("Microsoft YaHei", 10)).pack(side="left", padx=8)

    root.protocol("WM_DELETE_WINDOW", lambda: _quit_app(server))
    root.mainloop()
    _quit_app(server)


def main():
    # 必须最先调用：crew 子进程（multiprocessing spawn）依赖
    multiprocessing.freeze_support()
    os.environ.setdefault("OTEL_SDK_DISABLED", "true")
    os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
    _setup_stdout_log()

    # 0) 待升级任务：先于一切同步执行（静默安装完成后才继续正常启动）
    try:
        from src.djwriter.core import updater as _upd

        _flag = _upd.DL_DIR / "upgrade-next-startup.json"
        if _flag.exists():
            _splash0, _splash0_lbl = _splash("正在升级到新版本…")
            try:
                _r = _upd.pending_startup_upgrade()
                _log("下次启动升级执行: %s" % _r)
            finally:
                try:
                    _splash0.destroy()
                except Exception:
                    pass
    except Exception as _e:
        _log("待升级检查异常: %s" % _e)

    port = _pick_port()
    url = f"http://127.0.0.1:{port}"

    # 1) 闪屏立即反馈（双击图标后第一眼就有响应）
    try:
        splash, splash_lbl = _splash("正在启动服务…")
    except Exception:
        splash = splash_lbl = None

    # 2) 起服务 + 健康检查（闪屏动画同步刷新）
    server = _start_server(port)
    ok = _wait_health_with_splash(port, splash, splash_lbl) if splash else _wait_health_plain(port)
    if not ok:
        _log("服务健康检查失败")
        try:
            if splash:
                splash.destroy()
        except Exception:
            pass
        try:
            import tkinter.messagebox as mb
            import tkinter as tk

            _r = tk.Tk()
            _r.withdraw()
            mb.showerror("大鲸华章", "本地服务启动失败，请重启程序；若反复出现请联系客服。")
        except Exception:
            pass
        _quit_app(server)
        return

    # 3) 收起闪屏 → 打开内嵌主窗口
    try:
        if splash:
            splash_lbl.config(text="启动完成，正在打开界面…")
            splash.update()
            time.sleep(0.3)
            splash.destroy()
    except Exception:
        pass

    try:
        import webview

        if not _ensure_webview2():
            raise RuntimeError("WebView2 运行时不可用且引导安装失败")

        window = webview.create_window(
            "大鲸华章 · 智能内容创作平台",
            url,
            width=1360,
            height=860,
            min_size=(1080, 680),
            background_color="#f5f6fa",
        )
        window.events.closed += lambda: _quit_app(server)
        _setup_tray(window, server)
        _log("窗口模式: pywebview/edgechromium port=%d" % port)
        webview.start(gui="edgechromium")
        _log("窗口已关闭")
        _quit_app(server)
        return
    except Exception as e:
        _log("内嵌窗口不可用: %s" % e)

    _fallback_gui(url, server)


def _wait_health_plain(port: int, timeout_s: int = 45) -> bool:
    import urllib.request

    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/health" % port, timeout=2)
            return True
        except Exception:
            time.sleep(0.5)
    return False


if __name__ == "__main__":
    main()
