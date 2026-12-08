#!/usr/bin/env python3
"""
步骤 4：源文对齐补漏。

统计模型对「纯汉字 + 括号数字」的垃圾串召回不足。
这里借用源文：对每一行，比较源文与当前清理结果的最长公共前缀/后缀，
把中间那段「只在源文里出现、且带广告标记」的内容从成品里去掉。

注意：本模块只做保守修复——差异段必须含广告标记才动手，
避免把正常修改或笔误当成垃圾。

被 clean.py 自动调用；也可单独 import 使用。
"""

from __future__ import annotations

import re

import config as C
from common import CharModel

MARK_RE = re.compile(C.MARK_RE)
CHAPTER_RE = re.compile(C.CHAPTER_RE)
JUNKISH = re.compile(
    r"[0-9０-９]|【|】|\*|∆|ↀ|∞|Ⅹ|і|ѕ|у|е|о|х|а|ԛ|ɩ|ι|ӏ|Ꭵ|ı|៳|̂|̸]"
)


def _common_prefix(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def _common_suffix(a: str, b: str, limit: int) -> int:
    n = 0
    while n < limit and a[-1 - n] == b[-1 - n]:
        n += 1
    return n


def repair_cjk_residue(lines: list[str], aligned_src: list[str], model: CharModel):
    """
    对齐修复纯汉字垃圾串。
    lines: 当前清理结果
    aligned_src: 与 lines 一一对应的源文行（已同步删除 C0 行）
    """
    edits = {}
    n = min(len(lines), len(aligned_src))
    for idx in range(n):
        cur = lines[idx]
        src = aligned_src[idx]
        if not MARK_RE.search(cur) or CHAPTER_RE.match(cur):
            continue
        new = cur
        for _ in range(6):
            if new == src or not MARK_RE.search(new):
                break
            p = _common_prefix(src, new)
            if p >= len(new) or p >= len(src):
                break
            q = _common_suffix(src, new, min(len(new) - p, len(src) - p))
            mid_o = new[p:len(new) - q]
            mid_s = src[p:len(src) - q]
            if not mid_o:
                break
            if not (
                MARK_RE.search(mid_s)
                or MARK_RE.search(mid_o)
                or JUNKISH.search(mid_s)
                or JUNKISH.search(mid_o)
            ):
                break
            if len(mid_o) > 40:
                break
            new = new[:p] + new[len(new) - q:]
        if new != cur:
            edits[idx] = new
    return [edits.get(i, ln) for i, ln in enumerate(lines)], len(edits)


def repair_chapter_titles(lines: list[str]):
    """
    修复三类被垃圾污染的章标题：
      1) 数字与「章」之间夹了垃圾字：第50林章 -> 第50章
      2) 标题前粘了垃圾前缀：壹澪第320章 ... -> 第320章 ...
      3) 标题被并进正文行尾：...~第530章 火锅搞起！ -> 拆成独立行
    返回 (lines, 修复处数)。
    """
    out = []
    fixes = 0

    # 行内「第N章 标题」且不在行首：把标题拆成独立行
    inline = re.compile(r"^(.+?)(第\d+章\s*[^\n]{0,60})$")

    for ln in lines:
        # 情况 1：数字与「章」之间夹垃圾
        m = re.match(r"^([\u3000 ]*第)(\d+)([^\d]{1,6}?)(章)", ln)
        if m:
            mid = m.group(3)
            if not (any("\u4e00" <= c <= "\u9fff" for c in mid) and len(mid) > 3):
                ln = m.group(1) + m.group(2) + m.group(4) + ln[m.end():]
                fixes += 1

        # 情况 2：行首有垃圾前缀 + 章标题，且前缀不是正文标点
        m = re.match(r"^(\u3000\u3000)([^\d\u3000]{1,10}?)(第\d+章\s.*)$", ln)
        if m:
            prefix = m.group(2)
            if any("\u4e00" <= c <= "\u9fff" for c in prefix) or any(
                ord(c) < 32 or c in C.INVISIBLE for c in prefix
            ):
                ln = m.group(1) + m.group(3)
                fixes += 1

        # 情况 3：标题被粘在正文行尾，前面是 ~ 或长正文
        m = inline.match(ln)
        if m and len(m.group(1)) > 6 and re.match(r"^[\u3000 ]*第\d+章", m.group(2)):
            head, tail = m.group(1), m.group(2)
            out.append(head)
            out.append(tail)
            fixes += 1
            continue

        out.append(ln)

    return out, fixes
