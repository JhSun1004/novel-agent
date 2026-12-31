"""Run a reproducible editorial session on the bundled synthetic fixture only."""
import json
from pathlib import Path

from .ledger import Ledger, read_object

FIXTURE = Path(__file__).resolve().parent.parent / "examples" / "radio"
VIEWS = {"author": "作者", "reader": "读者", "character:方禾": "方禾"}


def case():
    stages = []
    with Ledger() as ledger:
        def save():
            report = ledger.report()
            for ruling in report["rulings"]:
                ruling.pop("at", None)
            docs = ledger.docs()
            report["briefs"] = {
                doc: {v: ledger.brief(doc, v) for v in VIEWS}
                for doc in docs if docs[doc]["kind"] == "final"}
            report["docs"] = {k: {"title": d["title"], "body": d["body"], "kind": d["kind"]}
                              for k, d in docs.items()}
            stages.append(report)

        ledger.sync(FIXTURE / "first.json", apply=True)
        ids = ledger.propose(read_object(FIXTURE / "notes.json"))
        ledger.decide(ids, "accept")
        save()
        ledger.decide(["names"], "correct", text="老严负责维修，严老师是夜班主持。两人同姓。",
                      reason="作者确认电话簿和排班表记的是两个人。")
        save()
        change = ledger.sync(FIXTURE / "revised.json", apply=True)
        save()
        new = ledger.propose(read_object(FIXTURE / "repair.json"))
        ledger.decide(new, "accept")
        ledger.decide(["leave", "broadcast", "heard", "caller", "permission"], "retire",
                      reason="请假记录混淆了两人，播出相关判断由修订版证据替代。下一场提纲留给作者决定。")
        save()
    return {"stages": stages, "impact": list(change["impact"]), "new": new, "views": VIEWS}


def demo(path=None):
    data = case()
    if path:
        template = Path(__file__).with_name("demo.html").read_text(encoding="utf-8")
        payload = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
        with Path(path).open("x", encoding="utf-8") as out:
            out.write(template.replace("/*__SCENE_DATA__*/null", payload))
    stage = data["stages"][2]
    print("《零点来电》 · 自拟演示，离线运行")
    print("01  初版采纳", len(stage["notes"]), "条示例记录，其中一条故意误认身份。")
    print("02  作者裁定", stage["rulings"][0]["replacement"], "关联的请假记录待核。")
    print("03  修改第二章，新增待核", len(data["impact"]), "条")
    for key in data["impact"]:
        row = stage["notes"][key]
        print("    ", row["doc"], key, "←", "、".join(row["via"] or row["reasons"]))
    print("04  重新举证后，方禾的写作材料")
    for row in data["stages"][-1]["briefs"]["air-4"]["character:方禾"]["records"]:
        print("    ", row["text"])
    if path:
        print("查看交互演示", path)
