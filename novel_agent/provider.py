"""One operator-selected HTTPS Chat Completions service. No credential in browser or DB."""
import http.client
import json
import os
import re
from urllib.parse import urlsplit

from . import usage
from .ledger import label, require

# Set only by the native launcher before serving a book. Never set from HTTP.
_session = None


def endpoint():
    return _session[0] if _session else normalize(os.environ.get("NOVEL_AGENT_API_URL", ""))


def normalize(raw):
    raw = raw.strip()
    require(raw, "请在启动工作台前设置 NOVEL_AGENT_API_URL（含服务版本路径）")
    require(len(raw) <= 512 and re.fullmatch(
        r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[A-Za-z0-9._~-]+)*/?", raw),
        "API 地址必须是 HTTPS 基础地址，不可含账号、参数或密钥")
    parts = urlsplit(raw)
    require(parts.port != 0 and all(p not in (".", "..") for p in parts.path.split("/"))
            and not parts.path.rstrip("/").endswith(("/chat/completions", "/models")),
            "请填写 API 基础地址，去掉具体接口名")
    return raw.rstrip("/")


def validate_key(token):
    token = token.strip()
    require(token and token.isascii() and token.isprintable() and " " not in token,
            "缺少有效的 API 密钥，请重新配置后启动")
    return token


def configure_session(url=None, key=None):
    global _session
    _session = (normalize(url), validate_key(key)) if url is not None else None


def credentials(target):
    current = _session
    if current:
        require(target == current[0], "API 地址已改变，请重新核对并保存模型设置")
        return current[1]
    require(target == normalize(os.environ.get("NOVEL_AGENT_API_URL", "")),
            "API 地址已改变，请重新核对并保存模型设置")
    name = os.environ.get("NOVEL_AGENT_KEY_ENV", "NOVEL_AGENT_API_KEY")
    require(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*_API_KEY", name), "密钥变量名须以 _API_KEY 结尾")
    return validate_key(os.environ.get(name, ""))


def request(target, path, data=None):
    token = credentials(target)
    url = urlsplit(target)
    conn = http.client.HTTPSConnection(url.hostname, url.port or 443, timeout=180 if data else 15)
    limit = 2_000_000 if data else 500_000
    headers = {"Accept": "application/json", "Authorization": "Bearer " + token}
    body = None
    if data:
        headers["Content-Type"] = "application/json"
        body = json.dumps(data, ensure_ascii=False).encode()
    try:
        conn.request("POST" if data else "GET", url.path + path, body=body, headers=headers)
        response = conn.getresponse()
        hint = {401:"，请核对密钥", 403:"，请核对服务权限", 404:"，请核对地址及模型名",
                429:"，请检查额度或稍后再试"}.get(response.status, "")
        require(response.status == 200, f"模型 API 返回 HTTP {response.status}{hint}，未重试或转发")
        raw = response.read(limit + 1)
        require(len(raw) <= limit, "模型 API 返回内容过大")
        try:
            result = json.loads(raw)
        except (ValueError, RecursionError):
            raise ValueError("模型 API 未返回有效 JSON") from None
        # Reject even an accidental echo from a misconfigured gateway.
        require(token not in json.dumps(result, ensure_ascii=False), "API 响应包含凭据，已丢弃")
        return result
    except (OSError, http.client.HTTPException):
        raise ValueError("无法连接模型 API，请检查 HTTPS 地址、证书和网络。未切换服务") from None
    finally:
        conn.close()


def answer(result):
    try:
        first = result["choices"][0]
        if first.get("finish_reason") in ("length", "content_filter"):
            raise ValueError("模型输出被截断或拦截，未保存。请缩短材料或调整模型。")
        content = first["message"]["content"]
    except (AttributeError, IndexError, KeyError, TypeError):
        raise ValueError("模型返回格式不兼容，请检查 Chat Completions 接口") from None
    require(isinstance(content, str), "模型没有返回文本")
    # Some servers emit the template's empty closing tag even in non-thinking mode.
    # Only remove a standalone leading marker. Never scan a story for internal tags.
    content = re.sub(r"\A(?:<think>\s*)?</think>(?:[ \t]*\r?\n|$)", "", content.strip(), count=1).strip()
    require(content and not content.startswith("<think>"),
            "模型没有返回可用正文，或混入了思考过程，请检查服务端输出设置")
    return content


def structured(raw):
    """Allow one complete Markdown wrapper, never fish JSON out of arbitrary prose."""
    wrapper = re.fullmatch(r"\x60{3}(?:json)?\s*(.*?)\s*\x60{3}", raw.strip(), re.I | re.S)
    try:
        return json.loads(wrapper[1] if wrapper else raw)
    except (ValueError, RecursionError):
        raise ValueError("模型未按要求返回完整 JSON，请检查输出格式或缩短材料") from None


def chat(messages, model, target):
    result = request(target, "/chat/completions",
                     dict(model=label(model, "模型名称"), messages=messages, stream=False))
    usage.observe(result,model,target)
    return answer(result)
