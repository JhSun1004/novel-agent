"""Selection-only writing requests and private, read-only Markdown exports."""
from . import assistant, dossier, entities, planning
from .ledger import require
from .review import plain

TASKS = {
    "continue": "只写接在选区之后、下文之前的新段落。不重复选区或上下文。",
    "polish": "只润色选区，保留情节、人物立场和原意。",
    "expand": "只扩写选区，保留原有事件与结果，以动作和感官细节补足过程。",
    "verify": "只查证选区。按有依据、可能冲突、材料不足分列，标注所用证据序号。禁止改稿。"
}
LAYERS = {"fact": "正文事实", "reader": "读者所知", "character": "人物认知"}


def usable(note, docs):
    return (note and note["state"] == "ready" and note["layer"] in LAYERS
            and note.get("line") and docs.get(note["doc"], {}).get("kind") == "final")


def selection(ledger, payload, config):
    task = payload.get("task")
    require(isinstance(task, str) and task in TASKS, "请选择一种选区操作")

    def field(name, limit):
        value = payload.get(name, "")
        require(isinstance(value, str) and "\0" not in value and len(value) <= limit,
                f"材料格式有误或超过 {limit} 字符")
        return value

    text = field("selection", 12000)
    require(text.strip(), "请先选中一段正文")
    ids = payload.get("refs", [])
    require(isinstance(ids, list) and len(ids) <= 8 and all(isinstance(k, str) for k in ids)
            and len(set(ids)) == len(ids), "最多附带 8 条不同的已采纳记录")
    evidence = []
    if ids:
        docs, notes = ledger.docs(), ledger.report()["notes"]
        for i, key in enumerate(ids, 1):
            n = notes.get(key)
            require(usable(n, docs), "所选依据已失效，请重新核对原文")
            evidence.append(dict(number=i, chapter=docs[n["doc"]]["title"], line=n["line"],
                                 layer=LAYERS[n["layer"]], who=n["who"], text=n["text"], quote=n["quote"]))
    rules = TASKS[task] + " 保持叙述视角。只按作者的 instruction 调整。人物认知和读者信息不得当作客观事实。"
    if task != "verify":
        rules += "只输出候选正文，不加标题、代码块、批注或前后文。"
    chat = assistant.messages(rules, dict(instruction=field("instruction", 800), selection=text,
                                         before=field("before", 400), after=field("after", 400),
                                         references=evidence))
    size = sum(len(m["content"]) for m in chat)
    require(size <= 24000, "选区与原文依据过长，请减少材料")
    return dict(passage=task, config=config, thread=None, messages=chat, stats=dict(chars=size))


def export(ledger, mode):
    require(mode in ("book", "archive", "both") and ledger.book, "请选择导出范围")
    docs = ledger.docs()
    finals = {k: d for k, d in docs.items() if d["kind"] == "final"}
    parts = []
    if mode != "archive":
        require(finals, "还没有正式章节")
        parts.append("# " + plain(ledger.book))
        for d in finals.values():
            # Escape embedded links/HTML rather than fetching resources in a Markdown reader.
            parts.extend(["## " + plain(d["title"]), "  \n".join(plain(line) for line in d["body"].split("\n"))])
    if mode != "book":
        parts.append(dossier.markdown(entities.index(ledger)).rstrip())
        parts.append("## 已采纳记录与原文依据")
        by_doc = {}
        for n in ledger.report()["notes"].values():
            if usable(n, docs):
                by_doc.setdefault(n["doc"], []).append(n)
        for key, d in finals.items():
            if key not in by_doc:
                continue
            parts.append("### " + plain(d["title"]))
            for n in sorted(by_doc[key], key=lambda r: r["line"]):
                who = " · " + plain(n["who"]) if n["who"] else ""
                parts.append(f"- {LAYERS[n['layer']]}{who} · 第 {n['line']} 行　{plain(n['text'])}"
                             f"\n  - 引文　{plain(n['quote'])}")
        if planning.version(ledger.db):
            parts.append("## 作者规划与伏笔（含剧透，未兑现的安排仅供构思）")
            for row in planning.Board(ledger).rows():
                if row["state"] == "archived":
                    continue
                flag = " · 依据待核" if row["state"] == "check" else ""
                parts.extend([f"### {planning.KINDS[row['kind']]} · {plain(row['title'])}{flag}", plain(row["body"])])
                for beat in row["beats"]:
                    state = "已登记" if beat["proof"] else "计划"
                    parts.append(f"- {state} · 第 {beat['chapter']} 章　{plain(beat['text'])}")
    return dict(text="\n\n".join(parts) + "\n", count=len(finals), book=ledger.book)
