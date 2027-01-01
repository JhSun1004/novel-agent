"""Book-local author intentions. No row here is a canon or character knowledge record."""
import json
import re
import secrets
from collections import Counter

from . import learning
from .ledger import digest, ident, label, require

KINDS = {"thread":"伏笔", "growth":"人物成长", "rhythm":"章节节奏", "promise":"长期约定", "style":"写作偏好"}
ARCS = ("thread","growth","rhythm")
MOVES = {"plant":"埋设", "build":"推进", "turn":"转折", "peak":"高潮", "rest":"缓冲", "payoff":"兑现"}
SCHEMA = """CREATE TABLE IF NOT EXISTS story_log (
    seq INTEGER PRIMARY KEY, card TEXT NOT NULL, body TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP)"""
RULE = ("memory 是作者选择采用的创作偏好和后续规划。target 为拟写的正文章序。"
        "写作偏好只在作者标注的适用场景中参考，优先满足本次具体要求。"
        "不要把计划视作正文事实、读者信息或角色认知。不得仅凭偏好或规划判断正文冲突。"
        "逾期节点可能已写但尚未登记，需要核对。规划与有效事实矛盾时保留事实，指出待调整处。")
ROADMAP = (
    "只设计一条跨章剧情线。按 request 的要求安排具体行动、阻力和可观察到的变化。"
    "仅返回 JSON 对象，不用 Markdown。格式为"
    '{"kind":"thread","title":"短标题","body":"贯穿全线的创作意图",'
    '"beats":[{"chapter":5,"move":"plant","text":"这一章的关键动作"}]}。'
    "kind 选 thread 伏笔、growth 人物成长或 rhythm 章节节奏。"
    "chapter 为正文章号正整数，严格递增。move 选 plant 埋设、build 推进、turn 转折、"
    "peak 高潮、rest 缓冲、payoff 兑现。安排 1 至 24 个节点，单个节点不超过 240 字符。"
    "不要返回身份、来源、完成状态或其他字段。"
)


def exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='story_log'").fetchone()


def version(db):
    return db.execute("SELECT coalesce(max(seq),0) FROM story_log").fetchone()[0] if exists(db) else 0


def records(db, key=None):
    if not exists(db):
        return []
    if key is None:
        query = "SELECT * FROM story_log WHERE seq IN (SELECT max(seq) FROM story_log GROUP BY card) ORDER BY seq DESC"
        args = ()
    else:
        query = "SELECT * FROM story_log WHERE card=? ORDER BY seq DESC"
        args = (ident(key),)
    return [dict(json.loads(r["body"]),id=r["card"],rev=r["seq"],created=r["created"])
            for r in db.execute(query,args)]


def string(value, limit):
    require(isinstance(value,str) and 0 < len(value.strip()) <= limit and "\0" not in value,
            f"内容应为 1 至 {limit} 字符")
    return value.strip()


def clean(fields, candidate=False):
    allowed = {"kind","title","body","beats"}
    require(isinstance(fields,dict) and set(fields) <= (allowed if candidate else allowed | {"anchor","source","entity","sample","study"}),
            "规划只能包含指定字段")
    kind = fields.get("kind")
    require(isinstance(kind,str) and kind in (ARCS if candidate else KINDS), "规划类别无效")
    title = label(fields.get("title"),"规划标题")
    require(len(title) <= 60,"标题最多 60 字符")
    row = dict(kind=kind,title=title,body=string(fields.get("body"),1200),beats=[])
    steps = fields.get("beats",[])
    require(isinstance(steps,list) and (1<=len(steps)<=24 if kind in ARCS else not steps),
            "剧情线需要 1 至 24 个节点，偏好和约定不设节点")
    prev, pending = 0, False
    for beat in steps:
        keys = {"chapter","move","text"}
        require(isinstance(beat,dict) and set(beat) <= (keys if candidate else keys | {"proof"}), "节点字段无效")
        num, move = beat.get("chapter"), beat.get("move")
        require(type(num) is int and prev < num <= 99999, "节点按正文章号从小到大排列，同一条线每章一个节点")
        require(isinstance(move,str) and move in MOVES, "请选择有效的节奏类型")
        proof = beat.get("proof")
        require(proof is None or not pending, "请依次核实节点，尚未发生的步骤可调整计划顺序")
        pending = proof is None
        row["beats"].append(dict(chapter=num,move=move,text=string(beat.get("text"),240),
                                 proof=None if proof is None else ident(proof)))
        prev = num
    for k in ("anchor","source","entity"):
        row[k] = None if fields.get(k) is None else ident(fields[k])
    if fields.get("sample") is not None:
        require(kind == "style", "只有写作偏好可以关联参考定稿")
        row["sample"] = ident(fields["sample"])
    if fields.get("study") is not None:
        require(kind == "style" and "sample" not in row, "风格学习只能关联独立的写作偏好")
        row["study"] = ident(fields["study"])
    return row


def parse(value):
    raw = string(value,24000)
    try:
        obj = json.loads(re.sub(r"\A\x60{3}(?:json)?\s*|\s*\x60{3}\Z","",raw,flags=re.I))
    except (ValueError, RecursionError):
        raise ValueError("请粘贴一条完整的 JSON 规划，可对照示例调整") from None
    return clean(obj,candidate=True)


class Board:
    """All calculations use the order of final chapters, ignoring drafts and outlines."""
    def __init__(self, ledger):
        from . import entities
        self.ledger = ledger
        self.catalog = None
        self.docs = {k:d for k,d in ledger.docs().items() if d["kind"]=="final"}
        self.num = {k:i for i,k in enumerate(self.docs,1)}
        self.notes = ledger.report()["notes"]
        self.index = entities.index(ledger) if self.docs else {"cards":{},"mentions":{},"evidence":{}}

    def pin(self, row):
        """Derive evidence and identity from the book, never from browser-supplied metadata."""
        anchor, owner = row["anchor"], row["entity"]
        require(anchor is None or anchor in self.docs, "起用章已失效，请重新选择正文")
        pins = dict(start=self.num.get(anchor,0),facts={})
        if row.get("study"):
            if self.catalog is None:
                docs = learning.documents(self.ledger)
                self.catalog = learning.trends(learning.read_pairs(self.ledger.db, docs))
            prior = row.get("pins",{}).get("study")
            pins["study"] = learning.pin(self.catalog, row["study"], prior)
        sample = row.get("sample")
        if sample:
            require(sample in self.docs, "参考定稿已移除，请解除关联或重新对照")
            pins["sample"] = dict(chapter=self.num[sample], stamp=self.docs[sample]["digest"])
        if owner:
            card = self.index["cards"].get(owner)
            require(card and (row["kind"]!="growth" or card["kind"]=="person"), "关联身份无效，成长线只能关联人物")
            candidates = [(k,self.index["mentions"][k]) for k in card["mentions"]]
            usable = [(mid,m) for mid,m in candidates if m["doc"] in self.num and
                      any(self.notes[n]["state"]=="ready" for n in m["notes"])]
            require(usable, "关联实体没有已采纳的依据，请核对身份")
            mid,m = min(usable,key=lambda pair:(self.num[pair[1]["doc"]],pair[0]))
            pins.update(mention=mid, name=m["name"], role=m["role"], first=self.num[m["doc"]])
        last = 0
        for key in [row["source"]]+[b["proof"] for b in row["beats"]]:
            if not key:
                continue
            n = self.notes.get(key)
            require(n and n["state"]=="ready" and n["layer"]=="fact" and n["doc"] in self.docs,
                    "引用依据不再是可用的正文事实，请重新核对")
            d = self.docs[n["doc"]]
            pos = self.num[n["doc"]]
            require(pos >= last, "兑现依据的实际章序早于上一条依据，请检查先后顺序")
            last = pos
            refs = self.index["evidence"].get(key,{}).get("mentions",[])
            bound = [(mid,self.index["mentions"][mid]["entity"]) for mid in refs]
            pins["facts"][key] = dict(chapter=pos,doc=n["doc"],text=n["text"],
                stamp=digest(json.dumps([d["digest"],n["text"],bound],sort_keys=True)))
        pins["through"] = max(last,pins["start"],pins.get("first",0),self.num.get(sample,0),
                              pins.get("study",{}).get("through",0))
        return pins

    def evaluate(self,row):
        reasons = []
        if not row["archived"]:
            try:
                if self.pin(row) != row["pins"]:
                    reasons.append("关联正文、章序或实体归属变化，请核对后重新保存")
            except ValueError as exc:
                reasons.append(str(exc))
        pending = [b for b in row["beats"] if not b["proof"]]
        due = pending[0]["chapter"] if pending else None
        state = ("archived" if row["archived"] else "check" if reasons else
                 "done" if row["beats"] and not pending else "late" if due and due<=len(self.docs) else
                 "next" if due==len(self.docs)+1 else "live")
        return dict(row,state=state,reasons=reasons,due=due,done=len(row["beats"])-len(pending))

    def rows(self):
        return [self.evaluate(row) for row in records(self.ledger.db)]

    def board(self):
        rows = self.rows()
        density = Counter()
        peaks = Counter()
        for row in rows:
            if row["state"] not in ("next","late","live"):
                continue
            for beat in row["beats"][row["done"]:]:
                chapter = beat["chapter"]
                density[chapter] += 1
                peaks[chapter] += beat["move"]=="peak"
        warnings = []
        for ch in sorted(density):
            if density[ch]>=3:
                warnings.append(f"第 {ch} 章安排了 {density[ch]} 个节点，可核对场景容量")
            if peaks[ch]>=2:
                warnings.append(f"第 {ch} 章有多个高潮，检查是否在争夺同一场戏的重点")
            if peaks[ch] and peaks[ch-1]:
                warnings.append(f"第 {ch-1}、{ch} 章连续出现高潮，可留意过渡和余波")
        return dict(rows=rows,chapters=len(self.docs),warnings=warnings,moves=MOVES,kinds=KINDS)

    def change(self,action):
        key = action.get("id")
        previous = None
        if key is not None:
            old = records(self.ledger.db,ident(key))
            require(old and old[0]["rev"]==action.get("rev"), "记录已有新版本，请刷新后重试")
            previous = old[0]
        if action["op"]=="story-archive":
            require(previous and not previous["archived"], "找不到使用中的记录")
            body = {k:v for k,v in previous.items() if k not in ("id","rev","created")}
            body["archived"] = True
        else:
            body = clean(action.get("fields"))
            if body.get("study"):
                other = learning.active_links(self.ledger).get(body["study"])
                require(not other or other["id"] == key, "此建议已有写作偏好，请编辑已有记录")
            body.update(archived=False,pins=self.pin(body))
        db = self.ledger.db
        db.execute(SCHEMA)
        key = key or secrets.token_hex(12)
        saved = db.execute("INSERT INTO story_log(card,body) VALUES (?,?)",
                           (key,json.dumps(body,ensure_ascii=False)))
        return dict(row=self.evaluate(dict(body,id=key,rev=saved.lastrowid)),previous=previous,
                    count=1,warnings=[])

    def recall(self, at, focus, target=None, roadmap=False):
        require(at in self.num or (at is None and not self.docs), "已有正文时请先选择断点，再引用长期记忆")
        through = self.num.get(at,0)
        if target is None:
            target = through+1
        require(type(target) is int and through<target<=99999, "计划章号必须晚于所选正文断点")
        choices = []
        for r in self.rows():
            if r["state"] in ("archived","check","done") or r["pins"]["through"]>through:
                continue
            if focus and r["entity"] and r["entity"]!=focus:
                continue
            beats = [dict(chapter=b["chapter"],move=MOVES[b["move"]],text=b["text"])
                     for b in r["beats"] if not b["proof"] and b["chapter"]<=target]
            if r["beats"] and not beats:
                continue
            item = dict(kind=KINDS[r["kind"]],title=r["title"],intent=r["body"])
            if r["source"]:
                item["source"] = r["source"]
            if r["entity"]:
                item.update(entity=r["entity"],name=r["pins"]["name"],role=r["pins"]["role"])
            if beats:
                item["pending"] = beats if roadmap else beats[:1]+[b for b in beats[1:] if b["chapter"]==target]
                if r["done"]:
                    prev = r["beats"][r["done"]-1]
                    fact = r["pins"]["facts"][prev["proof"]]
                    item["last"] = dict(chapter=fact["chapter"],text=fact["text"],source=prev["proof"])
            priority = (0 if r["kind"]=="promise" else 1 if r["kind"]=="style" else
                        2 if r["due"]==target else 3)
            choices.append(((priority,r["due"] or 0,-r["rev"]),item))
        items, left = [], 7000
        for _, item in sorted(choices):
            cost = len(json.dumps(item,ensure_ascii=False))+2
            if cost<=left and len(items)<20:
                items.append(item)
                left -= cost
        return dict(target=target,through=through,items=items,omitted=len(choices)-len(items))


def seed_example(ledger):
    board = Board(ledger)
    sources = {n["text"]:k for k,n in board.notes.items() if n["state"]=="ready"}
    repair = next(k for k,c in board.index["cards"].items() if "修复师" in c["roles"])
    rows = [
        dict(kind="thread",title="消失的底片",body="让读者先看到编号上的异常，暂时保留取走底片的人。",
             source=sources["记者周岚把木盒交给修复师周岚。"],
             beats=[dict(chapter=1,move="plant",text="木盒在两人之间交接。",proof=sources["记者周岚把木盒交给修复师周岚。"]),
                    dict(chapter=5,move="build",text="核对底片袋和登记簿的数量，留下一个空号。"),
                    dict(chapter=8,move="payoff",text="用旧照片中的反光还原谁动过底片袋。")]),
        dict(kind="growth",title="第一次独立判断",entity=repair,body="让修复师逐渐学会质疑老师的解释。",
             beats=[dict(chapter=2,move="plant",text="先把木盒交给老师处理。",proof=sources["修复师周岚把木盒交给林牧。"]),
                    dict(chapter=5,move="turn",text="她决定自己去核查交接凭据。"),
                    dict(chapter=7,move="peak",text="当面给出与老师不同的鉴定结论。")]),
        dict(kind="rhythm",title="闭馆前的十二分钟",body="用闭馆倒计时串起三场戏。",
             beats=[dict(chapter=4,move="build",text="确认值班员什么时候离开。"),
                    dict(chapter=6,move="turn",text="闭馆铃提早响了。"),
                    dict(chapter=8,move="rest",text="人群散去，给两人一次沉默的对视。")]),
        dict(kind="style",title="让动作替人物作答",body="避开大段解释。犹豫时写手上的小动作。"),
        dict(kind="promise",title="保留记者的动机",body="在记者亲自开口以前，叙述者不解释她为什么来。"),
    ]
    with ledger.transaction():
        for fields in rows:
            board.change(dict(op="story-save",fields=fields))
