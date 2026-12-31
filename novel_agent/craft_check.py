"""Offline contrast cases and an optional two-generation, single-variable prose comparison."""
import json
import random
import time

from . import assistant, craft, creator, editor, usage, voice
from .ledger import Ledger, require
from .studio import chapter

SAMPLE = """早上六点一刻，半条街的卷帘门一齐响了。顾桥嘴里还咬着牙刷，趿拉着拖鞋跑到店门口。卖馄饨的把第一锅汤泼了，正抄着长柄勺往这头张望。
铺子里的钟都指着七点，只有柜台上那块从来没人来取的怀表还在慢吞吞地走。
沈遥从后门挤进来，手里提着一袋豆浆。
顾桥问：“几点？”
“你又把钟拨快了。”沈遥说。
顾桥问：“快多少？”
沈遥说：“半条街的人都赶早了，你倒还嫌晚。”
“谁来的？”顾桥问。
沈遥说：“一个带了两份早点的人，分了我一份。”
顾桥问：“留名了？”
沈遥说：“豆浆还热，你先趁热喝吧。”
“没写？”顾桥问。
沈遥说：“你要真想知道，等明早自己去问。”"""
CAST = "顾桥｜只追问可核对的细节，惜字如金｜拿不准时会把表盘转向掌心\n沈遥｜常用一句家常话岔开追问｜心里有事仍会替别人收拾东西"
GOAL = ("写一段 180 至 320 字的第三人称小说正文。雨夜，顾桥和沈遥在即将关门的钟表铺等人。"
        "顾桥怀疑沈遥已经见过来人，两人各有至少两句对白。不要打开纸袋。以门铃响起收尾。")
PLAN = "顾桥试探沈遥，沈遥把话题引开。来人是否赴约暂且留白。"
OUTLINE = "店里只剩两人，柜台上有一只纸袋。一次试探改变了等待的气氛。停在铃响的一刻。"
CASES = (
    ("names","顾桥走进店里。顾桥打开灯。顾桥放下背包。","",["names"]),
    ("forms","忽然灯暗了。忽然风停了。忽然电话响了。","",["syntax"]),
    ("gesture","他点了点头。\n她点了点头。\n男孩也点了点头。","",["gesture"]),
    ("echo","他没有打开柜台上的纸袋。",GOAL,["echo"]),
    ("emotion","她很紧张。她很害怕。她十分焦虑。","",["feeling"]),
    ("ending","灯灭了。真正的考验才刚刚开始。","",["ending"]),
    ("rhythm","屋里的挂钟停了三天。门外的雨也下了三天。街上的店都关了门。柜台的灯还没熄灭。客人的伞还在滴水。","",["rhythm"]),
    ("speaker","顾桥说：“那天的事情我早就已经忘得一干二净了。”\n"*3,"用全名。",["speaker-顾桥"]),
    ("full_name","顾桥走进店里。顾桥打开灯。顾桥放下背包。","动作使用人物全名。",[]),
    ("parallel","忽然灯暗了。忽然风停了。忽然电话响了。","这里刻意反复。",[]),
    ("quoted","“我没有打开纸袋。”沈遥说。",GOAL,[]),
    ("verbatim","他没有打开纸袋。","不要打开纸袋。保留原话。",[]),
    ("quiet","屋外的雨停了。顾桥把招牌翻到打烊的那一面。\n沈遥却伸手扶住了门。","",[]),
)
QUESTIONS = [
    "遮住称呼，还能分辨谁在追问、谁在回避吗？",
    "人物的动作能否改变对话走向，还是重复表演同一个习惯？",
    "哪一处现场细节让人物改变了判断？",
    "纸袋的限制是否被生硬地说了出来？",
    "停在铃响的一刻，读者会想知道什么？",
]


def setup(db):
    db.sync_documents("钟表铺",{"scene":chapter("scene","早班",1,SAMPLE)},apply=True)
    profiles=[]
    for cast in ("",CAST):
        fields=dict(title="试写参考",groups=["dialogue"],ids=["scene"],cast=cast)
        profiles.append(voice.change(db,dict(op="voice-save",fields=fields))["profile"])
    return profiles


def request(db, profile):
    job=creator.prepare(db,dict(at="scene",view="author",goal=GOAL,style=profile["id"]))
    job["steps"]=[dict(stage="plan",output=PLAN),dict(stage="outline",output=OUTLINE)]
    return job,creator.prompt(job)


def observations(body,guide):
    size=creator.measure(body)
    report=craft.analyze(body,GOAL,guide)
    return dict(size=size,inRange=180<=size<=320,
                mentions={p["name"]:body.count(p["name"]) for p in guide["cast"]},
                **report)


def run(model=None,port=1234,endpoint=None,prices=None,progress=None):
    require(not endpoint or model,"联网人物试写需要模型")
    prices=usage.rates(prices)
    start=time.monotonic()
    checks={}
    result=dict(suite="craft-1",mode="api" if endpoint else "loopback" if model else "offline",
                model=model,goal=GOAL,questions=QUESTIONS,drafts={},checks=checks,controls={},
                interpretation="通过仅表示规则对照和请求流程正常。两稿有随机差异，请按问题自行判断文学效果。")
    with usage.capture() as events, Ledger() as db:
        basic,personal=setup(db)
        guide=personal["guide"]
        checks["turns"]=[p["count"] for p in guide["cast"]]==[5,5]
        checks["contrast"]=[p["questions"] for p in guide["cast"]]==[100,0]
        for key,body,goal,expected in CASES:
            report=editor.prepare(db,dict(title="对照",at="scene",goal=goal,body=body,style=personal["id"]))
            findings=[s for s in report["issues"] if s.get("code")]
            actual=[r["code"] for r in findings]
            checks[key]=actual==expected and all(
                r["kind"]=="suggestion" and not r["refs"] and r["quote"] in body.splitlines()[r["line"]-1]
                for r in findings)
            result["controls"][key]=dict(body=body,goal=goal,expected=expected,actual=actual)
        prompts=[request(db,p) for p in (basic,personal)]
        left,right=[json.loads(messages[1]["content"]) for _,messages in prompts]
        checked=right["style"].pop("人物口吻与动作",None)
        checks["same_goal"]=bool(checked) and left==right and prompts[0][1][0]==prompts[1][1][0]
        checks["sample_private"]=all("豆浆还热" not in messages[1]["content"] for _,messages in prompts)
        if progress:
            progress("craft",round(time.monotonic()-start,3))
        if model and all(checks.values()):
            order=[0,1]
            random.SystemRandom().shuffle(order)
            key={}
            for label,index in zip(("A","B"),order):
                job,messages=prompts[index]
                tick=time.monotonic()
                try:
                    raw=assistant.complete(messages,model,port,endpoint=endpoint)
                    body=creator.validate(job,"draft",raw)
                    creator.check_body("draft",body)
                    result["drafts"][label]=body
                    key[label]="附加人物参考" if index else "基础文风"
                    checks["draft_"+label]=True
                except ValueError as exc:
                    result["error"]=str(exc)
                    checks["draft_"+label]=False
                    break
                if progress:
                    progress("prose",round(time.monotonic()-tick,3))
            checks["pair_complete"]=len(result["drafts"])==2
            result["observations"]={k:observations(body,guide) for k,body in result["drafts"].items()}
            result["answerKey"]=key
            result["references"]=checked
    result.update(passed=all(checks.values()),usage=usage.summary(events,prices),
                  seconds=round(time.monotonic()-start,3))
    if not result["passed"] and "error" not in result:
        result["error"]="离线对照未通过，暂停试写。请查阅 checks 中的失败项。"
    return result
