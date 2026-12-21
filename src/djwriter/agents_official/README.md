# 大鲸华章 · 风格 Skill 包（8 种写作风格）

> 版本 v1.0 · 2026-11-10
> 内容来源：《大鲸华章-文章风格与提示词库》（2026-11-07 确认版），提示词正文与之一致。
> 用途：直接落地到写作引擎（CrewAI 或自建），每个风格是声明式配置（提示词 + 参数），不含代码。

## 三层归属（重要）

**换平台不变的是底座，换风格不变的是渠道适配器，只有"怎么写"进风格 skill。**

- **底座层 `base/`**（全局各 1 份，勿按风格复制）：
  - `common_constraints.md` —— 公共约束段 + 变量表，拼接到每个 system prompt 末尾
  - `deai_rewriter.md` —— 去AI味深度改写器（后处理）+ 档位规则 + 质检
  - `image_pipeline.md` —— 母图生成 → 本地裁剪 → 本地叠字流水线 + 文生图模板
  - `channel_meta_generator.md` —— 渠道标题/摘要/话题生成器 + 发布前校验清单
- **风格层 `styles/`**：8 个 skill，只管"怎么写"
- **渠道层**：发布适配器，不在本包内（渠道注册表 image_spec / publish_meta 字段见风格库文档第 11/12 章）

## 目录结构

```text
大鲸华章-风格skills包/
├─ README.md
├─ base/
│  ├─ common_constraints.md
│  ├─ deai_rewriter.md
│  ├─ image_pipeline.md
│  └─ channel_meta_generator.md
└─ styles/
   ├─ wechat-deep/      公众号深度长文体（一期）
   ├─ news-flash/       资讯快评体（一期）
   ├─ zhihu-answer/     知乎专业回答体（一期）
   ├─ tech-blog/        技术博客体（一期）
   ├─ xhs-note/         小红书种草体（一期）
   ├─ weibo-short/      微博短文体（一期）
   ├─ smzdm-review/     好物测评体（二期，默认关闭）
   └─ deep-comment/     深度评论体（二期，默认关闭）
```

每个风格目录内固定 6 个文件：`SKILL.md`（说明）、`style.json`（元数据）、`system_prompt.md`（persona）、`task_template.md`（任务模板）、`qc_checklist.md`（质检项）、`image_profile.json`（配图策略）。

## 引擎组装顺序（每次生成）

1. **system prompt** = `styles/<id>/system_prompt.md` 全文 + `base/common_constraints.md` 公共约束段（注入 `{blacklist}`）；
2. **task prompt** = `styles/<id>/task_template.md` 注入 `{topic}` `{references}` `{materials}` `{word_min}` `{word_max}`；
3. 生成正文 →（开关开启时）**去AI味深度改写**：`base/deai_rewriter.md`，档位 = min(渠道档, 风格档)，用户可在创作页/批量生成/无人值守三处覆盖；
4. **质检** = `styles/<id>/qc_checklist.md` + 去AI味质检项，未命中触发一次重写；
5. **配图** = `styles/<id>/image_profile.json` + `base/image_pipeline.md`（母图 1–3 张 → 本地裁剪各渠道比例 → 本地叠字）；
6. **渠道元数据** = `base/channel_meta_generator.md`，按渠道注册表 publish_meta 产出标题/摘要/话题。

## CrewAI 映射

| 文件 | CrewAI 概念 |
| --- | --- |
| system_prompt.md | Agent 的 backstory / system prompt |
| task_template.md | Task 的 description |
| qc_checklist.md | reviewer agent 的检查项 |

## 批次与启用状态

- **一期（enabled=true）**：wechat-deep / news-flash / zhihu-answer / tech-blog / xhs-note / weibo-short
- **二期（enabled=false）**：smzdm-review / deep-comment
- ⚠️ 口径提醒：风格库把知乎、技术博客体列为一期风格，但现行规则总册中知乎/CSDN/博客园是二期渠道——建议风格随渠道就绪逐步开放分发，两个文档排期需回写统一。

## 风格 = 数据，不是代码

创作页"文章风格"下拉、无人值守风格下拉、模板管理，全部读 `style.json` 这一份数据——和渠道注册表同一治理思路。用户基于官方风格"另存为"的改版 = 模板管理里的风格实例，不改动官方 8 个 skill。
