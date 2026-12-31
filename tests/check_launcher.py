"""Hidden native launcher exercise. All books, paths and settings are temporary."""
import base64
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from novel_agent import desktop, launcher, library_cli
from novel_agent.ledger import Ledger


def main():
    with tempfile.TemporaryDirectory() as tmp:
        home=Path(tmp).resolve()
        p=home/"初雪.txt"
        p.write_text("第一章 初雪\n清晨。\n第二章 晴天\n天晴。",encoding="utf-8")
        window=tk.Tk()
        window.withdraw()
        errors=[]
        window.report_callback_exception=lambda kind, exc, trace:errors.append(exc)
        def all_widgets(w):
            for child in w.winfo_children():
                yield child
                yield from all_widgets(child)
        def push(text):
            window.update_idletasks()
            control=next(w for w in all_widgets(window) if isinstance(w,(tk.Label,tk.Button))
                         and w.cget("text")==text)
            if isinstance(control,tk.Label):
                control.master.event_generate("<Button-1>")
            else:
                control.invoke()
            assert not errors,errors
        def entry():
            return next(w for w in all_widgets(window) if isinstance(w,tk.Entry))
        def run():
            push("继续写已有小说")
            push("导入已有小说")
            push("一整本文件")
            assert entry().get()=="初雪"
            push("下一步，检查章节")
            db=next(iter(desktop.Shelf().entries()))
            assert desktop.Shelf().entries()[db]==str(p)
            with Ledger(db) as book:
                assert book.book=="初雪" and not book.docs()
            push("停止服务并返回")
            push("整理作品档案")
            push("整理上次的作品")
            assert len(desktop.Shelf().entries())==1
            push("停止服务并返回")
            exe=home/"WonderPen.exe"
            exe.touch()
            key="local:"+base64.urlsafe_b64encode("D:\\书架\\初雪.wplibrary".encode()).decode().rstrip("=")
            with patch.object(library_cli,"installed",return_value=exe), \
                    patch.object(library_cli.Library,"_request",return_value=dict(libKey=key,items=[dict(id=5)])), \
                    patch.object(messagebox,"askokcancel",side_effect=[False,True,False,True,True]), \
                    patch.object(library_cli.Library,"read",side_effect=AssertionError("unexpected scan")):
                push("从妙笔继续导入")
                push("从妙笔继续导入")
                assert desktop.Shelf().entries()=={db:str(p)}
                with Ledger(db) as book:
                    assert not book.docs()
                push("停止服务并返回")
                push("导入已有小说")
                push("妙笔当前文档库")
                assert entry().get()=="初雪"
                push("下一步，检查章节")
                assert not (Path(db).parent/"初雪 (2).db").exists()
                push("下一步，检查章节")
                assert desktop.Shelf().entries()=={db:str(p)}
                push("停止服务并返回")
                push("作品书架")
                push("从妙笔导入到所选作品")
                assert desktop.Shelf().entries()=={db:str(p)}
                push("停止服务并返回")
            push("继续上次的作品")
            push("加入书架与关联稿件")
            push("断开来源并忘记目录")
            assert not desktop.Shelf().entries()[db]
            push("返回")
            push("停止服务并返回")
            push("从零开始写")
            entry().insert(0,"山中来信")
            push("开始写第一章")
            assert len(desktop.Shelf().entries())==2
            push("停止服务并返回")
            push("作品书架")
            push("移出书架")
            push("返回")
            push("设置与恢复")
            push("软件更新")
            push("关闭")
            push("返回首页")
            push("先体验示例")
            push("停止服务并返回")
            assert len(desktop.Shelf().entries())==1 and Path(db).is_file()
        with patch.object(tk,"Tk",return_value=window),patch.object(window,'mainloop',side_effect=run), \
                patch.object(desktop,'home',return_value=home),patch.object(filedialog,'askopenfilename',return_value=str(p)), \
                patch.object(messagebox,'showerror',side_effect=lambda *a,**k:errors.append(a)), \
                patch.object(desktop,'open_window') as launch,patch.object(launcher.webbrowser,'open') as tab:
            try:
                launcher.main()
                assert not errors and launch.call_count+tab.call_count==8,errors
                print("Native onboarding, authoring, shelf, demo and recovery navigation OK")
            finally:
                window.destroy()


if __name__=="__main__":
    main()
