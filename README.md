# Novel Agent · 长篇小说协作助手

作者把第 12 章的交接改成了「没有收到」。到了第 40 章，谁还拿着那把钥匙？Novel Agent 会把人物、事件和判断关联到原文，标出改稿后需要重看的记录。你可以在本机查证，再决定是否让模型参与构思、续写和审稿。

**v3.3.0 免费公开试用版**　[下载 Windows x64 便携版](https://github.com/JhSun1004/novel-agent/releases/download/v3.3.0/novel-agent-3.3.0-windows-x64.zip) · [所有发行版及校验值](https://github.com/JhSun1004/novel-agent/releases) · [第一次打开](docs/首次使用与自动同步.md) · [升级与恢复](docs/试用与升级.md) · [版本记录](CHANGELOG.md) · [GPL-3.0-only](LICENSE)

无需注册。写作、离线建档、核对人物和备份均可在本机完成。AI 功能支持本机模型或自带 API，外部模型费用由所选服务商收取。Windows 便携版尚未签名，请在发行页核对校验值。

[编辑器与稿件来源](docs/编辑器与稿件来源.md) · [完整创作流程](docs/完整创作流程.md)

## 先选择你想做的事

**首页快捷任务**　点「整理全书」「关系与伏笔」「检查剧情漏洞」「构思下一章」或「续写并审稿」。全书整理先在本机试读。续写会先列出首步材料、各步模型和估价。需要使用自己的密钥时点「接入自己的 API」，详见[连接步骤](docs/模型API.md)。

**按任务选模型。** 在「AI 创作 → 模型库与分工」添加模型，分别指定建档、构思、正文和审稿用哪个。填写单价后可在确认发送前查看预计费用。原有单模型设置继续有效。[查看分工和估价示例](docs/模型分工与估价.md)

**打开作品后，可以直接在首页说你想做什么。** 输入「整理人物关系和未回收的伏笔，再根据最近三章构思下一章」，点「开始整理」。先在本机查档和对照原文，确认后才调用模型。详见[创作任务助手](docs/创作任务助手.md)。

新书点「从零开始写」。第一次接续已有稿件，点「继续写已有小说 → 导入已有小说」。要整理人物和伏笔，点「整理作品档案」。旧版数据库可以直接打开。详见[第一次打开图解](docs/首次使用与自动同步.md)。

- **Windows x64 便携版**　完整解压 `novel-agent-3.3.0-windows-x64.zip`，双击 `Novel Agent.exe`。包内带 Python。保留同级的 `runtime` 文件夹。
- **源码版**　使用 Python 3.10 或更高版本。Windows 可双击[启动工作台.cmd](启动工作台.cmd)，窗口启动器需要 Tkinter。也可以在项目目录运行 `python -m novel_agent studio --open`。
- **无需模型**　选择「先体验示例」，从首页打开「读人物卡」，再去「候选审核」核对一处受改稿影响的判断。进入「自主创作」选择「查看离线示例」，可以对照原稿与修订稿。

![创作首页与本章安排](docs/desk-preview.png)

简洁首页保留写作入口和作品进度。点「更多工具」打开自主审稿、剧情规划和档案核对。选「展开完整首页」查看全部任务。桌面启动器右上角可以[检查软件更新](docs/版本更新.md)，自动检查默认关闭。

## 用自己的作品

多部作品可以放到「作品书架」。在首页点「检查来稿」，勾选要同步的章节。可按需开启自动收录和离线建档。编辑器支持随文查证、选区写作和逐段采纳。定稿和作者档案可以分开导出 Markdown。

1. 停止示例服务，选择「整理作品档案 → 导入已有小说」并核对书名和章节。整库读取妙笔需要启用本机 CLI，此功能仍在试用。正式使用前建议用独立副本试导。
2. 打开「建档助手 → 按人物整理」，先勾选主角，预览并确认人物归属。也可以跳过整理，直接写下一章。想让模型分析动机、人物关系和伏笔，参考[从导入到第一张人物卡](docs/智能建档.md)试读一章。
3. 在创作首页保存本章目标和工作稿，送审后查看意见。参考[语义证据与事件归因](docs/语义证据与事件归因.md)核对哪一处修改影响了剧情。
4. 每天首次打开已有库时自动备份，也可在首页立即备份。升级前先停服并保留副本。恢复操作只写新文件。

**隐私与费用**　作品和对话存放在本机数据库。使用外部模型时，选中的正文、档案和任务信息会发送给该服务。请先检查[模型配置](docs/模型API.md)与请求预览。生成预算按当前档案、服务和模型分别设置，最后一次请求可能超出估算金额。

**许可与反馈**　Copyright © 2026 Novel Agent contributors。项目采用 [GNU GPL 第 3 版](LICENSE)（GPL-3.0-only），不提供担保。随包运行环境适用其各自许可。使用者的独立文稿不因使用本软件而自动适用项目许可。反馈问题请提供自编短例，勿附真实文稿、数据库、断点或密钥。[发布与复验指南](docs/发布检查.md)

## 功能指南

[自主审稿与质量评估](docs/自主审稿.md)可从自己的章节或 AI 试写稿开始，逐项核对人物动机、知情范围、情节逻辑、行文节奏和伏笔。采纳的建议可以带入修订，改稿后可对照上一版报告。

[文风档案](docs/文风档案.md)用正式章节分析叙述人称、句式、引语、感官描写和章节节奏。试写后可以逐项对照，回到原句决定哪些地方值得改。

[剧情规划与长期记忆](docs/剧情规划与长期记忆.md)可以按章节安排伏笔、人物成长和节奏。作者给出目标后，自主创作 Agent 可检索档案、制定方案、列出细纲、试写正文和复核连续性。原稿只读。生成回答可使用外部 API 或本机模型。

## 启动工作台

Windows 用户完整解压后双击 [启动工作台.cmd](启动工作台.cmd)，选择“先体验示例”“打开已有档案”或“从零开始写”。保持启动器开启。可用 Edge 或 Chrome 的独立窗口，也可以使用默认浏览器。启动器使用 Python 自带的 Tkinter。

也可以在项目目录中运行下列命令，使用临时示例。去掉 `--open` 可以手动打开终端打印的本机地址。

```sh
python -m novel_agent studio --open
```

**第一次使用**可以从临时示例的“开始本章”进入，粘贴几行自拟正文并保存。点“送审本稿”，查看检查意见，保存报告后点“带回工作稿”。回到首页点“预览定稿”，检查提取候选和本章待核规划。确认仅向当前本机数据库追加正式章节。示例库会在服务关闭后清除。实际写作请新建独立档案。

**体验自主审稿**时，进入“自主审稿”，点“时间间隔需核对”。对照两处钟点和过渡语，保存报告并采纳这一条。点“改稿复审”，将示例末尾的“十分钟后”改为“十五分钟后”，重新离线审稿，展开复审对照。整个过程不需要模型。

**体验文风对照**时，打开“文风档案”，点选《夜班来信》的一章回看例句，再点“对照候选稿”粘贴一段文字。分析和对照均可离线运行。要带入创作，请用当前作品的正式章节新建档案。可以为不同视角和场景分别保存。

**体验跨章规划**时，在临时示例中打开“剧情规划”，选第 5 章 → “交给 Agent” → “检索并预览”。检查本章的线索和角色目标，再选第 8 章对照变化。手动规划、历史版本、兑现登记和检索预览都能离线运行。

**体验自主创作**时，在临时示例中选“自主创作” → “查看离线示例”。对照木盒交接前后的两版稿件，尝试编辑细纲并保存新分支。示例内容预先编写，不调用模型。使用自己作品时，点“检索并预览”，核对目标和引用材料，选择“只运行本步”或“连续运行”。详见 [自主创作指南](docs/自主创作.md)。

点左侧 **AI 创作**，选择任务、章节断点和视角，输入要求后预览完整消息。尚未配置模型时可以复制请求、编辑草稿。点“设置”选择外部 API 或本机服务，填入模型名，核对预览后点“确认发送”。详见 [AI 创作与模型配置](docs/AI创作.md)。

[本地工作台使用指南](docs/本地工作台.md)介绍章节导入、同名拆分、化名合并、审核、导出和改稿复核。自己作品的数据库请保存在项目外，示例数据在停止服务后清除。

## 人物消歧与实体档案

![工作台中的修复师周岚与时间线](docs/studio-preview.png)

“记者周岚把木盒交给修复师周岚。”程序按行内位置区分两人。后文只写“周岚”时，如果身份不明确，会单列待核。作者可以把化名指定到同一人物，用编号分别查询其各个身份的知情范围。

```sh
python -m novel_agent sync examples/atelier/catalog.json --db paper.db --apply
python -m novel_agent archive --db paper.db
python -m novel_agent entities --db paper.db
python -m novel_agent entities --db paper.db --sheet --out 核对01.json
python -m novel_agent resolve 核对01.json --db paper.db
```

最后一条只预览。请先核对表中的身份和关系，再加 `--apply` 确认。正文判断单独审核。查看[完整演示及审核步骤](docs/人物消歧与实体档案.md)、[样例实体档案](docs/纸鹤实体档案.md)及[修复师的人物卡](docs/修复师周岚.md)。从 0.2 升级时先备份数据库，新版离线规则会触发重读。

## 命令行体验

在项目根目录运行以下命令。首次体验请使用一个新的数据库文件名。默认使用中文规则，不需要模型或网络。

```sh
python -m novel_agent sync examples/harbor/catalog.json --db harbor.db --apply
python -m novel_agent archive --db harbor.db
python -m novel_agent review --db harbor.db
python -m novel_agent review --db harbor.db --person 顾遥
```

原始清单只有文稿。程序读完三章正文，跳过提纲和草稿，从票根、钥匙追到开门。查看[自主建档审阅结果](docs/末班渡船审阅.md)和[顾遥的人物卡](docs/顾遥人物卡.md)。候选要经过作者采纳才能用于写作。

使用 `archive --preview` 预览队列，`--limit 10` 每次做十章。新章要先用 `sync` 更新本地快照。接入自己的书、处理改稿和使用模型的完整步骤见[自主建档指南](docs/自主建档.md)。

## 交互演示与改稿追踪

另有固定案例供体验作者纠正和视角隔离。

```sh
python -m novel_agent demo --html radio.html
```

打开新建的 `radio.html`。如果输出文件已存在，换一个名字。也可以直接用随交付包附带的 `零点来电.html`。网页是可交互的固定案例，所有计算来自该案例的一次完整运行，不读取你的文稿或数据库。

先看“改动旧章”。电台通知没有播出，阿棠却说自己听过。展开右侧“待核”记录，看哪些判断依赖这条通知。再切换“重新举证”，比较方禾与读者看到的材料。作者可以让阿棠说谎，也可以给他补一条消息来源，程序只指出需交代的地方。

- [产品设计](docs/产品设计.md)说明目标作者、使用场景、优先级和评测方式。
- [数据与接口](docs/数据与接口.md)说明正文清单、候选记录、档案隔离和模型调用。
- [自拟初版](examples/radio/first.json)和[修订稿](examples/radio/revised.json)只有一个句子不同。配套的[初版记录](examples/radio/notes.json)有意加入了一个人物误读，另有[复核记录](examples/radio/repair.json)。

## 用命令复现一次真实的档案操作

以下命令在本机建立一个演示数据库。第一次执行用一个新文件名。每个命令都可以在不同会话中单独运行。示例为了复现故意采纳一次误判，正常工作中请先逐项复核。

**接入初稿并查看候选**

```sh
python -m novel_agent sync examples/radio/first.json --db radio.db
python -m novel_agent sync examples/radio/first.json --db radio.db --apply
python -m novel_agent propose examples/radio/notes.json --db radio.db
python -m novel_agent report --db radio.db --state pending
python -m novel_agent accept names power battery check broadcast heard light caller claim leave permission outage tape --db radio.db
```

**作者纠正人物并更换正文**

```sh
python -m novel_agent correct names --text "老严负责维修，严老师是夜班主持。两人同姓。" --reason "作者确认电话簿和排班表记的是两个人。" --db radio.db
python -m novel_agent sync examples/radio/revised.json --db radio.db
python -m novel_agent sync examples/radio/revised.json --db radio.db --apply
python -m novel_agent report --state check --db radio.db
```

应看到 6 条待核。请假记录来自之前的人物纠正，另外 5 条来自这次改稿。阿棠自称听过通知这句对白依然存在，助手保留该证词。

**重新举证和收尾**

```sh
python -m novel_agent propose examples/radio/repair.json --db radio.db
python -m novel_agent accept silent held doubt ride --db radio.db
python -m novel_agent retire leave broadcast heard caller permission --reason "已对照修订稿，旧结论停用" --db radio.db
python -m novel_agent brief --at air-4 --view character:方禾 --db radio.db
python -m novel_agent brief --at air-4 --view reader --db radio.db
python -m novel_agent ask --at idea-5 --view author --plans --mode audit "下一场哪里需要补足动机？" --db radio.db
```

最后一条命令默认只预览请求内容。剩下的待核项是旧提纲 `tape`。审稿时可以讨论，正常续写不会带上这条旧判断。添加 `--json` 可以让其他工具读取结果。

## 可选的 AI 协作

没有模型时，`ask` 和 `extract` 会显示准备好的请求，方便在已有的写作会话中核对或使用。`archive` 默认直接运行离线提取。

有兼容 Chat Completions 的本机服务时，把下方的 `your-model` 替换为服务实际列出的模型名。

```sh
python -m novel_agent ask --db radio.db --at air-4 --view character:方禾 --mode outline "她怎么试探来电者？只给两个场景。" --model your-model --port 1234
python -m novel_agent extract --db radio.db --at air-4 --model your-model --port 1234
python -m novel_agent archive --db harbor.db --model your-model --port 1234 --limit 1
python -m novel_agent report --db radio.db --state pending
```

`ask` 支持讨论、细纲、起草、审稿、模拟读者和跨章规划。结果只输出到终端。长期记忆由工作台按作者选择附加。`extract` 一次处理一份文稿，模型只能建议候选记录。用 `accept` 或 `reject` 加具体编号决定是否保留。

## 使用边界

- 数据库包含正文、草稿、引文和作者意见，按私稿保管。真实作品请放在本项目和公开仓库之外，每个作品或分支用单独的文件。
- 原句、版本和依赖由程序检查。语义解释可能有误。未登记的关系、同义改写、只改变相邻段落的反转可能漏检。《零点来电》交互演示中的记录与依赖是人工准备的。《末班渡船》从正文自动提取。
- 本版不直接连接写作软件，不自动同步，不自动修改或发布正文。工作台可以打开自己的数据库。`零点来电.html` 仍是旧版固定演示。

## 验证

```sh
python -m unittest discover -s tests -v
node tests/test_demo.cjs 零点来电.html
```

第二项是可选的界面逻辑单元测试，需要 Node.js 和随包提供的演示文件。自动测试使用虚构文本和模拟模型响应。它们不能证明具体模型的长篇理解或文学创作质量。
