"""Optional, session-only WonderPen MCP client for the active document."""
import http.client
import json
import re

from . import __version__
from .ledger import require, digest
from .manuscripts import LIMIT

# Never call a generic command runner or accept a tool name/arguments from the web UI.
READERS = {"getcurrentdocument", "readcurrentdocument", "getactivedocument", "readactivedocument",
           "getcurrentdoc", "readcurrentdoc", "getactivedoc", "readactivedoc"}


def choose(tools):
    for tool in tools:
        name = tool.get("name", "")
        short = re.sub(r"[_\-.]", "", name.lower()).removeprefix("wonderpen").removeprefix("wp")
        hints = tool.get("annotations") or {}
        if (short in READERS and not tool.get("inputSchema", {}).get("required")
                and hints.get("readOnlyHint") is not False and not hints.get("destructiveHint")):
            return name
    raise ValueError("鉴权成功，但此版本未提供可识别的免参数当前文档读取工具。请使用目录同步。")


def document(result):
    data = result.get("structuredContent")
    if not isinstance(data, dict):
        parts = result.get("content", [])
        require(len(parts) == 1 and parts[0].get("type") == "text", "无法识别当前文档，请使用目录同步")
        data = json.loads(parts[0]["text"])
    require(isinstance(data, dict), "当前文档缺少结构化信息")
    for key in ("data", "document", "doc"):
        if isinstance(data.get(key), dict):
            data = data[key]
    def take(*names):
        return next((data[k] for k in names if k in data), None)
    uid = take("id", "_id", "uuid", "docId", "documentId")
    title, text = take("title", "name"), take("content", "text", "body", "markdown")
    require(isinstance(uid, (str, int)) and str(uid).strip() and isinstance(title, str) and title.strip()
            and isinstance(text, str) and text.strip() and not data.get("truncated"),
            "当前文档缺少编号、标题或完整正文，请打开一篇非空章节或使用目录同步")
    return str(uid), title, text


class ActiveDocument:
    label = "妙笔 · 当前文档"
    complete = False

    def __init__(self, port, token):
        require(type(port) is int and 0 < port < 65536 and isinstance(token, str)
                and re.fullmatch(r"[\x21-\x7e]{1,512}", token), "请核对端口和 API Token")
        self.port, self._token = port, token
        self.namespace = "wonderpen:active"
        self.session = None
        self.protocol = "2025-03-26"
        self.reader = None
        self.pinned = None

    def rpc(self, method, params, seq=None):
        headers = {"Authorization": "Bearer " + self._token, "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream"}
        if method != "initialize":
            headers["MCP-Protocol-Version"] = self.protocol
            if self.session:
                headers["Mcp-Session-Id"] = self.session
        request = dict(jsonrpc="2.0", method=method, params=params)
        if seq is not None:
            request["id"] = seq
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=8)
        try:
            conn.request("POST", "/mcp", json.dumps(request).encode(), headers)
            response = conn.getresponse()
            require(response.status not in (401, 403), "妙笔拒绝访问，请核对 API Token")
            require(response.status in (200, 202, 204), "妙笔接口不可用，请重新连接或改用目录同步")
            if seq is None:
                return
            if method == "initialize":
                self.session = response.getheader("Mcp-Session-Id")
            if "text/event-stream" in response.getheader("Content-Type", ""):
                remaining, lines = LIMIT, []
                while remaining > 0:
                    line = response.readline(remaining + 1)
                    remaining -= len(line)
                    require(remaining >= 0, "妙笔返回内容过大")
                    if line.startswith(b"data:"):
                        lines.append(line[5:].strip())
                    elif not line.strip() and lines:
                        packet = json.loads(b"\n".join(lines))
                        if packet.get("id") == seq:
                            break
                        lines = []
                    if not line:
                        raise ValueError("未收到妙笔返回的文档")
                require(lines and remaining > 0, "未收到完整的妙笔响应")
            else:
                raw = response.read(LIMIT + 1)
                require(len(raw) <= LIMIT, "妙笔返回内容过大")
                packet = json.loads(raw)
            result = packet.get("result")
            require(packet.get("id") == seq and isinstance(result, dict) and not result.get("isError"),
                    "妙笔未返回可用结果，请检查当前文档与权限")
            return result
        finally:
            conn.close()

    def read(self):
        try:
            if not self.reader:
                opened = self.rpc("initialize", dict(protocolVersion=self.protocol, capabilities={},
                                  clientInfo=dict(name="Novel Agent", version=__version__)), 1)
                self.protocol = opened["protocolVersion"]
                self.rpc("notifications/initialized", {})
                self.reader = choose(self.rpc("tools/list", {}, 2)["tools"])
            record = document(self.rpc("tools/call", dict(name=self.reader, arguments={}), 3))
            identity = digest(record[0])
            require(self.pinned in (None, identity), "妙笔已切换文档，请在启动器中重新连接后再同步")
            self.pinned = identity
            yield record
        except (OSError, http.client.HTTPException):
            raise ValueError("无法连接本机妙笔，请保持应用及文档库开启，并检查 API 服务") from None
        except (KeyError, AttributeError, TypeError, UnicodeError, json.JSONDecodeError, RecursionError):
            raise ValueError("无法解析妙笔响应，请使用目录同步") from None
