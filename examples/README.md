# 命令行示例

从[项目根目录](../README.md)运行以下命令，使用 Python 3.10 或更高版本。各示例独立，首次运行请使用新的数据库文件名。除最后的模型示例外，全程可离线完成。

| 示例 | 可以验证什么 |
| --- | --- |
| [atelier](atelier/catalog.json) | 拆分同名人物、核对化名和人物关系 |
| [harbor](harbor/catalog.json) | 从三章正文自动提取记录，跳过草稿和提纲 |
| [radio](radio/) | 生成交互演示，追踪旧章改动对后文的影响 |
| [cadence](cadence/catalog.json) | [文风分析与对照](../docs/文风档案.md) |

## 人物消歧与实体档案

![工作台中的修复师周岚与时间线](../docs/studio-preview.png)

“记者周岚把木盒交给修复师周岚。”程序按行内位置区分两人。后文只写“周岚”时，如果身份不明确，会单列待核。作者可以把化名指定到同一人物，用编号分别查询其各个身份的知情范围。

```sh
python -m novel_agent sync examples/atelier/catalog.json --db paper.db --apply
python -m novel_agent archive --db paper.db
python -m novel_agent entities --db paper.db
python -m novel_agent entities --db paper.db --sheet --out 核对01.json
python -m novel_agent resolve 核对01.json --db paper.db
```

最后一条只预览。请先核对表中的身份和关系，再加 `--apply` 确认。正文判断单独审核。查看[完整演示及审核步骤](../docs/人物消歧与实体档案.md)、[样例实体档案](../docs/纸鹤实体档案.md)及[修复师的人物卡](../docs/修复师周岚.md)。

## 从正文提取档案

使用内置中文规则提取人物和事件。

```sh
python -m novel_agent sync examples/harbor/catalog.json --db harbor.db --apply
python -m novel_agent archive --db harbor.db
python -m novel_agent review --db harbor.db
python -m novel_agent review --db harbor.db --person 顾遥
```

原始清单只有文稿。程序读完三章正文，跳过提纲和草稿，从票根、钥匙追到开门。查看[自主建档审阅结果](../docs/末班渡船审阅.md)和[顾遥的人物卡](../docs/顾遥人物卡.md)。候选要经过作者采纳才能用于写作。

使用 `archive --preview` 预览队列，`--limit 10` 每次做十章。新章要先用 `sync` 更新本地快照。接入自己的书、处理改稿和使用模型的完整步骤见[自主建档指南](../docs/自主建档.md)。

## 交互演示与改稿追踪

《零点来电》演示一次作者纠正和改稿复核。它的记录和依赖由人工准备，和上面从正文提取的例子不同。

```sh
python -m novel_agent demo --html examples/radio/demo.html
```

在浏览器打开新生成的 `examples/radio/demo.html`。页面可离线使用，只读取内置示例。若文件已存在，请换一个输出文件名。

先看“改动旧章”。电台通知没有播出，阿棠却说自己听过。展开右侧“待核”记录，看哪些判断依赖这条通知。再切换“重新举证”，比较方禾与读者看到的材料。作者可以让阿棠说谎，也可以给他补一条消息来源，程序只指出需交代的地方。

- [产品设计](../docs/产品设计.md)说明目标作者、使用场景、优先级和评测方式。
- [数据与接口](../docs/数据与接口.md)说明正文清单、候选记录、档案隔离和模型调用。
- [自拟初版](radio/first.json)和[修订稿](radio/revised.json)只有一个句子不同。配套的[初版记录](radio/notes.json)有意加入了一个人物误读，另有[复核记录](radio/repair.json)。

## 逐步复现改稿复核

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

下面的命令分别使用前面生成的 `radio.db` 和 `harbor.db`。

没有模型时，`ask` 和 `extract` 会显示准备好的请求，方便在已有的写作会话中核对或使用。`archive` 默认直接运行离线提取。

有兼容 Chat Completions 的本机服务时，把下方的 `your-model` 替换为服务实际列出的模型名。

```sh
python -m novel_agent ask --db radio.db --at air-4 --view character:方禾 --mode outline "她怎么试探来电者？只给两个场景。" --model your-model --port 1234
python -m novel_agent extract --db radio.db --at air-4 --model your-model --port 1234
python -m novel_agent archive --db harbor.db --model your-model --port 1234 --limit 1
python -m novel_agent report --db radio.db --state pending
```

`ask` 支持讨论、细纲、起草、审稿、模拟读者和跨章规划。结果只输出到终端。长期记忆由工作台按作者选择附加。`extract` 一次处理一份文稿，模型只能建议候选记录。用 `accept` 或 `reject` 加具体编号决定是否保留。
