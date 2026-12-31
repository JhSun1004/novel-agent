"""Per-user library shortcuts and a dedicated Chromium app window. No HTTP path API."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

from . import backups
from .ledger import require


def home():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()/".local"/"share")/"Novel Agent"


def engine():
    if os.name == "nt":
        for program in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
            for name in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
                base = os.environ.get(name)
                if base and (Path(base)/program).is_file():
                    return Path(base)/program
    return None


def open_window(exe, port):
    require(type(port) is int and 0 < port < 65536, "工作台端口无效")
    # Fixed loopback URL, dedicated profile, no shell or model credentials in command arguments.
    subprocess.Popen([str(exe), "--app=http://127.0.0.1:" + str(port) + "/",
                      "--user-data-dir=" + str(home()/"Window"), "--no-first-run",
                      "--no-default-browser-check", "--disable-sync", "--disable-extensions"],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Shelf:
    def __init__(self, path=None):
        self.file = path or home()/"shelf.json"

    def entries(self):
        if not self.file.exists():
            return {}
        try:
            rows = json.loads(self.file.read_text(encoding="utf-8"))
            require(isinstance(rows, dict) and all(Path(k).is_absolute() and isinstance(v, str)
                    and (not v or Path(v).is_absolute()) for k, v in rows.items()), "书架索引格式不正确")
            return rows
        except (json.JSONDecodeError, UnicodeError):
            raise ValueError("书架索引无法读取，仍可手动打开档案") from None

    def _save(self, rows):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.file.parent, delete=False) as f:
            tmp = Path(f.name)
            json.dump(rows, f, ensure_ascii=False)
        try:
            os.replace(tmp, self.file)
        finally:
            tmp.unlink(missing_ok=True)

    def add(self, path, folder=None):
        backups.inspect(path)
        items = self.entries()
        key = str(Path(path).resolve())
        prev = items.pop(key, "")
        self._save({key: prev if folder is None else str(folder), **items})

    def remove(self, key):
        rows = self.entries()
        rows.pop(key, None)
        self._save(rows)
