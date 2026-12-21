# -*- coding: utf-8 -*-
"""平台风格注册表（单一事实源）

- 各平台写作风格 + 提示词指令；弱风格平台通过 parent 继承（如 博客园→知乎、百家号→头条号）
- 供：生成链路注入 / 批量多风格 / 无人值守下拉 / 文章与模板归类
"""


class StyleEntry(dict):
    def __getitem__(self, k):
        return dict.get(self, k)


STYLES = {
    "微信公众号": {
        "name": "微信公众号",
        "parent": None,
        "group": "长文",
        "prompt": (
            "微信公众号长文风格：总-分-总结构，小标题用「01/02/03」编号分节；"
            "每段不超过4行，多换行；语言亲和但有信息密度；开头3句内抛出核心冲突或痛点；"
            "结尾自然收束并引导在看/转发。"
        ),
    },
    "小红书": {
        "name": "小红书",
        "parent": None,
        "group": "笔记",
        "prompt": (
            "小红书笔记风格：标题带1-2个emoji且吸睛；正文口语化像闺蜜聊天，多用短句和换行；"
            "适当emoji点缀但不过量；内容条理化（用「✅」「❗」等符号列要点）；"
            "结尾加3-6个相关话题标签（#格式）。全文控制在800字内。"
        ),
    },
    "微博": {
        "name": "微博",
        "parent": None,
        "group": "短文",
        "prompt": (
            "微博风格：开头第一句必须抓眼球；正文≤800字，信息紧凑；"
            "正文中自然嵌入2-3个 #话题#；观点鲜明、带一点态度；结尾抛互动提问引导评论。"
        ),
    },
    "头条号": {
        "name": "头条号",
        "parent": None,
        "group": "长文",
        "prompt": (
            "今日头条文章风格：标题信息量大（含数字更佳）；正文逻辑清晰、小标题分段；"
            "事实与观点分开陈述；多用具体案例和数据；结尾总结提炼可执行的行动点。"
        ),
    },
    "知乎": {
        "name": "知乎",
        "parent": None,
        "group": "问答",
        "prompt": (
            "知乎答主风格：理性专业、先给结论再展开论证；有逻辑链（first/then/therefore的中文表达）；"
            "适当引用数据、文献或亲身经历增加可信度；语言克制不煽情；可用「先说结论：」开头。"
        ),
    },
    "CSDN": {
        "name": "CSDN",
        "parent": "知乎",
        "group": "技术",
        "prompt": (
            "CSDN技术博客风格：面向开发者；结构步骤化（环境/步骤1/步骤2/踩坑/总结）；"
            "代码块用markdown代码围栏标注语言；命令和配置项用行内代码标注；"
            "重操作可复现性，少抒情。"
        ),
    },
    "博客园": {
        "name": "博客园",
        "parent": "知乎",
        "group": "技术",
        "prompt": (
            "博客园技术随笔风格：技术深度与可读性平衡；可带一点个人实践叙事；"
            "代码块规范标注；结尾可附参考链接。"
        ),
    },
    "百家号": {
        "name": "百家号",
        "parent": "头条号",
        "group": "长文",
        "prompt": (
            "百家号风格：与头条号一致的信息流长文风格，标题避免夸张党，"
            "内容合规措辞稳健。"
        ),
    },
}

# 发布能力映射（自动发布已打通的平台）
AUTO_PUBLISH = ("小红书", "今日头条")


def effective_key(key: str) -> str:
    """解析弱风格继承：返回最终生效的风格 key"""
    seen = set()
    while key in STYLES and STYLES[key].get("parent") and key not in seen:
        seen.add(key)
        key = STYLES[key]["parent"]
    return key


def prompt_for(key: str) -> str:
    """风格提示词（继承合并：父风格指令 + 自身差异指令）"""
    if key not in STYLES:
        return ""
    chain = [key]
    while STYLES[chain[-1]].get("parent") and STYLES[chain[-1]]["parent"] in STYLES:
        chain.append(STYLES[chain[-1]]["parent"])
    parts = []
    for k in reversed(chain):  # 父风格在前
        parts.append(STYLES[k]["prompt"])
    return " ".join(parts)


def choices(logged_platforms=None) -> list:
    """下拉/多选用选项列表：系统支持的全部风格，标注发布支持与登录状态"""
    logged_platforms = logged_platforms or []
    out = []
    for key, s in STYLES.items():
        out.append(
            {
                "key": key,
                "name": s["name"],
                "group": s["group"],
                "inherited_from": s.get("parent"),
                "publish_ok": key in AUTO_PUBLISH or effective_key(key) in ("微信公众号",),
                "logged_in": key in logged_platforms,
            }
        )
    # 已登录/支持发布的排前
    out.sort(key=lambda x: (not x["logged_in"], not x["publish_ok"], x["name"]))
    return out


def keys() -> list:
    return list(STYLES.keys())
