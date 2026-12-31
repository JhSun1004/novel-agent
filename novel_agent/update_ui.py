"""Tk release notifications. The worker thread never calls Tk or opens a browser."""
import queue
import threading
import webbrowser

from . import updates, release_channel, __version__
from .first_run import BG, INK, MUTED, ACCENT


class UpdatePanel:
    def __init__(self,root):
        import tkinter as tk
        self.root=root
        self.dialog=None
        self.repo,self.auto=updates.preferences()
        self.badge=tk.StringVar(root,value="检查更新")
        self.status=tk.StringVar(root,value="尚未检查。")
        self.notice=None
        self.running=False
        self.results=queue.Queue()
        self.timer=None
        if self.repo and self.auto:
            self.timer=root.after(1200,self.start)

    def start(self):
        if self.running or not self.repo:
            return
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer=None
        self.running=True
        self.status.set("正在检查 GitHub 上的正式版…")
        repo=self.repo
        def worker():
            try:
                self.results.put((updates.check(repo),""))
            except ValueError as exc:
                self.results.put((None,str(exc)))
            except Exception:
                self.results.put((None,"暂时无法确认版本，请稍后再试。"))
        threading.Thread(target=worker,daemon=True).start()
        self.root.after(150,self.poll)

    def poll(self):
        try:
            info,error=self.results.get_nowait()
        except queue.Empty:
            self.root.after(150,self.poll)
            return
        self.running=False
        self.notice=info if info and info["newer"] else None
        self.badge.set("新版 "+info["version"] if self.notice else "检查更新")
        if error:
            self.status.set(error)
        elif self.notice:
            self.status.set("发现新版本 "+info["version"]+"。"+
                            ("便携版已发布。" if info["download"] else "暂未找到配套 Windows 便携包。"))
        else:
            self.status.set("没有更新的正式版。仓库当前发布版本为 "+info["version"]+"。")
        if self.dialog and self.dialog.winfo_exists():
            self.links()
        if self.auto:
            self.timer=self.root.after(updates.INTERVAL*1000,self.start)

    def links(self):
        import tkinter as tk
        for w in self.actions.winfo_children():
            w.destroy()
        if self.notice:
            for key,title in (("page","查看发布说明"),("download","下载 Windows 便携版")):
                url=self.notice[key]
                if url:
                    tk.Button(self.actions,text=title,command=lambda link=url:webbrowser.open(link),
                              relief="flat",bg="white",fg=ACCENT,pady=6).pack(side="left",padx=3)

    def show(self):
        import tkinter as tk
        if self.dialog and self.dialog.winfo_exists():
            self.dialog.lift()
            return
        win=self.dialog=tk.Toplevel(self.root)
        win.title("Novel Agent · 软件更新")
        win.configure(bg=BG,padx=24,pady=20)
        win.transient(self.root)
        def label(text,strong=False):
            tk.Label(win,text=text,bg=BG,fg=INK if strong else MUTED,justify="left",wraplength=450,
                     font=("Microsoft YaHei UI",13 if strong else 10,"bold" if strong else "normal")
                     ).pack(anchor="w",pady=4)
        label("软件更新　·　当前版本 "+__version__,True)
        if release_channel.REPOSITORY:
            label("GitHub 发布仓库　"+self.repo)
        else:
            label("此包未绑定发布仓库。仅在作者提供正式仓库后，填写「用户名/仓库名」。请核实来源后下载。")
            entry=tk.Entry(win,font=("Segoe UI",11),width=42)
            entry.insert(0,self.repo)
            entry.pack(fill="x",ipady=5,pady=6)
        enabled=tk.BooleanVar(win,value=self.auto)
        tk.Checkbutton(win,text="启动时检查，运行期间每 4 小时再检查一次",variable=enabled,bg=BG,
                       font=("Microsoft YaHei UI",10)).pack(anchor="w",pady=5)
        label("仅查询 GitHub 公开版本信息。不会发送作品、书架、密钥或用户标识。不会自动下载或安装。")
        def apply(check=False):
            if self.running:
                return
            repo=release_channel.REPOSITORY or entry.get().strip()
            try:
                updates.save(repo,enabled.get())
            except (OSError,ValueError) as exc:
                self.status.set(str(exc) if isinstance(exc,ValueError) else "无法保存设置，请检查本机目录权限。")
                return
            if repo!=self.repo:
                self.notice=None
                self.badge.set("检查更新")
                self.links()
            self.repo,self.auto=repo,enabled.get()
            if self.timer:
                self.root.after_cancel(self.timer)
                self.timer=None
            if check:
                self.start()
            else:
                self.status.set("设置已保存。"+("已开启自动检查。" if self.auto else "仅在手动检查时联网。"))
                if self.auto:
                    self.timer=self.root.after(updates.INTERVAL*1000,self.start)
        row=tk.Frame(win,bg=BG)
        row.pack(fill="x",pady=9)
        for text,command,bg,fg in [("立即检查",lambda:apply(True),ACCENT,"white"),
                                   ("保存设置",apply,"white",INK),("关闭",win.destroy,BG,ACCENT)]:
            tk.Button(row,text=text,command=command,bg=bg,fg=fg,relief="flat",pady=6,padx=12
                      ).pack(side="left",padx=3)
        tk.Label(win,textvariable=self.status,fg=ACCENT,bg=BG,wraplength=450,justify="left").pack(anchor="w")
        self.actions=tk.Frame(win,bg=BG)
        self.actions.pack(fill="x",pady=8)
        self.links()
        label("升级前先保存、备份并停止旧版。完整解压到新目录，启动新版后从书架继续。保留旧程序和备份，确认无误后再清理。")
