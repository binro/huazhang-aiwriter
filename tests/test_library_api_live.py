# -*- coding: utf-8 -*-
"""M1 API 自测：收藏/分类/素材 CRUD"""
import json
import sys
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
B = "http://127.0.0.1:27020"


def call(method, path, body=None):
    req = urllib.request.Request(B + path, method=method)
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, data=data, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


# 1) 拿第一篇文章
arts = call("GET", "/api/library/articles?tab=all")["data"]
assert arts, "no articles"
p = arts[0]["path"]
print("target:", arts[0]["title"])

# 2) 收藏
r = call("POST", "/api/library/favorite", {"path": p, "favorite": True})
print("favorite:", r)
fav_list = call("GET", "/api/library/articles?tab=favorites")["data"]
assert any(a["path"] == p for a in fav_list), "favorite not in favorites tab"
print("favorites tab OK, count =", len(fav_list))

# 3) 分类
r = call("PUT", "/api/library/category", {"path": p, "category": "科技数码"})
cats = call("GET", "/api/library/categories")["data"]
print("categories:", cats)
assert "科技数码" in cats
arts2 = call("GET", "/api/library/articles?tab=all&category=科技数码")["data"]
assert any(a["path"] == p for a in arts2)
print("category filter OK")

# 4) 素材 CRUD
mid = call("POST", "/api/library/materials", {
    "title": "测试素材", "content": "好的开头是成功的一半：先抛反常识结论。",
    "tags": "开头,钩子",
})["id"]
print("material added id =", mid)
mats = call("GET", "/api/library/materials?q=钩子")["data"]
assert any(m["id"] == mid for m in mats), "material search miss"
call("PUT", f"/api/library/materials/{mid}", {
    "title": "测试素材(改)", "content": "更新后的素材内容。", "tags": "测试",
})
mats2 = call("GET", "/api/library/materials?q=更新后")["data"]
assert any(m["id"] == mid for m in mats2)
call("DELETE", f"/api/library/materials/{mid}")
mats3 = call("GET", "/api/library/materials")["data"]
assert not any(m["id"] == mid for m in mats3)
print("material CRUD OK")

# 5) 取消收藏恢复
call("POST", "/api/library/favorite", {"path": p, "favorite": False})
print("unfavorite OK")

print("ALL M1 API TESTS PASSED")
