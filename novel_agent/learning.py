"""Book-local style evidence from author-selected revisions. Never store the pasted prose."""
import json
import secrets
from collections import Counter, defaultdict
from statistics import median

from . import editions
from .ledger import digest, ident, label, require
from .voice import measure

SCHEMA = """CREATE TABLE IF NOT EXISTS style_pairs(
    seq INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT UNIQUE NOT NULL, body TEXT NOT NULL)"""

# key, unit, decreasing (label, suggestion), increasing (label, suggestion)
RULES = {
    "explain": ("解释用语", "处",
                ("减少解释", "线索已经足够时，用行动或细节留出判断空间，少替读者下结论。"),
                ("补足解释", "关键推断不够清楚时，补一句人物得出结论的依据。")),
    "talk": ("对白占比", "%",
             ("收起对白", "次要信息可用叙述带过，把对白留给真正改变局面的那句话。"),
             ("增加对白", "让人物直接说出诉求或试探，减少对谈话内容的转述。")),
    "paragraphs": ("段落数量", "段",
                   ("合并短段", "连续的动作和反应可写在同一段，换人或转折时再分段。"),
                   ("拆分长段", "在话题、动作或情绪转折处另起一段，给读者留出停顿。")),
    "sentence": ("句长中位数", "字",
                 ("缩短句子", "在动作落点处断句，减少连续嵌套的分句。"),
                 ("连贯长句", "用动作先后或因果串起紧密相连的细节，避免频繁断句。")),
    "length": ("篇幅", "字",
               ("压缩篇幅", "删去重复解释和重复动作，保留推动情节的原因与结果。"),
               ("展开细节", "在关键行动前后补足反应和感官细节，写清变化如何发生。"))
}


def version(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='style_pairs'").fetchone():
        return (db.execute("SELECT seq FROM sqlite_sequence WHERE name='style_pairs'").fetchone()[0],
                db.execute("SELECT count(*) FROM style_pairs").fetchone()[0])
    return None


def features(changes):
    """Combine eligible changes first. Even a long chapter has at most one vote per metric."""
    clean = [c for c in changes if c["kind"] == "replace" and not c["flags"] and min(c["chars"]) > 0]
    require(clean, "没有可学习的改写。纯增删和涉及数字、否定词的改动不计入学习。")
    left, right = ("\n".join(c[side]["text"] for c in clean) for side in ("before", "after"))
    a, b = [measure(text).summary() for text in (left, right)]
    pairs = {}

    def vote(key, old, new, threshold):
        if old is not None and new is not None and abs(new-old) >= threshold:
            pairs[key] = [old, new]

    x, y = a["chars"], b["chars"]
    if not a["missing"] and not b["missing"]:
        vote("talk", a["values"]["talk"], b["values"]["talk"], 12)
    first, last = (Counter(editions.EXPLANATIONS.findall(txt)) for txt in (left, right))
    vote("explain", sum(first.values()), sum(last.values()), 1)
    if min(x, y) >= .75 * max(x, y):
        vote("paragraphs", a["paragraphs"], b["paragraphs"], 1)
    if min(a["sentences"], b["sentences"]) >= 3:
        vote("sentence", a["values"]["sentence"], b["values"]["sentence"], 4)
    if max(x, y) >= 30:
        vote("length", x, y, max(x, y)*.25)
    require(pairs, "没有明显的写法变化。可继续手动记录偏好，或换一组改动更集中的片段。")
    # Only fixed dictionary entries, never copy arbitrary phrases from a manuscript.
    cues = {word:last[word]-first[word] for word in first.keys() | last.keys() if first[word]!=last[word]}
    return dict(values=pairs, cues=cues, included=len(clean), skipped=len(changes)-len(clean))


def documents(ledger):
    docs = {}
    position = 0
    for d in ledger.db.execute("SELECT id,kind,title,digest FROM chapters ORDER BY pos"):
        if d["kind"] == "final":
            position += 1
        docs[d["id"]] = dict(d, number=position if d["kind"]=="final" else 0)
    return docs


def read_pairs(db, docs):
    if not version(db):
        return []
    items = []
    for entry in db.execute("SELECT seq,uid,body FROM style_pairs ORDER BY seq DESC"):
        row = json.loads(entry["body"])
        reasons = []
        for role, tag in (("draft", "试稿"), ("final", "定稿")):
            ref = row[role]
            if ref:
                doc = docs.get(ref["id"])
                if not doc or doc["kind"] != role or doc["digest"] != ref["stamp"]:
                    reasons.append(tag+"已修改或移除")
        anchor = row["anchor"]
        if anchor and docs.get(anchor, {}).get("number") != row["through"]:
            reasons.append("参考章序已变化")
        row.update(id=entry["uid"], seq=entry["seq"], reasons=reasons)
        items.append(row)
    return items


def observations(key, votes, positive):
    aligned = [(item, a, b) for item, a, b in votes if (b>a)==positive]
    if key == "explain":
        counts = Counter(word for item, _, _ in aligned for word, n in item.get("cues",{}).items()
                         if (n>0)==positive and editions.EXPLANATIONS.fullmatch(word))
        recurring = sorted(w for w, n in counts.items() if n>=3 and 4*n>=3*len(votes))
        if recurring:
            return "多次"+("补入" if positive else "删减")+"了"+"、".join("“"+w+"”" for w in recurring[:3])+"。"
    if key == "length":
        ratio = median(b/a for _,a,b in aligned)
        return f"同向改写中，定稿篇幅与试稿之比的中位数为 {ratio:.0%}。"
    unit = RULES[key][1]
    before = median(a for _,a,_ in aligned)
    after = median(b for _,_,b in aligned)
    return f"同向样本中，{RULES[key][0]}的典型变化为 {before:g}{unit} → {after:g}{unit}。"


def trends(items):
    groups = defaultdict(list)
    for row in items:
        if row["reasons"]:
            continue
        for key, (old, new) in row["values"].items():
            groups[(row["scene"], key)].append((row, old, new))
    result = {}
    for (scene, key), votes in groups.items():
        up = sum(new > old for _, old, new in votes)
        down = len(votes)-up
        positive = up > down
        support, opposed = max(up, down), min(up, down)
        stable = support >= 3 and support*4 >= len(votes)*3
        status = "ready" if stable else "mixed" if opposed else "collect"
        name, unit, decreasing, increasing = RULES[key]
        title, advice = increasing if positive else decreasing
        note = observations(key, votes, positive) if stable else ""
        if key == "explain" and note.startswith("多次"):
            advice = "这类场景以往"+note+advice
        elif stable and key in ("talk","sentence"):
            advice += note+"只参考节奏，按场景需要调整。"
        token = digest(json.dumps([scene, key, positive]))
        latest = max((v[0] for v in votes), key=lambda r:r["through"])
        evidence = [dict(seq=r["seq"], id=r["id"], old=old, new=new, supports=(new>old)==positive)
                    for r, old, new in votes]
        result[token] = dict(id=token, status=status, scene=scene, metric=key, name=name, unit=unit,
                             title=title if up != down else name+"方向不一", body=advice if stable else "", note=note,
                             anchor=latest["anchor"], through=latest["through"], evidence=evidence,
                             support=support, opposed=opposed)
    return result


def pin(catalog, token, previous=None):
    """Preserve the confirmed evidence set when newer observations agree."""
    entry = catalog.get(token)
    require(entry and entry["status"] == "ready", "风格样本不足或改法分歧，请重新核对写作偏好")
    refs = [v["id"] for v in entry["evidence"]]
    if previous:
        require(set(previous["refs"]) <= set(refs), "已确认的风格样本发生变化，请重新核对")
        return previous
    return dict(refs=refs, through=entry["through"], title=entry["title"], scene=entry["scene"])


def active_links(ledger):
    from . import planning
    return {r["study"]:r for r in planning.records(ledger.db) if r.get("study") and not r["archived"]}


def present(item, docs):
    def title(role):
        ref = item[role]
        return "粘贴稿" if not ref else docs.get(ref["id"], {}).get("title", "已移除")
    return dict(id=item["id"], seq=item["seq"], scene=item["scene"], draft=title("draft"), final=title("final"),
                through=item["through"], reasons=item["reasons"], included=item["included"], skipped=item["skipped"],
                metrics=[dict(name=RULES[k][0], unit=RULES[k][1], old=a, new=b)
                         for k,(a,b) in item["values"].items()])


def review(ledger):
    docs = documents(ledger)
    items = read_pairs(ledger.db, docs)
    catalog = trends(items)
    links = active_links(ledger)
    for key, entry in catalog.items():
        record = links.get(key)
        entry["card"] = record["id"] if record else None
    return dict(samples=[present(r, docs) for r in items], trends=list(catalog.values()))


def new_sample(ledger, action, items, docs):
    scene = label(action.get("scene"), "场景")
    require(len(scene) <= 24, "场景最多 24 字符")
    sides = {}
    stamps = []
    for kind in ("draft", "final"):
        source = action.get(kind)
        sides[kind] = editions.read(source, kind, ledger)
        stamps.append(digest("".join("".join(line.split()) for _,line in sides[kind])))
    sources = [action[k].get("doc") for k in ("draft", "final")]
    for row in items:
        if row["reasons"]:
            continue
        require(not set(stamps).intersection(row["stamps"]) and
                not any(ref and ref["id"] in sources for ref in (row["draft"], row["final"])),
                f"与样本 {row['seq']} 重复。请使用不同的试稿和定稿，或先移除原样本。")
    changes = editions.compare_lines(**sides)["changes"]
    info = features(changes)
    for kind, key in zip(("draft", "final"), sources):
        info[kind] = dict(id=key, stamp=docs[key]["digest"]) if key else None
    anchor = sources[1] or next((k for k in reversed(docs) if docs[k]["number"]), None)
    return dict(info, scene=scene, stamps=stamps, anchor=anchor, through=docs[anchor]["number"] if anchor else 0)


def change(ledger, action):
    require(ledger.book, "请先打开本书的档案")
    db = ledger.db
    docs = documents(ledger)
    old = read_pairs(db, docs)
    if action["op"] == "study-add":
        row = new_sample(ledger, action, old, docs)
        uid = secrets.token_hex(12)
        db.execute(SCHEMA)
        db.execute("INSERT INTO style_pairs(uid,body) VALUES (?,?)", (uid, json.dumps(row, ensure_ascii=False)))
    else:
        uid = ident(action.get("id"))
        require(any(r["id"]==uid for r in old), "这份样本已不存在")
        db.execute("DELETE FROM style_pairs WHERE uid=?", (uid,))
    new = read_pairs(db, docs)
    item = next(r for r in old+new if r["id"]==uid)
    before, after = trends(old), trends(new)
    paused = []
    for token, card in active_links(ledger).items():
        try:
            pin(before, token, card["pins"]["study"])
        except ValueError:
            continue
        try:
            pin(after, token, card["pins"]["study"])
        except ValueError:
            paused.append(card["title"])
    return dict(sample=present(item,docs), paused=paused, count=1, warnings=[])
