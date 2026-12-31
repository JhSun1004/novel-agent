"""Consistent SQLite snapshots. Never restore into an existing file."""
import os
from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3
import tempfile

from . import __version__
from .ledger import APP_ID, require

EXTENSIONS={".db",".sqlite",".sqlite3"}


def folder(book):
    book=Path(book)
    return book.with_name(book.name+".backups")


def check(db):
    require(db.execute("PRAGMA application_id").fetchone()[0]==APP_ID,"请选择 Novel Agent 的档案库")
    require(db.execute("PRAGMA user_version").fetchone()[0]==0,"当前版本无法识别此档案格式，请保留原库并检查版本")
    for table,columns in (("metadata","book"),("chapters","id,body,digest"),("notes","id,layer,text"),
                          ("decisions","seq,target,action")):
        try:
            db.execute(f"SELECT {columns} FROM {table} LIMIT 0")
        except sqlite3.Error:
            raise ValueError("档案缺少必需的数据表或字段") from None


def inspect(path,full=False):
    path=Path(path)
    require(path.is_file() and path.suffix.lower() in EXTENSIONS,"请选择已有的档案库")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        check(db)
        if full:
            require(db.execute("PRAGMA integrity_check").fetchall()==[("ok",)],"档案完整性检查失败")
            require(db.execute("PRAGMA foreign_key_check").fetchone() is None,"档案引用检查失败")
        return dict(book=(db.execute("SELECT book FROM metadata").fetchone() or [None])[0],
                    chapters=db.execute("SELECT COUNT(*) FROM chapters").fetchone()[0],
                    notes=db.execute("SELECT COUNT(*) FROM notes").fetchone()[0])


def copy_database(source,destination):
    """Snapshot includes committed WAL content. Publish only a verified copy."""
    source,destination=Path(source),Path(destination)
    require(source.is_file() and source.suffix.lower() in EXTENSIONS,"请先选择已有的档案库")
    require(destination.suffix.lower() in EXTENSIONS and destination.parent.is_dir(),"请选择有效目录中的新 .db 文件")
    require(not destination.exists(),"目标已存在，请选择新文件名，不会覆盖原库")
    require(not any(Path(str(destination)+suffix).exists() for suffix in ("-journal","-wal","-shm")),
            "目标旁存在同名数据库的日志或缓存文件，请换一个新文件名")
    with tempfile.TemporaryDirectory(dir=destination.parent,prefix=".snapshot-") as tmp:
        staged=Path(tmp)/"snapshot.db"
        with closing(sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True)) as src, \
                closing(sqlite3.connect(staged)) as dest:
            check(src)
            src.backup(dest)
            dest.execute("PRAGMA journal_mode=DELETE")
        inspect(staged,full=True)
        # Exclusive publication. Keep both source and pre-existing destinations intact.
        if os.name=="nt":
            staged.rename(destination)
        else:
            os.link(staged,destination)
    return destination


def save(book,automatic=False,now=None):
    clock=now or datetime.now()
    tag=clock.strftime("%Y%m%d")+"-v"+__version__+"-"
    directory=folder(book)
    inspect(book)
    directory.mkdir(exist_ok=True)
    path=directory/(tag+("auto" if automatic else clock.strftime("%H%M%S-%f"))+".db")
    if automatic and path.exists():
        inspect(path,full=True)
        return path
    return copy_database(book,path)


def status(book):
    directory=folder(book)
    copies=sorted((p for p in directory.glob("20??????-v*-*.db") if p.is_file()),
                  key=lambda p:p.stat().st_mtime_ns,reverse=True) if directory.is_dir() else []
    return dict(folder=directory.name,count=len(copies),latest=copies[0].name if copies else None)
