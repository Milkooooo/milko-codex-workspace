#!/usr/bin/env python3
"""三国杀牌局程序的命令行入口。用法见 README.md，或运行 python3 sgs.py -h。"""
import argparse
import json
import sys

from sgs_engine import render
from sgs_engine.api import handle


def ints(text):
    return [int(x) for x in text.replace("，", ",").split(",") if x.strip()]


def names(text):
    return [x.strip() for x in text.replace("，", ",").split(",") if x.strip()]


def counts(text):
    """闪电=0,杀=40 这样的写法。"""
    out = {}
    for x in names(text.replace("＝", "=")):
        k, _, n = x.partition("=")
        out[k.strip()] = int(n)
    return out


def build_parser():
    top = argparse.ArgumentParser(description="三国杀牌局程序：管洗牌、发牌、结算、存档，每个座位只看得到自己该看的")
    sub = top.add_subparsers(dest="cmd", required=True)

    def add(name, text, save=True):
        p = sub.add_parser(name, help=text, description=text)
        if save:
            p.add_argument("--save", default="current.sgs", help="存档文件，默认 current.sgs")
        if name in ("new", "act", "run"):
            p.add_argument("--brains", help="自定义大脑文件；开局用了，之后每次都要带上")
        p.add_argument("--json-out", action="store_true", help="输出 JSON，不排成文字")
        return p

    p = add("new", "开一局")
    p.add_argument("--players", type=names, help="玩家名字，逗号隔开")
    p.add_argument("--me", help="真人玩家的名字，默认视角也用这个人")
    p.add_argument("--manual", type=names, help="其他由外面回答的人，逗号隔开；没写到的由程序托管")
    p.add_argument("--mode", choices=["identity", "2v2", "doudizhu", "身份局", "斗地主"], help="玩法：身份局（默认）、2v2、doudizhu 斗地主")
    p.add_argument("--edition", choices=["标准", "经典", "界限", "新版", "混战"], help="武将和牌堆用哪个版本，默认经典。各版本说明见 rules 版本")
    p.add_argument("--landlord", help="斗地主指定谁当地主，不写就随机")
    p.add_argument("--roles", type=ints, help="主公,忠臣,反贼,内奸 的人数，例如 1,2,4,1")
    p.add_argument("--pool", help="自己定武将池：武将名逗号隔开；不写就按版本来")
    p.add_argument("--card-counts", type=counts, help="改牌堆张数，例如 闪电=0,桃=10")
    p.add_argument("--choices", type=int, help="每人几个候选武将，默认 3，武将不够分会自动减少")
    p.add_argument("--free-pick", action="store_true", default=None, help="不发候选，直接从武将池里随便选")
    p.add_argument("--pace", choices=["ask", "turn"], help="ask 轮到你才停（默认）；turn 每个人的回合结束都停一下，方便边打边聊")
    p.add_argument("--archive", help="经历档案文件夹：开局时每个人带着自己以前的牌桌记忆上场")
    p.add_argument("--seed", help="洗牌种子，不写就随机")
    p.add_argument("--config", help="JSON 配置文件，可写全部开局选项")
    p.add_argument("--overwrite", action="store_true", default=None, help="覆盖同名存档")

    p = add("view", "看某个座位的视野")
    p.add_argument("--seat", help="名字或座位号，0 是旁观；默认是真人玩家")
    p.add_argument("--last", type=int, default=15, help="带上最近几条战报")

    p = add("act", "替某个座位回答当前这一步")
    p.add_argument("--seat")
    p.add_argument("--choice", help="选项编号，就是方括号里的那个")
    p.add_argument("--cards", type=ints, help="牌的编号，逗号隔开")
    p.add_argument("--targets", type=ints, help="目标座位号，逗号隔开")
    p.add_argument("--bottom", type=ints, help="只给观星用：放到牌堆底的牌")
    p.add_argument("--json", dest="raw", help="直接给 JSON 回答；给一个列表就是连续操作，局面有变会停")

    p = add("run", "让托管的座位往下走，走到需要外面回答为止")
    p.add_argument("--seat")
    p.add_argument("--to-end", action="store_true", default=None, help="真人阵亡后，一口气看到结局")
    p = add("say", "公开发言或表态，全桌都听得见，托管会各自决定信不信")
    p.add_argument("--seat")
    p.add_argument("--text", help="说的话，只记进战报")
    p.add_argument("--claim", choices=["忠臣", "反贼", "内奸"], help="自称什么身份（可以撒谎）")
    p.add_argument("--doubt", type=names, help="怀疑谁，名字或座位号，逗号隔开")
    p.add_argument("--trust", type=names, help="力挺谁，名字或座位号，逗号隔开")
    p.add_argument("--because", help="理由：抄一段公开战报的原文，或写第几条")
    p = add("hunch", "替一个托管的人补一条直觉，必须拿一条公开战报当依据")
    p.add_argument("--seat", required=True, help="谁的直觉")
    p.add_argument("--about", required=True, help="对谁")
    p.add_argument("--lean", required=True, choices=["忠臣", "反贼", "内奸"], help="觉得他像什么")
    p.add_argument("--because", required=True, help="依据：抄一段提到这个人的公开战报原文，或写第几条")
    p.add_argument("--strength", type=float, help="多强烈，0 到 1，默认 0.6")
    p = add("guess", "军师表：只按你看得到的信息推每个人是什么身份，顺带看看别人眼里的你")
    p.add_argument("--seat")
    p = add("archive", "打完一局，给每个人各记一份经历，下一局开局时可以带上")
    p.add_argument("--archive", required=True, help="放经历档案的文件夹")
    add("pending", "后台查：现在等谁回答")
    p = add("control", "改某个座位由谁操作")
    p.add_argument("--seat", required=True)
    p.add_argument("--mode", choices=["manual", "bot"], help="manual 由外面回答，bot 程序托管")
    p.add_argument("--auto", choices=["on", "off"], help="纯好处技能自动发动，还是每次都问")
    p = add("undo", "退回上一次手动操作之前")
    p.add_argument("--seat")
    add("abort", "作废这一局，之后可以看复盘")
    add("replay", "完整复盘（牌局结束或作废后才给）")
    p = add("check", "核对某一步的校验码是不是程序给的")
    p.add_argument("--step", type=int)
    p.add_argument("--stamp")
    p = add("rules", "查武将、技能、牌、版本、玩法、桌规、来源", save=False)
    p.add_argument("name", nargs="?")
    sub.add_parser("serve", help="逐行 JSON 模式：一行一个命令，一行一个结果")
    return top


def main(argv=None):
    for stream in (sys.stdout, sys.stdin):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = {k: v for k, v in vars(build_parser().parse_args(argv)).items() if v is not None}
    if args["cmd"] == "serve":
        for line in sys.stdin:
            if line.strip():
                try:
                    out = handle(json.loads(line))
                except ValueError:
                    out = {"ok": False, "error": "这一行不是合法的 JSON"}
                print(json.dumps(out, ensure_ascii=False), flush=True)
        return 0
    as_json = args.pop("json_out", False)
    try:
        if "config" in args:
            with open(args.pop("config"), encoding="utf-8") as f:
                args = dict(json.load(f), **args)
        if args["cmd"] == "act":
            raw = args.pop("raw", None)
            if raw is not None:
                a = json.loads(raw)
                args["answers" if isinstance(a, list) else "answer"] = a
            else:
                args["answer"] = {k: args.pop(k) for k in ("choice", "cards", "targets", "bottom") if k in args}
        if isinstance(args.get("pool"), str) and args["pool"] not in ("all", "standard"):
            args["pool"] = names(args["pool"])
    except (OSError, ValueError) as e:
        print("❌ 读不了这段内容：%s" % e)
        return 2
    if "auto" in args and isinstance(args["auto"], str):
        args["auto"] = args["auto"] == "on"
    out = handle(args)
    print(json.dumps(out, ensure_ascii=False, indent=1) if as_json else render.result(out))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
