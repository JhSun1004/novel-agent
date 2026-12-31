import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from novel_agent import adjudication as judge, attribution, checkpoint, creator, longform, natural, revision, semantic
from novel_agent.ledger import Ledger
from test_stability import interrupted, respond


def question(quote,reason,refs=()):
    return dict(kind="question",quote=quote,reason=reason,evidence=list(refs),fix="复查原句")


def compare(x,y,before,after):
    a=judge.classify(x,dict(issues=before))
    b=judge.classify(y,dict(issues=after))
    return judge.compare(x.splitlines(),y.splitlines(),a,b,True,[],True)


START="她把录音机停下。她取出信封。"
MIDDLE="一辆车开过街口。"
END="录音机里传出歌声。她望向窗外。"
DRAFT="\n".join((START,MIDDLE,END))
EDIT=DRAFT.replace("她取出信封","她拿起书签").replace("她望向窗外","门口来了人")
A=question("她把录音机停下","第1行停机，第3行又写“录音机里传出歌声”，中间没有重新播放。")
B=question("录音机里传出歌声","第1行的“她把录音机停下”后没有启动，第3行却仍有声音。")


class Attribution(unittest.TestCase):
    def test_cross_line_support_and_changed_unrelated_clauses(self):
        result=compare(DRAFT,EDIT,[A],[B])
        self.assertTrue(result["checked"])
        self.assertFalse(result["newFlags"])
        item,=result["attribution"]
        self.assertEqual((item["previousLine"],item["line"],item["state"]),(1,3,"持续存在"))
        self.assertEqual(item["lines"],[1,3])
        self.assertEqual(item["editedLines"],[1,3])
        self.assertEqual(item["impactLines"],[])
        self.assertEqual(item["level"],"review")

    def test_bridge_deletion_even_with_same_question(self):
        initial=DRAFT.replace(MIDDLE,"她按下播放键。"+MIDDLE)
        for prev in ([A],[B],[]):
            q=compare(initial,EDIT,prev,[B])
            self.assertFalse(q["checked"])
            self.assertEqual(q["attribution"][0]["impactLines"],[2])
            self.assertEqual(q["attribution"][0]["level"],"block")
            self.assertTrue(q["risks"])

    def test_removed_transition_on_referenced_line(self):
        body=DRAFT.replace(START,START+"她倒回带子，重新播放。")
        q=compare(body,EDIT,[A],[B])
        self.assertIn(1,q["attribution"][0]["impactLines"])
        self.assertFalse(q["checked"])

    def test_single_citation_still_checks_nearby_action_and_duplicate_positions(self):
        initial=DRAFT.replace(MIDDLE,"她重新按下播放键。"+MIDDLE)
        finding=dict(B,reason="停机后没有重新播放。")
        q=compare(initial,EDIT,[],[finding])
        self.assertEqual(q["attribution"][0]["impactLines"],[2])
        self.assertFalse(compare(DRAFT,EDIT+"\n"+END,[],[finding])["checked"])

    def test_changed_condition_in_main_clause(self):
        q=compare(DRAFT,DRAFT.replace("录音机里传出","她梦见录音机里传出"),[A],[B])
        self.assertFalse(q["checked"])
        self.assertIn(3,q["attribution"][0]["impactLines"])

    def test_other_entities_and_references_do_not_merge(self):
        for new in (dict(B,reason="录音机为什么在这里？"),dict(B,evidence=["R2"]),
                    dict(B,reason="第1行的录音机是什么颜色，第3行同一台机器的颜色变了。")):
            q=compare(DRAFT,EDIT,[A],[new])
            self.assertIsNone(q["attribution"][0]["previous"])
        self.assertEqual(attribution.numbers(dict(line=2,reason="第 5、7、 8 行和第 9 行")),{2,5,7,8,9})

    def test_unverified_reference_or_duplicate_remains_open(self):
        for body,item in ((EDIT.replace(END.split("。")[0],"录音机里传出歌声。录音机里传出歌声"),B),
                          (EDIT,dict(B,reason="第99行写了停机"))):
            self.assertFalse(compare(DRAFT,body,[A],[item])["checked"])

    def test_grounded_conflicts_and_invalid_refs_cannot_be_cleared_by_matching(self):
        issue=dict(B,kind="conflict",evidence=["R1"])
        result=compare(DRAFT,EDIT,[A],[issue])
        self.assertFalse(result["checked"])
        self.assertEqual(result["attribution"][0]["level"],"block")
        ruling=judge.classify(EDIT,dict(excluded=[dict(index=1,error="未知编号")]))
        self.assertFalse(ruling["coreValid"])
        self.assertEqual(ruling["items"][0]["level"],"block")

    def test_different_action_pairs(self):
        x="门卫反锁大门。雨停了。\n他推门进屋。"
        y=x.replace("雨停了","风声渐弱")
        a=question("门卫反锁大门","第2行写“他推门进屋”，中间谁开门？")
        b=question("他推门进屋","第1行“门卫反锁大门”后没有开锁。")
        self.assertEqual(compare(x,y,[a],[b])["attribution"][0]["state"],"持续存在")
        self.assertFalse(compare(x.replace("雨停了","门卫开锁了"),y,[a],[b])["checked"])


TEXT="邵晴把信封握在手里，没有递过去。\n风吹得窗框咯咯响。\n邵晴低头看了看信封，没有递出去。"
GOAL="写两个人的对峙。暂不转交。"


def literary_job(polish=False):
    with Ledger() as db:
        job=creator.prepare(db,dict(view="author",goal=GOAL,initial=TEXT,loop=True,polish=polish))
    return job


def review(job):
    checks=[]
    for item in job["preflight"]["rules"]+revision.targets(job):
        checks.append(dict(id=item["id"],line=3,quote="低头看了看信封",state="ok",reason="已对读",fix=""))
    return json.dumps(dict(summary="核对",issues=[],checks=checks,readings=dict.fromkeys(semantic.TOPICS)))


class NaturalRevision(unittest.TestCase):
    def test_advice_only_by_default(self):
        job=literary_job()
        checkpoint.append(job,"audit",review(job))
        self.assertFalse(revision.targets(job))
        result=creator.status(job)["loopReport"]
        self.assertTrue(result["levels"]["literary"])
        self.assertFalse(result["levels"]["block"])
        note,=result["naturalNotes"]
        self.assertEqual((note["firstLine"],note["line"]),(1,3))
        self.assertFalse(note["added"])
        self.assertNotIn("没有递",note["shorter"])

    def test_narrow_permission_and_recheck(self):
        job=literary_job(polish=True)
        checkpoint.append(job,"audit",review(job))
        target,=revision.targets(job)
        self.assertEqual((target["kind"],target["quote"]),("literary","，没有递出去"))
        payload=json.loads(creator.prompt(job)[-1]["content"])
        self.assertEqual(payload["naturalContext"]["shown"],[dict(id="T1",line=1,quote="没有递过去")])
        edit=dict(id="T1",line=3,before=target["quote"],after="")
        with self.assertRaises(ValueError):
            revision.revise(job,json.dumps(dict(edits=[dict(edit,before="低头看了看信封")])))
        checkpoint.append(job,"revise",json.dumps(dict(edits=[edit])))
        self.assertEqual(creator.remaining(job),["recheck"])
        checkpoint.append(job,"recheck",review(job))
        status=creator.status(job)["loopReport"]
        self.assertTrue(status["outcomes"][0]["resolved"])
        self.assertFalse(status["naturalNotes"])
        self.assertFalse(status["levels"]["block"])
        self.assertIn("没有递过去",revision.step(job,"revise")["output"])

    def test_cosmetic_rephrasing_is_not_a_fix(self):
        job=literary_job(polish=True)
        checkpoint.append(job,"audit",review(job))
        edit=dict(id="T1",line=3,before="，没有递出去",after="，并未递过去")
        checkpoint.append(job,"revise",json.dumps(dict(edits=[edit])))
        checkpoint.append(job,"recheck",review(job))
        summary=creator.status(job)["loopReport"]
        self.assertFalse(summary["outcomes"][0]["resolved"])
        self.assertTrue(summary["levels"]["block"])

    def test_authored_and_quoted_lines_protected(self):
        pf=dict(rules=[dict(id="C1",title="邵晴"),dict(id="C2",title="纪衡")])
        for text,goal in (("“没有递过去。”\n“没有递出去。”",GOAL),
                          (TEXT,GOAL+"刻意反复。"),(TEXT,"保留原句。"+GOAL),
                          (TEXT.replace("邵晴低头","纪衡低头"),GOAL),
                          (TEXT.replace("邵晴低头","次日，邵晴低头"),GOAL)):
            self.assertFalse(natural.compare(text,text,goal,pf))

    def test_action_then_explanation_is_advisory(self):
        body="她攥紧信封。这说明她心里很害怕。"
        note,=natural.compare("",body,"只写动作。",{})
        self.assertEqual(note["topic"],"解释动机")
        self.assertTrue(note["added"])
        self.assertNotIn("anchor",note)
        self.assertFalse(natural.compare("",body,"直接说明人物心理。",{}))

    def test_disclosure_variants(self):
        body="她攥着报告，没有公布结果。\n她合上文件夹，并未公开结论。"
        note,=natural.compare("",body,"暂不公开结论。",{})
        self.assertEqual(note["topic"],"公开")
        self.assertEqual(note["shorter"],"她合上文件夹。")

    def test_real_changes_have_distinct_echo_lines(self):
        text=TEXT+"\n邵晴看着手里的信封，没有递出去，也没有放回抽屉。"
        notes=natural.compare(TEXT,text,GOAL,{})
        self.assertEqual([n["added"] for n in notes],[False,True])
        self.assertNotIn("anchor",notes[-1])


class Rejudgment(unittest.TestCase):
    def test_old_failure_recomputed_from_steps_with_cross_line_evidence(self):
        from test_longform import answer
        def generate(messages,*args,**kwargs):
            data=json.loads(messages[-1]["content"])
            if data.get("priorPassages"):
                raise ValueError("模拟连写中断")
            raw=answer(data)
            if data["stage"]=="draft":
                return START+raw.replace("\n","\n"+END,1)
            if data["stage"]=="revise":
                return raw
            report=json.loads(raw)
            finding=dict(A if data["stage"]=="audit" else B)
            finding["reason"]=finding["reason"].replace("第3行","第2行")
            report["issues"]=[finding]
            return json.dumps(report)
        with patch("novel_agent.assistant.complete",side_effect=generate):
            run=longform.run("fixture")
        self.assertEqual(run.get("error"),"模拟连写中断")
        old=json.loads(json.dumps(run))
        old["chapters"]=old["chapters"][:1]
        row=old["chapters"][0]
        row.pop("after")
        row["checks"]["no_new_damage"]=False
        row["comparison"]["quality"]["checked"]=False
        result=longform.rejudge(old)
        chapter,=result["chapters"]
        self.assertEqual(result["resume"]["chapter"],2)
        self.assertEqual(chapter["after"],"邵晴持有")
        self.assertEqual(chapter["attribution"][0]["previousLine"],1)
        self.assertFalse(chapter["levels"]["block"])
        self.assertEqual(len(chapter["levels"]["review"]),1)
        self.assertTrue(chapter["checks"]["no_new_damage"])

    def test_rejudge_complete_without_model_or_trusting_stored_status(self):
        report=interrupted(12)
        expected=deepcopy(report)
        report["passed"]=False
        report["chapters"][0]["after"]="伪造持有人"
        report["chapters"][0]["comparison"]={}
        with patch("novel_agent.assistant.complete") as model:
            verdict=longform.rejudge(report)
            model.assert_not_called()
        self.assertEqual(verdict["verified"],3)
        self.assertIsNone(verdict["resume"])
        self.assertTrue(verdict["allComplete"])
        self.assertEqual(verdict["chapters"][0]["after"],expected["chapters"][0]["after"])
        self.assertEqual(report["chapters"][0]["comparison"],{})

    def test_cli_rejudges_to_new_summary_only(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/"in.json"
            output=Path(folder)/"out.json"
            raw=json.dumps(interrupted(4))
            source.write_text(raw,encoding="utf-8")
            cmd=[sys.executable,"-B","-X","utf8","-m","novel_agent","rejudge",str(source),"--out",str(output)]
            p=subprocess.run(cmd,capture_output=True,timeout=20)
            self.assertEqual(p.returncode,0,p.stderr)
            report=json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(report["callsAttempted"],0)
            self.assertEqual(report["verified"],1)
            self.assertEqual(report["resume"]["callLimit"],8)
            self.assertNotIn("candidate",report["chapters"][0])
            self.assertEqual(source.read_text(encoding="utf-8"),raw)
            with self.assertRaises(FileExistsError):
                longform.rejudge_file(source,output)
            with self.assertRaises(ValueError):
                checkpoint.load(output)

    def test_resume_after_rejudgment_requests_only_later_chapters(self):
        source=interrupted(4)
        plan=longform.rejudge(source)["resume"]
        with patch("novel_agent.assistant.complete",side_effect=respond) as model:
            result=longform.run("fixture",resume=source)
        self.assertTrue(result["passed"])
        self.assertEqual(result["resume"],plan)
        self.assertEqual(model.call_count,8)
        self.assertEqual(result["chapters"][0]["callsAttempted"],0)
        self.assertEqual(json.loads(model.call_args_list[0].args[0][-1]["content"])["stage"],"draft")
