#!/usr/bin/env python3
"""重新生成 RULES.md，并把程序打包成 dist/sanguosha.zip。"""
import os
import sys
import zipfile
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from sgs_engine.cards import CARD_TEXT, build_deck  # noqa: E402
from sgs_engine.engine import ROLE_SETS  # noqa: E402
from sgs_engine.generals import GENERALS, SKILL_TEXT  # noqa: E402

HEAD = """# 规则（由 tools/build.py 生成，和程序实际执行的一致）

## 桌规

- 身份局每人 4 张起始手牌，每回合摸 2 张，手牌上限等于当前体力。
- 主公先选将、先亮将，其他人暗选后一起亮。5 人以上，主公体力上限 +1。
- 击倒反贼的人摸三张；主公击倒忠臣，弃掉自己所有牌。
- 主公阵亡时，场上只剩一名内奸，算内奸赢；否则反贼赢。反贼和内奸全部出局，主公和忠臣赢。
- 【无懈可击】从当前回合的人开始按座次依次问，不抢先手。程序不会公开正在问谁。
- 牌堆摸完就洗弃牌堆；两边都空，算平局。
- 2v2：1、4 号一队，2、3 号一队，队友可以互看手牌。1 号位第一回合少摸一张，4 号位起始多一张，队友阵亡后摸一张。后三条是本程序自定的桌规，前两条可以在配置里写 `"balance_2v2": false` 关掉。
- 默认人数：%s（依次是主公、忠臣、反贼、内奸）。

## 说明

- 武将是经典老将版，不是界限突破版，也没有周处、界孙尚香这些新将。
- 技能按经典规则编写，没能逐条对照官方原文。以下文字就是程序实际执行的内容，和你们平时的打法不同就以约定为准来改。
- 牌堆也没有拿实体牌逐张核对。

## 牌
"""


def rules():
    out = [HEAD % "；".join("%d 人 %s" % (n, "/".join(map(str, r))) for n, r in ROLE_SETS.items())]
    count = Counter(c.name for c in build_deck())
    kinds = {}
    for c in build_deck():
        kinds.setdefault(c.kind, {})[c.name] = c
    for kind, items in kinds.items():
        out.append("### %s牌（%d 张）\n" % (kind, sum(count[n] for n in items)))
        out += ["- **%s** ×%d：%s" % (n, count[n], CARD_TEXT[n]) for n in items]
        out.append("")
    out.append("## 武将（%d 名）\n" % len(GENERALS))
    for k in "魏蜀吴群":
        out.append("### %s\n" % k)
        for name, (kingdom, gender, hp, skills, _) in GENERALS.items():
            if kingdom == k:
                out.append("- **%s**（%s，%d 血）" % (name, gender, hp) + "".join("\n  - %s：%s" % (s, SKILL_TEXT[s]) for s in skills))
        out.append("")
    return "\n".join(out)


def main():
    with open(os.path.join(ROOT, "RULES.md"), "w", encoding="utf-8") as f:
        f.write(rules())
    os.makedirs(os.path.join(ROOT, "dist"), exist_ok=True)
    path = os.path.join(ROOT, "dist", "sanguosha.zip")
    files = ["README.md", "GPT_GUIDE.md", "RULES.md", "requirements.txt", "sgs.py"]
    for d in ("sgs_engine", "tests", "examples", "config", "tools"):
        files += sorted("%s/%s" % (d, f) for f in os.listdir(os.path.join(ROOT, d)) if f.endswith((".py", ".json")))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(os.path.join(ROOT, f), "sanguosha/" + f)
    print("打包好了：%s（%d 个文件，%.0f KB）" % (path, len(files), os.path.getsize(path) / 1024))


if __name__ == "__main__":
    main()
