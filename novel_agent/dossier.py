"""Render private editorial reports using only the supplied archive snapshot."""
from .ledger import STATES
from .review import plain
from .signals import KINDS, VERBS


def markdown(data):
    cards, mentions = data["cards"], data["mentions"]
    events, evidence = data["events"], data["evidence"]
    focus = data["focus"]
    lines = [f"# {plain(data['book'])} · " + ("实体卡" if focus else "人物消歧与实体档案"), "",
             "作者审阅专用。编号和化名归属只代表作者的整理结果。状态汇总仅采用已核准的事件。", ""]
    if data["at"]:
        lines.extend([f"阅读断点　{plain(data['at'])}", ""])
    if not focus:
        unconfirmed = sum(not m["entity"] for m in mentions.values())
        lines.extend([f"{len(cards)} 个已建实体 · {len(mentions)} 处提及 · {unconfirmed} 处待指定 · "
                      f"{sum(e['state']=='ready' for e in events.values())} 条可用事件", ""])
    if data["stale"]:
        lines.extend(["已隔离的旧判断　" + "、".join(plain(i) for i in data["stale"]), ""])
    if data["detached"]:
        lines.extend([f"有 {len(data['detached'])} 项历史决定已失去当前依据，可在历史表查阅。", ""])
    if data["conflicts"]:
        lines.extend(["## 同称核对", ""])
        for c in data["conflicts"]:
            reason = "、".join(c["roles"]) or "出现过多个指向"
            if c["repeated"]:
                reason += "，同句多次出现"
            lines.append(f"- **{plain(c['name'])}**　{plain(reason)}。已指定 {len(c['ids'])} 个编号。")
        lines.append("")
    if not focus and any(not m["entity"] for m in mentions.values()):
        lines.extend(["## 待指定的提及", ""])
        for mid, m in mentions.items():
            if m["entity"]:
                continue
            lines.append(f"- {plain(m['doc'])} 第 {m['line']} 行第 {m['column']} 列 · "
                         f"{KINDS[m['kind']]} **{plain(m['name'])}** · {m['why']} · "
                         f"{plain(m['proposal']) or '暂不归并'}（{mid}）")
            lines.append("  - " + plain(m["quote"]))
        lines.append("")
    if data["issues"]:
        lines.extend(["## 需要核对的衔接", ""])
        for x in data["issues"]:
            note = evidence[events[x["event"]]["note"]]
            lines.append(f"- {plain(note['doc'])} 第 {note['line']} 行　{x['message']}。依据为「{plain(note['quote'])}」")
        lines.append("")
    def show_event(e):
        row = evidence[e["note"]]
        tag = VERBS[e["verb"]] + (" · " + e["relation"] if e["relation"] else "")
        status = "关系待审" if not e["decision"] else STATES[e["state"]]
        lines.append(f"- **{tag}** · {status} · {plain(row['doc'])} 第 {row['line']} 行　"
                     f"{plain(row['quote'])}（{plain(e['note'])}）")
    for kind, title in KINDS.items():
        selected = [(k, c) for k, c in cards.items() if c["kind"] == kind]
        if not selected:
            continue
        lines.extend(["## " + title, ""])
        for key, card in selected:
            roles = "、".join(card["roles"])
            names = " / ".join(card["names"])
            lines.extend([f"### {plain(names)}" + (f"（{plain(roles)}）" if roles else "") +
                          f" · {plain(key)}", ""])
            state = card["state"]
            if card.get("unverified_alias"):
                lines.extend(["多称归属来自作者指定，当前断点没有可用的化名证据。", ""])
            if "holder" in state:
                holder = state["holder"]
                who = " / ".join(cards[holder]["names"]) + " · " if holder in cards else ""
                lines.extend(["最后一次确认接收　" + plain(who + holder), ""])
            if "stage" in state:
                lines.extend([{"open":"尚未解答", "closed":"已找到前后呼应", "unpaired":"解答缺少前文依据"}[state["stage"]], ""])
            if "actors" in state:
                for actor, verb in state["actors"].items():
                    lines.append(f"最近记录　{plain(actor)} · {VERBS[verb]}")
                lines.append("")
            for eid in card["events"]:
                show_event(events[eid])
            if card["events"]:
                lines.append("")
            if kind == "person" or focus:
                seen = {events[e]["note"] for e in card["events"]}
                for mid in card["mentions"]:
                    for nid in mentions[mid]["notes"]:
                        if nid in seen:
                            continue
                        seen.add(nid)
                        row = evidence[nid]
                        tag = "本人认知" if (row["layer"] == "character" and
                            row["who"] == mentions[mid]["name"] and row["quote"].count(row["who"]) == 1) else "相关提及"
                        lines.append(f"- {tag} · {STATES[row['state']]} · {plain(row['doc'])} 第 {row['line']} 行　"
                                     f"{plain(row['quote'])}（{plain(nid)}）")
                lines.append("")
    if not focus:
        undecided = [e for e in events.values() if e["state"] != "ignored"
                     and not any(k in cards for k in e["ids"].values())]
        if undecided:
            lines.extend(["## 未绑定的候选事件", ""])
            for e in undecided:
                show_event(e)
    if not mentions:
        lines.append("暂无可用提及。请检查正文同步、建档进度和证据状态。")
    return "\n".join(lines).strip() + "\n"
