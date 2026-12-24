#!/usr/bin/env python3
"""重新生成 RULES.md，并把程序打包成 dist/sanguosha-版本号.zip。旧版本的包不会动。"""
import os
import sys
import zipfile
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from sgs_engine import rulebook  # noqa: E402
from sgs_engine.api import VERSION  # noqa: E402
from sgs_engine.cards import CARD_TEXT, build_deck  # noqa: E402
from sgs_engine.engine import ROLE_SETS  # noqa: E402
from sgs_engine.generals import EDITIONS, GENERALS, PACKS, general_info, short  # noqa: E402


def rules():
    out = ["# 规则", "", "程序版本 %s。这份文件由 tools/build.py 生成，和程序实际执行的一致，也可以用 `python3 sgs.py rules 名字` 随时查。" % VERSION,
           "", "## 三国杀有哪些版本", "", rulebook.HISTORY, "", "## 玩法", ""]
    for k in rulebook.MODES:
        head, _, body = rulebook.mode_text(k).partition("\n")
        out += ["### " + head, "", body, ""]
    out += ["身份局默认人数（主公/忠臣/反贼/内奸）：" + "；".join("%d 人 %s" % (n, "/".join(map(str, r))) for n, r in ROLE_SETS.items()) + "。", ""]
    out += ["## 版本（决定用哪些武将和哪副牌）", ""]
    for k in EDITIONS:
        head, _, body = rulebook.edition_text(k).partition("\n")
        out += ["- **%s**　%s" % tuple(head.split("：", 1)), "  - " + body]
    out += ["", "## 没做的", "", rulebook.NOT_DONE, "", "## 桌规：规则有争议或没写清的地方，本程序这样处理", "", rulebook.DISPUTES,
            "", "## 规则文字从哪来，有多可靠", "", rulebook.SOURCES, "", "## 牌", ""]
    full, basic = Counter(c.name for c in build_deck()), Counter(c.name for c in build_deck(False))
    out += ["军争牌堆 %d 张，标准牌堆 %d 张（标准版用）。每张牌后面写着两副牌里各有几张。" % (sum(full.values()), sum(basic.values())), ""]
    kinds = {}
    for c in build_deck():
        kinds.setdefault(c.kind, {})[c.name] = c
    for kind, items in kinds.items():
        out += ["### %s牌" % kind, ""] + ["- **%s** 军争 %d / 标准 %d：%s" % (n, full[n], basic[n], CARD_TEXT[n]) for n in items] + [""]
    out += ["## 武将（%d 名）" % len(GENERALS), ""]
    for pack, names in PACKS.items():
        out += ["### %s（%d 名）" % (pack, len(names)), ""]
        for name in names:
            g = general_info(name)
            out.append("- **%s**（%s，%s，%d 血%s）" % (name, g["kingdom"], g["gender"], g["hp"], "，可当主公" if g["lord"] else ""))
            out += ["  - %s：%s" % (short(x["name"]), x["text"]) for x in g["skills"]]
            out += ["  - （途中获得）%s：%s" % (short(x["name"]), x["text"]) for x in g["later"]]
        out.append("")
    return "\n".join(out)


def main():
    with open(os.path.join(ROOT, "RULES.md"), "w", encoding="utf-8") as f:
        f.write(rules())
    os.makedirs(os.path.join(ROOT, "dist"), exist_ok=True)
    path = os.path.join(ROOT, "dist", "sanguosha-%s.zip" % VERSION)
    files = ["README.md", "GPT_GUIDE.md", "RULES.md", "requirements.txt", "sgs.py"]
    for d in ("sgs_engine", "tests", "tests/data", "examples", "config", "tools"):
        files += sorted("%s/%s" % (d, f) for f in os.listdir(os.path.join(ROOT, d)) if f.endswith((".py", ".json")))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(os.path.join(ROOT, f), "sanguosha/" + f)
    print("打包好了：%s（%d 个文件，%.0f KB）" % (path, len(files), os.path.getsize(path) / 1024))


if __name__ == "__main__":
    main()
