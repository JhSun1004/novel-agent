"""Evidence-level entity disambiguation. Machine suggestions never change the ledger."""
import json
import re
from collections import defaultdict

from .ledger import digest, evaluate, ident, label, prefixes, require
from .reading import SUBJECT
from .signals import KINDS, ROLE, VERBS, parse


def code(prefix, *fields):
    return prefix + digest(json.dumps(fields, ensure_ascii=False))[:16]


def journal(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='entity_log'").fetchone():
        return []
    return [dict(r, value=json.loads(r["value"])) for r in db.execute("SELECT * FROM entity_log ORDER BY seq")]


def bits(note, signal):
    """Source-relative offsets distinguish two occurrences in the same sentence."""
    quote = note["quote"]
    result = {}
    if signal:
        for part in signal["parts"].values():
            result[part["kind"], part["offset"], part["name"]] = part
    names = set(note.get("people", ()))
    if note["who"]:
        names.add(note["who"])
    if not names and not signal:
        names.update(m["who"] for m in SUBJECT.finditer(quote))
    for name in sorted(names, key=lambda n: (-len(n), n)):
        for hit in re.finditer(re.escape(name), quote):
            start, end = hit.span()
            if any(start < p["offset"] + len(p["name"]) and p["offset"] < end for p in result.values()):
                continue
            title = re.search(ROLE + "$", quote[:start])
            result["person", start, name] = dict(kind="person", name=name, offset=start,
                                                  role=title[0] if title else "")
    return sorted(result.values(), key=lambda p: p["offset"])


def collect(ledger, at=None):
    docs, notes = ledger.docs(), ledger.notes()
    require(ledger.book and (at is None or at in docs), "请先同步作品并指定有效的断点")
    limit = docs[at]["pos"] if at is not None else len(docs)
    current, fingerprints = evaluate(docs, notes), prefixes(docs)
    # Keep valid source spans editable even when a binding conflict puts their claim on hold.
    sources = current
    if any(n.get("entity_hold") for n in notes.values()):
        sources = evaluate(docs, {k: dict(n, entity_hold=[]) for k, n in notes.items()})
    mentions, events, evidence, stale = {}, {}, {}, []
    ordered = []
    for n in sources.values():
        doc = docs.get(n["doc"])
        if not doc or doc["pos"] > limit or doc["kind"] != "final" or n["layer"] == "plan":
            continue
        if n["state"] not in {"ready", "pending", "check"}:
            continue
        if (n["state"] == "check" or not n["line"] or
                (n["state"] == "pending" and n.get("prefix", fingerprints.get(n["doc"])) != fingerprints.get(n["doc"]))
                or any(r != "前提待核或未采纳" for r in n["reasons"])):
            stale.append(n["id"])
            continue
        ordered.append((doc["pos"], doc["body"].find(n["quote"]), n["seq"], current[n["id"]]))
    for _, start, _, n in sorted(ordered):
        note, src, quote = n["id"], n["doc"], n["quote"]
        signal = parse(quote)
        row = {k: n[k] for k in ("doc", "line", "layer", "who", "quote", "text", "state")}
        row["identity_conflicts"] = n.get("entity_hold", [])
        row["mentions"] = []
        line_start = docs[src]["body"].rfind("\n", 0, start) + 1
        for part in bits(n, signal):
            offset = start - line_start + part["offset"]
            mid = code("m", src, n["proof"], offset, part["kind"], part["name"])
            data = mentions.setdefault(mid, dict(part, column=offset + 1, doc=src, line=n["line"],
                                                  notes=[], quote=quote))
            data["notes"].append(note)
            row["mentions"].append(mid)
        evidence[note] = row
        if signal and n["layer"] == "fact":
            refs = {role: code("m", src, n["proof"], start - line_start + p["offset"], p["kind"], p["name"])
                    for role, p in signal["parts"].items()}
            event = code("e", note, signal["verb"], signal["relation"], refs)
            events[event] = dict(note=note, verb=signal["verb"], relation=signal["relation"], refs=refs)
    log = journal(ledger.db)
    last = {x["ref"]: x["value"] for x in log}
    for mid, row in mentions.items():
        row["entity"] = last.get(mid, {}).get("to", "")
    for eid, event in events.items():
        ids = {k: mentions[ref]["entity"] for k, ref in event["refs"].items()}
        saved = last.get(eid, {})
        event.update(ids=ids, decision=saved.get("vote", ""))
        if event["decision"] == "ignore":
            state = "ignored"
        elif event["decision"] != "accept":
            state = "pending"
        elif ids != saved["ids"] or not consistent(event["verb"], ids):
            state = "check"
        else:
            state = evidence[event["note"]]["state"]
        event["state"] = state
    return dict(book=ledger.book, at=at, mentions=mentions, events=events, evidence=evidence,
                stale=stale), log


def consistent(verb, ids):
    if any(not v or v == "-" for v in ids.values()):
        return False
    if verb == "alias":
        return ids["actor"] == ids.get("other", ids.get("alias"))
    if verb == "exchange":
        return ids["item"] != ids["received"]
    if "other" in ids:
        return ids["actor"] != ids["other"]
    return True


def suggest(data):
    mentions = data["mentions"]
    groups = defaultdict(list)
    for mid, row in mentions.items():
        groups[row["kind"], row["name"]].append(mid)
    conflicts = []
    for (kind, name), keys in groups.items():
        roles, assigned, by_role, seen = set(), set(), defaultdict(set), set()
        repeated = False
        for key in keys:
            m = mentions[key]
            if m["entity"] == "-":
                continue
            if m["role"]:
                roles.add(m["role"])
            if m["entity"]:
                assigned.add(m["entity"])
                by_role[m["role"]].add(m["entity"])
            for note in m["notes"]:
                if note in seen:
                    repeated = True
                seen.add(note)
        mixed = len(roles) > 1 or len(assigned) > 1 or repeated
        if mixed:
            conflicts.append(dict(kind=kind, name=name, roles=sorted(roles), ids=sorted(assigned),
                                  repeated=repeated, mentions=keys))
        proposed = {}
        for key in keys:
            m = mentions[key]
            role, existing = m["role"], m["entity"]
            options = by_role[role] if mixed else assigned
            if existing:
                target, why = existing, "已忽略" if existing == "-" else "作者已指定"
            elif mixed and (not role or len(options) > 1 or (repeated and len(roles) <= 1)):
                target, why = "", "同称指向不明，请逐处指定"
            elif len(options) == 1:
                target, why = next(iter(options)), "同称且身份线索相符" if role else "原称相同，待确认"
            else:
                bucket = role if mixed else ""
                target = proposed.setdefault(bucket, code(kind[0], key))
                why = "按身份线索暂分" if mixed else "按原称暂分"
            m.update(proposal=target, why=why)
    aliases = defaultdict(set)
    for event in data["events"].values():
        if event["verb"] != "alias" or event["state"] == "ignored":
            continue
        refs = event["refs"]
        source = mentions[refs["actor"]]["proposal"]
        alt = mentions[refs.get("alias") or refs["other"]]
        if source and source != "-":
            aliases[alt["name"]].add(source)
    for name, targets in aliases.items():
        keys = groups["person", name]
        assigned = {mentions[k]["entity"] for k in keys} - {"", "-"}
        if len(targets | assigned) > 1:
            conflicts.append(dict(kind="person", name=name, ids=sorted(targets | assigned),
                                  roles=[], repeated=False, mentions=keys))
        for key in keys:
            row = mentions[key]
            if not row["entity"] and row["proposal"]:
                if len(targets | assigned) > 1:
                    row.update(proposal="", why="化名有多个可能身份")
                elif not row["role"]:
                    row.update(proposal=next(iter(targets)), why="原文明确提及化名，待确认")
    data["conflicts"] = conflicts
    return data



def mark_conflicts(rows, bindings, docs):
    """Hold literal item dependencies contradicted by author-confirmed identities."""
    cache = {}
    def roles(n):
        if n["id"] in cache:
            return cache[n["id"]]
        signal = parse(n["quote"]) if n["layer"] == "fact" else None
        if signal is None or n["doc"] not in docs:
            return None
        body = docs[n["doc"]]["body"]
        start = body.find(n["quote"])
        if start < 0:
            return None
        column = start - body.rfind("\n", 0, start) - 1
        mapped = {}
        for role, p in signal["parts"].items():
            mid = code("m", n["doc"], n["proof"], column + p["offset"], p["kind"], p["name"])
            mapped[role] = (p["name"], bindings.get(mid))
        cache[n["id"]] = (signal["verb"], mapped)
        return cache[n["id"]]

    def distinct(a, b):
        return a[0] == b[0] and a[1] not in (None, "", "-") and b[1] not in (None, "", "-") and a[1] != b[1]

    for n in rows.values():
        if not n["needs"] or n["status"] not in ("pending", "accepted"):
            continue
        usage = roles(n)
        if not usage or usage[0] not in ("use", "exchange"):
            continue
        for dep in n["needs"]:
            source = roles(rows[dep])
            if not source or source[0] not in ("obtain", "transfer", "exchange"):
                continue
            _, part = source
            owner = part.get("other", part["actor"])
            obj = part.get("received", part["item"])
            user, used = usage[1]["actor"], usage[1]["item"]
            if obj[0] == used[0] and (distinct(owner, user) or distinct(obj, used)):
                n.setdefault("entity_hold", []).append(dep)


def sheet(ledger, data=None, log=None):
    if data is None:
        data, log = collect(ledger)
        suggest(data)
    revision = digest(json.dumps([ledger.version(), log], ensure_ascii=False, sort_keys=True))
    bindings, events = [], []
    for ref, m in data["mentions"].items():
        bindings.append(dict(ref=ref, kind=m["kind"], name=m["name"], role=m["role"],
                             source=f"{m['doc']} / {m['line']} 行 {m['column']} 列", quote=m["quote"],
                             why=m["why"], current=m["entity"], to=m["proposal"]))
    for eid, e in data["events"].items():
        proposed = {role: data["mentions"][k]["proposal"] for role, k in e["refs"].items()}
        vote = e["decision"]
        if not vote:
            vote = "accept" if consistent(e["verb"], proposed) else ""
        elif e["state"] == "check":
            vote = ""
        events.append(dict(ref=eid, note=e["note"], verb=VERBS[e["verb"]], refs=e["refs"],
                           quote=data["evidence"][e["note"]]["quote"], vote=vote))
    return dict(book=data["book"], revision=revision, bindings=bindings, events=events)


def changes(rows, template, field):
    require(isinstance(rows, list), "审核表条目需要数组")
    known, seen = {row["ref"]: row for row in template}, set()
    for row in rows:
        require(isinstance(row, dict) and isinstance(row.get("ref"), str), "审核表条目无效")
        ref = row["ref"]
        require(ref in known and ref not in seen and field in row, "审核目标缺失、重复或已失效")
        require(row == dict(known[ref], **{field: row[field]}), f"{ref} 仅可修改 {field}")
        seen.add(ref)
        yield ref, row[field]


def resolve(ledger, bundle, *, apply=False, reason="作者核对"):
    """Preview or append one atomic decision batch. Never accept or rewrite a source note."""
    reason = label(reason, "说明")
    with ledger.transaction():
        data, log = collect(ledger)
        current = sheet(ledger, suggest(data), log)
        require(isinstance(bundle, dict) and set(bundle) == set(current) and
                bundle["book"] == current["book"] and bundle["revision"] == current["revision"],
                "审核表不属于当前版本，请重新导出")
        kinds = {x["value"]["to"]: x["value"]["kind"] for x in log if x["value"].get("to") not in (None, "", "-")}
        updates, warnings = [], []
        mentions = data["mentions"]
        for ref, to in changes(bundle["bindings"], current["bindings"], "to"):
            m = mentions[ref]
            if to not in ("", "-"):
                ident(to)
                require(kinds.setdefault(to, m["kind"]) == m["kind"], f"{to} 不可跨实体类型绑定")
            if to != m["entity"]:
                updates.append((ref, dict(to=to, kind=m["kind"], name=m["name"], doc=m["doc"],
                                          line=m["line"], previous=m["entity"])))
                m["entity"] = to
        for ref, vote in changes(bundle["events"], current["events"], "vote"):
            e = data["events"][ref]
            require(vote in ("accept", "ignore", ""), "vote 仅可填 accept、ignore 或空字符串")
            ids = {role: mentions[k]["entity"] for role, k in e["refs"].items()}
            if vote == "accept" and not consistent(e["verb"], ids):
                warnings.append(f"{ref} 身份未定或角色冲突，暂不采纳该关系")
                vote = ""
            if vote == "accept" and e["decision"] == "accept" and e["ids"] != ids:
                warnings.append(f"{ref} 绑定已移动，请重新核对该关系")
                vote = ""
            if vote != e["decision"] or (vote == "accept" and e["state"] == "check"):
                updates.append((ref, dict(vote=vote, ids=ids, note=e["note"], verb=e["verb"])))
        if apply and updates:
            db = ledger.db
            db.execute("""CREATE TABLE IF NOT EXISTS entity_log(
                seq INTEGER PRIMARY KEY, ref TEXT NOT NULL, value TEXT NOT NULL,
                reason TEXT NOT NULL, at TEXT DEFAULT CURRENT_TIMESTAMP)""")
            db.executemany("INSERT INTO entity_log(ref,value,reason) VALUES (?,?,?)",
                           [(ref, json.dumps(value, ensure_ascii=False), reason) for ref, value in updates])
        return dict(applied=apply, changes=len(updates), warnings=warnings,
                    unresolved=[k for k, m in mentions.items() if not m["entity"]],
                    decisions=[dict(ref=ref, **value) for ref, value in updates])



def character_brief(ledger, at, view):
    """An entity is an author tool. A model may see only one of its named personas."""
    data, log = collect(ledger, at)
    mentions = data["mentions"]
    explicit = view.startswith("person:")
    if explicit:
        key, _, name = view[7:].partition(":")
        names = {m["name"] for m in mentions.values() if m["entity"] == key and m["kind"] == "person"}
        require(key and key != "-" and names and (not name or name in names), "此断点没有匹配的人物身份")
        require(name or len(names) == 1, "该人物有多个原称，请用 person:编号:原称 限定单一口吻")
        name = name or next(iter(names))
    else:
        name = view[10:]
        relevant = [m for m in mentions.values() if m["kind"] == "person" and m["name"] == name]
        assigned = {m["entity"] for m in relevant} - {"", "-"}
        ambiguous = any(c["name"] == name and c["kind"] == "person" for c in suggest(data)["conflicts"])
        managed = any(row["value"].get("kind") == "person" and row["value"].get("name") == name
                      for row in log)
        require(not ambiguous and len(assigned) <= 1, "原称有歧义，请用 person:编号:原称 查询")
        if not managed:
            return None  # Backward compatibility for untracked v0.2 and manual character notes.
        require(len(assigned) == 1, "此称呼尚未确认归属，请核对实体审核表")
        key = next(iter(assigned))
    docs, rows = ledger.docs(), []
    for row in data["evidence"].values():
        if row["state"] != "ready" or row["layer"] != "character" or row["who"] != name:
            continue
        owners = [mentions[m]["entity"] for m in row["mentions"]
                  if mentions[m]["kind"] == "person" and mentions[m]["name"] == name]
        if owners == [key]:
            rows.append(dict(pos=docs[row["doc"]]["pos"], text=row["text"]))
    return dict(view="character:" + name, through=docs[at]["pos"], records=rows)


def summarize(data):
    """Fold only fully approved events in narrative order, recording gaps instead of guessing."""
    cards, issues = {}, []
    for eid, event in data["events"].items():
        if data["evidence"][event["note"]]["identity_conflicts"]:
            issues.append(dict(event=eid, message="同名的人物或物件已分开，原有前提待核"))
    for mid, m in data["mentions"].items():
        key = m["entity"]
        if not key or key == "-":
            continue
        card = cards.setdefault(key, dict(kind=m["kind"], names=[], roles=[], mentions=[],
                                          events=[], state={}))
        for field, value in (("names", m["name"]), ("roles", m["role"])):
            if value and value not in card[field]:
                card[field].append(value)
        card["mentions"].append(mid)
    for eid, event in data["events"].items():
        if event["state"] == "ignored":
            continue
        ids, verb = event["ids"], event["verb"]
        for key in set(ids.values()) & cards.keys():
            cards[key]["events"].append(eid)
        if event["state"] != "ready":
            continue
        actor = ids["actor"]
        def warn(message):
            issues.append(dict(event=eid, message=message))
        if "item" in ids:
            status = cards[ids["item"]]["state"]
            holder = status.get("holder")
            if holder and holder != actor and verb in ("transfer", "use", "exchange"):
                warn("交出者或使用者与上次接收者不同，请核对中间是否另有交接")
            if verb in ("obtain", "transfer"):
                status.update(holder=ids.get("other", actor), last=eid)
            elif verb == "exchange":
                cards[ids["received"]]["state"].update(holder=actor, last=eid)
        if "ability" in ids:
            status = cards[ids["ability"]]["state"].setdefault("actors", {})
            if verb == "cast" and status.get(actor) == "lose":
                warn("失去能力后再次施展，需核对恢复依据")
            status[actor] = verb
        if "thread" in ids:
            status = cards[ids["thread"]]["state"]
            if verb == "payoff" and status.get("stage") != "open":
                warn("解答前没有找到已确认的未解线索")
                status.update(stage="unpaired", last=eid)
            else:
                status.update(stage="open" if verb == "plant" else "closed", last=eid)
    for card in cards.values():
        if card["kind"] == "person" and len(card["names"]) > 1:
            card["unverified_alias"] = not any(
                data["events"][eid]["verb"] == "alias" and data["events"][eid]["state"] == "ready"
                for eid in card["events"])
    data.update(cards=cards, issues=issues)
    return data


def index(ledger, *, at=None, key=None):
    data, log = collect(ledger, at)
    summarize(suggest(data))
    live = set(data["mentions"]) | set(data["events"])
    data["detached"] = [] if at is not None else sorted({x["ref"] for x in log} - live)
    data["focus"] = key
    if key is not None:
        require(key in data["cards"], "当前断点没有此实体的有效绑定")
        card = data["cards"][key]
        included = set(card["mentions"])
        data["events"] = {k: data["events"][k] for k in card["events"]}
        data["issues"] = [i for i in data["issues"] if i["event"] in data["events"]]
        data["conflicts"] = [c for c in data["conflicts"] if included.intersection(c["mentions"])]
        data["mentions"] = {k: m for k, m in data["mentions"].items() if k in included}
        data["evidence"] = {k: n for k, n in data["evidence"].items() if included.intersection(n["mentions"])}
        data["cards"] = {key: card}
    return data
