"""Incremental chapter reading. The archive worker cannot make author decisions."""
import json
import re
from collections import defaultdict

from .ledger import claim_key, digest, evaluate, label, locate, prefixes, require
from .reading import MIND, context_for, model_notes, movement, pieces, rules, subject

RULES_VERSION = "rules-4"
MODEL_VERSION = "local-1"


def storage(db):
    # Existing 0.1 ledgers stay readable. Preview never initializes tables.
    db.execute("""CREATE TABLE IF NOT EXISTS archive_tags(
        note TEXT PRIMARY KEY REFERENCES notes(id), prefix TEXT NOT NULL, people TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS archive_jobs(
        doc TEXT PRIMARY KEY, prefix TEXT NOT NULL, engine TEXT NOT NULL, warnings TEXT NOT NULL)""")


def jobs(ledger):
    if not ledger.has_archive():
        return {}
    return {r["doc"]: dict(r, warnings=json.loads(r["warnings"]))
            for r in ledger.db.execute("SELECT * FROM archive_jobs")}


def stamp(db):
    return db.execute("PRAGMA data_version").fetchone()[0], db.total_changes


def signature(row):
    return (row["doc"], *claim_key(row), row["quote"], row["proof"], tuple(sorted(row["needs"])))


def premise_id(key):
    # A manual record may already use a local name such as n1. "~" is not a valid ledger id.
    return "~" + key if re.fullmatch(r"n[1-9][0-9]{0,6}", key) else key


def check_row(row, doc, source, aliases, available, last):
    fields = {"id", "layer", "text", "quote", "people", "needs"}
    require(isinstance(row, dict) and fields <= set(row) <= fields | {"who"},
            "候选缺少必填字段或带有额外字段")
    name = row["id"]
    require(isinstance(name, str) and re.fullmatch(r"n[1-9][0-9]{0,6}", name)
            and name not in aliases and name not in available, "候选局部编号无效或重复")
    layer = row["layer"]
    require(layer in ("fact", "reader", "character"), "正文层次无效")
    who = label(row.get("who"), "人物") if layer == "character" else ""
    require(who or not row.get("who"), "who 只能用于人物认知")
    text, quote = label(row["text"], "判断"), label(row["quote"], "引文")
    require(len(text) <= 300 and len(quote) <= 400 and quote in source, "判断过长或引文不在本段")
    line, proof = locate(doc, quote)
    require(line and doc["body"].index(quote) >= last, "缺少按顺序出现的章内唯一引文")
    people = row["people"]
    require(isinstance(people, list) and len(people) <= 12 and all(
        label(p, "人物") == p and len(p) <= 32 and p in quote for p in people)
        and len(set(people)) == len(people) and (not who or who in people),
        "人物必须逐字出现在引文里，且不得重复或遗漏知情者")
    needs = row["needs"]
    require(isinstance(needs, list) and all(isinstance(k, str) and (k in aliases or k in available)
            for k in needs) and len(set(needs)) == len(needs), "前提未提供、尚未出现或重复")
    parents = [aliases.get(k, k.removeprefix("~")) for k in needs]
    require(None in parents or len(set(parents)) == len(parents), "前提重复")
    return dict(doc=doc["id"], text=text, layer=layer, who=who, quote=quote, needs=parents,
                people=people, proof=proof, status="pending")


class Batch:
    def __init__(self, doc, prefix, previous, notes, blocked, held):
        self.doc, self.prefix = doc, prefix
        self.notes, self.blocked = notes, blocked
        self.lookup = {signature(r): r for r in previous}
        self.held = {signature(r)[:-1] for r in held}
        self.approved = {signature(r)[:-1]: r for r in previous if r["status"] == "accepted"}
        self.rows = {}
        self.warnings = []
        self.last = -1

    def read(self, rows, source, prior):
        aliases, available = {}, {r["id"] for r in prior}
        for row in rows:
            record = check_row(row, self.doc, source, aliases, available, self.last)
            if record["layer"] == "fact":
                match = subject(record["quote"])
                if match and not match.start() and re.fullmatch(MIND, match["verb"]):
                    line = locate(self.doc, record["quote"])[0]
                    self.warnings.append(f"第 {line} 行「{match['who']}{match['verb']}」被列为事实，"
                                         "请核对是否应归入人物认知，勿将误信直接采纳为事实")
            self.last = self.doc["body"].index(record["quote"])
            key = signature(record) if None not in record["needs"] else None
            if key is None or claim_key(record) in self.blocked:
                aliases[row["id"]] = None
                self.warnings.append(f"第 {locate(self.doc, record['quote'])[0]} 行涉及已拒绝、裁定或停用的判断，跳过")
                continue
            if key[:-1] in self.approved:
                # An existing author decision owns its evidence and dependencies.
                record = self.approved[key[:-1]]
            elif key[:-1] in self.held:
                aliases[row["id"]] = None
                self.warnings.append(f"第 {locate(self.doc, record['quote'])[0]} 行已有待核判断，请先复核原有前提")
                continue
            elif key in self.lookup:
                record = self.lookup[key]
            else:
                base = "a" + digest(json.dumps([self.prefix, key], ensure_ascii=False))[:12]
                code = base
                n = 1
                while code in self.notes or code in self.rows:
                    n += 1
                    code = f"{base}-{n}"
                record.update(id=code, prefix=self.prefix)
                self.lookup[key] = record
            self.rows[record["id"]] = record
            aliases[row["id"]] = record["id"]

    def commit(self, ledger, docs, engine, old, before, reset_tail):
        fresh = [r for key, r in self.rows.items() if key not in self.notes]
        pending = [k for k in old if k not in self.rows and "prefix" in self.notes[k]
                   and not self.notes[k].get("smart") and self.notes[k]["status"] == "pending"]
        if not self.rows:
            self.warnings.append("本次未提取可登记的记录，请核读本章")
        with ledger.transaction():
            db = ledger.db
            require(stamp(db) == before, "建档期间资料已变化，已放弃本章，请重试")
            storage(db)
            items = [{k: row[k] for k in ("id", "doc", "layer", "text", "quote", "who", "needs")}
                     for row in fresh]
            added = ledger._insert(items, docs, self.notes, self.blocked)
            db.executemany("INSERT INTO archive_tags VALUES (?,?,?)", [
                (r["id"], self.prefix, json.dumps(r["people"], ensure_ascii=False)) for r in fresh])
            # Only machine proposals which the author has never acted on can be replaced.
            db.executemany("UPDATE notes SET status='superseded' WHERE id=? AND status='pending'",
                           [(key,) for key in pending])
            if reset_tail:
                db.execute("DELETE FROM archive_jobs WHERE doc IN (SELECT id FROM chapters WHERE pos>?)",
                           (self.doc["pos"],))
            db.execute("INSERT OR REPLACE INTO archive_jobs VALUES (?,?,?,?)",
                       (self.doc["id"], self.prefix, engine, json.dumps(self.warnings, ensure_ascii=False)))
        return dict(doc=self.doc["id"], added=added, replaced=pending, warnings=self.warnings)


def archive(ledger, *, preview=False, limit=None, model=None, port=1234, endpoint=None):
    require(limit is None or limit > 0, "每批章数必须大于零")
    engine = RULES_VERSION if model is None else f"{MODEL_VERSION}/{port}/{label(model, '模型名称')}"
    if endpoint is not None:
        require(model, "使用 API 需要指定模型名")
        engine = f"api-1/{digest(endpoint)}/{model}"
    db = ledger.db
    version, docs, previous = stamp(db), ledger.docs(), jobs(ledger)
    require(ledger.book, "请先导入章节清单")
    fingerprints = prefixes(docs)
    out = dict(book=ledger.book, engine=engine, preview=preview, excluded=[], blank=[],
               unchanged=[], queue=[], remaining=[], processed=[])
    for key, doc in docs.items():
        if doc["kind"] != "final":
            out["excluded"].append(key)
        elif key not in fingerprints:
            out["blank"].append(key)
        else:
            job = previous.get(key)
            if not out["queue"] and job and job["prefix"] == fingerprints[key] and job["engine"] == engine:
                out["unchanged"].append(key)
            else:
                out["queue"].append(key)
    if limit:
        out["remaining"] = out["queue"][limit:]
        out["queue"] = out["queue"][:limit]
    if preview or not out["queue"]:
        return out

    notes = ledger.notes()
    by_doc, rulings = defaultdict(list), defaultdict(list)
    for key, row in notes.items():
        by_doc[row["doc"]].append(key)
    for rule in ledger.rulings():
        if notes[rule["target"]]["layer"] == "plan":
            continue
        rulings[notes[rule["target"]]["doc"]].append({
            "ruling": rule["replacement"], "reason": rule["reason"]})
    blocked = {claim_key(r) for r in notes.values() if r["status"] in ("corrected", "rejected", "retired")}
    # The hypothetical pass is for premise discovery only. Stored status never changes to accepted.
    potential = evaluate(docs, {
        k: dict(n, status="accepted") if n["status"] == "pending" and
        n.get("prefix") == fingerprints.get(n["doc"], False) else n
        for k, n in notes.items()})
    queue = set(out["queue"])
    prior, guards, active, carried = [], [], set(), {}
    for key, prefix in fingerprints.items():
        if not queue:
            break
        doc = docs[key]
        guards.extend(rulings[key])
        eligible = [notes[k] for k in by_doc[key] if potential[k]["state"] == "ready"]
        approved = [n for n in eligible if n["status"] == "accepted"]
        if key in queue:
            require(stamp(db) == version, "建档期间资料已变化，请重试")
            held = [notes[k] for k in by_doc[key] if potential[k]["state"] == "check"]
            batch = Batch(doc, prefix, eligible, notes, blocked, held)
            try:
                if model is None:
                    rows, warnings = rules(doc, carried)
                    batch.warnings.extend(warnings)
                    batch.read(rows, doc["body"], prior)
                else:
                    for offset, source in pieces(doc["body"]):
                        current = [dict(r, id=premise_id(r["id"])) for r in batch.rows.values()]
                        context = context_for(prior, current, source)
                        try:
                            batch.read(model_notes(source, context, guards, model, port, endpoint), source, context)
                        except ValueError as error:
                            raise ValueError(f"第 {offset + 1} 字起的片段提取失败。{error}") from error
                result = batch.commit(ledger, docs, engine, by_doc[key], version, not out["processed"])
            except ValueError as error:
                raise ValueError(f"{key} 未提交，之前已完成的章节可保留。{error}") from error
            version = version[0], db.total_changes
            out["processed"].append(result)
            queue.remove(key)
            eligible = approved + [r for r in batch.rows.values() if r["status"] == "pending"]
        for row in sorted(eligible, key=lambda r: doc["body"].find(r["quote"])):
            if row["id"] not in active and all(k in active or notes.get(k, {}).get("doc") == key
                                               for k in row["needs"]):
                # Scope names to this extraction pass without changing stored record ids.
                row = dict(row, id=premise_id(row["id"]))
                prior.append(row)
                if model is None:
                    movement(row, carried)
                active.add(row["id"].removeprefix("~"))
    return out
