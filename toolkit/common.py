"""
共享工具：读写、字符判定、统计模型、语言模型。

被 recon.py / analyze.py / clean.py / repair.py / verify.py 共同 import。
"""

from __future__ import annotations

import collections
import math
import re
from pathlib import Path

import config as C


# ---------------------------------------------------------------- 文件读写

def read_lines(path: str | Path):
    """读取文本，返回 (lines, meta)。自动识别编码，统一换行符为 LF。"""
    p = Path(path)
    raw = p.read_bytes()
    meta = {
        "bytes": len(raw),
        "bom": raw.startswith(b"\xef\xbb\xbf"),
        "crlf": raw.count(b"\r\n"),
        "lf": raw.count(b"\n"),
    }
    text = None
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            text = raw.decode(enc)
            meta["encoding"] = enc
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise RuntimeError(f"无法识别编码: {path}")
    lines = [ln[:-1] if ln.endswith("\r") else ln for ln in text.split("\n")]
    meta["lines"] = len(lines)
    return lines, meta


def write_lines(path: str | Path, lines: list[str]) -> None:
    """写出 UTF-8 无 BOM、LF 换行的文件。"""
    p = Path(path)
    with open(p, "w", encoding=C.OUTPUT_ENCODING, newline="") as f:
        f.write(C.OUTPUT_NEWLINE.join(lines))


def ensure_different(src: str | Path, out: str | Path) -> None:
    """防止误覆盖源文件。"""
    if Path(src).resolve() == Path(out).resolve():
        raise SystemExit("输出路径不能等于输入路径，源文件必须保持不动。")


# ---------------------------------------------------------------- 字符判定

def is_c0(c: str) -> bool:
    return ord(c) < 32 and c not in "\n\r\t"


def has_c0(line: str) -> bool:
    return any(is_c0(c) for c in line)


def has_invisible(line: str) -> bool:
    return any(c in C.INVISIBLE for c in line)


def is_exotic(c: str) -> bool:
    """是否为「不该出现在中文小说里」的字符。"""
    if is_c0(c) or c in C.INVISIBLE:
        return True
    if c in C.WHITELIST:
        return False
    if "\u4e00" <= c <= "\u9fff" or "\uff00" <= c <= "\uffef":
        return False
    if 32 <= ord(c) <= 126:
        return False
    if c in "\u3000\t\r":
        return False
    return True


def is_dirty(line: str, markers=()) -> bool:
    return (
        any(is_exotic(c) for c in line)
        or has_invisible(line)
        or has_c0(line)
        or any(m in line for m in markers)
    )


# ---------------------------------------------------------------- 统计模型

class CharModel:
    """
    从「干净行 vs 污染行」学习两类分布：
      1) 字符的垃圾亲和度 jscore
      2) 垃圾字符集合 JUNK / JUNK2 / STRONG
      3) 二元语言模型，用于收紧删除跨度边界
    """

    def __init__(self, lines: list[str], markers=()):
        self.markers = tuple(markers)
        clean = [ln for ln in lines if ln.strip() and not is_dirty(ln, self.markers) and len(ln) > 10]
        dirt = [ln for ln in lines if ln.strip() and is_dirty(ln, self.markers)]
        if not clean or not dirt:
            raise RuntimeError("干净行或污染行样本不足，无法训练模型。请检查文本是否被过度污染。")
        self.n_clean, self.n_dirt = len(clean), len(dirt)
        self.cf = collections.Counter(c for ln in clean for c in ln)
        self.df = collections.Counter(c for ln in dirt for c in ln)

        # jscore：字符在污染行中相对干净行的对数密度比
        self._js_cache = {}

        # 核心垃圾字符：污染行高频、干净行极低频
        junk = {c for c, d in self.df.items() if d >= 3 and self.cf[c] <= 1}
        junk |= set(C.INVISIBLE)
        # 从站点词自动推导稀有字，避免硬编码
        for m in self.markers:
            for c in m:
                if c not in C.PROTECT_CJK and c not in C.WHITELIST and self.cf[c] <= 30:
                    junk.add(c)
        junk -= C.WHITELIST
        junk -= C.PROTECT_CJK
        # 站点词里常见的普通字也保护
        junk -= set("月群裙聊者尧梦")
        self.junk = junk

        # 强信号：非汉字、不可见、控制字符、异体字
        self.strong = {
            c for c in junk
            if (not ("\u4e00" <= c <= "\u9fff") and 32 <= ord(c) <= 126)
            or is_c0(c)
            or is_exotic(c)
        }

        # 二级垃圾集合：放宽阈值，用于多轮补漏
        junk2 = junk | {
            c for c, d in self.df.items()
            if d >= 3 and self.cf[c] <= 30 and self.jscore(c) >= 0.8
        }
        junk2 -= C.PROTECT_CJK
        junk2 -= set("月群裙聊")
        self.junk2 = junk2

        self.protect = C.WHITELIST | C.PROTECT_CJK
        # 极高频字必然是正常字
        self.protect |= {c for c, n in self.cf.items() if n >= 200}

        # 二元语言模型
        bi = collections.Counter()
        uni = collections.Counter()
        for ln in clean:
            s = ln.lstrip("\u3000 ")
            uni.update(s)
            for a, b in zip(s, s[1:]):
                bi[(a, b)] += 1
        bt = collections.Counter()
        for (prev, _), n in bi.items():
            bt[prev] += n
        self.V = max(len(uni), 1)
        self.TOT = max(sum(uni.values()), 1)
        self.ALPHA = 0.5
        self.log_uni = {c: math.log((n + 1) / (self.TOT + self.V + 1)) for c, n in uni.items()}
        self.bi, self.bt = bi, bt
        self._lp_cache = {}

    def jscore(self, c: str) -> float:
        if c not in self._js_cache:
            self._js_cache[c] = (
                math.log((self.df[c] + 0.5) / self.n_dirt)
                - math.log((self.cf[c] + 0.5) / self.n_clean)
            )
        return self._js_cache[c]

    def lp(self, c: str, prev: str) -> float:
        k = (prev, c)
        if k in self._lp_cache:
            return self._lp_cache[k]
        p2 = (self.bi[k] + self.ALPHA) / (self.bt.get(prev, 0) + self.ALPHA * self.V)
        p1 = math.exp(self.log_uni.get(c, math.log(1 / (self.TOT + self.V + 1))))
        v = math.log(0.85 * p2 + 0.15 * p1)
        self._lp_cache[k] = v
        return v

    def line_score(self, s: str) -> float:
        s = s.lstrip("\u3000 ")
        return sum(self.lp(b, a) for a, b in zip(s, s[1:])) if len(s) > 1 else 0.0

    def gain(self, ln: str, a: int, b: int) -> float:
        """删除 ln[a:b] 后语言模型得分的变化；越大表示删得越合理。"""
        if a <= 0 or b >= len(ln):
            return self.line_score(ln[:a] + ln[b:]) - self.line_score(ln)
        before = self.lp(ln[a], ln[a - 1]) + self.lp(ln[b], ln[b - 1])
        after = self.lp(ln[b], ln[a - 1])
        inside = sum(self.lp(ln[i], ln[i - 1]) for i in range(a + 1, b))
        return after - before - inside

    def extend_ok(self, c: str) -> bool:
        if c in self.protect:
            return False
        return (
            c in self.junk
            or c in C.INVISIBLE
            or is_exotic(c)
            or c in C.HOMOPHONE
            or self.cf[c] <= 100
            or self.jscore(c) > 0.75
        )

    def clusters(self, ln: str, chars=None, gap: int = 2) -> list[tuple[int, int]]:
        chars = self.junk if chars is None else chars
        pos = [i for i, c in enumerate(ln) if c in chars]
        if not pos:
            return []
        out = []
        s = p = pos[0]
        for i in pos[1:]:
            if i - p - 1 <= gap:
                p = i
            else:
                out.append((s, p + 1))
                s = p = i
        out.append((s, p + 1))
        keep = []
        for a, b in out:
            strong_n = sum(1 for c in ln[a:b] if c in self.strong)
            if (b - a >= 3 and strong_n >= 2) or (b - a >= 5 and strong_n >= 1):
                keep.append((a, b))
        return keep
