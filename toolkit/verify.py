#!/usr/bin/env python3
"""
步骤 5：校验。只读。

两类检查：
  A. 垃圾残留：不可见字符 / C0 / 站点词 / 括号数字 / 章节连续性 / 重复拼接
  B. 误删复查：对比源文与成品，列出被删掉的正常汉字，供人工复核

用法：
    python verify.py 源.txt 清理版.txt
    python verify.py 源.txt 清理版.txt --markers 月漪,玥漪 --out verify.txt
"""

from __future__ import annotations

import argparse
import collections
import difflib
import re
from pathlib import Path

import config as C
from common import read_lines

MARK_RE = re.compile(C.MARK_RE)
CHAPTER_RE = re.compile(C.CHAPTER_RE)


def check_residue(out_lines, markers):
    inv = [i for i, ln in enumerate(out_lines, 1) if any(c in C.INVISIBLE for c in ln)]
    c0 = [i for i, ln in enumerate(out_lines, 1) if any(ord(c) < 32 and c not in "\t" for c in ln)]
    marks = {m: sum(1 for ln in out_lines if m in ln) for m in markers}
    paren = [
        i for i, ln in enumerate(out_lines, 1)
        if MARK_RE.search(ln) and not CHAPTER_RE.match(ln)
    ]
    nums = [int(m.group(1)) for ln in out_lines if (m := CHAPTER_RE.match(ln))]
    missing = [n for n in range(1, max(nums) + 1) if n not in set(nums)] if nums else []
    dup = [n for n, c in collections.Counter(nums).items() if c > 1]

    repeats = ["第第", "福克斯福克斯", "那就是那就是", "不能让它们不能让", "沙土，沙土"]
    repeat_hits = {k: sum(1 for ln in out_lines if k in ln) for k in repeats}
    general_repeat = []
    for i, ln in enumerate(out_lines, 1):
        m = re.search(r"(.{2,4})\1", ln)
        if m:
            general_repeat.append((i, m.group(0)))

    return {
        "invisible": inv,
        "c0": c0,
        "markers": marks,
        "paren_digits": paren,
        "chapters": nums,
        "missing": missing,
        "dup": dup,
        "repeat_hits": repeat_hits,
        "general_repeat": general_repeat[:20],
    }


def check_misdelete(src_lines, out_lines, markers, top=60):
    """对齐源文与成品，统计被删掉的高频汉字，供人工判断是否误删。"""
    # 贪心对齐：用行首公共前缀做锚点，成品删行时源文指针多走一步。
    # 避免全局 difflib 在 8 万行上的 O(n²) 开销。
    def anchor(a, b):
        """行相似度：最长公共子串长度（用 difflib 的比值即可）。"""
        if a == b:
            return 2.0
        if not a or not b:
            return 0.0
        return difflib.SequenceMatcher(None, a[:300], b[:300], autojunk=False).ratio()

    pairs = []
    si = oi = 0
    while si < len(src_lines) and oi < len(out_lines):
        a, b = src_lines[si], out_lines[oi]
        av = anchor(a, b)
        if av >= 0.55:
            pairs.append((si, oi))
            si += 1
            oi += 1
        elif si + 1 < len(src_lines) and anchor(src_lines[si + 1], b) >= 0.55:
            si += 1   # 源文这一行在成品里被整行删掉
        else:
            oi += 1   # 成品这一行在源文里找不到对应，跳过

    deleted = collections.Counter()
    examples = collections.defaultdict(list)
    for si, oi in pairs:
        a, b = src_lines[si], out_lines[oi]
        if a == b or not a.strip():
            continue
        sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag in ("delete", "replace"):
                gone = a[i1:i2]
                for c in gone:
                    if "\u4e00" <= c <= "\u9fff":
                        deleted[c] += 1
                        if len(examples[c]) < 2:
                            examples[c].append((si + 1, a[:100], b[:100], gone[:30]))
    return deleted.most_common(top), examples, len(pairs), len(src_lines), len(out_lines)


def main():
    ap = argparse.ArgumentParser(description="校验清理结果（垃圾残留 + 误删复查）")
    ap.add_argument("source")
    ap.add_argument("output")
    ap.add_argument("--markers", default="", help="站点词，逗号分隔")
    ap.add_argument("--top", type=int, default=60, help="误删复查展示的高频汉字数")
    ap.add_argument("--out", help="报告输出路径")
    a = ap.parse_args()

    markers = tuple(m for m in a.markers.split(",") if m) or C.SITE_MARKERS
    src, src_meta = read_lines(a.source)
    out, out_meta = read_lines(a.output)

    r = check_residue(out, markers)
    lines = []
    p = lines.append
    p("== A. 垃圾残留 ==")
    p(f"不可见字符行: {len(r['invisible'])}  首 30: {r['invisible'][:30]}")
    p(f"C0 控制字符行: {len(r['c0'])}  首 30: {r['c0'][:30]}")
    p(f"站点词残留: {r['markers']}")
    p(f"括号/圈码数字行（非章标题）: {len(r['paren_digits'])}  首 40: {r['paren_digits'][:40]}")
    p(f"章标题数: {len(r['chapters'])}  最大: {max(r['chapters']) if r['chapters'] else 0}")
    p(f"缺号: {r['missing'][:80]}")
    p(f"重号: {r['dup'][:20]}")
    p(f"已知重复拼接: {r['repeat_hits']}")
    p(f"通用重复片段（前 20）: {r['general_repeat']}")
    p(f"编码/BOM: {out_meta.get('encoding')} / {out_meta['bom']}  CRLF={out_meta['crlf']}")

    p("\n== B. 误删复查（按源文行号对齐） ==")
    common, ex, n, ns, no = check_misdelete(src, out, markers, a.top)
    p(f"源文行 {ns} | 成品行 {no} | 对齐行 {n}")
    p("被删掉的正常汉字 top（需人工确认是广告字还是误伤）:")
    for c, cnt in common:
        p(f"  {c} {cnt:5d} | {ex[c][0][0]} | {ex[c][0][1]} => {ex[c][0][2]} | del={ex[c][0][3]!r}")

    text = "\n".join(lines)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(f"报告已写入 {a.out}")
    else:
        print(text)


if __name__ == "__main__":
    main()
