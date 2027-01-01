# Novel Agent

开源的长篇小说创作工作台。导入已有章节，整理人物与伏笔，写下一章。写作、建档、核对原文和备份都可以在本机完成，也可以接入自己的模型协助构思和审稿。

[下载 Windows x64 正式版 3.3.0](https://github.com/JhSun1004/novel-agent/releases/download/v3.3.0/novel-agent-3.3.0-windows-x64.zip) · [发行版与校验值](https://github.com/JhSun1004/novel-agent/releases) · [首次使用图解](docs/首次使用与自动同步.md) · [升级与恢复](docs/试用与升级.md)

![创作首页与本章安排](docs/desk-preview.png)

## 开始写作

完整解压 Windows 便携版，双击 `Novel Agent.exe`。包内已带 Python，请保留同级的 `runtime` 文件夹。当前便携版未签名，下载后可到发行页核对 SHA-256。

- **想先看看效果**　选「先体验示例」，在首页点「关系与伏笔」。示例关闭后清除，正式写作请另建作品。
- **已有小说**　选「继续写已有小说 → 导入已有小说」，选择 TXT、Markdown、章节文件夹或妙笔文档库，预览章序后确认同步。[稿件来源与编辑器](docs/编辑器与稿件来源.md)
- **准备开新书**　选「从零开始写」，保存本章目标，写完后送审。建议和定稿都由你确认。[完整创作流程](docs/完整创作流程.md)

## 试用 3.6 的新功能

[下载 3.6.0 预发布版](https://github.com/JhSun1004/novel-agent/releases/tag/v3.6.0) · [对照操作图解](docs/文风档案.md)

在「文风档案 → 定稿对照」比较试稿和定稿，按场景积累样本。看看哪些改法值得沿用，再决定是否记成写作偏好。也可以[把创作要求复制给 Codex，再贴回试稿](docs/AI创作.md)。

## 写到一半，怎么查前文？

| 想做的事 | 从这里开始 |
| --- | --- |
| 分清同名人物，合并化名 | [按人物整理](docs/智能建档.md)，对照每次出场的原句 |
| 改过旧章，找出受影响的线索 | [改稿复核](docs/本地工作台.md)，重看依赖旧证据的判断 |
| 安排伏笔，接着写下一章 | [剧情规划](docs/剧情规划与长期记忆.md) · [创作任务助手](docs/创作任务助手.md) |
| 复查人物动机、知情范围和行文节奏 | [自主审稿](docs/自主审稿.md) · [文风档案](docs/文风档案.md) |

作品和档案保存在本机。使用[外部模型](docs/模型API.md)时，请在确认发送前核对服务地址和预览内容。选中的正文、档案和任务信息会发给相应服务商。

## 从源码运行

使用 Python 3.10 或更高版本，在项目目录运行 `python -m novel_agent studio --open` 体验临时示例。Windows 用户也可双击 [启动工作台.cmd](启动工作台.cmd) 打开桌面启动器，需要 Tkinter。

[命令行示例](examples/README.md) · [测试与打包](docs/发布检查.md) · [更新记录](CHANGELOG.md) · [反馈问题](https://github.com/JhSun1004/novel-agent/issues)

反馈时请用自编短例，勿提交私稿、数据库、备份或密钥。

Copyright © 2026 Novel Agent contributors · [GPL-3.0-only](LICENSE)。随包运行环境适用各自许可。你独立创作的文稿不因使用本软件而自动适用项目许可。
