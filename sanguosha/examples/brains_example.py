"""自定义大脑的样板。复制一份改成自己的，运行时带上 --brains 文件名。

每个函数只收到 view：这个座位有权看到的一切。里面有：
  view["me"]       自己的身份、手牌、技能
  view["players"]  所有人的公开信息，外加 known_hand（自己确实知道的别人手牌）、距离
  view["ledger"]   公开行为账：谁对谁动过手（hostile）、谁帮过谁（friendly）
  view["acts"]     公开流水账：每一笔动手、示好、表态，附带当时大家怎么看那个目标
  view["events"]   自己看得到的全部战报
  view["pending"]  现在要回答的提问单，options 就是全部合法选择
  view["notes"]    自己的私人笔记，上次写了什么这次就拿到什么，别人看不见，赛后复盘解锁

返回一个回答，或者 (回答, 新笔记)，或者 (回答, 新笔记, 公开表态)。回答格式：{"choice": 选项编号, "cards": [...], "targets": [...]}
笔记里的“想法”会在复盘时显示成 💭。
公开表态全桌听得见，写成 {"text": 台词, "claim": 自称身份, "doubt": [怀疑谁], "trust": [力挺谁]}，只在自己出牌阶段有效，不想说就给 None。
"""
import random

from sgs_engine import bot
from sgs_engine.reason import infer


def grudge(view):
    """样板人物：记仇。谁打过我，出杀时就优先还回去。其余交给默认托管。"""
    me, req, notes = view["me"], view["pending"], dict(view["notes"])
    hurt = {r["from"]: r["hostile"] for r in view["ledger"] if r["to"] == me["seat"]}
    name = {p["seat"]: p["name"] for p in view["players"]}
    alive = {p["seat"] for p in view["players"] if p["alive"]}
    foes = sorted((s for s in hurt if s in alive and hurt[s] >= 1), key=lambda s: -hurt[s])
    answer = bot.decide(view, random.Random(), {"激进": 0.8, "留牌": 0.3})
    if foes:
        notes["想法"] = "%s 打过我，这笔账先记着" % name[foes[0]]
    if req["kind"] == "play" and foes:
        for o in req["options"]:
            if o.get("use") == "杀" and "cards" not in o and foes[0] in o["targets"]["from"]:
                answer = {"choice": o["id"], "targets": [foes[0]]}
                notes["想法"] = "轮到我了，先还 %s 一刀" % name[foes[0]]
                break
    return answer, notes


def careful(view):
    """样板人物：谨慎，爱留牌。"""
    return bot.decide(view, random.Random(), {"激进": 0.2, "留牌": 0.9, "随性": 0.1})


def schemer(view):
    """样板人物：心机深。会推身份，也会骗人。轮到自己时，把嫌疑推给别人。"""
    style = dict(bot.STYLE, 推理=0.95, 多疑=0.7, 伪装=0.9)
    answer, notes, words = bot.decide(view, random.Random(), style), dict(view["notes"]), None
    if view["mode"] == "identity" and view["pending"]["kind"] == "play" and notes.get("说过") != view["round"]:
        odds = infer(view, style)                       # {座位: {"忠臣": 0.2, "反贼": 0.7, "内奸": 0.1}}
        name = {p["seat"]: p["name"] for p in view["players"] if p["alive"] and not p["role"]}
        worst = max((s for s in odds if s in name), key=lambda s: odds[s]["反贼"], default=None)
        if worst:
            notes.update(说过=view["round"], 想法="我看 %s 有 %d%% 是反贼" % (name[worst], 100 * odds[worst]["反贼"]))
            words = {"text": "你们不觉得%s有点怪吗？" % name[worst], "doubt": [worst]}
    return answer, notes, words


# 名字对应函数；"*" 是没点名的其他托管座位。真人座位不用写。
BRAINS = {"*": careful}
# 例如：BRAINS = {"张三": grudge, "李四": schemer, "*": careful}
