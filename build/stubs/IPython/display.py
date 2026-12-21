# -*- coding: utf-8 -*-
"""IPython.display stub：满足 pyvis 冻结环境模块级 import"""


def display(*args, **kwargs):
    return None


class HTML(str):
    def __new__(cls, *args, **kwargs):
        return super().__new__(cls, args[0] if args else "")


class Javascript(str):
    def __new__(cls, *args, **kwargs):
        return super().__new__(cls, args[0] if args else "")


class IFrame:
    def __init__(self, src="", width=0, height=0, **kwargs):
        self.src = src
        self.width = width
        self.height = height

    def _repr_html_(self):
        return f"<iframe src='{self.src}'></iframe>"


class Image:
    def __init__(self, *args, **kwargs):
        pass


def clear_output(*args, **kwargs):
    return None
