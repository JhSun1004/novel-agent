"""Offline by default. Remote inference needs an explicit --api on each command."""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .assistant import MODES, complete, extract, extraction, prepare
from .archive import archive
from .demo import demo
from .ledger import LAYERS, STATES, Ledger, read_object, require
from .review import markdown, review
from . import dossier, entities, provider, usage


def model_options(cmd, *, required=False):
    cmd.add_argument("--rates", nargs=2, metavar=("INPUT","OUTPUT"), help="每百万 Token 的输入与输出单价")
    cmd.add_argument("--cached-rate", help="每百万缓存命中输入 Token 单价，需配合 --rates")
    cmd.add_argument("--model", required=required, help="明确指定调用的模型名")
    target = cmd.add_mutually_exclusive_group()
    target.add_argument("--port", type=int, default=1234, help="本机模型端口")
    target.add_argument("--api", action="store_true", help="允许向 NOVEL_AGENT_API_URL 指定的服务发送所选材料")


def parser():
    cli = argparse.ArgumentParser(prog="python -m novel_agent", description="Novel Agent · 小说协作助手")
    subs = cli.add_subparsers(dest="cmd", required=True)
    for name,info in (("backup","校验并备份本机数据库"),("restore","从备份恢复到新数据库")):
        task=subs.add_parser(name,help=info)
        task.add_argument("source",type=Path)
        task.add_argument("--out",type=Path,required=name=="restore",help="新的数据库文件名")
    show = subs.add_parser("demo", help="运行离线演示")
    show.add_argument("--html", type=Path, help="新建可交互的演示网页")
    from .validation import CASES
    check = subs.add_parser("evaluate", help="使用内置虚构样本实测模型，完整一轮最多 8 次请求")
    model_options(check, required=True)
    check.add_argument("--case", choices=("all", *CASES), default="all")
    check.add_argument("--out", type=Path, help="新建 JSON 实测报告")
    stress = subs.add_parser("stress", help="临时虚构长篇压测，默认离线，指定模型后最多增加 2 次生成")
    model_options(stress)
    stress.add_argument("--chapters",type=int,default=600,help="生成 40 至 3000 章，默认 600")
    stress.add_argument("--out",type=Path,help="新建 JSON 压测报告")
    serial = subs.add_parser("continuity", help="离线连续性对照与三章试写，指定模型后最多 3 次生成")
    model_options(serial)
    serial.add_argument("--out",type=Path,help="新建 JSON 连续性报告")
    craft = subs.add_parser("craft", help="离线文学对照，指定模型后最多 2 次同题试写")
    model_options(craft)
    craft.add_argument("--out",type=Path,help="新建 JSON 文学对照报告")
    scenes = subs.add_parser("behavior", help="三种处境下的人物行为对照，指定模型后最多 3 次试写和 3 次语义审稿")
    model_options(scenes)
    scenes.add_argument("--out",type=Path,help="新建 JSON 多场景报告")
    revise = subs.add_parser("revise", help="内置原稿的初审、局部修订和复核，指定模型后最多 3 次")
    model_options(revise)
    revise.add_argument("--out",type=Path,help="新建 JSON 修订对照报告")
    for name,help_text in (("blind","不标错误位置的档案盲审，指定模型后最多 3 次"),
                           ("longform","三章完整正文、审稿与交接验证，指定模型后最多 12 次")):
        cmd=subs.add_parser(name,help=help_text)
        model_options(cmd)
        cmd.add_argument("--out",type=Path,help="新建 JSON 验证报告")
        if name=="longform":
            cmd.add_argument("--resume",type=Path,help="恢复三章连写报告或断点。不指定模型时仅在本地预检")
    judge=subs.add_parser("rejudge",help="在本机重新裁决已有三章报告或断点，不请求模型")
    judge.add_argument("source",type=Path,help="模型三章报告或断点")
    judge.add_argument("--out",type=Path,help="另存新的 JSON 裁决摘要")
    studio = subs.add_parser("studio", help="启动本地工作台，默认体验临时示例")
    source = studio.add_mutually_exclusive_group()
    source.add_argument("--db", type=Path, help="打开已有档案")
    source.add_argument("--new", type=Path, help="新建独立档案")
    studio.add_argument("--port", type=int, default=0, help="本机端口，默认自动选择")
    studio.add_argument("--open", action="store_true", help="启动时打开浏览器")

    def command(name, help_text):
        cmd = subs.add_parser(name, help=help_text)
        cmd.add_argument("--db", type=Path, required=True, help="本机独立档案路径，例如 radio.db")
        cmd.add_argument("--json", action="store_true", help="输出完整 JSON")
        return cmd

    sync = command("sync", "预览或确认接入全量章节目录")
    timeline = command("timeline","按正文顺序导出时间、位置、伤势和物件线索，仅限作者本地核对")
    timeline.add_argument("--at",required=True,help="截止正文的章节 ID")
    timeline.add_argument("--out",type=Path,help="新建 JSON 时间线，省略时输出到终端")
    sync.add_argument("catalog", type=Path)
    sync.add_argument("--apply", action="store_true", help="确认更新本地档案")
    sync.add_argument("--allow-missing", action="store_true", help="确认使用有缺章的新目录")
    batch = command("archive", "按阅读顺序自主建档，默认离线，只登记候选")
    batch.add_argument("--preview", action="store_true", help="只查看队列，不调用模型或写入")
    batch.add_argument("--limit", type=int, help="本次最多处理几章")
    model_options(batch)
    review_cmd = command("review", "按人物、依赖和章节审阅自主建档结果")
    review_cmd.add_argument("--person", help="按原称生成人物卡，单列本人知情与误信")
    review_cmd.add_argument("--out", type=Path, help="新建 Markdown 报告，配合 --json 可新建 JSON")
    registry = command("entities", "查实体档案，导出人物消歧和关系审核表")
    registry.add_argument("--at", help="仅展示截至本章的作者档案")
    registry.add_argument("--id", help="只查看指定编号的实体卡")
    mode = registry.add_mutually_exclusive_group()
    mode.add_argument("--sheet", action="store_true", help="导出全书 JSON 审核表")
    mode.add_argument("--history", action="store_true", help="查看全部实体裁定历史 JSON")
    registry.add_argument("--out", type=Path, help="新建 .md 或 .json 文件")
    resolve = command("resolve", "预览或落实审核表中的实体归属与关系")
    resolve.add_argument("sheet", type=Path)
    resolve.add_argument("--apply", action="store_true", help="确认并记录本轮归属，不采纳正文判断")
    resolve.add_argument("--reason", default="作者核对", help="写入本轮调整说明")
    command("propose", "登记待审核记录").add_argument("bundle", type=Path)
    for action, desc in [("accept", "采纳指定候选"), ("reject", "拒绝指定候选")]:
        command(action, desc).add_argument("ids", nargs="+")
    correct = command("correct", "纠正已采纳的判断，保留原文")
    correct.add_argument("id")
    correct.add_argument("--text", required=True)
    correct.add_argument("--reason", required=True)
    retire = command("retire", "归档复核过的旧记录")
    retire.add_argument("ids", nargs="+")
    retire.add_argument("--reason", required=True)
    report = command("report", "查看作者档案、证据和影响")
    report.add_argument("--state", choices=list(STATES))
    for name, desc in [("brief", "按断点和视角筛选材料"), ("ask", "讨论、列纲、起草或审稿"),
                       ("extract", "从指定单章提取候选记录")]:
        p = command(name, desc)
        p.add_argument("--at", required=True, help="章节标识，包含该章")
        if name != "extract":
            p.add_argument("--view", default="reader", help="reader、author、character:姓名 或 person:编号:原称")
            p.add_argument("--plans", action="store_true", help="作者视角额外查看已采纳的规划记录")
        if name == "ask":
            p.add_argument("--mode", choices=list(MODES), required=True)
            p.add_argument("--excerpt", action="store_true", help="附带所选章末尾，限作者视角")
            p.add_argument("request")
        if name != "brief":
            model_options(p)
    return cli


def dispatch(db, a):
    endpoint = None
    if getattr(a, "api", False):
        require(a.model, "--api 必须同时指定 --model")
        endpoint = provider.endpoint()
    if a.cmd == "sync":
        return db.sync(a.catalog, apply=a.apply, allow_missing=a.allow_missing)
    if a.cmd=="timeline":
        from . import narrative
        return narrative.timeline(db.docs(),a.at)
    if a.cmd == "archive":
        return archive(db, preview=a.preview, limit=a.limit, model=a.model, port=a.port, endpoint=endpoint)
    if a.cmd == "review":
        return review(db, person=a.person)
    if a.cmd == "entities":
        if a.sheet or a.history:
            require(a.at is None and a.id is None, "审核表和历史仅供全书使用，不能指定断点或编号")
            return entities.sheet(db) if a.sheet else entities.journal(db.db)
        return entities.index(db, at=a.at, key=a.id)
    if a.cmd == "resolve":
        return entities.resolve(db, read_object(a.sheet), apply=a.apply, reason=a.reason)
    if a.cmd == "propose":
        return {"pending": db.propose(read_object(a.bundle))}
    if a.cmd in {"accept", "reject", "correct", "retire"}:
        if a.cmd == "correct":
            check = db.decide([a.id], a.cmd, text=a.text, reason=a.reason)
        elif a.cmd == "retire":
            check = db.decide(a.ids, "retire", reason=a.reason)
        else:
            check = db.decide(a.ids, a.cmd)
        return {"check": check}
    if a.cmd == "report":
        info = db.report()
        if a.state:
            info["notes"] = {k: r for k, r in info["notes"].items() if r["state"] == a.state}
        return info
    if a.cmd == "brief":
        return db.brief(a.at, a.view, plans=a.plans)
    if a.cmd == "extract":
        if a.model:
            return {"pending": extract(db, a.at, a.model, a.port, endpoint=endpoint)}
        return {"preview": extraction(db, a.at)}
    chat = prepare(db, a.at, a.view, a.mode, a.request, plans=a.plans, excerpt=a.excerpt)
    return {"candidate": complete(chat, a.model, a.port, endpoint)} if a.model else {"preview": chat}


def print_result(a, data):
    if a.cmd=="timeline":
        if a.out:
            require(a.out.suffix.lower()==".json","请使用新的 .json 时间线文件")
            with a.out.open("x",encoding="utf-8") as f:
                json.dump(data,f,ensure_ascii=False,indent=2)
            print("已导出",a.out)
        else:
            print(json.dumps(data,ensure_ascii=False,indent=2))
    elif a.cmd in {"review", "entities"}:
        as_json = a.json or (a.cmd == "entities" and (a.sheet or a.history))
        render = dossier.markdown if a.cmd == "entities" else markdown
        result = json.dumps(data, ensure_ascii=False, indent=2) + "\n" if as_json else render(data)
        if a.out:
            require(a.out.suffix.lower() == (".json" if as_json else ".md"), "导出文件扩展名有误")
            with a.out.open("x", encoding="utf-8", newline="\n") as dest:
                dest.write(result)
            print("已导出", a.out)
        else:
            print(result, end="")
    elif a.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    elif a.cmd == "resolve":
        print("已记录" if a.apply else "预览，未写入", data["changes"], "项调整。未指定", len(data["unresolved"]), "处。")
        for change in data["decisions"]:
            if "to" in change:
                print(change["doc"], change["line"], change["name"], change["previous"] or "未定", "→",
                      change["to"] or "未定")
            else:
                print(change["note"], change["verb"], change["vote"] or "待核")
        for warning in data["warnings"]:
            print("提醒", warning)
        print("正文判断仍按 accept、reject 等命令单独审核。")
    elif a.cmd == "archive":
        print(data["book"], "·", data["engine"], "·", "预览，未写入" if a.preview else "本轮完成")
        for name, title in (("excluded", "排除草稿和提纲"), ("blank", "空章未处理"),
                            ("unchanged", "沿用进度"), ("remaining", "下批继续")):
            if data[name]:
                print(title, len(data[name]), "章", "、".join(data[name][:8]), "…" if len(data[name])>8 else "")
        if a.preview:
            print("预计处理", "、".join(data["queue"]) or "无")
        for row in data["processed"]:
            print(row["doc"], "新增候选", len(row["added"]), "替换旧候选", len(row["replaced"]))
            for warning in row["warnings"]:
                print("  提醒", warning)
        if not a.preview:
            print("合计新增", sum(len(r["added"]) for r in data["processed"]), "条。请用 review 审阅。")
    elif a.cmd == "sync":
        print(data["book"], "·", "档案已更新" if data["applied"] else "预览，未写入")
        names = dict(added="新增", missing="缺失", edited="正文改动", renamed="改名",
                     retyped="类型变动", moved="相对次序变化", blank="空章")
        for key, val in data["changes"].items():
            if val:
                print(names[key], "、".join(val))
        if not any(data["changes"].values()):
            print("与前次目录和正文一致")
        for key, impact in data["impact"].items():
            print(key, STATES[impact["from"]], "→", STATES[impact["to"]],
                  "、".join(impact["reasons"] + impact["via"]))
        print("仅检查已登记的依据与依赖。新段落仍需核读。")
    elif a.cmd == "report":
        print(data["book"], "·", data["chapters"], "份文稿")
        for key, row in data["notes"].items():
            print(f"[{STATES[row['state']]}] {key} · {row['who'] or LAYERS[row['layer']]} · {row['text']}")
            print(f"  {row['doc']} 第 {row['line'] or '?'} 行 · 登记引文「{row['quote']}」",
                  "、".join(row["reasons"] + row["via"]))
        for item in data["rulings"]:
            print("作者裁定", item["target"], item["replacement"], item["reason"])
    elif a.cmd == "brief":
        print(data["view"], "· 截至目录第", data["through"], "项")
        for row in data["records"]:
            print(row["pos"], row.get("who") or LAYERS.get(row.get("layer"), ""), row["text"])
        for item in data.get("author_only", []):
            print("作者裁定", item["ruling"])
        if not data["records"]:
            print("当前视角暂无可用的已采纳记录。")
    elif "preview" in data:
        print("仅预览，未发送给模型。")
        for msg in data["preview"]:
            print(msg["content"])
    elif "candidate" in data:
        print("【候选输出 · 未写入正文或档案】")
        print(data["candidate"])
    elif "pending" in data:
        print("新增候选", "、".join(data["pending"]) or "无")
    else:
        print("处理完成。当前待核", "、".join(data["check"]) or "无")


def main():
    a = parser().parse_args()
    try:
        if a.cmd in ("backup","restore"):
            from . import backups
            path=backups.copy_database(a.source,a.out) if a.out else backups.save(a.source)
            print("已校验并恢复到" if a.cmd=="restore" else "已校验并备份到",path)
            return 0
        if hasattr(a,"rates"):
            require(a.cached_rate is None or a.rates,"缓存价需同时提供 --rates")
            require(a.model or not (a.api or a.rates),"使用 --api 或 --rates 需要 --model")
            a.prices=usage.rates((a.rates or [])+([a.cached_rate] if a.cached_rate is not None else []))
        if a.cmd in ("evaluate","stress","continuity","craft","behavior","revise","blind","longform"):
            from .validation import run
            return run(a, provider.endpoint() if a.api else None)
        if a.cmd=="rejudge":
            from .longform import rejudge_file
            result=rejudge_file(a.source,a.out)
            if not a.out:
                print(json.dumps(result,ensure_ascii=False,indent=2))
            else:
                print(f"已复验通过 {result['verified']} 章 · 结果保存在 {a.out}")
                for warning in result["formWarnings"]:
                    print("表达偏差 ·",warning)
                from .api_check import quality_lines
                for row in result["chapters"]:
                    report=row["cognitiveReview"]
                    print(f"《{row['title']}》 · {report['scope']} · {len(report['changes'])} 处判断变化、{len(report['actions'])} 处行动待核")
                    for line in quality_lines(row):
                        print(line)
                if result.get("pending"):
                    from .api_check import ruling_lines
                    print("待续写 ·",result["pending"]["title"],"·",result["resume"]["next"])
                    for line in ruling_lines(result["pending"]):
                        print(line)
            return 0
        if a.cmd == "studio":
            from .studio import serve
            serve(a.db, a.new, a.port, a.open)
            return 0
        if a.cmd == "demo":
            if a.html:
                require(a.html.suffix.lower() == ".html", "请指定新的 .html 文件")
            demo(a.html)
            return 0
        sync = a.cmd == "sync"
        preview = sync and not a.apply and not a.db.exists()
        if sync:
            require(a.db.resolve() != a.catalog.resolve(), "档案不能覆盖清单")
        with Ledger(":memory:" if preview else a.db, create=sync and a.apply) as db:
            with usage.capture() as events:
                try:
                    print_result(a, dispatch(db, a))
                finally:
                    if events:
                        print(usage.describe(usage.summary(events,a.prices)),file=sys.stderr)
        return 0
    except (ValueError, OSError, sqlite3.Error) as e:
        print("未完成。", e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
