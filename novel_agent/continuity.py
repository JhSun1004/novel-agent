"""A bounded, read-only projection of author-scoped evidence and proposed changes.

State is reconstructed at the selected chapter, never carried forward from a draft.
Literal names (including role prefixes) are kept separate. No pronoun resolution.
"""
import re
from collections import defaultdict
from . import storage

from .reading import NAME, TITLE
from .signals import BODY_TOOL, RECEIVE, ROLE, parse

RULE = (
    "continuity 是断点交接表，按所附 ref 回查。states 是最后一次明确记录，completed 是断点章已做过的动作。"
    "直接从动作结果接写，不重演交接或入柜。物件若从柜内回到手里，先交代取出。"
    "位置、伤势和持有关系要逐次衔接，不能只核对结尾。改换视角、回忆、跳时和同名者须分别判断。"
    "continuityHints 只是离线疑点，需独立检查。衔接缺口只列待核，不能单凭提示认定冲突。"
)
WHO = rf"(?:{ROLE})?(?:{TITLE}|{NAME})"
NOUN = r"[\u3400-\u9fffA-Za-z0-9·]{1,14}?"
ACTOR = rf"(?:(?P<who>{WHO})|[我他她])?(?:又|再度|重新|再次|刚刚|刚|随即|依然|已经|已)?"
PART = r"左手|右手|左腿|右腿|左臂|右臂|肩膀|手臂|腿部|头部"
COUNT = r"(?:[那这一]?[把枚只张件本封串块支个份颗]|那|这)?"
ITEM = rf"{COUNT}(?P<item>{NOUN})"
OFFER = re.compile(rf"(?P<giver>{WHO})(?:把|将){ITEM}(?:递到|送到)了?(?P<recipient>{WHO})(?:面前|手边|眼前)")
ACCEPT = re.compile(rf"(?P<who>{WHO}){RECEIVE}了?{ITEM}")
HAND = r"(?:(?:左|右)手(?:中|里|心)?|手中|手心|手里|掌心)"
FROM_HAND = rf"从自己(?:的)?{HAND}"
IN_HAND = rf"(?P<to>{WHO})的{HAND}"
PASS = r"(?:递进|递入|递到|放进|放入|放到|交到|塞进|塞入|送到|送进)了?"
MOVES = (
    # A named destination in the hand is stronger evidence than a direction or offer.
    ("交接", rf"{ACTOR}(?:把|将){ITEM}(?:{FROM_HAND})?{PASS}{IN_HAND}"),
    ("交接", rf"{ACTOR}{FROM_HAND}(?:把|将){ITEM}{PASS}{IN_HAND}"),
    ("交接", rf"{ITEM}被(?P<who>{WHO}){PASS}{IN_HAND}"),
    ("交接", rf"(?P<to>{WHO})(?:用(?:左|右|双)手)?从(?P<who>{WHO})的?{HAND}(?:接过|接下|接住)了?{ITEM}"),
    ("交接", rf"{ACTOR}(?:把|将){ITEM}(?:转交给|交给|递给|送给|交还给|还给)了?(?P<to>{WHO})"),
    ("随身收存", rf"(?P<who>{WHO})(?:把|将){ITEM}(?:收|放|塞|揣)(?:进|入)了?自己的(?P<container>衣袋|口袋|衣兜|裤兜|裤袋)(?:里|中)?"),
    ("存放", rf"{ACTOR}(?:用(?:左手|右手|双手))?(?:把|将)(?:(?:自己(?:的)?)?(?P<held>{HAND})的)?{ITEM}"
             rf"(?:从(?:自己(?:的)?)?(?P<hand>{HAND}))?(?P<verb>锁|放|塞|收|存|藏|搁|摆|置)(?:进|入|到|在)了?(?P<to>{NOUN})"),
    ("存放", rf"{ITEM}(?:已被|被|已)?(?:搁|摆|放|置)在了?(?P<to>{NOUN})"),
    ("存放", rf"{ITEM}(?:已被|被|已)?(?P<verb>锁|藏|放|存)(?:进|入)了?(?P<to>{NOUN})"),
    ("放下", rf"{ACTOR}(?:把|将){ITEM}(?:放下|搁下)了?"),
    ("放下", rf"{ACTOR}(?:放下|搁下)了?{ITEM}"),
    ("仍存放", rf"{ITEM}(?:仍然|依然|还|仍|一直|依旧|已经|已)?(?:被)?(?:留|放|锁|藏|存)?在(?P<to>{NOUN})"),
    ("取出", rf"{ACTOR}(?:从(?P<container>{NOUN}))?(?:取出|拿出|取回|取走|拿走|掏出|摸出|拿回)了?{ITEM}"),
    ("取出", rf"{ACTOR}(?:把|将){ITEM}(?:从(?P<container>{NOUN}))?(?:取出|拿出|取回|掏出)(?:来|来了|了)?"),
    ("取得", rf"{ACTOR}(?:收下|{RECEIVE}|收到|得到|捡到|拿到)了?(?:{WHO}交来的)?{ITEM}"),
    ("使用", rf"{ACTOR}(?:用|拿着|凭){ITEM}(?:打开|开启|解开|撬开|换取){NOUN}"),
    ("持有", rf"{ACTOR}用(?:左手|右手|双手)(?:仍然|仍|紧紧|重新)?(?:攥紧|握紧|攥住|握住|抓紧|抓住|握着|攥着|拿着|捏着)了?{ITEM}"),
    ("持有", rf"{ACTOR}(?:的)?(?:掌心|手心|手中|手里|手上|右手|左手|怀中|口袋|兜里)?(?:里|中)?"
             rf"(?:竟然|竟|又|还|仍然|依旧|仍|正|紧紧|一直|重新|已经|紧)?(?:握着|拿着|攥着|握紧|攥紧|抓着|捏着|握住|攥住|捧着|提着|带着|揣着)了?{ITEM}"),
    ("持有", rf"{ITEM}(?:此刻|又|还|仍然|仍|一直|重新|已经)?(?:回到|在|握在|躺在|落在)了?(?P<who>{WHO})的?(?:掌心|手心|手里|手中|手上|怀里|口袋里|兜里)"),
    ("失去", rf"{ACTOR}(?:遗失|丢失|丢掉|丢了|失去|毁掉)了?{ITEM}"),
    ("抵达", rf"(?P<who>{WHO})(?:抵达|来到|赶到|进入|走进|回到|返回|搬进)了?(?P<to>{NOUN})"),
    ("身处", rf"(?P<who>{WHO})(?:此刻|依旧|仍然|仍|还|一直|正)?(?:身处|站在|坐在|留在|待在|守在|躺在|住在)(?P<to>{NOUN})"),
    ("身处", rf"(?P<who>{WHO})(?:此刻|依旧|仍然|仍|还|一直|正)?在(?P<to>(?:{NOUN})?(?:室|站|港|码头|街|楼|门口|车间|仓库|走廊|病房|餐厅|学校|医院|家里))"),
    ("离开", rf"(?P<who>{WHO})离开了?(?P<to>{NOUN})"),
    ("受伤", rf"(?P<who>{WHO})的?(?P<part>{PART})?"
             r"(?:负伤|受了?伤|身受重伤|骨折|受了?重伤|中枪|受伤了)"),
    ("康复", rf"(?P<who>{WHO})的?(?P<part>{PART})?(?:伤口|伤势|伤|身体)?(?:早已|已|完全|已经)?(?:痊愈|康复|愈合|恢复如初|毫发无伤|安然无恙|完好无损)了?"),
    ("动作", rf"(?P<who>{WHO})(?:推开|打开|关上|锁好|锁上|合上|签下|按下|拔出|撕碎|点燃|关掉|拨通|发出)了?{NOUN}"),
)
PATTERNS = [(action, re.compile(pattern)) for action, pattern in MOVES]
SKIP = re.compile(r"如果|假如|假设|回忆|回想|想起|记得|当初|曾经|昨天|昨日|上次|先前|此前|原先|梦见|仿佛|似乎|以为|听说|打算|准备|没(?:有|能)|并未|尚未|从未|不曾|并非|并不|要是|本想|差点|可能|说过")
BREAK = re.compile(r"^(?:翌日|次日|第二天|几天后|数日后|多年后|后来|[一二三四五六七八九十\d]+(?:小时|天|年|个月)后|与此同时|另一边|转眼间)")
RECORD = re.compile(r"(?P<lead>(?:[一几两]行(?:小|铅笔|钢笔)?字[^。！？：:，,]{0,12}|备注栏?|登记簿|借还簿|交班簿|日志|记录本|账本|"
                    r"档案|旧报纸|纸条|收据|信中|记录显示|记载|写着|写道|注明|标注)[：:])"
                    r"(?:“[^”\n]*”|「[^」\n]*」|[^。！？!?\n“”「」])*")
CONTAINER = re.compile(r"(?:柜子?|抽屉|箱子?|盒子?|保险箱|保险柜|库房|仓库|背包|包裹|口袋|袋子|密匣|匣子|书包|包中|保险库|衣兜|桌上|床下)[里内中上下]?$|(?:桌|桌面|台|台面|灯座|窗台|柜顶|架子|椅子|床头|茶几|托盘|柜子|箱子)(?:旁边?|上面?|边上?|下方|下面|前)$")
OPENED=re.compile(rf"(?P<who>{WHO})(?:拉开|打开|推开|掀开)了?(?P<container>{NOUN})")
NARRATOR=re.compile(rf"(?P<who>{WHO})(?:重复了?(?:一遍)?这(?:一|几)?个(?:字|词)|点了点头|摇了摇头|说完|说|答道|说着|转身)")
QUALIFIED=re.compile(r"如果|假如|假设|回忆|回想|想起|记得|当初|曾经|昨天|昨日|上次|先前|此前|原先|梦见|仿佛|似乎|以为|听说|打算|准备|要是|本想|可能|说过|据说|万一|猜想|或许")
ANON = {"他们", "她们", "我们", "有人", "大家", "小心", "手中", "手里", "掌心", "此刻", "时间", "刚才"}


def event(clause):
    for action, pattern in PATTERNS:
        m = pattern.fullmatch(clause)
        if not m:
            continue
        fields = m.groupdict()
        who = fields.get("who") or ""
        dest = fields.get("to") or ""
        item = fields.get("item")
        if action=="存放" and ("从" in item or who.endswith(("问","能","该","将","应","拟"))
                           or fields.get("held") and fields.get("hand")):
            return None
        if action == "交接" and (dest == who or dest.endswith(("的","也","手边","没","未","不","要","想")) or
                               re.search(r"从|试图|打算|差点|并未|还没|正要|想要", item)):
            return None
        if who in ANON or dest in ANON or item in ("它", "它们", "他", "她", "这个", "那个"):
            return None
        if who.endswith(("不","没","未","要","想","会")) or (item and re.search("没|未|不|把|将",item)):
            return None
        if item:
            if action == "使用" and BODY_TOOL.fullmatch(item):
                return None
            kind, name = "物件", item
            if action in ("存放", "仍存放"):
                if not CONTAINER.search(dest) or (action=="仍存放" and item.endswith(("站","坐","躺","守","靠","停","留","蹲","趴","住","待","身处"))):
                    continue
                value = "存放于" + dest.rstrip("里内中")
            elif action == "放下":
                value = "已放下，位置待核"
            elif action == "失去":
                value = (who or "原持有人") + "已失去"
            else:
                value = (dest or who or "未指明者") + "持有"
        elif action in ("抵达", "身处", "离开"):
            kind, name, value = "位置", who, ("已离开" if action == "离开" else "在") + dest
        elif action in ("受伤", "康复"):
            kind, name, value = "伤势", who, (fields.get("part") or "") + action
        else:
            kind, name, value = "动作", clause, "已完成"
        result = dict(kind=kind, name=name, value=value, action=action, actor=who, text=clause)
        if action=="存放":
            if fields.get("hand") or fields.get("held"):
                result["origin"]=re.sub(r"^([左右]手)[里中]$",r"\1",fields.get("hand") or fields["held"])
            if fields.get("verb")=="锁":
                result.update(locked=True,lockProof=clause)
        if fields.get("container"):
            result["container"] = fields["container"]
        return result
    return None


def narration(raw,closing=""):
    """Remove speech but keep the surrounding narration, including across paragraphs."""
    out=[]
    for ch in raw:
        if closing:
            if ch==closing:
                closing=""
                out.append("。")
        elif ch in '“「『"':
            closing={'“':'”','「':'」','『':'』','"':'"'}[ch]
            out.append("。")
        else:
            out.append(ch)
    return "".join(out),closing


def events(body):
    """Process clauses in order. A time cut ends comparison with the previous scene."""
    quoted = ""
    offer = None
    clause = 0
    paragraph = 0
    for line, raw in enumerate(body.split("\n"), 1):
        if not raw.strip():
            continue
        paragraph+=1
        # Remove a written entry before stripping dialogue: quoted labels inside it must
        # not split it into a second, apparent scene (e.g. 备注“试录”；次日还回).
        visible=RECORD.sub(r"\g<lead>",raw) if "：" in raw or ":" in raw else raw
        plain,quoted=narration(visible,quoted)
        if plain!=raw:
            offer=None
        for sentence in re.findall(r"[^。！？!?\n]+[。！？!?]*", plain):
            if sentence.endswith(("?", "？")):
                offer = None
                continue
            opened=None
            subject=""
            for part in re.split(r"[，,。；;：:！!]", sentence):
                phrase = part.strip()
                if not phrase:
                    continue
                clause += 1
                if QUALIFIED.search(phrase) or re.search(r"据称|假使|试图|正要|险些|差一点|打算|正准备|想要|计划|尝试|试着|是否|要不要|能不能|考虑|将要|拟将|准备",phrase):
                    offer=None
                    break
                if SKIP.search(phrase) or re.search(r"[没未不别莫](?:把|将|握|拿|取|在|受|去|走|到|交|放|锁|接|递|搁|摆)|拒绝|收回|缩回|抽回",phrase):
                    offer = None
                    opened=None
                    subject=""
                    continue
                cut = BREAK.match(phrase)
                if cut:
                    offer = None
                    yield line, None
                    phrase = phrase[cut.end():]
                phrase = re.sub(r"^(?:随即|随后|接着|然后|紧接着|此刻|这时|转身|再一次|又一次|于是|只见)", "", phrase)
                phrase = re.sub(r"[（(]R\d+(?:[、,，]R\d+)*[）)]$", "", phrase)
                if 2 <= len(phrase) <= 64:
                    # Only inherit a named subject from the immediately preceding clause.
                    previous,actor=opened,subject
                    opened=OPENED.fullmatch(phrase)
                    named=opened or NARRATOR.fullmatch(phrase)
                    subject=named["who"] if named else ""
                    if opened and not CONTAINER.search(opened["container"]):
                        opened=None
                    # An offer alone is not a handoff. Require the named recipient and
                    # same object within the next two clauses, retaining both spans.
                    giving = OFFER.fullmatch(phrase)
                    if giving:
                        offer = (line, paragraph, clause, giving)
                        continue
                    change = event(phrase)
                    if change:
                        if change["action"]=="存放":
                            storage.extend(change,sentence,raw)
                        if not change["actor"] and actor and phrase.startswith(("从","把","将","取出","拿出")):
                            change["actor"]=actor
                            if change["value"]=="未指明者持有":
                                change["value"]=actor+"持有"
                            if previous and change["action"]=="取出":
                                change["container"]=previous["container"]
                                full=previous[0]+"，"+phrase
                                if full in raw:
                                    change["text"]=full
                        receiving = ACCEPT.fullmatch(phrase) if offer else None
                        if receiving and change["action"] == "取得":
                            start, offered, index, giving = offer
                            if (paragraph-offered <= 1 and clause-index <= 2 and
                                    giving["item"] == receiving["item"] == change["name"] and
                                    giving["recipient"] == receiving["who"] == change["actor"] and
                                    giving["giver"] != giving["recipient"]):
                                change.update(action="交接", actor=giving["giver"],
                                              offer=giving[0], offerLine=start)
                        offer = None
                        yield line, change


def key(row):
    return row["kind"], row["name"]


def preserves_holder(old, new):
    # A pronoun can signal possession without demonstrating a change of owner.
    return (old and old["value"].endswith("持有") and new["value"] == "未指明者持有"
            and (new["action"] in ("持有","使用") or
                 old["action"] == "随身收存" and new["action"] == "取出"))


def ambiguous(rows, notes, docs, db):
    """Suppress bare homonyms and separately bound items. Only inspect in-scope evidence."""
    from . import entities
    bindings = {r["ref"]:r["value"]["to"] for r in entities.journal(db) if "to" in r["value"]}
    roles, ids = defaultdict(set), defaultdict(set)
    for row in rows:
        if row.get("layer") not in ("fact","character"):
            continue
        n = notes[row["id"]]
        quote = n["quote"]
        body = docs[n["doc"]]["body"]
        start = body.find(quote)
        column = start - body.rfind("\n", 0, start) - 1
        for part in entities.bits(n, parse(quote)):
            name, kind = part["name"], part["kind"]
            role = part["role"]
            if role:
                roles[name].add(role)
            if bindings:
                mid = entities.code("m", n["doc"], n["proof"], column + part["offset"], kind, name)
                if mid in bindings:
                    ids[name].add(bindings[mid])
                    ids[role+name].add(bindings[mid])
    return {name for name,values in [*roles.items(),*ids.items()] if len(values)>1 or "-" in values}


def project(rows, through, query, excerpt="", *, notes=None, docs=None, db=None):
    """Find last applicable sources BEFORE ranking. Never fall back to superseded rows."""
    current, completed = {}, []
    facts = [r for r in rows if r.get("layer") == "fact"]
    skip = ambiguous(rows,notes,docs,db) if db is not None and notes else set()
    # Archive order need not match narrative order, especially after manual re-entry.
    def position(row):
        offset = 0
        if notes and docs and row["id"] in notes:
            offset = docs[row["doc"]]["body"].find(notes[row["id"]]["quote"])
        return row["pos"], row["line"], offset

    def apply(source, pos, text):
        for _, e in events(text):
            if not e or e["name"] in skip or e["actor"] in skip or e["value"].removesuffix("持有") in skip:
                continue
            e.update(source=source, pos=pos)
            if e["kind"] != "动作" and not preserves_holder(current.get(key(e)),e):
                current[key(e)] = e
            if pos == through and e["action"] not in ("身处", "持有", "仍存放"):
                completed.append(e)

    for row in sorted(facts, key=position):
        apply(row["id"], row["pos"], row["text"])
    if excerpt:
        apply(None, through, excerpt)
    def rank(e):
        return (e["name"] in query or bool(e["actor"] and e["actor"] in query), e["pos"])
    latest = sorted(reversed(list(current.values())), key=rank, reverse=True)
    done = list({e["text"]: e for e in completed}.values())[-6:]
    return dict(states=latest[:12], completed=done)


def sources(window):
    return {e["source"] for rows in window.values() for e in rows if e["source"]}


def bind(window, evidence):
    refs = {r.get("id"): r["ref"] for r in evidence if r["layer"] in ("fact", "excerpt")}
    return {name: [dict({k:v for k,v in e.items() if k not in ("source","pos")}, ref=refs[e["source"]])
                   for e in rows if e["source"] in refs] for name, rows in window.items()}


def compare(old, new):
    action = new["action"]
    prior = {"仍存放":"存放","随身收存":"持有"}.get(old["action"],old["action"])
    if action == "随身收存":
        action = "持有"
    if prior == "存放" and action == "取出" and new.get("container"):
        dest = old["value"].removeprefix("存放于").rstrip("子")
        source = new["container"].rstrip("里内中子")
        if dest and source and dest not in source and source not in dest:
            return "物件取出地点变化", "核对物件上次的存放处，或交代移动过程。"
    if prior == "存放" and action == "取得":
        return "核对物件是否重复取得", "核对交接是否已完成，若再次取得请交代来源。"
    if prior == "存放" and action in ("持有", "使用", "交接"):
        return "物件缺少取出过程", "先交代从何处取出，或让人物继续空手行动。"
    if prior == "存放" and action == "存放":
        return "重复存放物件", "从已存放的结果接写。若确实再次存放，请先交代取出过程。"
    if prior in ("交接", "取得", "取出", "持有", "使用") and action in ("持有", "使用", "交接", "存放"):
        if action == "交接" and new["value"] == old["value"]:
            return "重复交接物件", "沿用上次交接的结果，或交代物品如何回到交付者手里。"
        if new["actor"] and old["value"] not in (new["actor"]+"持有", "未指明者持有"):
            return "物件持有人变化", "检查两人之间是否缺少递交、取回或转手。"
    if prior == "失去" and action in ("使用", "持有", "交接", "存放"):
        return "物件重新出现", "交代找回、替换或重新取得的经过。"
    if prior in ("抵达", "身处", "离开") and action == "身处":
        if (prior == "离开" and old["value"][3:] == new["value"][1:]) or (
                prior != "离开" and old["value"] != new["value"]):
            return "人物位置变化", "核对是否需要转场或移动过程。"
    if prior == "受伤" and action == "康复":
        return "伤势变化过快", "若时间连续，请交代治疗或恢复的经过。"
    return None


def review(window, body):
    """Local findings are always questions. Never mutate the accepted snapshot."""
    current = {key(e): e for e in window["states"]}
    done = {e["text"]: e for e in window["completed"]}
    issues, changes = [], []
    for line, new in events(body):
        if not new:
            current.clear()
            done.clear()
            continue
        k = key(new)
        old = current.get(k)
        problem = compare(old, new) if old else None
        if not problem and new["text"] in done and (not old or "line" not in old):
            old = done[new["text"]]
            problem = "重演断点动作", "检查上章已完成的动作是否需要再做一遍。若为刻意回顾可保留。"
        if problem:
            title, fix = problem
            where = f"本稿第 {old['line']} 行" if "line" in old else f"断点依据 {old['ref']}"
            if len(issues) < 10:
                issues.append(dict(title=title, line=line, quote=new["text"], other=old.get("line"),
                                   reason=f"{where} 已写「{old['text']}」。请确认这里是否有过渡。",
                                   fix=fix, refs=[old["ref"]] if "ref" in old else []))
            # An unexplained jump is not a transition. Do not erase the original state.
            continue
        done.pop(new["text"], None)
        if new["kind"] != "动作" and not preserves_holder(old,new):
            current[k] = dict(new, line=line)
            if not old or (old["value"] != new["value"] and new["action"] != "仍存放"):
                changes.append(dict(new, line=line))
    return dict(issues=issues, changes=changes[:24], omitted=max(0, len(changes)-24))
