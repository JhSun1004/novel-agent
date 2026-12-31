"""Read-only public release lookup. Independent of books, API tokens and model settings."""
import http.client
import json
import os
from pathlib import Path
import re
import tempfile

from . import __version__, desktop, release_channel

INTERVAL = 4 * 60 * 60
LIMIT = 1024 * 1024


def repository(value):
    if not isinstance(value, str) or not re.fullmatch(
            r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/[A-Za-z0-9_.-]{1,100}", value):
        raise ValueError("请填写 GitHub 用户名/仓库名，不要输入网址、密钥或路径。")
    if value.split("/")[1] in (".","..") or value.lower().endswith(".git"):
        raise ValueError("发布仓库名称无效。")
    return value


def version(value):
    if not isinstance(value,str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,7})(?:\.(?:0|[1-9][0-9]{0,7})){2}",value):
        raise ValueError("仅支持三段数字的正式版号，例如 v3.0.1。")
    return tuple(map(int,value.split(".")))


def parse(repo, data, current=__version__):
    repo=repository(repo)
    if not isinstance(data,dict) or data.get("draft") is not False or data.get("prerelease") is not False:
        raise ValueError("没有可用的正式发布。")
    tag=data.get("tag_name")
    name=tag.removeprefix("v") if isinstance(tag,str) else ""
    newer=version(name)>version(current)
    # Never open a URL from release notes or an asset's browser_download_url.
    page=f"https://github.com/{repo}/releases/tag/{tag}"
    if str(data.get("html_url","")).lower()!=page.lower():
        raise ValueError("版本信息与发布仓库不符，已停止检查。")
    assets=data.get("assets",[])
    if not isinstance(assets,list):
        raise ValueError("发布附件信息无效。")
    filename=f"novel-agent-{name}-windows-x64.zip"
    available=any(isinstance(a,dict) and a.get("name")==filename and a.get("state")=="uploaded"
                  and type(a.get("size")) is int and a["size"]>0 for a in assets)
    link=f"https://github.com/{repo}/releases/download/{tag}/{filename}" if newer and available else ""
    return dict(version=name,newer=newer,page=page,download=link,repo=repo)


def check(repo):
    repo=repository(repo)
    conn=http.client.HTTPSConnection("api.github.com",timeout=8)
    try:
        conn.request("GET",f"/repos/{repo}/releases/latest",
                     headers={"Accept":"application/vnd.github+json","User-Agent":"Novel-Agent-Release-Check"})
        response=conn.getresponse()
        if response.status==404:
            raise ValueError("没有找到公开正式版，请核对仓库或稍后再试。")
        if response.status in (403,429):
            raise ValueError("GitHub 暂时限制了检查请求，请稍后再试。")
        if response.status!=200:
            raise ValueError(f"GitHub 返回 HTTP {response.status}，暂时无法确认版本。")
        raw=response.read(LIMIT+1)
        if len(raw)>LIMIT:
            raise ValueError("发布信息过大，已停止读取。")
        return parse(repo,json.loads(raw))
    except (OSError,http.client.HTTPException) as exc:
        raise ValueError("暂时无法连接 GitHub。请检查网络，离线写作不受影响。") from exc
    except (json.JSONDecodeError,UnicodeError,RecursionError) as exc:
        raise ValueError("发布信息格式异常，请稍后再试。") from exc
    finally:
        conn.close()


def preferences():
    """Opt-in belongs to one repository. A different build must ask again."""
    pinned=release_channel.REPOSITORY
    try:
        raw=json.loads((desktop.home()/"updates.json").read_text(encoding="utf-8"))
        if isinstance(raw,dict):
            repo=repository(pinned or raw.get("repo"))
            return repo, raw.get("repo")==repo and raw.get("auto") is True
    except (ValueError,OSError,RecursionError):
        pass
    return pinned,False


def save(repo, automatic):
    repo=repository(repo)
    if release_channel.REPOSITORY and repo!=release_channel.REPOSITORY:
        raise ValueError("此版本只能使用随包指定的发布仓库。")
    dest=desktop.home()/"updates.json"
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile("w",dir=dest.parent,encoding="utf-8",delete=False) as f:
        tmp=Path(f.name)
        json.dump(dict(repo=repo,auto=automatic is True),f)
    try:
        os.replace(tmp,dest)
    finally:
        tmp.unlink(missing_ok=True)
