#!/usr/bin/env python3
"""
步骤 3：主清理流水线（源文件只读，另存输出）。

流程：
  1. 从干净行/污染行训练字符模型与二元语言模型
  2. pass_v3：垃圾字符聚类 + 语言模型收紧删除边界
  3. pass_residual × N：用放宽的垃圾集多轮补漏
  4. 删除被二进制噪声灌满的整行
  5. 源文对齐补漏（见 repair.py）

用法：
    python clean.py 小说.txt -o 小说_清理版.txt
    python clean.py 小说.txt -o out.txt --markers 月漪,玥漪 --rounds 4
    python clean.py 小说.txt -o out.txt --no-repair     # 不跑源文对齐补漏
"""

from __future__ import annotations

import argparse
import re
import sys

import config as C
from common import is_c0
from common import CharModel, ensure_different, has_c0, read_lines, write_lines


def refine_span(model: CharModel, ln: str, a: int, b: int, max_steps: int = 8):
    """用语言模型向外扩展删除跨度，但只吃「看起来也像垃圾」的字符。"""
    min_a = 2 if ln.startswith("\u3000\u3000") else 0
    cur = model.gain(ln, a, b)
    steps = 0
    while steps < max_steps:
        steps += 1
        best = None
        if a > min_a and model.extend_ok(ln[a - 1]):
            g = model.gain(ln, a - 1, b)
            if g > cur + 0.4:
                best = (g, a - 1, b)
        if b < len(ln) and model.extend_ok(ln[b]):
            g = model.gain(ln, a, b + 1)
            if g > cur + 0.4 and (best is None or g > best[0]):
                best = (g, a, b + 1)
        if best is None:
            break
        cur, a, b = best
    return a, b


def pass_v3(lines: list[str], model: CharModel):
    edits = {}
    for i, ln in enumerate(lines, 1):
        if not ln.strip():
            continue
        spans = model.clusters(ln)
        if not spans:
            continue
        cur = ln
        for a, b in reversed(spans):
            na, nb = refine_span(model, cur, a, b)
            cur = cur[:na] + cur[nb:]
        if cur != ln:
            edits[i] = cur
    return [edits.get(i, ln) for i, ln in enumerate(lines, 1)], edits


def pass_residual(lines: list[str], model: CharModel):
    edits = {}
    for i, ln in enumerate(lines, 1):
        if not ln.strip():
            continue
        pos = [j for j, c in enumerate(ln) if c in model.junk2 or c in C.INVISIBLE]
        if not pos:
            continue
        spans = []
        s = p = pos[0]
        for j in pos[1:]:
            if j - p - 1 <= 3:
                p = j
            else:
                spans.append((s, p + 1))
                s = p = j
        spans.append((s, p + 1))
        cur = ln
        changed = False
        for a, b in reversed(spans):
            if b - a < 2:
                continue
            min_a = 2 if cur.startswith("\u3000\u3000") else 0
            for _ in range(3):
                if a > min_a and cur[a - 1] not in model.protect and (
                    cur[a - 1] in model.junk2
                    or cur[a - 1] in C.INVISIBLE
                    or cur[a - 1] in "\u3000 "
                ):
                    a -= 1
                else:
                    break
            for _ in range(3):
                if b < len(cur) and cur[b] not in model.protect and (
                    cur[b] in model.junk2
                    or cur[b] in C.INVISIBLE
                    or cur[b] in "\u3000 "
                ):
                    b += 1
                else:
                    break
            g = model.gain(cur, a, b)
            junk_n = sum(1 for c in cur[a:b] if c in model.junk2 or c in C.INVISIBLE)
            if g > -3 or junk_n >= 3:
                cur = cur[:a] + cur[b:]
                changed = True
        if changed:
            edits[i] = cur
    return [edits.get(i, ln) for i, ln in enumerate(lines, 1)], edits


def pass_hard(lines: list[str], markers):
    """
    兜底硬删除：不可见字符、站点词整词、残留括号/圈码数字。
    这些信号本身在正文里几乎不会合法出现，直接删掉是安全的。
    """
    mark_re = re.compile(C.MARK_RE)
    edits = {}
    for i, ln in enumerate(lines, 1):
        cur = ln
        for ch in C.INVISIBLE:
            if ch in cur:
                cur = cur.replace(ch, "")
        for m in markers:
            if m in cur:
                cur = cur.replace(m, "")
        if mark_re.search(cur):
            cur = mark_re.sub("", cur)
        if cur != ln:
            edits[i] = cur
    return [edits.get(i, ln) for i, ln in enumerate(lines, 1)], edits


def main():
    ap = argparse.ArgumentParser(description="清理中文网文 txt 中的盗版广告垃圾（源文件不动）")
    ap.add_argument("input", help="源 txt")
    ap.add_argument("-o", "--output", required=True, help="输出 txt（必须与源文件不同）")
    ap.add_argument("--markers", default="", help="站点词，逗号分隔；默认用 config.SITE_MARKERS")
    ap.add_argument("--rounds", type=int, default=3, help="残余补漏轮数，默认 3")
    ap.add_argument("--no-delete-c0", action="store_true", help="不删除整行 C0 噪声行")
    ap.add_argument("--no-repair", action="store_true", help="不跑源文对齐补漏")
    a = ap.parse_args()

    ensure_different(a.input, a.output)
    markers = tuple(m for m in a.markers.split(",") if m) or C.SITE_MARKERS
    lines, _ = read_lines(a.input)
    aligned_src = list(lines)   # 与 lines 一一对应的源文行
    model = CharModel(lines, markers)

    lines, e1 = pass_v3(lines, model)
    print(f"pass_v3 修改行: {len(e1)}", file=sys.stderr)

    for k in range(a.rounds):
        lines, e2 = pass_residual(lines, model)
        print(f"residual pass {k+1}: {len(e2)}", file=sys.stderr)
        if not e2:
            break

    # repair 必须在删行之前：它依赖 lines 与 aligned_src 的行号一一对应
    if not a.no_repair:
        import repair
        lines, n1 = repair.repair_cjk_residue(lines, aligned_src, model)
        lines, n2 = repair.repair_chapter_titles(lines)
        print(f"源文对齐补漏: 垃圾串 {n1} 行, 章标题 {n2} 处", file=sys.stderr)

    # 兜底硬删除：不可见字符、站点词、括号数字
    lines, e3 = pass_hard(lines, markers)
    print(f"兜底硬删除: {len(e3)} 行", file=sys.stderr)

    if not a.no_delete_c0:
        kept = [ln for ln in lines if not has_c0(ln)]
        print(f"删除整行 C0 噪声: {len(lines) - len(kept)}", file=sys.stderr)
        lines = kept

    write_lines(a.output, lines)
    print(f"已写出 {a.output}  ({len(lines)} 行, UTF-8 无 BOM / LF)", file=sys.stderr)


if __name__ == "__main__":
    main()
