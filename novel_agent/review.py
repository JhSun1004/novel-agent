"""Local author review. No model calls, manuscript edits or approval side effects."""
import html
import re
from collections import Counter

from .archive import jobs
from .ledger import LAYERS, STATES, evaluate, prefixes, require


def review(ledger, person=None):
    docs, records, history = ledger.docs(), ledger.notes(), jobs(ledger)
    fingerprints = prefixes(docs)
    current = evaluate(docs, records)
    groups = {}
    for key, source in docs.items():
        if source["kind"] != "final":
            continue
        job = history.get(key)
        if key not in fingerprints:
            status = "空章"
        elif not job:
            status = "待处理"
        elif job["prefix"] != fingerprints[key]:
            status = "待重读"
        else:
            status = job["engine"]
        groups[key] = dict(title=source["title"], status=status, ids=[],
                           warnings=job["warnings"] if job and status == job["engine"] else [])
    people, links, notes = {}, [], {}
    for key, row in current.items():
        if "prefix" not in row or row["state"] not in {"pending", "ready", "check"}:
            continue
        if person is not None and person not in row["people"]:
            continue
        group = groups.setdefault(row["doc"], dict(title="旧版依据", status="来源已移除或改类",
                                                    ids=[], warnings=[]))
        group["ids"].append(key)
        notes[key] = {k: row[k] for k in (
            "doc", "state", "line", "text", "layer", "who", "quote", "needs", "people", "reasons", "via")}
    if person is not None:
        require(notes, "没有匹配的自主建档记录，请按人物索引中的原称查询")
        groups = {k: group for k, group in groups.items() if group["ids"]}
    ordered = {}
    for group in groups.values():
        group["ids"].sort(key=lambda k: (notes[k]["line"] or 10**10, current[k]["seq"]))
        for key in group["ids"]:
            row = ordered[key] = notes[key]
            for name in row["people"]:
                if person is None or name == person:
                    people.setdefault(name, []).append(key)
            for parent in row["needs"]:
                links.append(dict(parent=parent, child=key, source=current[parent]["doc"],
                                  state=current[parent]["state"], text=current[parent]["text"]))
    return dict(book=ledger.book, person=person, chapters=groups, notes=ordered, people=people, links=links,
                counts=dict(Counter(row["state"] for row in ordered.values())))


def plain(text):
    # Rendering manuscript data must not create HTML tags or Markdown image/link syntax.
    return re.sub(r"([\\\x60*_\[\]<>#|!~])", r"\\\1", html.escape(text, quote=False))


def markdown(data):
    items, groups, counts = data["notes"], data["chapters"], data["counts"]
    person = data["person"]
    title = f"{plain(person)}的人物卡" if person else "自主建档审阅"
    lines = [f"# {plain(data['book'])} · {title}", "",
             f"{len(groups)} 章来源 · {len(data['people'])} 个人物称呼 · "
             f"{counts.get('pending', 0)} 条候选 · {counts.get('ready', 0)} 条已采纳可用 · "
             f"{counts.get('check', 0)} 条待核", "",
             "仅供作者审阅。候选须经采纳才能用于写作。人物按原称索引，同名者可能是不同的人。", "",
             "## 事件与提及" if person else "## 人物索引", ""]
    if person:
        for knowledge in (False, True):
            if knowledge:
                lines.extend(["", "## 本人知情与误信", ""])
            matches = [r for r in items.values() if (r["who"] == person) == knowledge]
            for r in matches:
                lines.append(f"- {plain(r['doc'])} · {STATES[r['state']]}　{plain(r['text'])}")
            if not matches:
                lines.append("暂无记录。")
    else:
        for name, keys in data["people"].items():
            refs = "、".join(f"{plain(items[k]['doc'])}（{k}）" for k in keys)
            lines.append(f"- **{plain(name)}**　{refs}")
    if not data["people"]:
        lines.append("暂未提取人物称呼。")
    lines.extend(["", "## 事件与前提", ""])
    if not data["links"]:
        lines.append("暂未登记依赖关系。")
    for edge in data["links"]:
        child = items[edge["child"]]
        lines.append(f"- {plain(edge['source'])}「{plain(edge['text'])}」"
                     f"（{STATES[edge['state']]}）→ {plain(child['doc'])}「{plain(child['text'])}」"
                     f"（{STATES[child['state']]}）")
    lines.extend(["", "## 逐章核对", ""])
    for key, group in groups.items():
        lines.extend([f"### {plain(group['title'])} · {plain(key)}", "", f"处理状态　{plain(group['status'])}", ""])
        for warning in group["warnings"]:
            lines.append(f"- 提醒　{plain(warning)}")
        if group["warnings"]:
            lines.append("")
        for code in group["ids"]:
            row = items[code]
            layer = row["who"] + "的认知" if row["who"] else LAYERS[row["layer"]]
            line = row["line"] if row["line"] else "待定位"
            lines.append(f"- **{STATES[row['state']]}** · {plain(layer)} · {code} · 原稿第 {line} 行")
            if row["text"] == row["quote"]:
                lines.append(f"  - 原句摘录　{plain(row['quote'])}")
            else:
                lines.append(f"  - 判断　{plain(row['text'])}")
                lines.append(f"  - 登记引文　{plain(row['quote'])}")
            if row["needs"]:
                lines.append("  - 依赖　" + "、".join(plain(k) for k in row["needs"]))
            if row["reasons"]:
                lines.append("  - 复核　" + "、".join(plain(r) for r in row["reasons"] + row["via"]))
        lines.append("")
    return "\n".join(lines).strip() + "\n"
