#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ZPB 讲题输出格式检查器。

用法：
    python scripts/check_format.py 输出.md
    python scripts/check_format.py 输出.md --strict

退出码 0 表示没有错误（可能有警告）；1 表示存在必须修掉的违规。
E 类为错误，必须改到 0 才能交付；W 类为警告，供人工判断。

检查项：
    E1  七个一级标题缺失、改名或顺序错乱
    E2  某节下的二级编号没有从 1 开始
    E3  三级编号混用（（1）与（i）同时出现）
    E4  正文出现未进数学模式的数学符号 / LaTeX 命令 / 裸上下标
    E5  反引号或代码围栏里装着数学内容
    E6  美元符号不成对（公式没闭合）
    E7  数学模式里出现汉字
    E8  出现“显然”“容易得到”“同理可得”“不难看出”
    W1  双美元符号所在行还夹着正文
    W2  第五步某个小问缺少通俗思路 / 规范书写 / 结论
"""

import argparse
import re
import sys
from pathlib import Path

SEVEN = [
    "一、整体思路与思路来源",
    "二、主干知识、二级结论与三级推论",
    "三、考场核心思考流程",
    "四、高频易错点与注意事项",
    "五、原题演练与规范书写",
    "六、考场策略、卡点与验算",
    "七、变形与深入拓展",
]

# 正文里出现即违规的强数学符号（箭头类属于叙述符号，只在 --strict 下提示）
MATH_SYMBOLS = "≤≥≠≈≡∫∬∭∮∯√∞∑∏∂∇±×÷∈∉⊂⊃⊆⊇∪∩∅∀∃∴πθφλμσωαβγδεΩΔΓΛΣΠΦΨ"

STRICT_EXTRA = "→←⇒⇔↔·±"

BANNED = ["显然", "容易得到", "同理可得", "不难看出", "易见"]

CJK_RE = re.compile(r"[\u3400-\u9fff]")
LATEX_CMD_RE = re.compile(r"\\[A-Za-z]+")
SUP_SUB_RE = re.compile(r"(?<![\\$])([A-Za-z0-9)\]])(\^|_)(?=[A-Za-z0-9({])")

INLINE_CODE = re.compile(r"`([^`\n]*)`")
DISPLAY_MATH = re.compile(r"\$\$(.+?)\$\$")
INLINE_MATH = re.compile(r"(?<!\\)\$([^$\n]+?)\$")
LINK_TARGET = re.compile(r"\]\([^)]*\)")
BARE_URL = re.compile(r"https?://\S+")
FILE_LIKE = re.compile(
    r"^[\w./\\-]+\.(py|md|txt|json|ya?ml|sh|ps1|js|ts|csv|ipynb|toml|ini)$", re.I
)

NUM3 = re.compile(r"^\s*（\d+）")
ROMAN3 = re.compile(r"^\s*（[ivx]+）")


class Report:
    def __init__(self):
        self.items = []

    def error(self, line, code, msg):
        self.items.append((line, code, msg, True))

    def warn(self, line, code, msg):
        self.items.append((line, code, msg, False))

    @property
    def errors(self):
        return [i for i in self.items if i[3]]

    def dump(self, path):
        for line, code, msg, is_err in sorted(self.items):
            tag = "E" if is_err else "W"
            print(f"{path}:{line}: [{code}] {msg}")
        print(
            f"\n合计：错误 {len(self.errors)} 条，警告 {len(self.items) - len(self.errors)} 条。"
        )
        return 0 if not self.errors else 1


def mask_segments(line):
    """把行内的代码段、独立公式、行内公式替换成等长空格，返回骨架与各段内容。"""
    math_parts, code_parts = [], []

    def take_code(m):
        code_parts.append(m.group(1))
        return " " * len(m.group(0))

    def take_display(m):
        math_parts.append(m.group(1))
        return " " * len(m.group(0))

    def take_inline(m):
        math_parts.append(m.group(1))
        return " " * len(m.group(0))

    skeleton = INLINE_CODE.sub(take_code, line)
    skeleton = DISPLAY_MATH.sub(take_display, skeleton)
    skeleton = INLINE_MATH.sub(take_inline, skeleton)
    skeleton = LINK_TARGET.sub(lambda m: " " * len(m.group(0)), skeleton)
    skeleton = BARE_URL.sub(lambda m: " " * len(m.group(0)), skeleton)
    return skeleton, math_parts, code_parts


def check(path, strict=False):
    text = Path(path).read_text(encoding="utf-8")
    lines = text.splitlines()
    rep = Report()

    symbols = MATH_SYMBOLS + (STRICT_EXTRA if strict else "")

    in_fence = False
    fence_start = 0
    fence_body = []

    seen_h2 = []
    current_h2 = None
    h3_numbers = []
    three_level = {"num": 0, "roman": 0}
    h3_spans = []  # (lineno, title, start, end)

    for idx, raw in enumerate(lines, start=1):
        line = raw.rstrip("\n")

        if line.strip().startswith("```"):
            if not in_fence:
                in_fence, fence_start, fence_body = True, idx, []
            else:
                body = "\n".join(fence_body)
                if LATEX_CMD_RE.search(body) or SUP_SUB_RE.search(body):
                    rep.error(
                        fence_start,
                        "E5",
                        "代码围栏里装着数学内容；公式请用独立公式块，代码块只留给程序代码",
                    )
                in_fence = False
            continue

        if in_fence:
            fence_body.append(line)
            continue

        if idx == 1 and line.strip() == "---":
            continue

        stripped = line.strip()

        if stripped.startswith("## "):
            title = stripped[3:].strip()
            seen_h2.append((idx, title))
            current_h2 = title
            h3_numbers = []
            continue

        if stripped.startswith("### "):
            title = stripped[4:].strip()
            m = re.match(r"^(\d+)\.", title)
            if m and current_h2:
                h3_numbers.append(int(m.group(1)))
                if len(h3_numbers) == 1 and h3_numbers[0] != 1:
                    rep.error(idx, "E2", f"「{current_h2}」下的二级编号不是从 1 开始")
                elif len(h3_numbers) > 1 and h3_numbers[-1] != h3_numbers[-2] + 1:
                    rep.warn(idx, "E2", "二级编号不连续，检查是否漏号")
            if title.startswith("第"):
                h3_spans.append([idx, title, idx, len(lines)])
            elif h3_spans:
                h3_spans[-1][3] = idx - 1
            continue

        skeleton, math_parts, code_parts = mask_segments(line)

        # E6 美元符号成对
        if skeleton.count("$") % 2 == 1:
            rep.error(idx, "E6", "美元符号不成对，公式没有闭合")

        # W1 独立公式与正文同行
        for mdisp in DISPLAY_MATH.finditer(raw):
            outside = (raw[: mdisp.start()] + raw[mdisp.end() :]).strip()
            if outside:
                rep.warn(idx, "W1", "双美元符号所在行还夹着正文，独立公式应单独成行")
                break

        # E5 代码段里装数学
        for code in code_parts:
            if FILE_LIKE.match(code.strip()):
                continue
            if LATEX_CMD_RE.search(code) or SUP_SUB_RE.search(code) or "^{" in code:
                rep.error(
                    idx,
                    "E5",
                    f"反引号里装着数学内容「{code[:20]}」；请改用数学模式",
                )

        # E7 数学模式里的汉字
        for mp in math_parts:
            if CJK_RE.search(mp):
                rep.error(idx, "E7", "数学模式里出现汉字；请退出数学模式再写中文")

        # E4 正文里的裸数学
        for ch in symbols:
            if ch in skeleton:
                rep.error(
                    idx,
                    "E4",
                    f"正文出现未排版的数学符号「{ch}」；请放进数学模式",
                )
                break
        cm = LATEX_CMD_RE.search(skeleton)
        if cm:
            rep.error(idx, "E4", f"数学模式外出现 LaTeX 命令「{cm.group(0)}」")
        sm = SUP_SUB_RE.search(skeleton)
        if sm:
            rep.error(
                idx, "E4", f"正文出现裸上下标「{sm.group(0)}」；请放进数学模式"
            )

        # E8 禁用词
        for w in BANNED:
            if w in skeleton:
                rep.error(idx, "E8", f"出现禁用措辞「{w}」")
                break

        # E3 三级编号
        if NUM3.match(line):
            three_level["num"] += 1
        if ROMAN3.match(line):
            three_level["roman"] += 1

    if in_fence:
        rep.error(fence_start, "E5", "代码围栏没有闭合")

    # E1 七个一级标题
    titles = [t for _, t in seen_h2]
    for k, want in enumerate(SEVEN, start=1):
        hit = any(t == want or t == want + "（扩展阅读）" for t in titles)
        if not hit:
            rep.error(1, "E1", f"缺少一级标题「{want}」或标题被改名")
    order = [titles.index(t) for t in titles if t in SEVEN]
    if order != sorted(order):
        rep.error(1, "E1", "七个一级标题顺序错乱")

    # E3 混用
    if three_level["num"] and three_level["roman"]:
        rep.error(
            1,
            "E3",
            f"三级编号混用：全角数字 {three_level['num']} 处、罗马数字 {three_level['roman']} 处",
        )

    # W2 每问三块
    for start, title, _, end in h3_spans:
        block = "\n".join(lines[start - 1 : end])
        missing = [w for w in ("通俗思路", "规范书写", "结论") if w not in block]
        if missing:
            rep.warn(start, "W2", f"「{title}」缺少标签：{'、'.join(missing)}")

    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description="ZPB 讲题输出格式检查器")
    ap.add_argument("file", help="待检查的 Markdown 文件")
    ap.add_argument("--strict", action="store_true", help="把箭头、间隔号等也算作数学符号")
    args = ap.parse_args(argv)

    p = Path(args.file)
    if not p.exists():
        print(f"找不到文件：{p}", file=sys.stderr)
        return 2

    rep = check(p, strict=args.strict)
    code = rep.dump(p)
    if code == 0:
        print("通过：未发现必须修掉的排版错误。")
    else:
        print("未通过：请按上面的行号逐条改完再交付。")
    return code


if __name__ == "__main__":
    sys.exit(main())
