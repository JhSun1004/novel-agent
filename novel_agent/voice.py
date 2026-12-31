"""Local Chinese prose measurements. Training samples and untrusted prose stay in the ledger."""
import json
import math
import re
import secrets
from collections import Counter
from statistics import median

from . import behavior
from .ledger import ident, label, read_catalog, require

VERSION = 1
GROUPS = {"voice": "叙述人称", "syntax": "句式习惯", "dialogue": "对话方式",
          "detail": "感官描写", "pace": "段落与节奏"}
RULE = ("style 是作者授权的文风参考。百分比和长度只是样本的常见特征，不要凑数或刻意复刻。"
        "人称只统计引号外的代词，感官只匹配部分词语。尊重当前场景，作者的明确要求优先。"
        "建议只影响措辞与节奏，不能作为剧情事实、角色认知或冲突证据。不要在正文中复述这些指标。")
# group, label, unit, minimum useful difference, upper bound (None for lengths)
METRICS = {
    "first": ("voice","叙述中第一人称占比","%",25,100),
    "second": ("voice","叙述中第二人称占比","%",25,100),
    "sentence": ("syntax","句长中位数","字",5,None),
    "short": ("syntax","短句占比","%",15,100),
    "comma": ("syntax","每百字逗号","个",2,None),
    "talk": ("dialogue","引语字数占比","%",14,100),
    "turn": ("dialogue","单段引语长度中位数","字",6,None),
    "ask": ("dialogue","带问号的引语","%",18,100),
    "solo": ("dialogue","含引语段中纯引语占比","%",18,100),
    "sense": ("detail","含感官词的叙述段","%",16,100),
    "paragraph": ("pace","段长中位数","字",12,None),
    "single": ("pace","单句成段占比","%",17,100),
    "opening": ("pace","章首句长中位数","字",5,None),
    "middle": ("pace","章中句长中位数","字",5,None),
    "ending": ("pace","章末句长中位数","字",5,None),
}
# Suggestions are alternatives for the author to consider, never enforced quotas.
ADVICE = {
    "first": ("检查是否离开了叙述者的亲历视角。","核对引号外的“我”是否来自旁白、书信或人物心声。"),
    "second": ("检查叙述者是否仍在直接对某人讲述。","核对叙述中的“你”指代谁，是否有意转向读者。"),
    "sentence": ("相邻动作可以连写，保留必要的停顿。","试着从转折处拆句，给关键动作单独落点。"),
    "short": ("在信息突变处试一句短句。","看看连续短句是否截断了同一动作。"),
    "comma": ("检查长句中是否需要自然停顿。","把连续分句按动作或因果关系分组。"),
    "talk": ("若是交锋场景，可以让人物直接说出一个诉求。","检查是否有说明性对白能交给动作表达。"),
    "turn": ("检查一段完整的意思是否被切得太碎。","看看长段台词能否被对方的一次反应打断。"),
    "ask": ("可以让人物用提问试探一次。","留意连续问答是否让对话像访谈。"),
    "solo": ("试读一遍，看看哪些对白能省去说话人提示。","注意连续对白中的说话人是否仍然清楚。"),
    "sense": ("挑一个影响人物选择的声音、触感或光线。","保留与视角人物最相关的感受，检查是否有重复。"),
    "paragraph": ("试着把同一视角下的连续动作合段。","在说话者、镜头或目标变化时考虑另起一段。"),
    "single": ("可以把落点最强的一句独立成段。","检查连续的独句段是否稀释了强调。"),
    "opening": ("检查开场是否跳过了必要的观察动作。","试着让开场的第一个选择更早出现。"),
    "middle": ("过密的短句可能打断中段的因果关系。","核对中段有无可以拆开的解释或转场。"),
    "ending": ("检查收尾是否还需要一拍余韵。","试着让关键的收尾动作单独成句。"),
}
SENSE = {
    "视觉": "看见 望见 亮光 亮起 灯光 光线 反光 影子 倒影 阴影 暗红 雪白 漆黑 刺眼 昏暗 耀眼",
    "听觉": "听见 听到 声音 脚步声 回声 作响 响起 低鸣 轰鸣 咔哒 叮当 窸窣 沙沙 铃声 耳边",
    "嗅味": "闻到 闻见 气味 香气 香味 霉味 焦味 腥味 苦味 酸味 甜味 刺鼻 清香 苦涩",
    "触觉": "摸到 触到 冰凉 冰冷 滚烫 发烫 温热 粗糙 柔软 潮湿 刺痛 扎手 湿冷 黏腻 硌手 麻木",
}
SENSE_RE = {name:re.compile("|".join(words.split())) for name,words in SENSE.items()}
WORD = re.compile(r"[^\W_]",re.UNICODE)
END = re.compile(r"[。！？!?…]+|(?<!\d)\.+(?!\d)")
PRONOUN = re.compile("我们|咱们|我|咱|你们|你|您|他们|她们|它们|他|她|它")
WHO = "第一人称", "第二人称", "第三人称"
ZONES = ("opening","middle","ending")


def words(s):
    return len(WORD.findall(s))


def percent(value, total):
    return round(100*value/total,1) if total else None


def mid(values):
    return median(values) if values else None


def view_hint(counts):
    total = sum(counts)
    if total < 5:
        return "人称线索较少"
    high = max(counts)
    return WHO[counts.index(high)]+"较多" if high/total >= .7 else "多种人称并存"


def split_quotes(body, corner=False):
    """Mark only matched top-level spans. An unmatched opener never consumes the rest of a chapter."""
    pairs = {"“":"”", '"':'"'}
    if corner:
        pairs["「"] = "」"
    stack, spans, missing = [], [], 0
    for i,c in enumerate(body):
        if stack and c == stack[-1][0]:
            _, start = stack.pop()
            if not stack:
                spans.append((start,i))
        elif c in pairs:
            if stack and c==body[stack[-1][1]]:
                # Repeated opening marks may introduce another line of the same speech.
                if not body[body.rfind("\n",0,i)+1:i].strip():
                    continue
                missing += len(stack)
                stack.clear()
            stack.append((pairs[c],i))
        elif c in pairs.values():
            missing += 1
    mask = bytearray(len(body))
    for start,end in spans:
        mask[start:end+1] = b"\x01"*(end+1-start)
    return spans, mask, missing+len(stack)


class Sample:
    def __init__(self):
        self.count = Counter()
        self.sentences = []
        self.paragraphs = []
        self.turns = []
        self.pronouns = Counter()
        self.senses = Counter()
        self.thirds = [[],[],[]]
        self.sites = {}

    def extend(self, other):
        self.count.update(other.count)
        self.pronouns.update(other.pronouns)
        self.senses.update(other.senses)
        for a,b in zip(self.thirds,other.thirds):
            a.extend(b)
        self.sentences.extend(other.sentences)
        self.paragraphs.extend(other.paragraphs)
        self.turns.extend(other.turns)

    def locate(self,key,score,line):
        if score and score > self.sites.get(key,(0,0))[0]:
            self.sites[key]=(score,line)

    def summary(self):
        c=self.count
        pronouns=[self.pronouns[i] for i in range(3)]
        thirds=[mid(t) for t in self.thirds]
        values=dict(first=percent(pronouns[0],sum(pronouns)),second=percent(pronouns[1],sum(pronouns)),
                    sentence=mid(self.sentences),solo=percent(c["solo"],c["quoted"]),
                    short=percent(c["short"],len(self.sentences)),comma=round(100*c["comma"]/max(c["chars"],1),1),
                    talk=percent(c["spoken"],c["chars"]),turn=mid(self.turns),ask=percent(c["ask"],len(self.turns)),
                    sense=percent(c["sensory"],c["narrated"]),paragraph=mid(self.paragraphs),
                    single=percent(c["single"],len(self.paragraphs)))
        values.update(zip(ZONES,thirds))
        return dict(chars=c["chars"],sentences=len(self.sentences),paragraphs=len(self.paragraphs),
                    turns=len(self.turns),pronouns=pronouns,voice=view_hint(pronouns),missing=c["missing"],
                    quoted=c["quoted"],solo=c["solo"],narrated=c["narrated"],senses={k:self.senses[k] for k in SENSE},
                    thirds=thirds,zoneCounts=[len(t) for t in self.thirds],values=values)


def measure(body,corner=False):
    spans, mask, errors = split_quotes(body,corner)
    a = Sample()
    c = a.count
    c["missing"] = errors
    c["comma"] = body.count("，")+body.count(",")
    for start,end in spans:
        quote = body[start+1:end]
        length = words(quote)
        if length:
            a.turns.append(length)
            c["spoken"] += length
            c["ask"] += bool(re.search("[？?]",quote))
    offset, runs = 0, []
    for line,part in enumerate(body.split("\n"),1):
        block = mask[offset:offset+len(part)]
        offset += len(part)+1
        n=words(part)
        if not n:
            continue
        plain = "".join(ch if not tag else " " for ch,tag in zip(part,block))
        sizes = list(filter(None,map(words,END.split(part))))
        if not sizes:
            continue
        a.sentences.extend(sizes)
        a.paragraphs.append(n)
        c["chars"] += n
        c["short"] += sum(k<=12 for k in sizes)
        c["single"] += len(sizes)==1
        runs.append((n,sizes,line))
        outside=words(plain)
        if n>outside:
            c["quoted"]+=1
            c["solo"]+=outside==0
        if outside:
            c["narrated"] += 1
            matched = [name for name,rx in SENSE_RE.items() if rx.search(plain)]
            a.senses.update(matched)
            c["sensory"] += bool(matched)
            persons = PRONOUN.findall(plain)
            a.pronouns.update(0 if t[0] in "我咱" else 1 if t[0] in "你您" else 2 for t in persons)
            a.locate("detail",len(matched),line)
            a.locate("voice",len(persons),line)
        a.locate("syntax",max(sizes),line)
        a.locate("pace",n,line)
        a.locate("dialogue",n-outside,line)
    # Position by midpoint, per chapter. A paragraph is never split for the rhythm display.
    offset = 0
    for n,sizes,line in runs:
        zone=int(3*(offset+n/2)/c["chars"])
        a.thirds[zone].extend(sizes)
        a.locate(ZONES[zone],max(sizes),line)
        offset += n
    return a


def supported(key,s):
    if s["chars"]<200 or s["sentences"]<8:
        return False
    if key in ("first","second"):
        return sum(s["pronouns"])>=8
    if key in ZONES:
        return s["chars"]>=600 and min(s["zoneCounts"])>=5
    if key=="solo":
        return s["quoted"]>=8
    if key=="sense":
        return s["narrated"]>=8
    if key in ("turn","ask"):
        return s["turns"] >= (5 if key=="turn" else 8)
    if key in ("paragraph","single"):
        return s["paragraphs"]>=8
    return True


def bounds(key,summary,chapters):
    value=summary["values"][key]
    if value is None:
        return None
    floor, ceiling = METRICS[key][3:]
    # Typical variation across chapters, with a minimum tolerance even for a single sample.
    spread=[abs(s["values"][key]-value) for s in chapters if supported(key,s) and s["values"][key] is not None]
    width=max(floor,(median(spread)*1.5 if spread else 0),value*.25 if not ceiling else 0)
    return [round(max(0,value-width),1),round(min(ceiling or math.inf,value+width),1)]


def compare(guide,body):
    require(isinstance(body,str) and 0<len(body)<=160000 and "\0" not in body, "请提供最多 16 万字符的候选稿")
    sample=measure(body,guide["corner"])
    s=sample.summary()
    checks=[]
    for item in guide["metrics"]:
        key=item["key"]
        value=s["values"][key]
        level="few"
        if item["usable"] and supported(key,s) and value is not None:
            low,high=item["range"]
            level="low" if value<low else "high" if value>high else "within"
        advice=ADVICE[key][int(level=="high")] if level in ("low","high") else ""
        checks.append(dict(**item,actual=value,level=level,advice=advice))
    return dict(summary=s,checks=checks,count=sum(bool(r["advice"]) for r in checks),
                sites={k:line for k,(_,line) in sample.sites.items()
                       if k in guide["groups"] or (k in ZONES and "pace" in guide["groups"])})


def model_style(guide):
    """Transmit only chosen, aggregate hints. No source passage, chapter title, key or profile name."""
    from . import craft
    result = {}
    cast=[]
    for p in guide.get("cast",[]):
        if guide.get("castUnit")!="turn":
            p=dict(p,length=None,questions=None)
        if p["speech"] or p["action"] or p["length"] is not None:
            cast.append(craft.describe(p))
    if cast:
        result["人物口吻与动作"]=cast
    if guide.get("behavior"):
        result["人物行为参考"]=[behavior.describe(p) for p in guide["behavior"]]
    if guide["note"]:
        result["作者备注"]=guide["note"]
    for m in guide["metrics"]:
        if m["usable"]:
            result[m["title"]]=str(m["value"])+m["unit"]
            if m["key"]=="first":
                result["引号外的人称线索"]=guide["voice"]
            if m["key"]=="sense" and guide["senses"]:
                result["较常见的感官线索"]=guide["senses"]
    if not result:
        result["提示"]="样本不足，暂不推断文风。"
    return result


def build(docs,fields):
    from . import craft
    require(isinstance(fields,dict) and set(fields)<={"title","ids","groups","corner","note","cast","behavior"}, "文风字段无效")
    title = label(fields.get("title"),"档案名")
    require(len(title)<=60,"名称最多 60 字符")
    ids,groups = fields.get("ids"),fields.get("groups")
    require(isinstance(ids,list) and 0<len(ids)<=2000 and all(isinstance(k,str) and k in docs and
            docs[k]["kind"]=="final" for k in ids) and len(ids)==len(set(ids)),"请选 1 至 2000 章不同的正式正文")
    require(isinstance(groups,list) and 0<len(groups)<=len(GROUPS) and
            all(isinstance(k,str) and k in GROUPS for k in groups) and len(set(groups))==len(groups),
            "请选取需要的文风维度")
    corner,note=fields.get("corner",False),fields.get("note","")
    cast=craft.cast_lines(fields.get("cast",""),groups)
    choices=behavior.parse(fields.get("behavior",""))
    require(type(corner) is bool and isinstance(note,str) and len(note)<=800 and "\0" not in note,"检查引号设置和备注长度")
    combined=Sample()
    rows=[]
    for key in sorted(ids,key=lambda k:docs[k]["pos"]):
        doc=docs[key]
        sample=measure(doc["body"],corner)
        summary=sample.summary()
        require(summary["chars"],"所选样本含空章或没有可统计的文字")
        combined.extend(sample)
        rows.append(dict(id=key,digest=doc["digest"],title=doc["title"],summary=summary,
                         sites={k:line for k,(_,line) in sample.sites.items()}))
    summary=combined.summary()
    series=[r["summary"] for r in rows]
    metrics=[dict(key=k,group=area,title=name,unit=unit,value=summary["values"][k],
                  usable=supported(k,summary),range=bounds(k,summary,series))
             for k,(area,name,unit,*_) in METRICS.items() if area in groups]
    guide=dict(groups=groups,note=note.strip(),corner=corner,metrics=metrics,
               voice=summary["voice"],senses=[k for k,n in combined.senses.most_common(2) if n>=2])
    if cast:
        guide["cast"]=craft.learn(cast,(docs[r["id"]]["body"] for r in rows),corner)
        guide["castUnit"]="turn"
    if choices:
        guide["behavior"]=choices
    return dict(title=title,samples=rows,summary=summary,guide=guide,algorithm=VERSION,archived=False)


def exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='prose_styles'").fetchone()


def version(db):
    return db.execute("SELECT coalesce(max(seq),0) FROM prose_styles").fetchone()[0] if exists(db) else 0


def load(db,key):
    row=exists(db) and db.execute("SELECT * FROM prose_styles WHERE profile=? ORDER BY seq DESC LIMIT 1",
                                  (ident(key),)).fetchone()
    require(row,"找不到文风档案")
    return dict(json.loads(row["body"]),id=row["profile"],rev=row["seq"])


def info(record,docs):
    changed=[]
    through=0
    for row in record["samples"]:
        d=docs.get(row["id"])
        if not d or d["kind"]!="final" or d["digest"]!=row["digest"]:
            changed.append(row["id"])
        if d:
            through=max(through,d["pos"])
    state="archived" if record["archived"] else "check" if changed or record["algorithm"]!=VERSION else "ready"
    return dict(id=record.get("id"),rev=record.get("rev"),title=record["title"],state=state,
                changed=changed,through=through,count=len(record["samples"]))


def directory(db,docs):
    if not exists(db):
        return []
    rows=db.execute("""SELECT * FROM prose_styles WHERE seq IN (
                       SELECT max(seq) FROM prose_styles GROUP BY profile) ORDER BY seq DESC""")
    return [info(dict(json.loads(r["body"]),id=r["profile"],rev=r["seq"]),docs) for r in rows]


def attach(db,docs,key,at):
    record=load(db,key)
    meta=info(record,docs)
    require(meta["state"]=="ready","文风档案已归档或样本已变化，请重新分析")
    require(meta["through"]<=docs[at]["pos"],"文风档案含断点以后的章节，请改选较早的样本")
    return record["rev"],record["guide"]


def change(ledger,action):
    db=ledger.db
    docs=ledger.docs()
    key=action.get("id")
    prior=None
    if key is not None:
        prior=load(db,key)
        require(prior["rev"]==action.get("rev"),"文风档案已有新版本，请重新打开")
    if action["op"]=="voice-archive":
        require(prior and not prior["archived"],"只能归档使用中的档案")
        record={k:v for k,v in prior.items() if k not in ("id","rev")}
        record["archived"]=True
    else:
        record=build(docs,action.get("fields"))
    db.execute("""CREATE TABLE IF NOT EXISTS prose_styles (
             seq INTEGER PRIMARY KEY, profile TEXT NOT NULL, body TEXT NOT NULL)""")
    key=key or secrets.token_hex(12)
    seq=db.execute("INSERT INTO prose_styles(profile,body) VALUES (?,?)",
                   (key,json.dumps(record,ensure_ascii=False))).lastrowid
    return dict(profile=dict(record,id=key,rev=seq),count=1,warnings=[])


def read(ledger,payload,demo=False):
    docs=ledger.docs()
    route=payload["route"]
    if payload.get("id")=="example" and demo:
        from pathlib import Path
        _,docs=read_catalog(Path(__file__).resolve().parent.parent/"examples/cadence/catalog.json")
        record=dict(build(docs,dict(title="夜班来信 · 离线示例",ids=list(docs),groups=list(GROUPS),
            note="把试探藏在对话和小动作里，给读者留下自己判断的余地。")),id="example",rev=0)
    else:
        record=load(ledger.db,payload.get("id"))
    meta=info(record,docs)
    if route=="voice-get":
        return dict(record,**meta)
    require(meta["state"]=="ready","请先更新样本或恢复档案")
    if route=="voice-compare":
        body=payload.get("text")
        require(isinstance(body,str) and body.strip(),"请粘贴候选稿或选择草稿")
        from . import craft
        result=compare(record["guide"],body)
        if len(body)<=24000:
            result["prose"]=craft.analyze(body,guide=record["guide"])
        return result
    require(route=="voice-source","未知文风请求")
    key=ident(payload.get("chapter"))
    row=next((r for r in record["samples"] if r["id"]==key),None)
    require(row,"章节不在这份档案中")
    lines=docs[key]["body"].split("\n")
    return dict(title=docs[key]["title"],examples=[
        dict(group=group,line=line,text=lines[line-1][:360],truncated=len(lines[line-1])>360)
        for group,line in row["sites"].items() if group in GROUPS])
