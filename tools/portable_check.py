"""Offline smoke check for an extracted Windows build. Does not read user profiles."""
from pathlib import Path
import ssl
import sys
import tempfile
import threading
import tkinter
import urllib.request

from novel_agent import backups, creator, api_check, launcher, desktop, manuscripts
from novel_agent.studio import Studio, make_server, seed


def main():
    root=Path(__file__).resolve().parents[1]
    assert sys.flags.isolated and Path(sys.executable).parent==root/"runtime"
    assert all(Path(d).resolve().is_relative_to(root) for d in sys.path)
    assert ssl.OPENSSL_VERSION
    win=tkinter.Tk()
    try:
        win.withdraw()
        for key in ("tcl_library","tk_library"):
            assert Path(str(win.tk.getvar(key))).resolve().is_relative_to(root)
    finally:
        win.destroy()
    with tempfile.TemporaryDirectory() as tmp:
        db=Path(tmp)/"便携版 测试.db"
        seed(db)
        shelf=desktop.Shelf(Path(tmp)/"shelf.json")
        shelf.add(db,Path(tmp))
        assert str(db.resolve()) in shelf.entries()
        (Path(tmp)/"试读章节.md").write_text("风停了。",encoding="utf-8")
        with make_server(db) as server:
            server.studio.source=manuscripts.Folder(Path(tmp))
            version=server.studio.request(dict(route="state"))["version"]
            diff=server.studio.request(dict(route="voice-diff",version=version,
                                            draft=dict(text="显然雨停了。"),final=dict(text="雨停了。")))
            assert diff["changes"][0]["ideas"][0]["title"]=="减少解释"
            assert server.studio.request(dict(route="state"))["version"]==version
            for subject in ("雨停了","风起了","灯亮了"):
                action=dict(op="study-add",scene="通用",draft=dict(text="显然"+subject),final=dict(text=subject))
                preview=server.studio.request(dict(route="preview",version=version,action=action))
                server.studio.request(dict(route="apply",version=version,action=action,ticket=preview["ticket"]))
                version=server.studio.request(dict(route="state"))["version"]
            result=server.studio.request(dict(route="study-board",version=version))
            assert result["trends"][0]["status"]=="ready" and result["trends"][0]["card"] is None
            scan=server.studio.request(dict(route="source-scan",version=version))
            assert len(scan["rows"])==1 and scan["rows"][0]["status"]=="add"
            single=Path(tmp)/"长篇.txt"
            single.write_text("第一章 山谷\n天亮了。\n第二章 归途\n风停了。",encoding="gb18030")
            server.studio.source=manuscripts.Single(single)
            assert len(server.studio.request(dict(route="source-scan",version=version))["rows"])==2
            assert server.studio.request(dict(route="desk-markdown",mode="both",version=version))["count"]==4
            worker=threading.Thread(target=server.serve_forever,daemon=True)
            worker.start()
            try:
                opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open("http://"+server.host+"/",timeout=10) as response:
                    assert b"Novel Agent" in response.read()
            finally:
                server.shutdown()
                worker.join()
        copy=backups.copy_database(backups.save(db),Path(tmp)/"恢复.db")
        state=Studio(copy).request(dict(route="state"))
        assert len(state["chapters"])==5 and len(state["index"]["cards"])==6
    print("Portable runtime OK",sys.version.split()[0],ssl.OPENSSL_VERSION)


if __name__=="__main__":
    main()
