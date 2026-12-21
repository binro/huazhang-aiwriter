---
name: style-tech-blog
description: 技术博客体——问题导向，步骤+代码+踩坑。主发 CSDN、博客园、知乎。大鲸华章写作引擎风格 skill（一期）。
---

# 风格 4 · 技术博客体

- **ID**：tech_blog ｜ **批次**：一期（注意：CSDN/博客园/知乎渠道在现行实现中为二期渠道）
- **主发平台**：CSDN、博客园、知乎
- **篇幅**：1500–4000 字
- **去AI味默认档位**：light；**保护区**：代码块、命令、版本号逐字保留（deai_protect）

## 风格规格

问题导向：场景→方案→步骤→坑→总结；代码块、命令、配置片段必须完整可复制；小标题用祈使句或问题句。

## 标题公式

`技术栈 + 解决什么问题`
例：用 Docker Compose 部署 XX：从踩坑到跑通

## 文件组成

| 文件 | 用途 | 写作引擎映射 |
| --- | --- | --- |
| `style.json` | 风格元数据（名称/平台/篇幅/去AI味档位/启用状态） | styles 表一条记录，创作页/无人值守的风格下拉读此 |
| `system_prompt.md` | 风格灵魂（persona） | agent 的 backstory / system prompt；**末尾由底座拼接公共约束段** |
| `task_template.md` | 单篇任务模板（含变量） | task description，生成时注入变量 |
| `qc_checklist.md` | 本风格专属质检项 | reviewer agent 检查项，未命中触发一次重写 |
| `image_profile.json` | 配图策略声明 | 配图流水线读取，与渠道注册表 image_spec 联动 |

## 接入说明

- 去AI味深度改写时保护区（code_block/command/version_number）一个字符都不动，代码块 diff 必须为空
- CSDN 无封面参数、自动取正文第一张图——配图流水线需把封面图插到正文最前
- CSDN 专栏名必须是账号下已存在的专栏，由发布适配器预查询校验
