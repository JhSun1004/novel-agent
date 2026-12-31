"""Optional isolated Chrome/Edge smoke test. Pass the executable path as the only argument."""
import os
import subprocess
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from novel_agent.studio import Handler, Studio, seed
from novel_agent.manuscripts import Folder, Single
from novel_agent.library_cli import Library
from novel_agent.ledger import Ledger
from test_writing import FakeModel


class TestHandler(Handler):
    def do_POST(self):
        if self.local() and self.server.mode=="intake" and self.path in ("/test-add","/test-edit"):
            p=self.server.fixture
            text=p.read_text(encoding="utf-8")
            text=text+"\n第九章 风起\n安路找到了钥匙。" if self.path=="/test-add" else text.replace("进门","出门")
            p.write_text(text, encoding="utf-8")
            return self.send_data(b"{}")
        super().do_POST()

    def do_GET(self):
        if self.local() and self.path=="/test.js":
            return self.send_data((ROOT/"tests/ui_smoke.js").read_bytes(),"text/javascript")
        super().do_GET()

    def send_data(self, body, mime="application/json", status=200):
        if mime=="text/html":
            body=body.replace(b"</head>",b'<script defer src="/test.js"></script></head>')
            body=body.replace(b"<body>", f'<body data-mock-port="{self.server.mock_port}" data-mode="{self.server.mode}">'.encode())
        super().send_data(body,mime,status)


def run(exe, size, port, demo=True, mode=""):
    with tempfile.TemporaryDirectory() as tmp:
        db=Path(tmp)/"test.db"
        if demo:
            seed(db)
        else:
            with Ledger(db,create=True) as ledger:
                if mode in ("smart","organize"):
                    from novel_agent.studio import chapter
                    from novel_agent.archive import archive
                    text="林林拿到怀表。\n赵棠自称青芒。\n赵棠回来只为取回旧表。"
                    ledger.sync_documents("山谷",{"ch1":chapter("ch1","茶馆",1,text)},apply=True)
                    archive(ledger)
                elif mode:
                    ledger.sync_documents("山谷",{},apply=True)
        with ThreadingHTTPServer(("127.0.0.1",0),TestHandler) as server:
            server.host="127.0.0.1:"+str(server.server_port)
            server.mock_port=port
            server.mode=mode
            server.studio=Studio(db,demo)
            server.studio.start=mode or None
            if mode=="smart":
                from novel_agent.updates import parse
                release=parse("examples/demo",dict(tag_name="v99.0.1",draft=False,prerelease=False,
                    html_url="https://github.com/examples/demo/releases/tag/v99.0.1"))
                server.studio.release=lambda:release
            if mode=="library":
                tool=Path(tmp)/"WonderPen.exe"
                tool.touch()
                source=Library(tool)
                def fixture(uid=None):
                    rows=[dict(id="a",title="卷一",word_count=0,updated_at_ms=1),
                          dict(id="b",title="第一章 山路",word_count=5,updated_at_ms=2)]
                    if uid is None:
                        return dict(libKey="local:fixture",items=rows)
                    return rows[0] if uid=="a" else dict(rows[1],content="安路在登山。")
                source._request=fixture
                server.studio.start="intake"
                server.studio.source=source
            elif mode=="intake":
                server.fixture=Path(tmp)/"山谷.txt"
                server.fixture.write_text("第一章 来客\n安路进门。\n第二章 大雨\n安路离开大厅。"+
                                          "".join(f"\n第{i}章 清晨\n这是第{i}天。" for i in range(3,9)),encoding="utf-8")
                server.studio.source=Single(server.fixture)
            elif not demo and not mode:
                source=Path(tmp)/"incoming"
                source.mkdir()
                (source/"第三章.txt").write_text("安路推开了门。", encoding="utf-8")
                server.studio.source=Folder(source)
            worker=threading.Thread(target=server.serve_forever,daemon=True)
            worker.start()
            try:
                args=[exe,"--headless=new","--no-default-browser-check","--no-first-run",
                      "--disable-background-networking","--disable-gpu","--disable-extensions","--disable-sync",
                      "--user-data-dir="+str(Path(tmp)/"browser"),"--window-size="+size,"--dump-dom",
                      "--virtual-time-budget=25000","http://"+server.host+"/"]
                r=subprocess.run(args,capture_output=True,timeout=50,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                text=r.stdout.decode("utf-8","replace")
                if r.returncode or 'data-test="passed"' not in text:
                    print(text[text.find("<body"):text.find("<body")+380],r.stderr[-200:])
                    raise RuntimeError(f"Browser test failed at {size}")
                print("UI passed",size,mode or ("demo" if demo else "new book"))
            finally:
                server.shutdown()
                worker.join(3)


if __name__=="__main__":
    # Exercise the API selector without using the operator's settings or an actual API.
    os.environ.update(NOVEL_AGENT_API_URL="https://example.invalid/v1",
                      NOVEL_AGENT_KEY_ENV="TEST_API_KEY",TEST_API_KEY="browser-test-placeholder")
    with ThreadingHTTPServer(("127.0.0.1",0),FakeModel) as model:
        model.seen=[]
        threading.Thread(target=model.serve_forever,daemon=True).start()
        try:
            for size in ("1440,930","390,844"):
                run(sys.argv[1],size,model.server_port,True,"quick")
                run(sys.argv[1],size,model.server_port,True,"models")
                run(sys.argv[1],size,model.server_port,True,"tasks")
                run(sys.argv[1],size,model.server_port,False,"smart")
                run(sys.argv[1],size,model.server_port,False,"organize")
                run(sys.argv[1],size,model.server_port)
                run(sys.argv[1],size,model.server_port,False)
                run(sys.argv[1],size,model.server_port,False,"write")
                run(sys.argv[1],size,model.server_port,False,"intake")
                run(sys.argv[1],size,model.server_port,False,"library")
        finally:
            model.shutdown()
