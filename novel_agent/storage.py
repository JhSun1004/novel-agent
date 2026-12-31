"""Evidence for a single deposit and its lock. Never equate arbitrary container suffixes."""
import re

SEP=r"[，,]\s*"
CLOSE=r"(?:随手|随后|又|再|接着)?(?:合上|关上|带上|掩上|扣上|推上)了?(?:柜门|箱盖|盒盖|柜子|门|盖子)"
LOCK=r"(?:(?:随手|随后|又|再|接着)?(?:上了锁|上锁|锁上|锁好|反锁)(?:了)?(?:柜门|箱盖|盒盖|门|柜子)?|锁舌(?:咔哒|咔嗒|啪嗒|轻轻|应声)?(?:一声)?(?:落下|弹出|扣紧|扣住|卡住|咬合)(?:了)?)"
DRAWER=r"(?:(?:最[上下]层|[上中下]层|底层|顶层|第[一二三四五六七八九十\d]{1,3}层)的?)?抽屉"
DRAWER_CLOSE=rf"(?:随后|再|又)?(?:推上|推回|合上|关上)了?(?P<drawer>{DRAWER})"
LATCH=r"(?:随后|再|又)?(?:扣好|扣上|扣紧)了?搭扣"
CABINET_LOCK=r"(?:随后|再|又)?(?:锁上|锁好|反锁)了?(?:柜锁|柜门|柜子)"
FOLLOW=re.compile(rf"(?:{SEP}{CLOSE})?{SEP}{LOCK}")
CABINET_FOLLOW=re.compile(rf"(?:{SEP}{CLOSE})?(?:{SEP}{LATCH})?{SEP}(?:{CABINET_LOCK}|{LOCK})")
DRAWER_FOLLOW=re.compile(rf"(?:{SEP}{DRAWER_CLOSE})?(?:{SEP}{LATCH})?{SEP}(?:{CABINET_LOCK}|{LOCK}|锁上了?抽屉)")
FAILED=re.compile(r"(?:并未|并没|尚未|没有|没能|没|未|忘了|无法|不能|不曾|未能)(?:把.{0,6})?(?:上锁|锁|扣上|扣住|落下)|"
                  r"锁(?:舌|头)?(?:却|又|仍然|还是|还|根本)?(?:没|未|坏|失灵|卡死|卡住不动|无法|不住)|"
                  r"(?:柜门|箱盖|门锁|抽屉|柜锁)(?:又|却)?(?:开了|没关|弹开)|解锁|开了锁|撬开|"
                  r"(?:打开|拉开)(?:了)?(?:柜门|铁柜|箱盖|(?:那只|这只)?(?:\w{0,8}的?)?抽屉)")
PLACE=r"(?:墙角|角落|墙边|门口|门边|窗下|窗边|屋内|屋里|桌下|床下|身后|左侧|右侧|左边|右边|东侧|西侧|北侧|南侧|走廊尽头)"
TARGET=re.compile(r"锁(?:进|入|到|在)了?([\w·]{0,12}?(?:柜子?|箱子?|盒子?|抽屉|匣子?))(?=[里内中，,。；;！\s]|$)")


def requested(goal,name):
    """Only a positive instruction about the tracked item imposes a lock requirement."""
    for part in re.split(r"[。！？；\n，,]",goal):
        m=TARGET.search(part)
        if m and name in part[:m.start()] and not re.search(r"不|别|未|禁止|严禁|无需|避免|假如|如果",part[:m.start()]):
            return m[1]
    return ""


def extend(event,sentence,raw):
    """Only attach an uninterrupted and fully matched lock sequence, keeping the literal span."""
    text=event["text"]
    plain=sentence.strip().rstrip("。！？!?").strip()
    place=event["value"].removeprefix("存放于")
    pattern=FOLLOW
    if place.endswith(("柜","柜子")):
        pattern=CABINET_FOLLOW
    if place.endswith("抽屉"):
        pattern=DRAWER_FOLLOW
    tail=plain[len(text):]
    match=pattern.fullmatch(tail)
    if pattern in (DRAWER_FOLLOW,CABINET_FOLLOW) and re.search("箱盖|盒盖",tail):
        match=None
    if match and match.groupdict().get("drawer") and not place.endswith(match["drawer"]):
        match=None
    if plain.startswith(text) and plain in raw and match:
        event.update(text=plain,locked=True,lockProof=plain[len(text):].lstrip("，, "))
    if FAILED.search(plain[plain.find(text)+len(text):]):
        event.update(locked=False,lockProof="锁闭结果待核")


def destination(body,actual,target):
    """Location adjectives may qualify one container. Explicitly competing containers stay distinct."""
    if not target or not actual.startswith("存放于"):
        return False
    raw=actual[3:]
    child=rf"(?:(?:里|内)?的?{DRAWER})?" if target.endswith(("柜","柜子")) else ""
    if not re.fullmatch(rf"(?:{PLACE}的?)?{re.escape(target)}{child}",raw):
        return False
    if raw==target and re.match(PLACE,target):
        return True
    token=re.escape(target)
    if re.search(rf"(?:[两二三四五六七八九十几多2-9]|[1-9]\d+)(?:个|只|座|台|口)?{token}|"
                 rf"(?:另(?:外)?一|第二|其余|其他)(?:个|只|座|台|口)?{token}|{token}.{{0,6}}(?:各一|有两)",body):
        return False
    qualifiers={m[1] for m in re.finditer(rf"({PLACE})的?{token}",body)}
    return len(qualifiers)<2


def confirm(body,event,target):
    if not event or event["action"]!="存放":
        return "缺少明确存放动作"
    if not destination(body,event["value"],target):
        return "容器不符或有多个候选"
    if not event.get("locked"):
        return "缺少已上锁的证据"
    # A subsequent explicit failure or reopening cannot be erased by the earlier verb.
    from .continuity import narration
    tail=narration(body.partition(event["text"])[2])[0]
    for i,part in enumerate(re.findall(r"[^。！？!?\n]+",tail)):
        if FAILED.search(part) and (target in part or event["name"] in part or
                                     ("抽屉" in event["value"] and "抽屉" in part) or
                                     i==0 and re.match(r"^(?:[，,]|但|可|然而|那|这|他|她|又|却|随即|随后)*(?:锁|柜门|箱盖|打开|开了锁|解锁)",part)):
            return "后文可能开锁或上锁失败"
    return ""
