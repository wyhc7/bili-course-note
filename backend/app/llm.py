"""
OpenAI 兼容端点的响应收集工具。

「兼容」两个字经常名不副实：有的网关无视 `stream=false` 一律回 SSE 文本，
有的无视 `stream=true` 直接回整段 JSON。这里统一收成纯文本，
调用方只管拿内容，不用为每家网关写一套分支。

（实测某聚合网关：SDK 拿到的是 str 而不是 ChatCompletion，
直接读 `rsp.choices` 会 AttributeError。）
"""
import json


def _from_json_obj(obj) -> str:
    try:
        ch = obj["choices"][0]
    except Exception:
        return ""
    msg = ch.get("message") or {}
    if isinstance(msg.get("content"), str):
        return msg["content"]
    delta = ch.get("delta") or {}
    if isinstance(delta.get("content"), str):
        return delta["content"]
    return ""


def _from_text(text: str) -> str:
    """整段 SSE 或整段 JSON 两种形态。"""
    s = text.lstrip()
    if s.startswith("{"):
        try:
            return _from_json_obj(json.loads(s))
        except Exception:
            return ""
    parts = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            obj = json.loads(payload)
        except Exception:
            continue
        got = _from_json_obj(obj)
        if got:
            parts.append(got)
    return "".join(parts)


def collect_text(resp, sink: list | None = None) -> str:
    """
    把流式迭代器 / 整段文本 / 单个响应对象都收成字符串。

    sink：可选的外部列表，每收到一段就同步 append 一份。断流抛异常时，
    调用方还能从 sink 里拿到已经收到的内容做半截兜底（不会因为异常全丢）。
    """
    parts: list[str] = []

    def _add(piece: str):
        if not piece:
            return
        parts.append(piece)
        if sink is not None:
            sink.append(piece)

    if isinstance(resp, str):
        _add(_from_text(resp))
        return "".join(parts)
    try:
        iterator = iter(resp)
    except TypeError:
        try:
            _add(resp.choices[0].message.content or "")
        except Exception:
            pass
        return "".join(parts)

    for chunk in iterator:
        if isinstance(chunk, str):
            _add(_from_text(chunk))
            continue
        try:
            delta = chunk.choices[0].delta
        except (IndexError, AttributeError, TypeError):
            continue
        _add(getattr(delta, "content", None) or "")
    return "".join(parts)
