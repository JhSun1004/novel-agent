"""Standalone API check. Takes no book, password argument or saved profile."""
import argparse
import json
import queue
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from . import behavior_check, checkpoint, craft_check, longform, provider, revision_check, serial, usage, validation, writing
from .ledger import require

NAMES = dict(archive="建档分层", draft="角色试写", conflict="冲突审稿", control="对照审稿", agent="自主创作",
             craft="离线文学对照",prose="同题试写",scenes="人物场景对照",repair="修订流程完成一步",
             identity="同名消歧",recall="远端召回",revision="历史改稿",model="跨章模型验证",serial="本章衔接核对",
             blind="档案盲审完成一步",longform="三章连写完成一步")


OFFLINE={"stress":"离线压测 600 章","continuity":"离线连续性对照","craft":"离线文学对照","behavior":"离线行为对照",
         "loop":"离线修订对照","blind_local":"离线盲审对照","chapters_local":"离线三章对照"}
PROBES={"continuity":serial,"serial":serial,"craft":craft_check,"prose":craft_check,
        "behavior":behavior_check,"scenes":behavior_check,"loop":revision_check,"repair":revision_check}
CALLS={"draft":1,"all":8,"long":2,"serial":3,"prose":2,"scenes":6,"repair":3,"blind":3,"longform":12}
LONG_CASES={"blind_local":"blind","chapters_local":"chapters","blind":"blind","longform":"chapters"}


def run_test(target, key, model, case, folder, progress, prices=None, resume=None):
    """Called serially, in a separate process from the studio."""
    require(isinstance(case,str) and (case=="models" or case in CALLS or case in OFFLINE), "请选择测试类型")
    require(resume is None or case=="longform","只可在三章连写中恢复")
    if case in OFFLINE:
        folder.mkdir(parents=True, exist_ok=True)
        path=folder/(datetime.now().strftime("%Y%m%d-%H%M%S-%f")+"-"+case+".json")
        with path.open("x",encoding="utf-8") as stream:
            if case=="stress":
                result=validation.long_book(600,progress=progress)
            elif case in LONG_CASES:
                result=longform.run(case=LONG_CASES[case],progress=progress)
            else:
                result=PROBES[case].run(progress=progress)
            json.dump(result,stream,ensure_ascii=False,indent=2)
        return path
    target = provider.normalize(target)
    key = provider.validate_key(key)
    provider.configure_session(target, key)
    try:
        if case == "models":
            return writing.models(None, target)
        model = model.strip()
        require(0 < len(model) <= 200 and model.isprintable() and key not in model,
                "请填写模型 ID，密钥只能填在 API Key 栏")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + "-" + case + ".json")
        with path.open("x", encoding="utf-8") as stream:
            if case in LONG_CASES:
                savepoint=checkpoint.writer(path,key) if case=="longform" else None
                result=longform.run(model,endpoint=target,prices=prices,progress=progress,case=LONG_CASES[case],
                                    resume=resume,savepoint=savepoint)
            elif case in PROBES:
                result=PROBES[case].run(model,endpoint=target,prices=prices,progress=progress)
            elif case=="long":
                result=validation.long_book(600,model,endpoint=target,prices=prices,progress=progress)
            else:
                result = validation.evaluate(model, endpoint=target, case=case, progress=progress,prices=prices)
            text = json.dumps(result, ensure_ascii=False, indent=2)
            require(key not in text, "报告包含凭据，已停止保存")
            stream.write(text+"\n")
        return path
    finally:
        provider.configure_session()


def quality_lines(report):
    if report.get("reviewRetry"):
        yield f"已保留修订稿 · {report['reviewRetry']} 条引文仍未核实，下次仅重新复核本章"
        for row in report.get("isolated",[]):
            yield f"待核意见 {row['index']} · 材料编号 "+("、".join(row["refs"]) or "无")+" · 不推定原结论"
    if report.get("retryHint"):
        hint=report["retryHint"]
        label=hint.get("target") or "局部修订"
        if hint.get("attempted"):
            label+=f" 第 {hint['attempted']} 行"
        yield label+" · "+hint["instruction"]
    for item in report.get("reusableEdits",[]):
        yield f"下次可复用 {item['key']} · {item['id']} 第 {item['line']} 行 · 尚未应用"
    for item in report.get("normalizedCuts",[]):
        yield f"等价删除 · {item['target']} 第 {item['line']} 行 · 实际删除 {item['removed']} 个字符"
    for item in report.get("reusedEdits",[]):
        yield f"已合并复用 {item['key']} · {item['target']} 第 {item['line']} 行"
    quality=report.get("quality",report)
    for item in quality.get("attribution",[]):
        lines="、".join(map(str,item["lines"]))
        pos=f"第 {item['line']} 行" if item["line"] else "位置待核"
        if item.get("location"):
            pos+="（候选 "+ "、".join(map(str,item["candidateLines"]))+" 行，"+item["location"]+"）"
        yield item["state"]+" · "+pos+" · "+item["text"]+" · "+item["basis"]+(" · 关联行 "+lines if lines else "")
        event=item.get("eventEvidence")
        if event:
            for stage,label in (("original","原稿"),("candidate","修订稿")):
                steps=[f"{e['line']} 行 {e['verb']}" + ("（待核）" if e["ambiguous"] or e["uncertain"] else "")
                       for e in event[stage]]
                yield label+" · "+event["part"]+" · "+" → ".join(steps)+("（仅列首尾）" if event["truncated"] else "")
    safety=quality.get("protection",{})
    if safety.get("need"):
        yield f"原稿超出 {safety['need']} 字符 · 保留 {len(safety['keep'])} 处 · 可优先对读 {len(safety['candidates'])} 处"
    for note in safety.get("findings",[]):
        yield note["origin"]+" · "+note["message"]


def ruling_lines(report):
    cognition=report.get("cognitiveReview",{})
    if cognition:
        yield "人物认知 · "+cognition.get("scope","本稿对读")
        for link in cognition.get("prerequisites",[]):
            prior=link["before"]
            source=(prior.get("title","本稿")+f"第 {prior['line']} 行") if prior else "所附材料未定位前提"
            yield f"{link['topic']} · {link['state']} · {source} → 第 {link['after']['line']} 行 · {link['reason']}"
        for chain in cognition.get("chains",[]):
            yield chain["topic"]+" · "+" → ".join(f"第 {chain[k]['line']} 行" for k in ("before","during","after"))
        for pair in cognition["changes"]+cognition["actions"]:
            prev,now=pair["before"],pair["after"]
            yield f"对读 {prev.get('title','本章')}第 {prev['line']} 行 → 第 {now['line']} 行 · {pair['topic']} · {pair['reason']}"
    if report.get("eventReview",{}).get("supplied"):
        yield f"结构化事件 · 已定位 {len(report['eventReview']['events'])} 条"
    for item in report.get("localRetry",[]):
        yield f"本地复验通过 · 第 {item['line']} 行 · {item['source']} → {item['target']}"
    if report.get("excludedSites"):
        yield f"未通过定位的关联原句 · {report['excludedSites']} 项，不授权修改"
    for f in report.get("assessment",{}).get("findings",[]):
        yield f["category"]+" · "+f["detail"]
    for stamp in report.get("timeCoverage",{}).get("outsideEvidence",[]):
        if not stamp["recalledIn"]:
            yield f"时间待核 · 上章第 {stamp['line']} 行“{stamp['value']}”未随材料提供。"
    quality=report.get("quality",report)
    expanded={x["message"] for x in quality.get("protection",{}).get("findings",[]) if x["level"]!="block"}
    for key,label in (("block","阻断项"),("review","待作者核对"),("literary","文学建议")):
        for note in report.get("levels",{}).get(key,[]):
            if note not in expanded:
                yield label+" · "+note
    yield from quality_lines(report)


def main():
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog

    parser = argparse.ArgumentParser(description="只用独立虚构样本验证模型 API")
    parser.add_argument("--url", default="")
    parser.add_argument("--model", default="")
    args = parser.parse_args()
    root = tk.Tk()
    root.title("Novel Agent · 测试模型 API")
    root.geometry("730x720")
    root.minsize(630, 630)
    root.option_add("*Font", ("Microsoft YaHei UI",10))
    ttk.Style().configure("TButton", padding=5)
    box = ttk.Frame(root, padding=(24,18))
    box.pack(fill="both", expand=True)
    box.columnconfigure(0, weight=1)
    box.rowconfigure(11, weight=1)
    ttk.Label(box,text="连接模型服务",font=("Microsoft YaHei UI",16,"bold")).grid(row=0,sticky="w")
    ttk.Label(box,text="仅使用内置虚构样本，不打开作品。密钥仅在本次窗口内使用。").grid(row=1,sticky="w",pady=(4,10))
    ttk.Label(box,text="API 基础地址   ·   按平台文档填写，不含 /chat/completions").grid(row=2,sticky="w")
    url = ttk.Entry(box)
    url.insert(0,args.url)
    url.grid(row=3,sticky="ew",ipady=4,pady=(3,9))
    ttk.Label(box,text="API Key   ·   在下方粘贴密钥").grid(row=4,sticky="w")
    key = ttk.Entry(box,show="*",exportselection=False)
    key.grid(row=5,sticky="ew",ipady=4,pady=(3,9))
    ttk.Label(box,text="模型 ID   ·   手动输入或从列表选择").grid(row=6,sticky="w")
    fields = ttk.Frame(box)
    fields.grid(row=7,sticky="ew",pady=(3,12))
    model = ttk.Combobox(fields)
    model.set(args.model)
    model.pack(side="left",fill="x",expand=True,ipady=4)
    pricing=ttk.Frame(box)
    pricing.grid(row=8,sticky="ew",pady=(0,12))
    ttk.Label(pricing,text="单价 / 百万 Token（选填）").pack(side="left")
    amounts=[]
    for title in ("输入","输出","缓存命中"):
        ttk.Label(pricing,text=title).pack(side="left",padx=(8,3))
        amounts.append(ttk.Entry(pricing,width=8))
        amounts[-1].pack(side="left",ipady=2,fill="x",expand=True)
    tabs=ttk.Notebook(box)
    tabs.grid(row=9,sticky="ew")
    advanced=ttk.Frame(tabs,padding=4)
    buttons=ttk.Frame(tabs,padding=4)
    tabs.add(advanced,text="  盲审与三章连写  ")
    tabs.add(buttons,text="  基础与单项测试  ")
    events = queue.Queue()
    folder = Path.cwd()/"reports"
    running = False

    def display(text):
        log.configure(state="normal")
        log.insert("end", text+"\n")
        log.see("end")
        log.configure(state="disabled")

    def progress(name, row):
        if isinstance(row,(int,float)):
            events.put(("progress", f"{NAMES[name]} · {row} 秒"))
            return
        label = "通过" if row["passed"] else row.get("error","需复核")
        events.put(("progress", f"{NAMES[name]} · {row['seconds']} 秒 · {label}"))

    def worker(target, secret, name, case, prices, resume=None):
        try:
            if case=="rejudge":
                folder.mkdir(parents=True,exist_ok=True)
                path=folder/(datetime.now().strftime("%Y%m%d-%H%M%S-%f")+"-rejudge.json")
                summary=longform.rejudge_file(resume,path)
                for row in summary["chapters"]:
                    status=row["after"] or "未交接"
                    events.put(("progress",f"《{row['title']}》 · {row['characters']} 字符 · {status}"))
                    for note in ruling_lines(row):
                        events.put(("progress",note))
                    failed=[k for k,v in row["checks"].items() if not v]
                    if failed:
                        events.put(("progress","未通过 · "+"、".join(failed)))
                if summary.get("pending"):
                    for note in ruling_lines(summary["pending"]):
                        events.put(("progress",note))
                plan=summary["resume"]
                if plan:
                    stage={"draft":"试写","audit":"初审","revise":"局部修订","recheck":"复核"}[plan["next"]]
                    events.put(("progress",f"已通过 {summary['verified']} 章。继续时请选择原报告或断点。"
                                f"第{plan['chapter']}章《{plan['title']}》从{stage}开始，最多新增 {plan['callLimit']} 次请求。"))
                else:
                    events.put(("progress",f"三章交接均已通过。表达偏差 {len(summary['formWarnings'])} 项，"
                                f"修订后需对读 {len(summary['protectionWarnings'])} 项。无需再次请求模型。"))
                events.put(("done",path))
                return
            result = run_test(target,secret,name,case,folder,progress,prices,resume)
            if case!="models":
                report=json.loads(result.read_text(encoding="utf-8"))
                label="通过" if report["passed"] else "需复核"
                if report.get("drafts"):
                    events.put(("progress",report["goal"]))
                    for name,body in report["drafts"].items():
                        events.put(("progress",f"\n试写 {name}\n{body}\n"))
                    events.put(("progress","先比较人物说话和动作，再看报告末尾 answerKey。"))
                if case in ("behavior","scenes"):
                    for row in report["comparison"]["byScene"]:
                        events.put(("progress",row["title"]+" · "+row["question"]))
                        if row["choice"]:
                            events.put(("progress","模型解读 · "+row["choice"]))
                    events.put(("progress","请查看报告中的 comparison 和各场景的原稿、引文。"))
                if case in ("loop","repair","blind","blind_local"):
                    events.put(("progress",report["comparison"]["verdict"]))
                    events.put(("progress",report["comparison"]["quality"]["assessment"]))
                    for line in quality_lines(report["comparison"]):
                        events.put(("progress",line))
                    for item in report["comparison"]["changes"]:
                        events.put(("progress",f"第 {item['line']} 行\n原　{item['before']}\n改　{item['after']}"))
                if case in LONG_CASES:
                    if report.get("sceneAdvanced"):
                        events.put(("progress","修订涉及显影后的时间，请核对是否推进了场景。"))
                    if report.get("reviewWarnings"):
                        events.put(("progress","文学审读待核 · "+"、".join(report["reviewWarnings"])))
                        if report["passed"]:
                            label="核心检查通过，文学审读不完整"
                    for part in report["chapters"]:
                        size=part.get("comparison",{}).get("ruling",{}).get("objective",{}).get("characters",0)
                        events.put(("progress",f"《{part['title']}》 · {size} 字符 · {part.get('after','未交接')}"))
                        labels=dict(unique="变化次数",standalone="独立动作句",source="来源",actor="行动者",
                                    action="动作",destination="去向",anchor="原句定位",locked="上锁证据")
                        missing=[labels[k] for k,v in part.get("objectChecks",{}).items() if not v]
                        if missing:
                            events.put(("progress","物件待核 · "+"、".join(missing)))
                        for line in ruling_lines(part):
                            events.put(("progress",line))
                        for line in ruling_lines(part.get("comparison",{})):
                            events.put(("progress",line))
                    failed=[k for k,v in report["checks"].items() if not v]
                    if failed:
                        events.put(("progress","未通过 · "+"、".join(failed)))
                    events.put(("progress","请结合原稿和引文判断人物行为与伏笔。"))
                events.put(("progress",("流程检查 · " if case in LONG_CASES or case in ("craft","prose","behavior","scenes","loop","repair") else "测试结论 · ")+label))
                if report.get("error"):
                    events.put(("progress",report["error"]))
                if report["usage"]["responses"]:
                    events.put(("progress",usage.describe(report["usage"])))
            events.put(("done",result))
        except ValueError as exc:
            events.put(("error",str(exc).replace(secret,"[已隐藏]") if secret else str(exc)))
        except (OSError,sqlite3.Error):
            events.put(("error","无法建立临时库或写入 reports，请将程序放在可写目录。"))
        except Exception:
            events.put(("error","测试中断。请检查模型服务与返回格式。"))

    def busy(value):
        nonlocal running
        running=value
        for widget in (url,key,model,read,*tests,*amounts):
            widget.configure(state="disabled" if value else "normal")

    def poll():
        while not events.empty():
            action, value = events.get()
            if action=="progress":
                display(value)
                continue
            busy(False)
            if action=="error":
                display(value)
            elif isinstance(value,list):
                model.configure(values=value)
                display(f"已获取 {len(value)} 个模型，请在下拉列表选择。")
            else:
                display("报告已保存到 "+str(value))
        if running:
            root.after(100,poll)

    def start(case):
        if running:
            return
        if case in OFFLINE:
            busy(True)
            display(OFFLINE[case]+"，不读取密钥或连接模型…")
            threading.Thread(target=worker,args=("","","",case,None),daemon=True).start()
            root.after(100,poll)
            return
        resume=None
        try:
            if case in ("resume","rejudge"):
                filename=filedialog.askopenfilename(parent=root,title="选择自己的三章报告或断点",
                    initialdir=str(folder),filetypes=[("三章验证报告","*.json")])
                if not filename:
                    return
                if case=="rejudge":
                    busy(True)
                    display("正在本机重新裁决，不读取密钥或连接模型…")
                    threading.Thread(target=worker,args=("","","",case,None,filename),daemon=True).start()
                    root.after(100,poll)
                    return
                resume=checkpoint.load(filename)
                plan=longform.preview(resume)
                case="longform"
                stage={"draft":"试写","audit":"初审","revise":"局部修订","recheck":"复核"}[plan["next"]]
                notice=f"第{plan['chapter']}章《{plan['title']}》 · 从{stage}继续 · 本章已有 {plan['characters']} 字符"
                if plan.get("reviewRetry"):
                    notice+="\n已保留原稿、初审和修订。本章仅重新复核，不自动补全异常引文。"
                lines=[str(t["line"]) for t in plan["targets"] if t["line"]]
                if lines:
                    notice+="\n待核位置 · 第"+"、".join(lines)+" 行"
                display(notice+f"\n预计最多 {plan['callLimit']} 次新请求，尚未联网。")
            require(url.get().strip(), "请填写服务商提供的 HTTPS 基础地址")
            require(key.get().strip(), "请在 API Key 栏粘贴密钥")
            target=provider.normalize(url.get())
            secret=provider.validate_key(key.get())
            name=model.get().strip()
            values=[field.get().strip() for field in amounts]
            prices=usage.rates(values if values[-1] else values[:2]) if any(values) and case!="models" else None
            require(case=="models" or (name and secret not in name), "请先填写模型 ID，勿在此处填写密钥")
        except ValueError as exc:
            messagebox.showerror("检查连接信息",str(exc),parent=root)
            return
        if case=="models":
            prompt="只读取模型列表，不发送样本。"
        else:
            count=CALLS[case]
            prompt=f"模型 ID · {name}\n使用内置样本，最多生成 {count} 次，可能产生费用。"
            if case=="scenes":
                prompt+="\n日常、试探、险情各试写一次，再各做一次文学语义审稿。"
            if case=="repair":
                prompt+="\n用内置寄存单样稿测试初审、局部修订和复核。"
            if case=="blind":
                prompt+="\n发送内置档案和未标错的短稿，检验自主发现、修改与复核。"
            if resume is not None:
                prompt=(f"模型 ID · {name}\n{notice}\n最多新增 {plan['callLimit']} 次请求，可能产生费用。"
                        "\n将发送所选报告内的测试正文及相关审稿材料。请确认是自己的测试报告，不含私密内容。"
                        "\n本轮另存新报告和断点，费用统计仅含本轮。")
            elif case=="longform":
                prompt+="\n连续创作 3 章，每章 1000 至 1800 字符。每章试写、审稿，必要时修订一次并复核。可能耗时较长。"
        if not messagebox.askokcancel("确认目标服务",f"请核对密钥所属的服务地址。\n{target}\n\n{prompt}",parent=root):
            return
        busy(True)
        display("正在读取模型列表…" if case=="models" else "正在测试，请保持窗口打开…")
        threading.Thread(target=worker,args=(target,secret,name,case,prices,resume),daemon=True).start()
        root.after(100,poll)

    def close():
        if running and not messagebox.askokcancel("停止测试","已发出的请求可能仍计费。关闭后本轮报告可能不完整。",parent=root):
            return
        root.destroy()

    read=ttk.Button(fields,text="读取模型列表",command=lambda:start("models"))
    read.pack(side="right",padx=(8,0))
    once=ttk.Button(buttons,text="试写一次",command=lambda:start("draft"))
    full=ttk.Button(buttons,text="完整测试（最多 8 次）",command=lambda:start("all"))
    offline=ttk.Button(buttons,text="离线压测 600 章",command=lambda:start("stress"))
    long_test=ttk.Button(buttons,text="跨章验证（最多 2 次）",command=lambda:start("long"))
    control=ttk.Button(buttons,text="离线连续性对照",command=lambda:start("continuity"))
    chain=ttk.Button(buttons,text="连续试写（最多 3 次）",command=lambda:start("serial"))
    craft=ttk.Button(buttons,text="离线文学对照",command=lambda:start("craft"))
    prose=ttk.Button(buttons,text="同题试写（最多 2 次）",command=lambda:start("prose"))
    behavior=ttk.Button(buttons,text=OFFLINE["behavior"],command=lambda:start("behavior"))
    scenes=ttk.Button(buttons,text="多场景试写与语义审稿（最多 6 次）",command=lambda:start("scenes"))
    loop=ttk.Button(buttons,text=OFFLINE["loop"],command=lambda:start("loop"))
    repair=ttk.Button(buttons,text="自主修订与复核（最多 3 次）",command=lambda:start("repair"))
    rows=((offline,once,full),(control,long_test,chain),(craft,prose),(behavior,scenes),(loop,repair))
    tests=[button for row in rows for button in row]
    for n,(local,remote,title) in enumerate((("blind_local","blind","档案盲审"),("chapters_local","longform","三章连写与复核"))):
        for col,case in enumerate((local,remote)):
            title_text=OFFLINE[case] if col==0 else f"{title}（最多 {CALLS[case]} 次）"
            button=ttk.Button(advanced,text=title_text,command=lambda k=case:start(k))
            button.grid(row=n,column=col,padx=3,pady=4,sticky="ew")
            advanced.columnconfigure(col,weight=1)
            tests.append(button)
    resume_button=ttk.Button(advanced,text="从三章报告或断点继续",command=lambda:start("resume"))
    resume_button.grid(row=2,column=1,padx=3,pady=4,sticky="ew")
    tests.append(resume_button)
    judge_button=ttk.Button(advanced,text="离线重新裁决",command=lambda:start("rejudge"))
    judge_button.grid(row=2,column=0,padx=3,pady=4,sticky="ew")
    tests.append(judge_button)
    for n,row in enumerate(rows):
        for i,button in enumerate(row):
            buttons.columnconfigure(i,weight=1)
            button.grid(row=n,column=i,columnspan=2 if button in (prose,scenes,repair) else 1,sticky="ew",padx=2,pady=2)
    ttk.Label(box,text="测试结果   ·   联网前请核对服务地址。估算费用与所填单价使用相同币种。").grid(row=10,sticky="w",pady=(14,4))
    log=tk.Text(box,height=6,width=42,state="disabled",wrap="char",relief="flat",padx=9,pady=7)
    log.grid(row=11,sticky="nsew")
    display("报告保存在程序目录的 reports 文件夹。")
    root.protocol("WM_DELETE_WINDOW",close)
    (key if args.url else url).focus_set()
    root.mainloop()


if __name__=="__main__":
    main()
