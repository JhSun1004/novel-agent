"""Bounded evidence for a missing door/drawer transition in aligned Chinese prose.

Keep the actual clause and position. A generic door is a possible match, never
proof that a specific cabinet was closed. Unrelated actors are not transitions.
"""
import re

PART=re.compile(r"抽屉|柜门|铁门|木门|房门|屋门|大门|院门|车门|门")
OWNER=re.compile(r"旧带柜|档案柜|文件柜|储物柜|衣柜|书柜|铁皮柜|铁柜|木柜|柜子")
POSITION=re.compile(r"最?[上下底顶](?:一)?[格层]|第[一二三四五六七八九十\d]+[格层]|左侧|右侧")
VERBS={
    "解锁":r"解开了?锁|开锁|解锁|拧开了?锁|打开了?锁",
    "上锁":r"上了?锁|锁死|锁住|锁好|锁上|反锁|锁着|落锁|锁(?=门|柜门|抽屉)",
    "打开":r"拉开|打开|推开|掀开|抽出|敞开|敞着|开着|开了|开(?=门|柜门|抽屉)",
    "关闭":r"关上|关好|关紧|关严|关了|关着|掩上|掩好|带上|合上|阖上|闭合|闭上|闭着|关回|推回|推上|关闭|已闭|关(?=门|柜门|铁门|抽屉)",
}
VERB=re.compile("|".join("(?P<"+key+">"+pattern+")" for key,pattern in VERBS.items()))
UNCERTAIN=re.compile(r"没有|没|未|不|别|莫|想|准备|打算|将要|要是|如果|假如|仿佛|好像|应该|似乎|以为|可能|打听|听说|据说|差点|忘了|试图|计划|能否|是否|梦见|[“”「」『』\"？?]")
GAP=re.compile(r"未见|没有|缺[少失了]|没写|未写|未交代|没交代|漏[掉写]|中断|断开|跳过|跳步|不明|省略|怎么|何时|何人|谁关")
CLAUSE=re.compile(r"[^，,。！？；;!?]+[？?]?")
OPPOSITE={"关闭":"打开","打开":"关闭","解锁":"上锁","上锁":"解锁"}


def identity(text):
    part=PART.search(text)
    if not part:
        return None
    owner=OWNER.search(text[:part.end()])
    position=POSITION.search(text)
    name=part[0]
    if name=="柜门" or (owner and name in ("铁门","木门","门")):
        name="柜门"
    return name,owner[0] if owner else "",position[0] if position else ""


def compatible(focus,other):
    name,owner,pos=focus
    part,container,slot=other
    if (name=="抽屉")!=(part=="抽屉"):
        return False
    if pos and slot and pos!=slot:
        return False
    if owner and container and owner!=container and not {owner,container}&{"铁皮柜","铁柜","木柜","柜子"}:
        return False
    if name==part or "门" in (name,part):
        return True
    return "柜门" in (name,part) and {name,part}<={"柜门","铁门","木门"}


def scan(line,focus):
    """Bind within a clause. Only a nearby owner may carry over a comma."""
    previous=""
    for match in CLAUSE.finditer(line):
        clause=match[0].strip()
        context=previous if match.start() and line[match.start()-1] in "，," else ""
        previous=clause
        if len(clause)>240:
            continue
        part=identity(clause)
        if not part or not compatible(focus,part):
            continue
        if not part[1] and part[0]!="门" and OWNER.search(context):
            part=identity(OWNER.search(context)[0]+clause)
            if not compatible(focus,part):
                continue
        actions=list(VERB.finditer(clause))
        if not actions:
            continue
        # Retain attribution, polarity, modifiers and action order during comparison.
        prefix=line[:match.start()]
        speech=any(prefix.count(a)>prefix.count(b) for a,b in (("“","”"),("「","」"),("『","』"))) or prefix.count('"')%2
        uncertain=bool(speech or UNCERTAIN.search(clause) or re.search("如果|要是|假如|准备|打算|听说",context))
        ambiguous=part[0]=="门" or len(PART.findall(clause))>1 or len(actions)>1
        noun=PART.search(clause)
        for action in actions:
            # "从抽屉里抽出信封" binds the verb to the envelope. Do not
            # interpret an incidental location as the object of that action.
            if action.start()>=noun.end():
                between=clause[noun.end():action.start()]
                if re.search(r"里|内|旁|面前|前面|门口|边上|附近|上的|里的|中的|前$|旁边",between):
                    continue
            yield dict(part=part[0],owner=part[1],position=part[2],action=action.lastgroup,
                       verb=action[0],quote=clause,uncertain=uncertain,ambiguous=ambiguous,
                       signature=(part,uncertain,ambiguous,clause[:action.start()],action.lastgroup,clause[action.end():]))


def transition(item,before,after,refs,changes):
    """Return None to preserve generic attribution outside a specific missing-action question."""
    quote=item["quote"]
    anchor=item["line"]
    if not GAP.search(item.get("reason","")) or anchor!=max(refs) or len(before)!=len(after):
        return None
    # A clause with multiple parts or a short unqualified 'door' needs the general checks.
    contexts=[next((m[0] for m in CLAUSE.finditer(body[anchor-1]) if quote in m[0]),"")
              for body in (before,after)]
    clause=contexts[1]
    if not clause or len(PART.findall(clause))!=1:
        return None
    focus=identity(clause)
    if focus[0]=="门":
        return None
    end=list(scan(clause,focus))
    if len(end)!=1 or end[0]["uncertain"] or end[0]["ambiguous"]:
        return None
    goal=end[0]["action"]
    if not re.search(VERBS[goal],item["reason"]) and not re.search("动作|状态|过程",item["reason"]):
        return None
    # Limit unnumbered lookback. Explicit earlier lines may widen the window.
    first=min(min(refs),max(1,anchor-12))
    def collect(lines):
        chain={}
        for n in range(first,anchor+1):
            line=lines[n-1]
            if n==anchor:
                line=line[:next((m.end() for m in CLAUSE.finditer(line) if quote in m[0]),len(line))]
            events=list(scan(line,focus))
            if events:
                chain[n]=events
        return chain
    old,new=collect(before),collect(after)
    def signatures(events):
        return [e["signature"] for e in events]
    hit={n for n in old.keys()|new.keys() if signatures(old.get(n,()))!=signatures(new.get(n,()))}
    if contexts[0]!=contexts[1]:
        hit.add(anchor)
    # Unknown same-part edits remain reviewable even if the verb is outside the dictionary.
    for n,(touched,kept) in changes.items():
        if not first<=n<=anchor:
            continue
        for s in touched:
            part=identity(s)
            if part and compatible(focus,part) and not list(scan(s,focus)):
                hit.add(n)
            if not part and re.search(r"把它|将它|随手|顺手",s) and VERB.search(s):
                hit.add(n)
            if n in refs and not kept and n not in old and n not in new:
                hit.add(n)
    def records(chain):
        return [dict(line=n,**{k:v for k,v in event.items() if k!="signature"})
                for n,events in chain.items() for event in events]
    original,current=records(old),records(new)
    if (not current or current[-1]["line"]!=anchor or current[-1]["action"]!=goal
            or current[-1]["uncertain"] or current[-1]["ambiguous"]):
        return None
    previous=[e for e in current[:-1] if not e["uncertain"] and not e["ambiguous"]
              and e["action"] in (goal,OPPOSITE[goal])]
    if not previous and not hit:
        return None
    missing=bool(not hit and previous and previous[-1]["action"]==OPPOSITE[goal])
    if hit:
        basis="相关部位的动作、条件或指代发生变化，请对读两版"
    elif missing:
        basis=f"两版均从第 {previous[-1]['line']} 行的{OPPOSITE[goal]}写到第 {anchor} 行的{goal}，未定位到明确的中间动作"
    else:
        basis=f"两版第 {previous[-1]['line']} 行均有{goal}的表述，请核对是否指同一部位"
    def bounded(rows):
        return rows if len(rows)<=16 else rows[:8]+rows[-8:]
    return dict(impactLines=sorted(hit),basis=basis,eventEvidence=dict(
        part=focus[0],owner=focus[1],position=focus[2],action=goal,start=first,end=anchor,
        original=bounded(original),candidate=bounded(current),truncated=max(len(original),len(current))>16,
        priorGap=missing))


def bridges(lines):
    """Find explicit open → shut → observed shut triples, even if a reviewer missed them."""
    for name in ("柜门","抽屉"):
        focus=(name,"","")
        opened=closed=None
        for n,line in enumerate(lines,1):
            if not PART.search(line):
                continue
            for event in scan(line,focus):
                if event["part"]!=name or event["ambiguous"] or event["uncertain"]:
                    continue
                if event["action"]=="打开":
                    opened=(n,event)
                    closed=None
                    continue
                if not opened or n-opened[0]>24 or event["action"]!="关闭":
                    continue
                keys=("owner","position")
                if any(event[k] and opened[1][k] and event[k]!=opened[1][k] for k in keys):
                    continue
                if event["verb"] not in ("闭着","已闭","关着"):
                    closed=(n,event)
                elif closed:
                    if not any(event[k] and closed[1][k] and event[k]!=closed[1][k] for k in keys):
                        yield opened,closed,(n,event)
                    closed=None


def lost_bridges(before,after):
    if len(before)!=len(after):
        return
    for first,(n,action),last in bridges(before):
        if before[n-1]==after[n-1] or not all(e["quote"] in after[k-1] for k,e in (first,last)):
            continue
        focus=(action["part"],action["owner"],action["position"])
        def count(line):
            return sum(e["signature"]==action["signature"] for e in scan(line,focus))
        if count(before[n-1])>count(after[n-1]):
            yield n,action,first[0],last[0]
