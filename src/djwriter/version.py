# -*- coding: UTF-8 -*-

try:
    from pathlib import Path as _Path

    _v = (_Path(__file__).resolve().parent / "VERSION").read_text(encoding="utf-8").strip()
except Exception:
    _v = ""
__version__ = _v or "2.0"
__author__ = "https://shop590395644.taobao.com/"


def get_version():
    return __version__


def get_author():
    return __author__


def get_version_with_prefix():
    return f"v{__version__}"
