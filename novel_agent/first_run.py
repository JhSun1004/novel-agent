"""Intent-based native start screen. All path choices stay in the launcher."""
from pathlib import Path
import re
import sqlite3

from . import backups, desktop, library_cli, manuscripts
from .ledger import Ledger, label, require

BG, INK, MUTED, ACCENT = "#f6f5fc", "#28243e", "#655f79", "#6049a6"


def default_path(folder, title):
    title = label(title, "书名")
    require(len(title) <= 120, "书名最多 120 字符")
    stem = re.sub(r'[<>:"/\\|?*]', "_", title)[:64].strip(" .") or "作品"
    if re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", stem.split(".")[0], re.I):
        stem = "_" + stem
    return Path(folder) / (stem + ".db")


def book_path(folder, title):
    stem = default_path(folder,title).stem
    for i in range(1, 10001):
        dest = Path(folder) / (stem + ("" if i == 1 else f" ({i})") + ".db")
        if not dest.exists():
            return dest
    raise ValueError("重名文件过多，请更换保存位置")


def create(folder, title):
    path = book_path(folder, title)
    path.parent.mkdir(parents=True, exist_ok=True)
    with Ledger(path, create=True) as ledger:
        ledger.sync_documents(title.strip(), {}, apply=True)
    return path


def pick_source(parent, kind, resume=None):
    from tkinter import filedialog, messagebox, simpledialog
    if kind == "file":
        name = filedialog.askopenfilename(parent=parent, title="选择整本小说",
                                          filetypes=[("小说文件", "*.txt *.md")])
        return manuscripts.Single(name) if name else None
    if kind == "folder":
        name = filedialog.askdirectory(parent=parent, title="选择分章存放的文件夹", mustexist=True)
        return manuscripts.Folder(name) if name else None
    if kind in ("library","library-key"):
        exe = library_cli.installed() or filedialog.askopenfilename(parent=parent, title="选择官方 WonderPen.exe",
                                                                   filetypes=[("妙笔", "WonderPen.exe")])
        if not exe:
            return None
        lib = ""
        if kind=="library-key":
            lib = simpledialog.askstring("指定妙笔库 · 高级",
                "仅适用于支持指定库的妙笔版本。输入已打开库的路径或 libKey。\n"
                "普通导入请取消，选「妙笔当前文档库」。", parent=parent)
            if not lib or not lib.strip():
                return None
        parent.configure(cursor="watch")
        parent.update_idletasks()
        try:
            source = library_cli.Library(exe,lib.strip()).probe()
        finally:
            parent.configure(cursor="")
        if resume and not messagebox.askokcancel("核对妙笔来源与本机档案",
                f"{source.label}\n本机档案　{Path(resume).name}\n\n"
                "请确认来源和档案属于同一部作品。点「确定」进入选章预览，期间请勿切换妙笔库。"
                "确认同步前不会导入正文。",parent=parent):
            return None
        return source
    return None


class Welcome:
    def __init__(self, frame, clear, launch, shelf, library, settings):
        import tkinter as tk
        self.tk, self.frame, self.clear = tk, frame, clear
        self.launch, self.shelf, self.library, self.settings = launch, shelf, library, settings

    def text(self, text, *, bold=False, size=10, muted=False, gap=(0,6), **opts):
        tk = self.tk
        w = tk.Label(self.frame, text=text, fg=MUTED if muted else INK, bg=BG, justify="left",
                     anchor="w", font=("Microsoft YaHei UI",size,"bold" if bold else "normal"), **opts)
        w.pack(fill="x", pady=gap)
        return w

    def card(self, title, hint, action, symbol, primary=False):
        tk = self.tk
        base = ACCENT if primary else "#ffffff"
        hover = "#513b98" if primary else "#ede9fb"
        foreground = "#ffffff" if primary else INK
        muted = "#f0edff" if primary else MUTED
        card = tk.Frame(self.frame, bg=base, cursor="hand2", takefocus=1, highlightthickness=1,
                        highlightbackground=base if primary else "#e4e0ef", highlightcolor="#9976fb",
                        padx=16,pady=12)
        card.pack(fill="x", pady=5)
        card.grid_columnconfigure(1,weight=1)
        ink = muted if primary else ACCENT
        graphic = tk.Canvas(card,bg=base,width=34,height=34,highlightthickness=0)
        graphic.grid(row=0,column=0,rowspan=2,padx=(0,15))
        def stroke(*points):
            graphic.create_line(*points,width=2,fill=ink,capstyle="round",joinstyle="round")
        if symbol=="↓":
            stroke(17,5,17,21)
            stroke(10,14,17,21,24,14)
            stroke(5,21,5,27,29,27,29,21)
        elif symbol=="+":
            stroke(20,7,6,7,6,29,27,29,27,15)
            stroke(12,22,13,17,25,5,29,9,17,21,12,22)
        elif symbol=="◇":
            stroke(17,10,11,7,4,7,4,26,11,26,17,29,23,26,30,26,30,7,23,7,17,10,17,29)
        elif symbol=="▤":
            stroke(4,26,4,7,13,7,16,11,30,11,30,27,4,27,4,15,30,15)
        elif symbol=="≡":
            stroke(7,29,7,5,21,5,27,11,27,29,7,29)
            for y in (14,19,24):
                stroke(12,y,22,y)
        else:
            stroke(8,26,26,8,12,8)
            stroke(26,8,26,22)
        tk.Label(card,text=title,bg=base,fg=foreground,font=("Microsoft YaHei UI",12,"bold")).grid(
                 row=0,column=1,sticky="w")
        tk.Label(card,text=hint,bg=base,fg=muted,font=("Microsoft YaHei UI",10)).grid(
                 row=1,column=1,sticky="w")
        tk.Label(card,text="›",bg=base,fg=muted,font=("Segoe UI",18)).grid(row=0,column=2,rowspan=2)
        def paint(color):
            for w in [card,*card.winfo_children()]:
                w.configure(bg=color)
        for w in [card,*card.winfo_children()]:
            w.bind("<Button-1>",lambda e:action())
        card.bind("<Enter>",lambda e:paint(hover))
        card.bind("<Leave>",lambda e:paint(base))
        card.bind("<Return>",lambda e:action())
        card.bind("<space>",lambda e:action())
        return card

    def links(self, *entries):
        tk = self.tk
        line = tk.Frame(self.frame,bg=BG)
        line.pack(fill="x",pady=(10,3))
        for title, command in entries:
            tk.Button(line,text=title,command=command,relief="flat",background=BG,fg=ACCENT,
                      activebackground="#eae5fb",cursor="hand2",font=("Microsoft YaHei UI",10),
                      padx=4,pady=4).pack(side="left",padx=(0,12))

    def home(self):
        self.clear()
        try:
            recent = next((Path(k) for k in self.shelf.entries() if Path(k).is_file()), None)
        except (ValueError, OSError):
            recent = None
        self.text("今天想做什么？",size=17,bold=True,gap=(6,4))
        self.text("书稿保存在本机。写作、导入和整理人物都不需要密钥。",muted=True,gap=(0,10))
        if recent:
            self.card("继续上次的作品",recent.stem[:26]+" · 接着写",lambda:self.launch("open",recent),"↗",True)
        self.card("从零开始写","给新书起个名字，直接写第一章",lambda:self.details(None),"+",not recent)
        if not recent:
            self.card("继续写已有小说","从文件、文件夹、妙笔或已有档案接着写",self.resume_menu,"↗")
        self.card("整理作品档案","按名字整理人物，或让 AI 分析关系和伏笔",
                  lambda:self.organize(recent),"◇")
        if recent:
            self.links(("作品书架",self.library),("导入已有小说",self.incoming),
                       ("从妙笔继续导入",lambda:self.resume(recent)))
        self.links(("先体验示例",lambda:self.launch("demo")),("打开已有档案",lambda:self.launch("open")),
                   ("设置与恢复",self.settings))
        self.text("第一次用？打开示例看看人物卡。示例独立运行，退出后清除。",muted=True,size=9)

    def resume_menu(self):
        self.clear()
        self.text("从哪里接着写？",size=17,bold=True)
        self.card("导入已有小说","首次使用，选择 TXT、Markdown、分章文件夹或妙笔",self.incoming,"↓",True)
        self.card("打开已有档案","以前用过 Novel Agent，选择已有的 .db 文件",
                  lambda:self.launch("open"),"◇")
        self.links(("作品书架",self.library),("‹ 返回首页",self.home))

    def organize(self,recent):
        self.clear()
        self.text("要整理哪本书？",size=17,bold=True)
        self.text("先看人物和原句，或试读一章。使用外部模型前会预览请求。",muted=True)
        if recent:
            self.card("整理上次的作品",recent.stem[:28],lambda:self.launch("organize",recent),"◇",True)
        self.card("导入已有小说","从 TXT、Markdown、分章文件夹或妙笔读取",self.incoming,"↓",not recent)
        self.card("整理已有档案","选择 .db 文件，直接打开建档助手",lambda:self.launch("organize"),"▤")
        self.links(("‹ 返回首页",self.home))

    def resume(self, path):
        from tkinter import messagebox
        try:
            source = pick_source(self.frame.winfo_toplevel(),"library",resume=path)
            if source:
                self.launch("open",path,source)
        except (ValueError,OSError) as exc:
            messagebox.showerror("无法连接妙笔", str(exc), parent=self.frame)

    def incoming(self):
        self.clear()
        self.text("你的小说放在哪里？",size=17,bold=True,gap=(6,4))
        self.text("第 1 步  /  选稿件　　 2  /  核对书名　　 3  /  确认章节",muted=True,gap=(0,12))
        self.card("一整本文件","选择 TXT 或 Markdown，自动识别卷名和章标题",
                  lambda:self.pick("file"),"≡",True)
        self.card("一个文件夹","每个文件一章，按文件名中的数字排序",lambda:self.pick("folder"),"▤")
        self.card("妙笔当前文档库","将作品切到妙笔前台，自动识别，无需输入路径",
                  lambda:self.pick("library"),"↗")
        self.links(("‹ 返回首页",self.home))
        self.text("只读原稿。确认导入前可以检查分章、顺序和正文节选。",muted=True,size=9)

    def pick(self,kind):
        from tkinter import messagebox
        try:
            source = pick_source(self.frame.winfo_toplevel(),kind)
            if source:
                self.details(source)
        except (ValueError,OSError) as exc:
            messagebox.showerror("无法选择来源", str(exc), parent=self.frame)

    def details(self,source):
        from tkinter import filedialog,messagebox
        tk = self.tk
        self.clear()
        self.text("核对书名和保存位置" if source else "给新书起个名字",size=17,bold=True,gap=(6,4))
        self.text("第 2 步  /  即将打开工作台核对章节" if source else "保存后加入本机书架，直接进入第一章。",
                  muted=True,gap=(0,16))
        if source:
            self.text("稿件来源　" + source.label,wraplength=460,muted=True)
        self.text("书名",bold=True,gap=(8,4))
        name = tk.Entry(self.frame,font=("Microsoft YaHei UI",13),relief="flat",highlightthickness=1,
                        highlightbackground="#d8d4ea",highlightcolor=ACCENT)
        name.pack(fill="x",ipady=9)
        if isinstance(source,(manuscripts.Single,manuscripts.Folder)):
            name.insert(0,source.root.stem if source.kind=="file" else source.root.name)
        elif isinstance(source,library_cli.Library):
            name.insert(0,source.suggested_title)
        name.focus_set()
        self.text("本机档案保存位置",bold=True,gap=(18,4))
        folder = desktop.home()/"Books"
        dest = self.text(str(folder),muted=True,wraplength=460)
        def change():
            nonlocal folder
            path = filedialog.askdirectory(title="选择本机档案保存位置",parent=self.frame,mustexist=True)
            if path:
                folder = Path(path)
                dest.configure(text=path)
        def start():
            try:
                if isinstance(source,library_cli.Library):
                    existing = default_path(folder,name.get())
                    if existing.exists():
                        info = backups.inspect(existing)
                        if info["book"] and info["book"]!=name.get().strip():
                            raise ValueError("该文件名已用于另一部作品，请修改书名或保存位置")
                        if messagebox.askokcancel("继续使用已有档案",
                                f"{source.label}\n已有档案　{existing.name}（{info['chapters']} 篇文稿）\n\n"
                                "点「确定」用原档案检查章节。想单独建档，请取消后更改书名或位置。",
                                parent=self.frame):
                            self.launch("open",existing,source)
                        return
                path = create(folder,name.get())
            except (OSError,sqlite3.Error,ValueError) as exc:
                messagebox.showerror("无法创建作品",str(exc),parent=self.frame)
                return
            self.launch("guided",path,source)
        self.links(("更改位置",change))
        hint = ("同名档案会先询问是否继续使用。请保持妙笔库不变。"
                if isinstance(source,library_cli.Library) else
                "自动创建独立的 .db 档案。同名时另存，不覆盖旧档。" +
                (" 关联路径将记在本机书架。" if hasattr(source,"root") else ""))
        self.text(hint,muted=True,wraplength=460)
        tk.Button(self.frame,text="下一步，检查章节" if source else "开始写第一章",bg=ACCENT,fg="white",
                  font=("Microsoft YaHei UI",11,"bold"),relief="flat",cursor="hand2",pady=10,
                  command=start).pack(fill="x",pady=(14,2))
        self.links(("‹ 上一步",self.incoming if source else self.home))
