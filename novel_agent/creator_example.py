"""A hand-written, intentionally inconsistent draft for the temporary studio demo only."""
from . import creator


def seed_example(ledger):
    goal = "用两个周岚同名的巧合写一场试探。让修复师追查少掉的底片，别让她直接说破。"
    job = creator.prepare(ledger, dict(goal=goal, at="arrival", view="author", repair=True))
    job["id"] = "wooden-box"
    ref = next(r["ref"] for r in job["evidence"] if r["layer"]=="fact" and "木盒" in r["text"])
    error = "木盒还夹在记者臂弯里，进门到现在，她一直没把它交给别人。"
    fix = "修复师把接过来的木盒往怀里挪了挪，腾出右手。"
    draft = f"""“周岚，签个字。”

窗口里伸出一支圆珠笔。两只手同时去接，指尖碰到了一起。

“寄存人先签。”值班员说。

{error}

“您来吧。”修复师说。

记者在第一栏签了名，又把笔递给修复师。修复师没接，往登记簿上偏了偏下巴。

“还差一栏。您送来的时候，里头一共几张？”

“十二。”记者说。

笔尖落到纸上，刚写了一竖，忽然停了。

“等会儿，你问的是底片，还是装底片的袋子？”"""
    steps = [
        "让修复师借例行登记试探记者。她知道少了一张底片，却不知道记者是否知情。两人争接同一支笔，给修复师一个请对方先填数量的机会。",
        "一、值班员叫名字，两人同时伸手。\n二、记者先签，修复师顺势追问交来时的数量。\n三、记者把底片和袋子分开计数。停在反问上。",
        draft,
        dict(summary="木盒的交接与第一章冲突。", issues=[
            dict(kind="conflict",quote=error,evidence=[ref],reason="记者已经将木盒交给修复师，试写却写她从未交出。",
                 fix="让修复师挪动手里的木盒，记者仍能先签字。")]),
        draft.replace(error,fix),
        dict(summary="木盒的去向已与交接记录一致。记者知道多少仍然悬而未决。",issues=[
            dict(kind="question",quote="十二。",evidence=[],reason="第一章没有交代底片总数。这里是记者的回答，可能有误。",
                 fix="先保留这句，后续清点时再核实。")]),
    ]
    for answer in steps:
        stage = creator.remaining(job)[0]
        raw = creator.encode(answer) if isinstance(answer, dict) else answer
        output = creator.validate(job,stage,raw)
        job["steps"].append(dict(stage=stage,output=output,model=None,sample=True))
    with ledger.transaction():
        creator.save(ledger.db,job)
