"""网页端「模型设置」的离线验证：保存/脱敏/回退/校验、不泄漏明文。

运行：python3 tests/test_settings.py
"""
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

tmp = Path(tempfile.mkdtemp())
from app import config

config.DATA_DIR = tmp / "data"
config.DATA_DIR.mkdir(parents=True, exist_ok=True)

from app import settings

print("=== 1) 保存后立即写回 config（不用重启） ===")
snap = settings.update({
    "llm_base_url": "https://api.deepseek.com/v1/",
    "llm_api_key": "sk-1234567890abcdef",
    "llm_model": "deepseek-chat",
    "vision_enabled": True,
    "vision_model": "gpt-4o-mini",
})
assert config.LLM_BASE_URL == "https://api.deepseek.com/v1", config.LLM_BASE_URL   # 去掉尾部 /
assert config.LLM_API_KEY == "sk-1234567890abcdef"
assert config.VISION_ENABLED is True
assert config.VISION_MODEL == "gpt-4o-mini"
print(f"    base={config.LLM_BASE_URL} model={config.LLM_MODEL} vision={config.VISION_ENABLED}")

print("=== 2) 落盘文件权限 0600，且是合法 JSON ===")
p = config.DATA_DIR / "settings.json"
assert p.exists()
mode = stat.S_IMODE(os.stat(p).st_mode)
assert mode == 0o600, oct(mode)
data = json.loads(p.read_text(encoding="utf-8"))
assert data["llm_api_key"] == "sk-1234567890abcdef"
print(f"    {p.name} mode={oct(mode)} keys={sorted(data)}")

print("=== 3) 接口视图不含明文 Key，只给掩码 ===")
blob = json.dumps(snap, ensure_ascii=False)
assert "sk-1234567890abcdef" not in blob
assert snap["llm"]["key_hint"] == "sk-1…cdef", snap["llm"]["key_hint"]
assert snap["llm"]["has_key"] is True
assert snap["source"]["llm_api_key"] == "web"
print(f"    key_hint={snap['llm']['key_hint']} has_key={snap['llm']['has_key']}")

print("=== 4) 密钥留空=不修改；地址/模型名留空=回退 .env 默认 ===")
settings.update({"llm_api_key": ""})
assert config.LLM_API_KEY == "sk-1234567890abcdef", "密钥留空必须保持原值"
settings.update({"llm_model": "my-custom-model"})
assert config.LLM_MODEL == "my-custom-model"
settings.update({"llm_model": "  "})
assert config.LLM_MODEL == settings._ENV["LLM_MODEL"], config.LLM_MODEL
assert "llm_model" not in settings.stored()
print(f"    密钥保持、模型名回退到默认 {config.LLM_MODEL}")

print("=== 5) 只改一项，其他项不受影响 ===")
settings.update({"llm_model": "deepseek-reasoner"})
assert config.LLM_MODEL == "deepseek-reasoner"
assert config.LLM_API_KEY == "sk-1234567890abcdef"
print("    model 协作式覆盖正常")

print("=== 6) 视觉开关可关，且能回退复用 ===")
settings.update({"vision_enabled": False})
assert config.VISION_ENABLED is False
settings.update({"vision_enabled": True})
assert config.VISION_ENABLED is True

print("=== 7) 地址手填容错：只写域名自动补 /v1，非法协议拒绝 ===")
settings.update({"llm_base_url": "https://api.deepseek.com"})
assert config.LLM_BASE_URL == "https://api.deepseek.com/v1", config.LLM_BASE_URL
try:
    settings.update({"llm_base_url": "api.deepseek.com/v1"})
    raise AssertionError("应当拒绝无协议头的地址")
except ValueError as e:
    print(f"    拒绝原因：{e}")

print("=== 8) clear 显式清除后回退到环境默认值 ===")
settings.update({"llm_api_key": "sk-temp-000000000", "clear": ["llm_api_key"]})
env_default = settings._ENV["LLM_API_KEY"]
assert config.LLM_API_KEY == env_default, (config.LLM_API_KEY, env_default)
snap = settings.snapshot()
assert snap["source"]["llm_api_key"] in ("env", "none")
print(f"    回退后 has_key={snap['llm']['has_key']} source={snap['source']['llm_api_key']}")

print("=== 9) 重启（重新 load_saved）仍能恢复网页保存的值 ===")
settings.update({"llm_api_key": "sk-restart-check-9999", "llm_model": "qwen-plus"})
config.LLM_API_KEY = ""
config.LLM_MODEL = ""
n = settings.load_saved()
assert n >= 2
assert config.LLM_API_KEY == "sk-restart-check-9999"
assert config.LLM_MODEL == "qwen-plus"
print(f"    恢复 {n} 个字段")

print("=== 10) 没填 Key 时测试连接直接给可读提示（不发网络请求） ===")
_orig = config.LLM_API_KEY
config.LLM_API_KEY = ""
r = settings.test_connection("llm", {})
assert r["ok"] is False and "Key" in r["error"], r
print(f"    {r['error']}")
config.LLM_API_KEY = _orig

print("=== 11) 常见报错翻译成中文 ===")
cases = {
    "Error code: 401 - invalid api key": "Key",
    "Error code: 404 - not found": "/v1",
    "Connection error.": "连不上",
    "Request timed out.": "超时",
}
for raw, want in cases.items():
    got = settings._friendly_error(Exception(raw))
    assert want in got, (raw, got)
    print(f"    {raw[:28]:<30} -> {got}")

print("\n全部通过 ✅")
