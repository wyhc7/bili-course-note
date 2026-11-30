"""网关兼容层测试：SSE 整段文本 / 整段 JSON / 正常流式对象 都要收成同一份文本。

背景：实测某聚合网关无视 stream=false 返回 SSE 文本，SDK 给回 str，
旧代码读 rsp.choices 直接 AttributeError。

运行：python3 tests/test_llm.py
"""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.llm import collect_text


def chunk(text):
    return SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=text))])


print("=== 1) 正常流式对象：逐块拼接 ===")
out = collect_text(iter([chunk("你好"), chunk("，"), chunk("世界")]))
assert out == "你好，世界", out
print("   ", out)

print("=== 2) 整段 SSE（网关无视 stream=false 时 SDK 给回的 str） ===")
sse = (
    'data: {"choices":[{"delta":{"role":"assistant","content":""}}]}\n\n'
    'data: {"choices":[{"delta":{"content":"克拉"}}]}\n\n'
    'data: {"choices":[{"delta":{"content":"默法则"}}]}\n\n'
    'data: [DONE]\n\n'
)
assert collect_text(sse) == "克拉默法则", collect_text(sse)
print("   ", collect_text(sse))

print("=== 3) 整段 JSON（无视 stream=true 的网关） ===")
js = '{"choices":[{"message":{"role":"assistant","content":"整段回答"}}]}'
assert collect_text(js) == "整段回答"
print("   ", collect_text(js))

print("=== 4) 单个响应对象（非迭代） ===")
obj = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="直接返回"))])
assert collect_text(obj) == "直接返回"

print("=== 5) 空内容 / 异常块不炸 ===")
assert collect_text(iter([])) == ""
assert collect_text(iter([SimpleNamespace(), chunk(None), chunk("ok")])) == "ok"
print("   空流与坏块已跳过")

print("=== 6) sink：断流前收到的内容仍能拿到（半截兜底） ===")
def broken():
    yield chunk("前半段")
    yield chunk("内容")
    raise ConnectionError("stream reset")

sink = []
try:
    collect_text(broken(), sink=sink)
except ConnectionError:
    pass
else:
    raise AssertionError("断流应当抛给调用方，由它决定是否重试")
assert "".join(sink) == "前半段内容", sink
print("   sink =", "".join(sink))

print("\n全部通过 ✅")
