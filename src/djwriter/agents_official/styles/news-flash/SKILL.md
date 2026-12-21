---
name: style-news-flash
description: 资讯快评体——热点跟进，快、准、态度鲜明。主发头条号、百家号、微博长文。大鲸华章写作引擎风格 skill（一期，默认启用）。
---

# 风格 2 · 资讯快评体

- **ID**：news_flash ｜ **批次**：一期 · 默认启用
- **主发平台**：头条号、百家号、微博（头条文章）
- **篇幅**：800–1500 字
- **去AI味默认档位**：medium

## 风格规格

倒金字塔：结论先行 → 事实 recap → 三点快评 → 一句话收尾；适合热点 24 小时内跟进。

## 标题公式

`事件 + 锐评钩子`
例：误转1.98万被起诉：这钱必须还，但"怎么还"比"还不还"更值钱

## 文件组成

| 文件 | 用途 | 写作引擎映射 |
| --- | --- | --- |
| `style.json` | 风格元数据（名称/平台/篇幅/去AI味档位/启用状态） | styles 表一条记录，创作页/无人值守的风格下拉读此 |
| `system_prompt.md` | 风格灵魂（persona） | agent 的 backstory / system prompt；**末尾由底座拼接公共约束段** |
| `task_template.md` | 单篇任务模板（含变量） | task description，生成时注入变量 |
| `qc_checklist.md` | 本风格专属质检项 | reviewer agent 检查项，未命中触发一次重写 |
| `image_profile.json` | 配图策略声明 | 配图流水线读取，与渠道注册表 image_spec 联动 |

## 接入说明

- system prompt = `system_prompt.md` 全文 + 底座层公共约束段
- task prompt = `task_template.md` 注入变量；无素材库命中时 {materials} 置空
- 渠道标题改写（头条 ≤30 字等）由底座渠道元数据生成器负责
