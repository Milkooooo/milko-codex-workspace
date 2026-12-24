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
    p.add_argument("--mode", choices=["identity", "2v2"], help="身份局或 2v2")
    p.add_argument("--roles", type=ints, help="主公,忠臣,反贼,内奸 的人数，例如 1,2,4,1")
    p.add_argument("--pool", choices=["all", "standard"], help="武将池：全部 40 名，或只用标准 25 名")
    p.add_argument("--choices", type=int, help="每人几个候选武将，默认 3")
    p.add_argument("--free-pick", action="store_true", default=None, help="不发候选，直接从武将池里随便选")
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
    p = add("rules", "查武将、技能、牌的说明", save=False)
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
