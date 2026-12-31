"""Build private, allow-listed release candidates without a network connection."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[1]
VERSION=re.search(r'__version__ = "([0-9.]+)"',(ROOT/"novel_agent/__init__.py").read_text("utf-8"))[1]
BLOCKED={"reports","drafts","__pycache__",".git",".env","site-packages","backups"}
SECRET=re.compile(rb"(?i)(?:sk-[A-Za-z0-9_-]{24,}|wp-[A-Za-z0-9]{18,}|[a-z]:[\\/]Users[\\/]|-----BEGIN (?:RSA |EC )?PRIVATE KEY-----)")


def sources():
    """Only literal files in the release allowlist. No wildcards or repository metadata."""
    names=[x[2:] for x in (ROOT/".gitignore").read_text("utf-8").splitlines()
           if x.startswith("!/") and not x.endswith("/")]
    if len(set(names))!=len(names) or not {"LICENSE","README.md","tools/Launcher.cs"}<=set(names):
        raise ValueError("发布清单重复或缺少必需文件")
    for name in sorted(names):
        path=ROOT/name
        if (not path.is_file() or path.resolve()!=ROOT.resolve()/name or not path.resolve().is_relative_to(ROOT)
                or ".." in Path(name).parts or BLOCKED.intersection(Path(name).parts)
                or path.suffix.lower() in {".db",".sqlite",".sqlite3",".log",".pyc",".exe",".zip"}):
            raise ValueError("请检查发布清单 "+name)
        if path.suffix!=".png" and SECRET.search(path.read_bytes()):
            raise ValueError("疑似凭据或本机路径，请人工检查 "+name)
        if path.suffix==".md":
            for link in re.findall(r"\]\(([^)]+)\)",path.read_text(encoding="utf-8")):
                if link.startswith(("https:","http:","#","mailto:")):
                    continue
                dest=(path.parent/link.split("#")[0]).resolve()
                if dest.is_relative_to(ROOT) and not dest.is_dir() and dest.relative_to(ROOT).as_posix() not in names:
                    raise ValueError("缺少文档链接目标 "+name+" "+link)
        yield name


def add_runtime(app):
    """Use a clean official x64 CPython installation. No pip, user site or third party modules."""
    if os.name!="nt" or sys.version_info[:2]!=(3,14) or platform.machine().upper()!="AMD64" or sys.maxsize<2**32:
        raise ValueError("Windows 便携版需在 Windows x64 使用官方 CPython 3.14 x64 构建")
    src=Path(sys.base_prefix).resolve()
    dest=app/"runtime"
    def stage(file):
        origin=src/file
        if not origin.is_file() or origin.resolve()!=origin:
            raise ValueError("运行环境不完整或存在链接 "+str(file))
        target=dest/file
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(origin,target)
    for f in ("python.exe","pythonw.exe","python314.dll","python3.dll","vcruntime140.dll",
              "vcruntime140_1.dll","LICENSE.txt"):
        stage(f)
    for f in ("_asyncio.pyd","_bz2.pyd","_ctypes.pyd","_decimal.pyd","_elementtree.pyd","_hashlib.pyd",
              "_lzma.pyd","_multiprocessing.pyd","_overlapped.pyd","_queue.pyd","_socket.pyd","_sqlite3.pyd",
              "_ssl.pyd","_tkinter.pyd","_uuid.pyd","_wmi.pyd","_zoneinfo.pyd","_zstd.pyd","libcrypto-3.dll",
              "libffi-8.dll","libssl-3.dll","pyexpat.pyd","select.pyd","sqlite3.dll","tcl86t.dll","tk86t.dll",
              "unicodedata.pyd","winsound.pyd","zlib1.dll"):
        stage("DLLs/"+f)
    lib=src/"Lib"
    for path in sorted(lib.rglob("*.py")):
        rel=path.relative_to(lib)
        if Path(rel.parts[0]).stem not in sys.stdlib_module_names:
            continue
        if any(s in rel.parts for s in ("test","tests","idlelib","turtledemo","ensurepip","venv","site-packages")):
            continue
        stage(path.relative_to(src))
    for package in ("tcl8","tcl8.6","tk8.6"):
        for file in sorted((src/"tcl"/package).rglob("*")):
            if file.is_file() and "demos" not in file.parts:
                stage(file.relative_to(src))
    (dest/"python314._pth").write_text("Lib\nDLLs\n.\n..\n",encoding="ascii")
    compiler=Path(os.environ["SystemRoot"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([str(compiler),"/nologo","/target:winexe","/optimize+","/debug-","/utf8output","/codepage:65001",
                    "/reference:System.Windows.Forms.dll","/out:Novel Agent.exe",str(Path("tools")/"Launcher.cs")],cwd=app,check=True)
    for cmd,module in (("启动工作台.cmd","launcher"),("tools/测试模型API.cmd","api_check")):
        script=app/cmd
        home=os.path.relpath(app,script.parent)
        script.write_text(
            f'@echo off\nsetlocal\ncd /d "%~dp0{home}" || exit /b 1\n'
            'set TCL_LIBRARY=\nset TK_LIBRARY=\nset TCLLIBPATH=\n'
            f'"runtime\\python.exe" -I -B -S -X utf8 -m novel_agent.{module}\n'
            'if errorlevel 1 pause\n',encoding="ascii")


def build(output,windows,repository=None):
    if repository is not None:
        sys.path.insert(0,str(ROOT))
        try:
            from novel_agent.updates import repository as validate_repository
            repository=validate_repository(repository)
        finally:
            sys.path.pop(0)
    output.mkdir(exist_ok=True,parents=True)
    name="novel-agent-"+VERSION+("-windows-x64" if windows else "")
    filename=output/(name+".zip")
    if filename.exists():
        raise FileExistsError("目标包已存在，请更换输出目录 "+str(filename))
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        app=folder/"novel-agent"
        for entry in sources():
            file=app/entry
            file.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/entry,file)
        if repository:
            (app/"novel_agent/release_channel.py").write_text(f'REPOSITORY = "{repository}"\n',encoding="ascii")
        if windows:
            add_runtime(app)
        staged=folder/filename.name
        with zipfile.ZipFile(staged,"x",zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(app.rglob("*")):
                if path.is_file():
                    archive.write(path,path.relative_to(folder))
        trial=folder/"独立 解压"
        with zipfile.ZipFile(staged) as archive:
            if archive.testzip():
                raise ValueError("压缩包损坏")
            archive.extractall(trial)
        if windows:
            work=trial/app.name
            env={k:v for k,v in os.environ.items() if k.upper() in
                 {"SYSTEMROOT","WINDIR","TEMP","TMP","SYSTEMDRIVE","COMSPEC","LOCALAPPDATA","USERPROFILE"}}
            env["PATH"]=os.environ["SystemRoot"]+r"\System32"
            subprocess.run([str(work/"runtime/python.exe"),"-I","-B","-S","-X","utf8","-m","tools.portable_check"],
                           env=env,cwd=trial,check=True,timeout=90)
            subprocess.run([str(work/"Novel Agent.exe"),"--self-test"],env=env,cwd=trial,check=True,timeout=90,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        with staged.open("rb") as source,filename.open("xb") as dest:
            shutil.copyfileobj(source,dest)
    print(hashlib.sha256(filename.read_bytes()).hexdigest(),filename.name,flush=True)
    return filename


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--windows",action="store_true",help="构建含 Python 和启动程序的 Windows x64 包")
    parser.add_argument("--out",type=Path,default=ROOT/"dist")
    parser.add_argument("--repository",help="绑定 GitHub 正式版仓库，格式为 owner/repo")
    args=parser.parse_args()
    build(args.out,args.windows,args.repository)
