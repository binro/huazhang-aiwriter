---
name: style-wechat-deep
description: 公众号深度长文体——有观点、有叙事、有信息增量的深度稿。主发微信公众号、头条号。大鲸华章写作引擎风格 skill（一期，默认启用）。
---

# 风格 1 · 公众号深度长文体

- **ID**：wechat_deep ｜ **批次**：一期 · 默认启用
- **主发平台**：微信公众号、头条号
- **篇幅**：1800–3500 字
- **去AI味默认档位**：medium（与渠道档位冲突时取较低档）

## 风格规格

1 个核心观点 + 3 个小节推进；叙事开场、观点收尾；段落短（≤4 行），适度加粗金句；无表情包式网络烂梗。

## 标题公式

`具体细节/数字 + 冲突或悬念`
例：收1.98万误转账，约去派出所归还反被起诉：好人为什么没换来好报？

## 文件组成

| 文件 | 用途 | 写作引擎映射 |
| --- | --- | --- |
| `style.json` | 风格元数据（名称/平台/篇幅/去AI味档位/启用状态） | styles 表一条记录，创作页/无人值守的风格下拉读此 |
| `system_prompt.md` | 风格灵魂（persona） | agent 的 backstory / system prompt；**末尾由底座拼接公共约束段** |
| `task_template.md` | 单篇任务模板（含变量） | task description，生成时注入变量 |
| `qc_checklist.md` | 本风格专属质检项 | reviewer agent 检查项，未命中触发一次重写 |
| `image_profile.json` | 配图策略声明 | 配图流水线读取，与渠道注册表 image_spec 联动 |

## 接入说明

- system prompt = `system_prompt.md` 全文 + 底座层公共约束段（`../../base/common_constraints.md`，注入 {blacklist}）
- task prompt = `task_template.md` 注入 {topic} {references} {materials} {word_min} {word_max}
- 渠道标题/摘要/话题由底座渠道元数据生成器在正文定稿后产出，不在本 skill 内
