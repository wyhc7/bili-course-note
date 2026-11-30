"""
笔记文本的规范化工具（生成时与渲染时共用）。

为什么要它：
- 不少模型习惯输出 `\\(x^2\\)` / `\\[...\\]` 这种 LaTeX 原生定界符，而我们的
  Markdown 渲染链（前端预览、单文件 HTML、KaTeX）只认 `$...$` / `$$...$$`，
  不转换的话公式会原样裸露成一行反斜杠。
- 模型自己写的目录用「标题文字」当锚点（#一课程与第一讲知识点概览），
  而 HTML 里的标题 id 是 h1/h2 这种序号，点目录没反应。slugify 让两边对上。
"""
import re

_FENCE_RE = re.compile(r"(```[\s\S]*?```|~~~[\s\S]*?~~~)")


def _convert(chunk: str) -> str:
    # 块级 \[ ... \] -> $$ ... $$
    chunk = re.sub(r"\\\[([\s\S]+?)\\\]", lambda m: "$$" + m.group(1).strip() + "$$", chunk)
    # 行内 \( ... \) -> $ ... $
    chunk = re.sub(r"\\\(([\s\S]+?)\\\)", lambda m: "$" + m.group(1).strip() + "$", chunk)
    return chunk


def normalize_math(text: str) -> str:
    """把 \\( \\) / \\[ \\] 统一成 $ / $$；代码块内部不动。"""
    if not text or ("\\(" not in text and "\\[" not in text):
        return text
    parts = _FENCE_RE.split(text)
    # split 后奇数下标是代码块
    for i in range(0, len(parts), 2):
        parts[i] = _convert(parts[i])
    return "".join(parts)


def slugify(title: str) -> str:
    """近似 GitHub 的锚点规则：去标点、空格转 -、保留中英文数字。"""
    s = re.sub(r"<[^>]+>", "", title or "")
    s = s.strip().lower()
    s = re.sub(r"[\s]+", "-", s)
    # 只留中日韩、字母数字、连字符
    s = re.sub(r"[^\w\u4e00-\u9fff\-]", "", s, flags=re.UNICODE)
    s = re.sub(r"-{2,}", "-", s).strip("-")
    return s


def has_own_toc(text: str) -> bool:
    """模型是否已经自己写了目录（避免我们再插一个重复的）。"""
    return bool(re.search(r"^#{1,3}\s*目\s*录\s*$", text or "", flags=re.M))
