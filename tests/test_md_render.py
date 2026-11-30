"""笔记渲染链测试：模型写的 \\(...\\) 公式、目录锚点、重复目录。

运行：python3 tests/test_md_render.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

tmp = Path(tempfile.mkdtemp())
from app import config

config.DATA_DIR = tmp / "data"
config.OUTPUT_DIR = tmp / "data" / "output"
config.FRAMES_DIR = tmp / "data" / "frames"
for d in (config.DATA_DIR, config.OUTPUT_DIR, config.FRAMES_DIR):
    d.mkdir(parents=True, exist_ok=True)

from app.mdutil import has_own_toc, normalize_math, slugify
from app.main import _md_to_html

print("=== 1) \\( \\) / \\[ \\] 转成 $ / $$ ===")
md = r"""求 \(x^3\) 的系数，公式为：

\[
\begin{vmatrix}a&b\\c&d\end{vmatrix}=ad-bc
\]
"""
out = normalize_math(md)
assert "$x^3$" in out, out
assert "$$" in out and "\\[" not in out and "\\(" not in out
print("   ", out.splitlines()[0])

print("=== 2) 代码块里的 \\( 不能动 ===")
code = "```python\nprint(r'\\(x\\)')\n```\n正文 \\(y\\)"
out = normalize_math(code)
assert "print(r'\\(x\\)')" in out, out
assert "正文 $y$" in out
print("   代码块原样保留")

print("=== 3) slugify 与模型目录锚点一致 ===")
cases = {
    "一、课程与第一讲知识点概览": "一课程与第一讲知识点概览",
    "九、例题二：求 $x^3$ 的系数": "九例题二求-x3-的系数",
    "AI 总结": "ai-总结",
}
for raw, want in cases.items():
    got = slugify(raw)
    assert got == want, (raw, got, want)
    print(f"    {raw} -> #{got}")

print("=== 4) HTML：公式真的进了 KaTeX 容器，而不是裸文本 ===")
html = _md_to_html("# 标题\n\n求 \\(x^3\\) 的系数。\n")
assert 'data-tex="x^3"' in html, "公式未被识别"
assert "\\(x^3\\)" not in html
print("   data-tex 已生成")

print("=== 5) HTML：标题 id = slug，模型目录链接能跳 ===")
md2 = "## 目录\n- [一、课程](#一课程)\n\n## 一、课程\n内容\n\n## 二、排列\n内容\n"
assert has_own_toc(md2)
html2 = _md_to_html(md2)
assert '<h2 id="一课程">' in html2, html2[:400]
assert 'href="#一课程"' in html2
print("   <h2 id=\"一课程\"> 与 #一课程 对齐")

print("=== 6) 模型已写目录时不再插第二个目录 ===")
assert "📑 目录（点击跳转）" not in html2
md3 = "## 一、甲\nx\n\n## 二、乙\ny\n\n## 三、丙\nz\n"
html3 = _md_to_html(md3)
assert "📑 目录（点击跳转）" in html3, "没有自带目录时应自动生成"
print("   只有一份目录")

print("=== 7) 目录条目带 Content 标记也要变成链接 ===")
md4 = ("## 目录\n- [一、性质1：转置值不变 *Content-[00:15]](#一性质1转置值不变-content-0015)\n"
       "\n## 一、性质1：转置值不变\n内容\n")
html4 = _md_to_html(md4)
assert "<a href=\"#一性质1转置值不变-content-0015\">" in html4, [l for l in html4.split("<") if l.startswith("li")][:3]
assert "Content-[00:15]" not in html4
assert '<h2 id="一性质1转置值不变">' in html4
print("    目录条目已渲染为链接，锚点由页面脚本兜底对齐")

print("\n全部通过 ✅")
