#!/usr/bin/env python3
"""
步骤 1：侦察。只读，不修改任何文件。

用法：
    python recon.py 小说.txt
    python recon.py 小说.txt --markers 月漪,玥漪 --out report.txt
"""

from __future__ import annotations

import argparse
import collections
import re
import sys
import unicodedata
from pathlib import Path

import config as C
from common import read_lines


DEFAULT_AD_KEYS = (
    "月漪", "玥漪", "全网平台", "vip章节", "txt等格式", "私聊群主",
    "免费外群", "中转群", "防失联", "更多全网小说", "本书由",
    "下载后24小时", "拒绝盗版",
)


def build_report(path, lines, meta, markers):
    out = []
    p = out.append
    p("== 文件画像 ==")
    p(f"文件: {path}")
    p(f"字节: {meta['bytes']} | 行: {meta['lines']}")
    p(f"BOM: {meta['bom']} | 编码: {meta.get('encoding')}")
    p(f"CRLF: {meta['crlf']} | LF: {meta['lf']}")

    inv_lines = [i for i, ln in enumerate(lines, 1) if any(c in C.INVISIBLE for c in ln)]
    c0_lines = [i for i, ln in enumerate(lines, 1) if any(ord(c) < 32 and c not in "\t" for c in ln)]
    p("\n== 不可见 / 控制字符 ==")
    p(f"不可见字符行: {len(inv_lines)}  首 30: {inv_lines[:30]}")
    p(f"控制字符行: {len(c0_lines)}  首 30: {c0_lines[:30]}")
    p("不可见字符直方图: " + str(collections.Counter(c for ln in lines for c in ln if c in C.INVISIBLE).most_common()))
    p("控制字符直方图: " + str(collections.Counter(hex(ord(c)) for ln in lines for c in ln if ord(c) < 32 and c not in "\t").most_common()))

    p("\n== 广告关键词 ==")
    for k in dict.fromkeys((*DEFAULT_AD_KEYS, *markers)):
        hits = [i for i, ln in enumerate(lines, 1) if k in ln]
        if hits:
            p(f"{k}: {len(hits)}  首 25: {hits[:25]}")

    chap = re.compile(C.CHAPTER_RE)
    nums = [int(m.group(1)) for ln in lines if (m := chap.match(ln))]
    p("\n== 章节 ==")
    if nums:
        p(f"章标题行: {len(nums)}  最小: {min(nums)}  最大: {max(nums)}")
        p(f"缺号: {[n for n in range(1, max(nums)+1) if n not in set(nums)][:60]}")
        p(f"重号: {[n for n, c in collections.Counter(nums).items() if c > 1][:60]}")
    else:
        p("未匹配到章标题。若你的章节格式不同，请修改 config.CHAPTER_RE。")

    mark_re = re.compile(C.MARK_RE)
    p("\n== 垃圾标记（括号数字/圈码） ==")
    hit = [i for i, ln in enumerate(lines, 1) if mark_re.search(ln) and not chap.match(ln)]
    p(f"含标记的非章标题行: {len(hit)}  首 40: {hit[:40]}")

    p("\n== 异体字符直方图 top 60 ==")
    def exotic(c):
        if ord(c) < 32 or c in C.INVISIBLE:
            return True
        if c in C.WHITELIST:
            return False
        if "\u4e00" <= c <= "\u9fff" or "\uff00" <= c <= "\uffef":
            return False
        if 32 <= ord(c) <= 126 or c in "\u3000\t":
            return False
        return True
    hist = collections.Counter(c for ln in lines for c in ln if exotic(c))
    for c, n in hist.most_common(60):
        p(f"U+{ord(c):04X} {unicodedata.name(c, '?')[:32]:32s} {n:6d} {c!r}")

    p("\n== 长数字串 top 40 ==")
    runs = collections.Counter(
        m.group(0) for ln in lines for m in re.finditer(C.DIGIT_RUN_RE, ln)
    )
    for k, v in runs.most_common(40):
        p(f"{k!r}: {v}")

    p("\n== 首 20 行 / 末 10 行 ==")
    for i, ln in enumerate(lines[:20], 1):
        p(f"{i:6d}| {ln[:160]}")
    p("...")
    for i, ln in list(enumerate(lines, 1))[-10:]:
        p(f"{i:6d}| {ln[:160]}")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="侦察小说 txt 的编码与污染情况（只读）")
    ap.add_argument("input", help="输入 txt 路径")
    ap.add_argument("--markers", default="", help="站点词，逗号分隔")
    ap.add_argument("--out", help="报告输出路径；不写则打印到屏幕")
    a = ap.parse_args()

    markers = tuple(m for m in a.markers.split(",") if m) or C.SITE_MARKERS
    lines, meta = read_lines(a.input)
    report = build_report(a.input, lines, meta, markers)
    if a.out:
        Path(a.out).write_text(report, encoding="utf-8")
        print(f"报告已写入 {a.out}")
    else:
        print(report)


if __name__ == "__main__":
    main()
