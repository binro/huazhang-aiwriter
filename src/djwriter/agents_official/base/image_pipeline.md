# 底座层 · AI 配图流水线（一图多渠道）

> 归属：底座层，全局 1 份。对应风格库文档第 11.4 / 11.5 节。
> 每个风格 skill 的 image_profile.json 只声明"要几张、从哪来、用哪个模板"，裁剪与渲染全部走本流水线。

## 流水线

一篇文章只让文生图模型产出 **1–3 张母图**（高分辨率、无文字、主体居中、四周留白），渠道适配全部本地完成，不重复调用生图 API：

```text
母图（2048px 级，无文字，主体居中）
  ├─ 公众号：裁 2.35:1 → 中央安全区校验 → 本地叠加标题文字 → 900×383
  ├─ 小红书：裁 3:4 → 上下各留 10% → 本地叠加封面大字（≤10 字）→ 1080×1440
  ├─ 头条：裁 16:9 → 1175×667
  ├─ 百家号：裁 3:2 → 1200×800
  ├─ 知乎：裁 ≈2.46:1 → 690×280
  ├─ 微博：裁 16:9 → 关键内容压进 1000×400 安全区 → 1000×562
  └─ CSDN/博客园：缩放至宽 1080 直接内嵌
```

## 三条硬性规则

1. **封面文字一律本地渲染**（Pillow/Canvas 叠加），不让文生图模型生成文字——AI 生成中文字必出乱码；
2. **生图提示词必须带构图指令**：`no text, no watermark, subject centered, generous margin on all sides`，为后续裁剪留白；
3. **什么值得买等实拍导向平台不走 AI 图**，从素材库/用户上传取实拍图；AI 图仅用于公众号/知乎/头条等对插画宽容的平台。

## 文生图提示词模板（image_profile.json 的 prompt_template 字段引用这里的 key）

### cover_generic（封面母图 · 通用）

```text
{scene_description}, editorial illustration style, clean composition,
subject centered with generous negative space on all sides,
soft natural lighting, high detail, no text, no watermark, no logo,
suitable for cropping to multiple aspect ratios
```

### xhs_vertical（小红书封面母图 · 竖版构图）

```text
{scene_description}, lifestyle photography aesthetic, vertical composition,
main subject in the center 60% of frame, clean bright background,
ample empty space at top and bottom for title overlay,
no text, no watermark, no logo, photorealistic, 3:4
```

### tech_diagram（知乎/技术类示意图）

```text
{concept_description}, minimal flat design diagram, 2–3 colors on white background,
clear visual hierarchy, geometric shapes, no text, no letters, no watermark
```

> `{scene_description}` / `{concept_description}` 由写作引擎根据文章主题自动生成一句英文描述，**先过黑名单过滤**再送入生图 API——与公共约束段共用一份违禁词库。
