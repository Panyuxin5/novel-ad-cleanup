#!/usr/bin/env python3
"""
步骤 2：字符分布分析。找出垃圾亲和度最高的字符，帮助定制 PROTECT / 白名单。只读。

用法：
    python analyze.py 小说.txt
    python analyze.py 小说.txt --markers 月漪,玥漪 --top 200 --out chars.txt
"""

from __future__ import annotations

import argparse
import unicodedata
from pathlib import Path

import config as C
from common import CharModel, read_lines


def main():
    ap = argparse.ArgumentParser(description="分析干净行与污染行的字符分布")
    ap.add_argument("input")
    ap.add_argument("--markers", default="", help="站点词，逗号分隔")
    ap.add_argument("--top", type=int, default=120)
    ap.add_argument("--out")
    a = ap.parse_args()

    markers = tuple(m for m in a.markers.split(",") if m) or C.SITE_MARKERS
    lines, _ = read_lines(a.input)
    model = CharModel(lines, markers)

    rows = [
        (model.jscore(c), model.df[c], model.cf[c], c)
        for c in model.df
        if model.df[c] >= 4
    ]
    rows.sort(reverse=True)

    out = [
        f"干净行: {model.n_clean} | 污染行: {model.n_dirt}",
        f"核心垃圾字符数: {len(model.junk)} | 二级垃圾字符数: {len(model.junk2)}",
        "",
        "== 垃圾亲和度 top ==",
    ]
    for score, d, cl, c in rows[:a.top]:
        name = unicodedata.name(c, "?")[:28]
        out.append(
            f"score={score:7.2f} 脏={d:5d} 净={cl:6d} U+{ord(c):04X} {name:28s} {c!r}"
        )
    out += [
        "",
        "== 核心垃圾字符集（自动推导） ==",
        "".join(sorted(model.junk)),
        "",
        "若其中有正文常用字，请加入 config.PROTECT_CJK；",
        "若合法的特殊符号被误判，请加入 config.WHITELIST。",
    ]
    text = "\n".join(out)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(f"已写入 {a.out}")
    else:
        print(text)


if __name__ == "__main__":
    main()
