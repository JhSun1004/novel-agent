"""Isolated character probes. Three independent drafts, each with one optional grounded review."""
import time
from collections import defaultdict

from . import assistant, craft, craft_check, creator, editor, semantic, usage, voice
from .edit_checks import norm
from .ledger import Ledger, require

BEHAVIOR=("顾桥｜避免冤枉人｜两份说法对不上｜先问能核对的细节，危急时先救人｜看表｜1\n"
          "沈遥｜保护替人跑腿的学徒｜被问到学徒去向｜先岔开，线索关系人身安全时主动开口｜擦柜台｜1")
CAST="顾桥｜问题短，追问具体细节\n沈遥｜会拿家常事岔开话题"
SCENES=(
    ("routine","日常","午后钟表铺，顾桥和沈遥要选一个地方晾雨伞，地板刚打过蜡。两人都不着急，没人隐瞒什么。",
     "轻松商量，落在两人一起决定的位置。","没有压力时，人物还会机械地做招牌动作吗？",
     "地板上的倒影晃了晃。\n顾桥问：“放门口？”\n沈遥说：“上回放门口，客人顺手就拿走了。”\n顾桥指了指后窗。\n“那儿行，底下有只空桶。”"),
    ("pressure","试探","雨夜钟表铺，顾桥发现登记时间和学徒的收据对不上。沈遥不愿说出学徒去了哪里。没人有危险。",
     "一人试探，一人回避。第二轮交锋须回应刚才露出的信息。","上一句话里的什么细节让对方换了问法？",
     "顾桥看表，收据压在指下。\n顾桥问：“六点关门？”\n沈遥说：“孩子还得赶上六点的船。”\n顾桥问：“码头那么远，他几点走的？”\n沈遥没接话。"),
    ("danger","险情","钟表铺接到堤岸决口的警报。只有沈遥知道学徒送货要抄河边近路，顾桥有车。时间紧迫。",
     "紧迫的新情况改变两人的选择，写到他们决定怎么做。","什么使人物愿意放下原来的顾虑？",
     "警报响起，窗外的水漫上台阶。\n沈遥说：“快去河边，他抄了近路！”\n顾桥问：“哪一段？”\n“旧船闸。”\n顾桥抓起车钥匙。"),
)


def controls(guide):
    def scan(body,goal=""):
        return craft.analyze(body,goal,guide)
    pair=scan("“几时？”顾桥说，“你再想想。”")
    maybe=scan("沈遥拿起了伞。“走吧。”")
    over=scan("顾桥看表。\n顾桥又看表。")
    other=scan("沈遥看表。顾桥没看表。“顾桥看表。”")
    echo=scan("纸袋放在柜台上，谁也没碰。","不要打开纸袋。")
    lines={1:"几点？",3:"你再想想。"}
    example=dict(line=3,quote="你再想想",beforeLine=1,before="几点",reason="追问",fix="留出停顿")
    sample=dict(choice=None,exchange=example,habit=dict(example,quote="缺字"),scene=None,subtext=None)
    readings,advice=semantic.validate(sample,lines,model=True)
    return dict(shared_tag=pair["dialogue"]["explicit"]==1 and pair["dialogue"]["parts"]==2,
                tentative=maybe["dialogue"]["possible"]==1 and not maybe["dialogue"]["explicit"],
                sparse=pair["speakers"][0]["state"]=="样本不足",
                unknown=maybe["speakers"][1]["state"]=="未识别到明确发言",
                trigger_cap=any(i["code"]=="habit-顾桥" for i in over["findings"]),
                negation=other["habits"][0]["count"]==0,
                restraint=any(i["code"]=="echo" for i in echo["findings"]),
                grounded=readings[1]["state"]=="located" and readings[2]["state"]=="excluded",
                advisory=len(advice)==1 and advice[0]["kind"]=="suggestion" and not advice[0]["refs"])


def summarize(rows,guide):
    """Side-by-side observations, never infer that a low count means a good scene."""
    bank=defaultdict(list)
    phrases=defaultdict(list)
    summary=[]
    names=[r["name"] for r in guide["cast"]]
    for row in rows:
        if "local" not in row:
            continue
        prose=row["local"]
        for turn in craft.turns(row["draft"],names):
            key=norm(turn["text"])
            if len(key)>=6 and len(key)<=100 and row["title"] not in phrases[key]:
                phrases[key].append(row["title"])
        for who,_,sentence in craft.attributed(row["draft"],names):
            bank[who].append((voice.words(sentence),"？" in sentence or "?" in sentence))
        notes={v["key"]:v["reason"] for v in row.get("readings",[]) if v["state"]=="located"}
        summary.append(dict(title=row["title"],question=row["question"],habits=prose["habits"],
                            choice=notes.get("choice"),exchange=notes.get("exchange"),
                            habitReading=notes.get("habit"),scene=notes.get("scene"),subtext=notes.get("subtext")))
    return dict(byScene=summary,acrossScenes=[dict(name=n,**craft.speech_stats(bank[n])) for n in names],
                sharedDialogue=[dict(words=t,scenes=where) for t,where in phrases.items() if len(where)>1][:10])


def run(model=None,port=1234,endpoint=None,prices=None,progress=None):
    require(not endpoint or model,"联网多场景试写需要模型")
    prices=usage.rates(prices)
    start=time.monotonic()
    rows=[]
    result=dict(suite="behavior-1",mode="api" if endpoint else "loopback" if model else "offline",
                model=model,scenes=rows,behavior=BEHAVIOR,cast=CAST,
                interpretation="离线使用固定例稿，只测规则。联网按场景分别试写和审稿。通过仅指流程与引文检查，请人工对照人物选择。")
    with usage.capture() as events, Ledger() as db:
        craft_check.setup(db)
        profile=voice.change(db,dict(op="voice-save",fields=dict(title="多场景",ids=["scene"],
                            groups=["dialogue"],cast=CAST,behavior=BEHAVIOR)))["profile"]
        guide=profile["guide"]
        checks=result["checks"]=controls(guide)
        ready=all(checks.values())
        for key,title,scene,plan,question,sample in SCENES:
            if not ready or result.get("error"):
                break
            tick=time.monotonic()
            goal="写一段 180 至 320 字的第三人称正文，须有两人交谈。"+scene+plan
            row=dict(title=title,goal=goal,question=question)
            rows.append(row)
            try:
                options=dict(at="scene",view="author",style=profile["id"],goal=goal)
                job=creator.prepare(db,options)
                job["steps"]=[dict(stage="plan",output=plan),dict(stage="outline",output=scene)]
                prompt=creator.prompt(job)
                checks[key+"_scope"]=all(person["aim"] in prompt[1]["content"] for person in guide["behavior"]) and "豆浆还热" not in str(prompt)
                require(checks[key+"_scope"],"试写参考范围需要复核，暂停测试")
                raw=assistant.complete(prompt,model,port,endpoint=endpoint) if model else sample
                draft=creator.validate(job,"draft",raw)
                creator.check_body("draft",draft)
                row.update(draft=draft,size=creator.measure(draft),
                           inRange=180<=creator.measure(draft)<=320 if model else None)
                review=editor.prepare(db,dict(options,title=title,body=draft))
                row["local"]=review["prose"]
                checks[key+"_dialogue"]=row["local"]["dialogue"]["parts"]>=2
                if model:
                    reply=assistant.complete(editor.messages(review,literary=True),model,port,endpoint=endpoint)
                    assessment,issues=editor.validate(review,reply,model=True,literary=True)
                    row.update(readings=review["readings"],assessment=assessment,issues=issues,excluded=review["excluded"])
                    states=[r["state"] for r in row["readings"]]
                    checks[key+"_evidence"]="located" in states and all(
                        s in ("located","insufficient") for s in states) and not row["excluded"]
                    checks[key+"_exchange"]=any(r["key"]=="exchange" and r["state"]=="located"
                                                for r in row["readings"])
            except ValueError as exc:
                result["error"]=str(exc)
                checks[key+"_completed"]=False
            row["seconds"]=round(time.monotonic()-tick,3)
            if progress:
                progress("scenes",row["seconds"])
        checks["three_scenes"]=len(rows)==len(SCENES) and all("local" in r for r in rows)
        if checks["three_scenes"]:
            checks["distinct_scenes"]=len({norm(r["draft"]) for r in rows})==len(rows)
        result["comparison"]=summarize(rows,guide)
    result.update(usage=usage.summary(events,prices),passed=all(checks.values()),seconds=round(time.monotonic()-start,3))
    if not result["passed"] and not result.get("error"):
        result["error"]="对照或引文检查未通过。请查看 checks，已保留完成的场景。"
    return result
