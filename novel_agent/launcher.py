"""Optional desktop launcher. The CLI and HTTP server do not depend on Tk."""
import sqlite3
import tempfile
import threading
import webbrowser
from pathlib import Path

from . import __version__, backups, desktop, manuscripts, provider, wonderpen, first_run
from .ledger import Ledger
from .studio import make_server, seed


def main():
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog
    from .update_ui import UpdatePanel
    root = tk.Tk()
    releases = UpdatePanel(root)
    root.title(f"Novel Agent {__version__} · 本地工作台")
    root.configure(background="#f6f5fc")
    scale = max(1, root.winfo_fpixels("1i") / 100)
    width = min(root.winfo_screenwidth()-50, int(600*scale))
    height = min(root.winfo_screenheight()-86, int(608*scale))
    root.geometry(f"{width}x{height}")
    root.minsize(min(540,width),min(510,height))
    shelf = desktop.Shelf()
    browser = desktop.engine()
    window = tk.BooleanVar(value=bool(browser))
    canvas = tk.Canvas(root, background="#f6f5fc", borderwidth=0, highlightthickness=0)
    bar = tk.Scrollbar(root, orient="vertical",command=canvas.yview)
    canvas.configure(yscrollcommand=bar.set)
    canvas.pack(side="left",expand=True,fill="both")
    frame = tk.Frame(canvas, background="#f6f5fc", padx=32, pady=20)
    host = canvas.create_window(0,0,window=frame,anchor="nw")
    canvas.bind("<Configure>", lambda e:canvas.itemconfigure(host,width=e.width))
    def layout(event):
        canvas.configure(scrollregion=canvas.bbox("all"))
        if event.height>canvas.winfo_height() and canvas.winfo_height()>1:
            bar.pack(side="right",fill="y")
        else:
            bar.pack_forget()
    frame.bind("<Configure>", layout)
    root.bind("<MouseWheel>",lambda e:canvas.yview_scroll(-int(e.delta/120),"units")
              if bar.winfo_ismapped() and not isinstance(e.widget,tk.Listbox) else None)
    server = None
    workspace = None

    def clear():
        canvas.yview_moveto(0)
        for w in frame.winfo_children():
            w.destroy()
        header = tk.Frame(frame, bg=first_run.BG)
        header.pack(fill="x",pady=(0,10))
        logo = tk.Canvas(header,width=38,height=38,bg=first_run.BG,highlightthickness=0)
        logo.create_polygon(2,6,19,15,34,4,23,34,fill="#6852b1")
        logo.create_polygon(2,6,19,15,14,26,fill="#a997e1")
        logo.create_polygon(19,15,34,4,14,26,fill="#ddd3fa")
        logo.pack(side="left",padx=(0,6))
        tk.Label(header,text="Novel Agent",font=("Georgia",18,"bold"),
                 bg=first_run.BG,fg=first_run.INK).pack(side="left")
        tk.Button(header,textvariable=releases.badge,command=releases.show,relief="flat",cursor="hand2",
                  bg=first_run.BG,fg=first_run.ACCENT,font=("Microsoft YaHei UI",10)).pack(side="right")
        tk.Label(header,text=__version__,font=("Segoe UI",10),bg=first_run.BG,fg=first_run.MUTED).pack(side="right",padx=6)

    def caption(text):
        tk.Label(frame, text=text, font=("Microsoft YaHei UI", 10), background="#f6f5fc",
                 foreground="#615d74", wraplength=420, justify="left").pack(anchor="w", pady=(3,12))

    def button(name, action, primary=False):
        tk.Button(frame, text=name, font=("Microsoft YaHei UI",11), cursor="hand2", command=action,
                  background="#6551ab" if primary else "white", activebackground="#e4def4",
                  foreground="white" if primary else "#38304e", relief="flat", borderwidth=0,
                  pady=8).pack(fill="x", pady=5)

    def open_tab(regular=False):
        if browser and window.get() and not regular:
            try:
                desktop.open_window(browser, server.server_port)
                return
            except OSError:
                messagebox.showwarning("未能打开独立窗口", "将改用默认浏览器。", parent=root)
        webbrowser.open("http://" + server.host + "/")

    def library():
        try:
            rows = shelf.entries()
        except (ValueError, OSError) as exc:
            messagebox.showerror("无法读取书架", str(exc), parent=root)
            return
        clear()
        caption("作品书架　·　双击书名继续写。移出书架会解除来源关联，原档案继续保留。")
        keys = list(rows)
        listing = tk.Listbox(frame, height=9, relief="flat", activestyle="none", exportselection=False,
                             font=("Microsoft YaHei UI", 11), selectbackground="#6551ab")
        listing.pack(fill="both", expand=True)
        for key in keys:
            try:
                item = backups.inspect(key)
                title = item["book"] or Path(key).stem
                text = f"{title}　·　{item['chapters']} 篇文稿" + ("　·　已关联" if rows[key] else "")
                if Path(key).stem != title:
                    text += "　·　" + Path(key).name
            except (ValueError, OSError, sqlite3.Error):
                text = "无法打开　" + Path(key).name
            listing.insert("end", "  " + text)
        location = tk.StringVar(value="还没创建作品。返回首页，可导入小说或开始写新书。")
        tk.Label(frame, textvariable=location, wraplength=460, justify="left", bg="#f6f5fc",
                 fg="#615d74").pack(anchor="w", pady=5)
        def selected():
            return keys[listing.curselection()[0]] if listing.curselection() else ""
        def add():
            files = filedialog.askopenfilenames(title="添加到书架",filetypes=[("本机档案","*.db *.sqlite *.sqlite3")])
            try:
                for file in files:
                    shelf.add(file)
            except (ValueError, OSError, sqlite3.Error) as exc:
                messagebox.showerror("添加未完成", str(exc), parent=root)
            library()
        def remove():
            if selected():
                try:
                    shelf.remove(selected())
                    library()
                except (ValueError, OSError) as exc:
                    messagebox.showerror("无法更新书架", str(exc), parent=root)
        def read():
            if selected():
                launch("open",selected())
        def resume_library():
            if selected():
                path = Path(selected())
                try:
                    source = first_run.pick_source(root, "library", resume=path)
                    if source:
                        launch("open", path, source)
                except (ValueError, OSError) as exc:
                    messagebox.showerror("无法连接妙笔", str(exc), parent=root)
        listing.bind("<<ListboxSelect>>", lambda event: location.set(selected()))
        listing.bind("<Double-Button-1>", lambda event: read())
        if keys:
            listing.selection_set(0)
            location.set(keys[0])
        button("打开所选作品", read, True)
        button("从妙笔导入到所选作品", resume_library)
        button("添加已有档案", add)
        button("移出书架", remove)
        button("返回", choose)

    def sources(path):
        clear()
        active = server.studio.source
        caption("当前作品　" + path.name + "　·　" + (active.label if active else "未关联"))
        caption("选择后回到工作台首页点「检查来稿」。文件和文件夹会记在书架中。妙笔每次需重新连接。")
        def update(mode):
            try:
                if mode == "book":
                    shelf.add(path)
                    messagebox.showinfo("已加入书架", "下次可从作品书架直接打开。", parent=root)
                elif mode in ("file","folder","library","library-key"):
                    source = first_run.pick_source(root,mode,resume=path if mode.startswith("library") else None)
                    if not source:
                        return
                    shelf.add(path,getattr(source,"root",None))
                    server.studio.source = source
                elif mode == "off":
                    if str(path.resolve()) in shelf.entries():
                        shelf.add(path,"")
                    server.studio.source = None
                elif mode == "api":
                    port = simpledialog.askinteger("妙笔 · 实验功能", "请先在妙笔启用只读 API，打开要同步的章节。\n本机端口", initialvalue=8022, minvalue=1, maxvalue=65535, parent=root)
                    if not port:
                        return
                    token = simpledialog.askstring("只读当前文档", "输入妙笔 API Token，仅本次使用。将尝试读取当前打开的一章。\n不会写回妙笔。目录关联在下次启动时恢复。", show="*", parent=root)
                    if not token:
                        return
                    source = wonderpen.ActiveDocument(port,token.strip())
                    record = next(source.read())
                    server.studio.source = source
                    messagebox.showinfo("已读取当前文档", "《"+record[1]+"》\n请保持选中，在创作首页点「检查来稿」。", parent=root)
                sources(path)
            except (ValueError, OSError, sqlite3.Error) as exc:
                messagebox.showerror("操作未完成", str(exc), parent=root)
        button("关联整本 TXT / Markdown", lambda:update("file"), True)
        button("关联稿件目录", lambda:update("folder"))
        button("妙笔当前文档库", lambda:update("library"))
        button("指定妙笔库标识 · 高级", lambda:update("library-key"))
        button("妙笔当前文档 · 实验功能", lambda:update("api"))
        button("断开来源并忘记目录", lambda:update("off"))
        button("仅将作品加入书架", lambda:update("book"))
        button("返回", lambda:running(path,False))
        caption("妙笔整库使用只读 CLI 命令。当前文档使用 MCP，需兼容的免参数读取工具。")

    def stop(exit_app=False):
        nonlocal server, workspace
        if server:
            server.studio.source = None
            server.shutdown()
            server.server_close()
            server = None
        if workspace:
            workspace.cleanup()
            workspace = None
        provider.configure_session()
        if exit_app:
            root.destroy()
        else:
            choose()

    def running(path, demo):
        clear()
        caption("工作台正在运行，请保持此窗口开启。切换作品前请保存工作稿。")
        addr = tk.Entry(frame, relief="flat", font=("Consolas", 12), readonlybackground="white")
        addr.insert(0, "http://"+server.host+"/")
        addr.configure(state="readonly")
        addr.pack(fill="x", ipady=6, pady=5)
        caption("示例中的更改将在停止后清除。" if demo else "已打开本机档案　"+path.name)
        if not demo:
            caption("备份存放于档案旁的 "+backups.folder(path).name+" 目录。")
            button("加入书架与关联稿件",lambda:sources(path))
            button("连接外部 API（本次运行）",connect)
        if browser and window.get():
            button("重新打开独立窗口",open_tab,True)
        button("在浏览器中打开",lambda:open_tab(True))
        button("停止服务并返回",stop)

    def launch(mode, existing=None, source=None):
        nonlocal server, workspace
        try:
            if mode == "demo":
                workspace = tempfile.TemporaryDirectory(prefix="novel-studio-")
                path = Path(workspace.name)/"studio.db"
                seed(path)
            else:
                pick = filedialog.asksaveasfilename if mode == "new" else filedialog.askopenfilename
                name = existing or pick(title="选择未使用的新文件名" if mode=="new" else "打开 Novel Agent 档案",
                            defaultextension=".db", filetypes=[("本机档案","*.db *.sqlite *.sqlite3")])
                if not name:
                    return
                path = Path(name)
                if mode=="restore":
                    summary=backups.inspect(path,full=True)
                    copy=filedialog.asksaveasfilename(title="恢复到新文件，原库保持不变",
                        initialfile="恢复副本.db",defaultextension=".db",filetypes=[("本机档案","*.db")])
                    if not copy:
                        return
                    path=backups.copy_database(path,Path(copy))
                    messagebox.showinfo("已恢复到新库",f"校验完成，共 {summary['chapters']} 份文稿。将打开恢复副本。",parent=root)
                elif mode=="new":
                    if path.exists():
                        raise ValueError("文件已存在，请选择新文件名。不会覆盖旧档案。")
                    with Ledger(path,create=True):
                        pass
            server = make_server(path, demo=mode=="demo", fresh=mode in ("new","restore","guided"))
            server.studio.release=lambda:releases.notice
            threading.Thread(target=server.serve_forever, daemon=True).start()
            if mode=="guided":
                server.studio.source = source
                server.studio.start = "intake" if source else "write"
                try:
                    shelf.add(path,getattr(source,"root",""))
                except (OSError,ValueError,sqlite3.Error):
                    messagebox.showwarning("未加入书架","作品已创建，请记下位置。\n"+str(path),parent=root)
            if mode in ("open","organize"):
                if mode=="organize":
                    server.studio.start="organize"
                try:
                    entries = shelf.entries()
                    key = str(path.resolve())
                    folder = entries.get(key)
                    if key in entries:
                        shelf.add(path)
                    if folder and source is None:
                        server.studio.source = manuscripts.local_source(folder)
                except (ValueError, OSError):
                    messagebox.showwarning("无法关联稿件", "本机档案可继续使用。请核对书架和原稿位置。", parent=root)
                if source is not None:
                    server.studio.source = source
                    server.studio.start = "intake"
            running(path, mode=="demo")
            open_tab()
        except (OSError, sqlite3.Error, ValueError, webbrowser.Error) as exc:
            messagebox.showerror("启动未完成",str(exc))
            stop()

    def connect():
        url = simpledialog.askstring("设置外部 API", "输入 HTTPS 基础地址，包含版本路径。\n不要附上密钥或 /chat/completions。", parent=root)
        if url is None:
            return
        try:
            target = provider.normalize(url)
            key = simpledialog.askstring("本次连接", "仅向以下服务使用此密钥，请核对地址。\n"+target+
                                         "\n\n输入 API Key，停止工作台后清除。", show="*", parent=root)
            if key is None:
                return
            provider.configure_session(target, key)
            messagebox.showinfo("已设置本次连接", "尚未发送请求。在工作台的「建档助手 → AI 智能建档 → 模型设置」或「AI 创作 → 设置」选择外部 API 并填写模型名。", parent=root)
        except ValueError as exc:
            messagebox.showerror("设置未完成",str(exc),parent=root)

    def settings():
        clear()
        caption("设置与恢复　·　写作和离线建档不需要密钥。打开作品后也能在启动器连接外部 API。")
        if browser:
            tk.Checkbutton(frame,text="独立窗口打开工作台（取消后使用默认浏览器）",
                           variable=window, bg="#f6f5fc",font=("Microsoft YaHei UI",10)).pack(anchor="w",pady=4)
        button("设置外部 API（可选）",connect,True)
        button("软件更新",releases.show)
        button("从备份恢复到新库",lambda:launch("restore"))
        button("新建空白数据库（自选文件名）",lambda:launch("new"))
        button("返回首页",choose)
        caption("每天首次打开旧档案时自动备份。使用恢复功能时请指定新文件。")

    def choose():
        first_run.Welcome(frame,clear,launch,shelf,library,settings).home()

    choose()
    root.protocol("WM_DELETE_WINDOW", lambda:stop(True))
    root.mainloop()


if __name__ == "__main__":
    main()
