# -*- coding: utf-8 -*-
"""授权模块：19位订单号密钥 + 机器码 + 启动/每日验证 + 断网宽限"""
import hashlib
import json
import os
import re
import subprocess
import threading
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from src.djwriter.utils.path_manager import PathManager

BACKEND = os.environ.get("DJ_BACKEND", "https://backend.example.com/dj-api")
LICENSE_FILE = PathManager.get_config_dir() / "license.dat"
_LICENSE_FILE_LEGACY = PathManager.get_article_dir() / "license.dat"  # 旧版位置（文章目录，易被误删）：首次迁移
VERIFY_INTERVAL = 24 * 3600  # 使用中每天验证一次
GRACE_SECONDS = 3600  # 验证失败宽限1小时
_state = {"licensed": None, "expire_at": "", "msg": "", "last_ok": 0.0, "checking": False}
_MACHINE_ID_CACHE = {"id": None}
_MACHINE_ID_CACHE_FILE = PathManager.get_config_dir() / "machine_id.cache"  # 硬件指纹磁盘缓存（仅权威源成功时写入）


def _read_mid_cache() -> str:
    try:
        v = (_MACHINE_ID_CACHE_FILE.read_text(encoding="utf-8") or "").strip()
        return v if len(v) == 32 else ""
    except Exception:
        return ""


def _write_mid_cache(mid: str) -> None:
    try:
        _MACHINE_ID_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _MACHINE_ID_CACHE_FILE.write_text(mid, encoding="utf-8")
    except Exception:
        pass


def _wmic_or_cim(args_wmic: list, ps_expr: str) -> str:
    """wmic 优先（Win10 全系快），失败/超时/无输出回退 PowerShell CIM（Win11 24H2+ 无 wmic）。
    子进程显式关 stdin/stderr，避免无控制台会话下挂死。均失败返回空"""
    for runner, timeout_s in (
        (lambda: subprocess.run(
            args_wmic, capture_output=True, timeout=6,
            stdin=subprocess.DEVNULL, creationflags=0x08000000,
        ), 6),
        (lambda: subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_expr], capture_output=True, timeout=8,
            stdin=subprocess.DEVNULL, creationflags=0x08000000,
        ), 8),
    ):
        try:
            out = runner().stdout.decode("utf-8", errors="replace")
            lines = [l.strip() for l in out.splitlines() if l.strip()]
            lines = [l for l in lines if not re.match(r"^[A-Za-z]+\s*$", l)]  # 去掉表头行
            if lines:
                return lines[0]
        except Exception:
            continue
    return ""


def _machine_guid() -> str:
    """注册表 MachineGuid（Win 全系必存在，无子进程、毫秒级）——双失败时的保底指纹源"""
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography"
        ) as k:
            v, _ = winreg.QueryValueEx(k, "MachineGuid")
            return str(v)
    except Exception:
        return ""


def machine_id() -> str:
    """硬件指纹（CPU+主板序列号/机器UUID hash，Windows）。公式不变（保已绑定密钥兼容），采集三级稳：
    进程内缓存 → 磁盘缓存（权威源算过后即存，无控制台会话/守护场景秒回）→
    wmic→CIM→注册表 MachineGuid 兜底（杜绝多机共享 unknown 指纹）"""
    if _MACHINE_ID_CACHE["id"]:
        return _MACHINE_ID_CACHE["id"]
    cached = _read_mid_cache()
    if cached:
        _MACHINE_ID_CACHE["id"] = cached
        return cached
    uuid_line = _wmic_or_cim(
        ["wmic", "csproduct", "get", "uuid"], "(Get-CimInstance Win32_ComputerSystemProduct).UUID"
    )
    cpu_line = _wmic_or_cim(
        ["wmic", "cpu", "get", "ProcessorId"], "(Get-CimInstance Win32_Processor).ProcessorId"
    )
    authoritative = bool(uuid_line and cpu_line)  # 仅双权威源齐全才写磁盘缓存
    if not uuid_line or not cpu_line:
        guid = _machine_guid()
        if guid:
            # 保底源：只有原双查询都拿不到时才启用（此前这类机器会退化为共享 unknown 指纹）
            if not uuid_line:
                uuid_line = f"MACHINEGUID-{guid}"
            if not cpu_line:
                cpu_line = f"MACHINEGUID-{guid}"
    uuid_line = uuid_line or "unknown"
    cpu_line = cpu_line or "unknown"
    raw = f"{uuid_line}|{cpu_line}|dajinghuazhang"
    mid = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    if authoritative:
        _write_mid_cache(mid)
    _MACHINE_ID_CACHE["id"] = mid
    return mid


def _save_cache(data: dict):
    """本地缓存（轻混淆存储，写配置目录+原子替换；旧位置文件一次性迁移）"""
    try:
        try:
            LICENSE_FILE.parent.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        if not LICENSE_FILE.exists() and _LICENSE_FILE_LEGACY.exists():
            try:
                LICENSE_FILE.write_text(_LICENSE_FILE_LEGACY.read_text(encoding="utf-8"), encoding="utf-8")
            except Exception:
                pass
        raw = json.dumps(data, ensure_ascii=False)
        xored = "".join(chr(ord(c) ^ 0x5A) for c in raw)
        tmp = LICENSE_FILE.with_suffix(".dat.tmp")
        tmp.write_text(xored, encoding="utf-8")
        os.replace(tmp, LICENSE_FILE)
    except Exception:
        pass


def _load_cache() -> dict:
    try:
        xored = ""
        if LICENSE_FILE.exists():
            xored = LICENSE_FILE.read_text(encoding="utf-8")
        elif _LICENSE_FILE_LEGACY.exists():
            xored = _LICENSE_FILE_LEGACY.read_text(encoding="utf-8")
        if not xored:
            return {}
        raw = "".join(chr(ord(c) ^ 0x5A) for c in xored)
        return json.loads(raw)
    except Exception:
        return {}


def cached_key() -> str:
    return (_load_cache().get("key") or "").strip()


def activate(key: str) -> dict:
    """激活/手动验证：调后台 + 写缓存"""
    result = _verify_remote(key)
    if result.get("valid"):
        _save_cache({"key": key, "expire_at": result.get("expire_at", ""), "last_ok": time.time()})
        _state.update({"licensed": True, "expire_at": result.get("expire_at", ""), "msg": "验证通过", "last_ok": time.time()})
    else:
        _state.update({"licensed": False, "msg": result.get("msg", "验证失败")})
    return result


def _os_info() -> str:
    """操作系统描述（后台登记用）"""
    try:
        import platform

        return ("%s %s (%s) %s" % (platform.system(), platform.release(), platform.version(), platform.architecture()[0]))[:80]
    except Exception:
        return "Windows"


_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # 授权请求强制直连，不受系统代理影响


def _verify_remote(key: str) -> dict:
    """调云端验证（直连）"""
    try:
        req = urllib.request.Request(
            BACKEND + "/api/license/verify",
            data=json.dumps(
                {"key": key, "machine_id": machine_id(), "app_ver": _app_ver(), "os_info": _os_info()}
            ).encode("utf-8"),
            method="POST",
        )
        req.add_header("Content-Type", "application/json")
        with _DIRECT_OPENER.open(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return {"valid": False, "msg": f"网络异常: {str(e)[:60]}", "code": "NETWORK"}


def _heartbeat() -> dict:
    """轻量在位检查：被顶替/被踢出时立即下线（网络异常不动作，由宽限逻辑兜底）"""
    key = cached_key()
    if not key:
        return {"ok": False, "code": "NO_KEY"}
    try:
        req = urllib.request.Request(
            BACKEND + "/api/license/heartbeat",
            data=json.dumps(
                {"key": key, "machine_id": machine_id(), "app_ver": _app_ver(), "os_info": _os_info()}
            ).encode("utf-8"),
            method="POST",
        )
        req.add_header("Content-Type", "application/json")
        with _DIRECT_OPENER.open(req, timeout=12) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return {"ok": False, "code": "NETWORK", "msg": str(e)[:60]}


def _app_ver() -> str:
    try:
        from src.djwriter.config.version import get_version  # noqa

        return get_version()
    except Exception:
        try:
            vfile = Path(__file__).resolve().parents[1] / "VERSION"
            return vfile.read_text(encoding="utf-8").strip()
        except Exception:
            return "dev"


def check_now() -> dict:
    """立即验证（启动/轮询）"""
    key = cached_key()
    if not key:
        return {"licensed": False, "msg": "尚未激活", "need_activate": True}
    result = _verify_remote(key)
    now = time.time()
    if result.get("valid"):
        _save_cache({"key": key, "expire_at": result.get("expire_at", ""), "last_ok": now})
        _state.update({"licensed": True, "expire_at": result.get("expire_at", ""), "msg": "验证通过", "last_ok": now})
        return {"licensed": True, "expire_at": result.get("expire_at", ""), "msg": "验证通过"}
    # 验证失败：断网宽限逻辑
    cache = _load_cache()
    last_ok = cache.get("last_ok", 0)
    if result.get("code") == "NETWORK" and now - last_ok < GRACE_SECONDS:
        _state.update({"licensed": True, "msg": "网络异常，宽限期内可继续使用", "grace": True})
        return {"licensed": True, "msg": "网络异常，宽限期内可继续使用", "grace": True}
    # 明确失败（过期/禁用/不存在）或宽限已过
    _state.update({"licensed": False, "msg": result.get("msg", "验证失败")})
    return {"licensed": False, "msg": result.get("msg", "验证失败，请联系客服"), "code": result.get("code")}


def start_background_verify(on_result=None):
    """启动验证 + 心跳（每10分钟在位检查：被顶替/踢出立即下线）+ 每日全量验证（后台线程）"""

    def _loop():
        r = check_now()
        if on_result:
            try:
                on_result(r)
            except Exception:
                pass
        while True:
            time.sleep(600)  # 10 分钟心跳
            hb = _heartbeat()
            if hb.get("ok"):
                _state["last_ok"] = time.time()
                if _state.get("licensed") is not True:
                    # 心跳恢复（如被解除踢出后重新接管）
                    _state.update({"licensed": True, "msg": "验证通过", "grace": False})
                    if on_result:
                        try:
                            on_result({"licensed": True, "msg": "验证通过"})
                        except Exception:
                            pass
                continue
            code = hb.get("code", "")
            if code in ("KICKED", "BANNED", "DISABLED", "EXPIRED", "NOT_FOUND") and _state.get("licensed") is not False:
                _state.update({"licensed": False, "msg": hb.get("msg") or "密钥已在其他设备登录，本机已下线"})
                if on_result:
                    try:
                        on_result({"licensed": False, "msg": _state["msg"], "code": code})
                    except Exception:
                        pass
            # NETWORK / 其它异常：不动状态，宽限逻辑兜底；到时仍触发每日全量验证
            if time.time() - float(_state.get("last_ok") or 0) >= VERIFY_INTERVAL:
                r = check_now()
                if on_result:
                    try:
                        on_result(r)
                    except Exception:
                        pass

    t = threading.Thread(target=_loop, daemon=True, name="license-verify")
    t.start()
    return t


def is_licensed() -> bool:
    """当前是否可用（供 API 快速查询）。
    状态未知（启动后台验证未完成）时信任本地缓存——
    验证结果会在数秒内由后台线程刷新，失败时前端会收到 checking→false 并弹出遮罩。"""
    state = _state.get("licensed")
    if state is not None:
        return bool(state)
    return bool(_load_cache().get("key"))


def license_info() -> dict:
    cache = _load_cache()
    state = _state.get("licensed")
    if state is None:
        # 启动后台验证未完成：有缓存则报 checking（前端显示验证中，不弹输入框）
        licensed = "checking" if cache.get("key") else False
    else:
        licensed = bool(state)
    return {
        "licensed": licensed,
        "key": (cache.get("key") or "")[-4:].rjust(len(cache.get("key") or ""), "*"),
        "expire_at": cache.get("expire_at", ""),
        "msg": _state.get("msg", ""),
        "grace": bool(_state.get("grace", False)),
        "app_ver": _app_ver(),
        "machine_id": machine_id(),
    }
