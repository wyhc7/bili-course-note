"""
网页端可改的模型配置：API 地址 / Key / 模型名。

优先级：网页保存的值 > .env > 代码默认值。

设计要点：
1. 只落盘在服务端 data/settings.json（权限 0600），接口永不返回明文 Key，只回 "sk-1234…abcd" 这种提示。
2. 空字符串 = 不修改（前端不回显明文，留空就是"没想改"）；要清掉网页保存的值请显式传 clear。
3. 保存后直接写回 config 模块的属性——各 pipeline 都是运行时读 config.XXX，
   所以下一个任务（以及后续阶段的调用）立即生效，不需要重启服务。
"""
import json
import os
import re
import threading
import time
from pathlib import Path

from . import config

_LOCK = threading.RLock()

# 网页字段 -> config 属性
_FIELDS = {
    "llm_base_url": "LLM_BASE_URL",
    "llm_api_key": "LLM_API_KEY",
    "llm_model": "LLM_MODEL",
    "vision_enabled": "VISION_ENABLED",
    "vision_base_url": "VISION_BASE_URL",
    "vision_api_key": "VISION_API_KEY",
    "vision_model": "VISION_MODEL",
    "bili_cookie": "BILI_COOKIE",
}

# 启动时的 .env / 默认值快照：用于「清空网页值」时回退，以及告诉前端值来自哪里
_ENV = {attr: getattr(config, attr, "") for attr in _FIELDS.values()}

_SECRETS = {"llm_api_key", "vision_api_key", "bili_cookie"}
_URLS = {"llm_base_url", "vision_base_url"}


def _path() -> Path:
    """DATA_DIR 在测试里会被改，所以不能缓存成模块常量。"""
    return Path(config.DATA_DIR) / "settings.json"


def stored() -> dict:
    try:
        p = _path()
        if not p.exists():
            return {}
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        # 文件坏了就当没配过，绝不让它阻断启动
        return {}


def _apply(data: dict):
    for field, attr in _FIELDS.items():
        if field not in data:
            continue
        value = data[field]
        if field == "vision_enabled":
            value = bool(value)
        setattr(config, attr, value)


def load_saved() -> int:
    """启动时调用：把 data/settings.json 覆盖到 config 上。返回生效的字段数。"""
    data = stored()
    with _LOCK:
        _apply(data)
    return len([k for k in data if k in _FIELDS])


def mask(secret: str) -> str:
    """sk-abcdef...wxyz -> sk-a…wxyz；太短就全遮。"""
    s = str(secret or "")
    if not s:
        return ""
    if len(s) <= 8:
        return "****"
    return f"{s[:4]}…{s[-4:]}"


def _source(field: str, data: dict) -> str:
    if field in data:
        return "web"
    return "env" if _ENV.get(_FIELDS[field]) else "none"


def snapshot() -> dict:
    """给前端的视图：明文 Key 一律不出服务端。"""
    data = stored()
    return {
        "llm": {
            "base_url": config.LLM_BASE_URL,
            "model": config.LLM_MODEL,
            "has_key": bool(config.LLM_API_KEY),
            "key_hint": mask(config.LLM_API_KEY),
        },
        "vision": {
            "enabled": bool(config.VISION_ENABLED),
            "base_url": config.VISION_BASE_URL,
            "model": config.VISION_MODEL,
            "has_key": bool(config.VISION_API_KEY or config.LLM_API_KEY),
            "own_key": bool(config.VISION_API_KEY),
            "key_hint": mask(config.VISION_API_KEY),
        },
        "bili": {
            "has_cookie": bool(config.BILI_COOKIE),
            "cookie_hint": mask(config.BILI_COOKIE),
        },
        "source": {f: _source(f, data) for f in _FIELDS},
        "saved_at": data.get("_saved_at") or 0,
        "token_required": bool(getattr(config, "SETTINGS_TOKEN", "")),
    }


def _normalize_base(url: str) -> str:
    """补全常见的手填失误：只填域名时自动补 /v1（DeepSeek/OpenAI 兼容端点都在这条路径下）。"""
    u = url.strip().rstrip("/")
    if not re.match(r"^https?://", u, re.I):
        raise ValueError("Base URL 必须以 http:// 或 https:// 开头")
    rest = re.sub(r"^https?://[^/]+", "", u, flags=re.I)
    if rest in ("", "/"):
        u += "/v1"
    return u


def update(payload: dict) -> dict:
    """
    合并保存。payload 里没有的字段保持不动，空字符串视为"不修改"，
    clear=[字段名] 显式清掉网页保存的值（回退到 .env）。
    """
    with _LOCK:
        data = stored()
        for field in _FIELDS:
            if field not in payload:
                continue
            raw = payload[field]
            if field == "vision_enabled":
                data[field] = bool(raw)
                continue
            if raw is None:
                continue
            value = str(raw).strip()
            if not value:
                if field in _SECRETS:
                    continue      # 密钥留空 = 不改（页面本来就不回显明文）
                # 地址/模型名留空 = 清掉网页值，回退到 .env（输入框里能看到当前值，清空就是"用默认"）
                data.pop(field, None)
                setattr(config, _FIELDS[field], _ENV.get(_FIELDS[field], ""))
                continue
            if field in _URLS:
                value = _normalize_base(value)
            elif field.endswith("_model") and len(value) > 120:
                raise ValueError("模型名过长")
            data[field] = value

        for field in payload.get("clear") or []:
            if field in _FIELDS and field not in ("vision_enabled",):
                data.pop(field, None)
                setattr(config, _FIELDS[field], _ENV.get(_FIELDS[field], ""))

        data["_saved_at"] = int(time.time())
        _write(data)
        _apply(data)
        return snapshot()


def _write(data: dict):
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except Exception:
        pass
    tmp.replace(p)


# ---------------- 连通性测试 ----------------
def _friendly_error(exc: Exception) -> str:
    msg = str(exc)
    low = msg.lower()
    if "401" in low or "invalid api key" in low or "authentication" in low or "unauthorized" in low:
        return "Key 无效、过期或没有权限（401）"
    if "404" in low or "not found" in low:
        return "接口地址不对（404）——常见原因是 Base URL 少了 /v1"
    if "model" in low and ("not exist" in low or "not found" in low or "does not" in low):
        return "模型名不被该接口支持，检查拼写"
    if "timeout" in low or "timed out" in low:
        return "请求超时——网络不通或接口太慢"
    if "connect" in low or "network" in low or "resolve" in low or "ssl" in low:
        return "连不上该地址——检查域名、代理或网络"
    if "403" in low:
        return "被拒绝（403）——可能地区限制或需要白名单"
    if "429" in low:
        return "触发限流（429）——稍后再试或换 Key"
    return msg[:300]


def test_connection(target: str = "llm", overrides: dict | None = None) -> dict:
    """用「表单里正在填的值」优先，缺的用已保存的值，发一次最小请求验证。"""
    over = {k: v for k, v in (overrides or {}).items() if isinstance(v, str) and v.strip()}
    if target == "vision":
        base = over.get("vision_base_url") or config.VISION_BASE_URL or config.LLM_BASE_URL
        key = over.get("vision_api_key") or config.VISION_API_KEY or config.LLM_API_KEY
        model = over.get("vision_model") or config.VISION_MODEL or config.LLM_MODEL
    else:
        base = over.get("llm_base_url") or config.LLM_BASE_URL
        key = over.get("llm_api_key") or config.LLM_API_KEY
        model = over.get("llm_model") or config.LLM_MODEL

    if not key:
        return {"ok": False, "error": "还没填 API Key"}
    if not model:
        return {"ok": False, "error": "还没填模型名"}
    try:
        base = _normalize_base(base)
    except ValueError as e:
        return {"ok": False, "error": str(e)}

    t0 = time.time()
    try:
        from openai import OpenAI
        client = OpenAI(base_url=base, api_key=key, timeout=30.0, max_retries=0)
        rsp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": "回复 ok 两个字母即可"}],
            max_tokens=8,
            temperature=0,
            stream=True,
        )
        from .llm import collect_text
        text = collect_text(rsp).strip()
        return {
            "ok": True,
            "latency_ms": int((time.time() - t0) * 1000),
            "model": model,
            "reply": text[:60],
        }
    except Exception as e:
        return {"ok": False, "latency_ms": int((time.time() - t0) * 1000),
                "error": _friendly_error(e)}
