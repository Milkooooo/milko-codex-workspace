"""把视野和战报排成手机上好读的文字。公开内容和私密内容分开写。"""
from .generals import GENERALS, SKILL_TEXT, short

ROLE_HINT = {"主公": "清掉反贼和内奸", "忠臣": "保护主公，清掉反贼和内奸", "反贼": "击倒主公", "内奸": "先清场，最后单挑主公",
             "地主": "击倒两个农民", "农民": "和另一个农民一起击倒地主"}


def _names(view):
    return {p["seat"]: p["name"] for p in view["players"]}


def board(view):
    """公开牌桌。谁来看都必须一字不差，自己的暗身份只能出现在私密部分。"""
    out = []
    head = view["phase"] if not view["round"] else "第 %d 轮 · %s" % (view["round"], view["phase"])
    if view["turn_seat"] and not view["over"]:
        head = "第 %d 轮 · %s的回合 · %s" % (view["round"], _names(view)[view["turn_seat"]], view["phase"])
    out.append(head)
    out.append("牌堆 %d 张，弃牌堆 %d 张" % (view["deck_count"], view["discard_count"]))
    for p in view["players"]:
        name = p["name"] + ("【%s】" % p["general"] if p["general"] else "")
        role = "·" + p["role"] if p["role_public"] else ""
        if not p["alive"]:
            out.append("%d号 %s%s ☠️ 阵亡" % (p["seat"], name, role))
            continue
        if not p["general"]:
            out.append("%d号 %s%s ｜ 选将中" % (p["seat"], name, role))
            continue
        bits = ["❤️%d/%d" % (p["hp"], p["max_hp"]), "🂠%d" % p["hand_count"]]
        if p["equips"]:
            bits.append(" ".join("%s:%s" % (k, c["name"]) for k, c in p["equips"].items()))
        if p["judge_zone"]:
            bits.append("判定区:" + "、".join(c["acts_as"] for c in p["judge_zone"]))
        if p["chained"]:
            bits.append("⛓横置")
        if p["flipped"]:
            bits.append("🔄翻面")
        bits += p.get("tokens", [])
        mark = "👉" if p["seat"] == view["turn_seat"] else ""
        out.append("%s%d号 %s%s ｜ %s" % (mark, p["seat"], name, role, " ｜ ".join(bits)))
    if view.get("role_left"):
        out.append("还活着的身份：" + "，".join("%s×%d" % (r, n) for r, n in view["role_left"].items() if n))
    return "\n".join(out)


def private(view):
    me = view["me"]
    out = ["%d号 %s，身份【%s】%s" % (me["seat"], me["name"], me["role"],
                                "：" + ROLE_HINT[me["role"]] if me["role"] in ROLE_HINT else "")]
    if not me["alive"]:
        return out[0] + "\n你已经阵亡，可以旁观"
    if me["draft"]:
        out.append("候选武将：" + "、".join(me["draft"][:12]) + ("……" if len(me["draft"]) > 12 else ""))
    for k, t in me["skill_text"].items():
        out.append("〔%s〕%s" % (short(k), t))
    for k, t in me.get("skill_later", {}).items():
        out.append("（途中会得到）〔%s〕%s" % (short(k), t))
    if view["round"] or me["hand"]:
        out.append("手牌（%d 张）：%s" % (len(me["hand"]), "　".join("%d.%s" % (c["id"], c["text"]) for c in me["hand"]) or "没有"))
    if me.get("locked"):
        out.append("被锁住、暂时不能用的牌：" + "、".join("%d.%s" % (c["id"], c["text"]) for c in me["hand"] if c["id"] in me["locked"]))
    for k, cards in me.get("pile", {}).items():
        out.append("武将牌上的牌（%s）：%s" % (k, "　".join("%d.%s" % (c["id"], c["text"]) for c in cards)))
    known = ["%s：%s" % (p["name"], "、".join(c["text"] for c in p["known_hand"])) for p in view["players"] if p.get("known_hand")]
    if known:
        out.append("你知道的别人手牌：" + "；".join(known))
    near = [p["name"] for p in view["players"] if p.get("in_my_range") and p["alive"]]
    if near:
        out.append("你的攻击范围 %d，够得着：%s" % (me["attack_range"], "、".join(near)))
    return "\n".join(out)


def ask(view):
    req = view["pending"]
    if not req:
        return view.get("waiting", "")
    names = _names(view)
    text = {c["id"]: c["text"] for c in view["me"]["hand"]}
    for p in view["players"]:
        text.update({c["id"]: c["text"] for c in p["equips"].values()})
        text.update({c["id"]: c["text"] for c in p.get("known_hand", [])})
    text.update({c["id"]: c["text"] for v in view["me"].get("pile", {}).values() for c in v})
    text.update({c["id"]: c["text"] for c in req["context"].get("cards", [])})
    out = [req["prompt"]]
    for o in req["options"]:
        line = "· [%s] %s" % (o["id"], o["label"])
        if o.get("pairs"):
            line += "；可选：" + "；".join("%d号%s 的刀可以杀 %s" % (q, names[q], "、".join("%d号%s" % (r, names[r]) for r in rs))
                                      for q, rs in o["pairs"])
        elif "targets" in o:
            t = o["targets"]
            line += "；目标选 %s 个：%s" % (_span(t), "、".join("%d号%s" % (s, names[s]) for s in t["from"]))
        if "cards" in o:
            c = o["cards"]
            line += "；牌选 %s 张：%s" % (_span(c), "、".join("%d.%s" % (i, text.get(i, "?")) for i in c["from"]))
        out.append(line)
        if req["kind"] == "general" and len(req["options"]) <= 12:     # 选将时把技能原文摆出来，不用凭印象
            out += ["　〔%s〕%s" % (short(k), SKILL_TEXT[k]) for k in GENERALS[o["id"][8:]][3]]
    return "\n".join(out)


def tempers(table, style):
    out = ["现成的性子（可以叠几个，写法见 README 的 tempers）："]
    out += ["%s：%s" % (n, "、".join("%s %.2g" % x for x in d.items())) for n, d in table.items()]
    return "\n".join(out + ["没写到的旋钮用默认值：" + "、".join("%s %.2g" % x for x in style.items())])


def guess(rows, name, me=None):
    """身份推理表。"""
    out = ["【只给%s看 · 按公开信息推的身份】" % name]
    for r in rows:
        odds = "　".join("%s %d%%" % (k, round(100 * x)) for k, x in sorted(r["odds"].items(), key=lambda t: -t[1]))
        out.append("%d号 %s【%s】　%s" % (r["seat"], r["name"], r["general"], odds))
        out += ["　· " + w for w in r["why"]]
    if me:
        out.append("\n旁观者眼里的你：" + "　".join("%s %d%%" % (k, round(100 * x)) for k, x in sorted(me["odds"].items(), key=lambda t: -t[1])))
        out += ["　· " + w for w in me["why"]]
    out.append("这是按出牌行为算的倾向，不是答案。会演的人照样骗得过它。")
    return "\n".join(out)


def _span(x):
    return str(x["min"]) if x["min"] == x["max"] else "%d~%d" % (x["min"], x["max"])


def result(r):
    """把接口返回的结果排成一段文字。"""
    if not r.get("ok"):
        return "❌ " + r["error"]
    out = []
    if "view" in r:
        v = r["view"]
        out.append("【牌局 %s · 第 %d 步 · 校验码 %s】" % (r["game_id"], r["step"], r["stamp"]))
        if r.get("notice"):
            out.append("⚠️ " + r["notice"])
        if r["events"]:
            out.append("\n【公开战报】\n" + "\n".join(e["text"] for e in r["events"]))
        out.append("\n【公开牌桌】\n" + board(v))
        if v.get("me"):
            mine = [e["private"] for e in r["events"] if e.get("private")]
            out.append("\n【只给%s看】" % v["me"]["name"])
            if mine:
                out.append("\n".join(mine))
            out.append(private(v))
            if v["pending"]:
                out.append("\n【只给%s看 · 该你决定】\n%s" % (v["me"]["name"], ask(v)))
            elif v.get("waiting"):
                out.append("\n" + v["waiting"])
        if v["over"]:
            out.append("\n🏁 " + v["over"]["reason"] + "。身份：" + "，".join("%s=%s" % x for x in v["over"]["roles"].items()))
    elif "replay" in r:
        out.append(replay(r["replay"]))
    elif "text" in r:
        out.append(r["text"])
    return "\n".join(out)


def replay(d):
    out = ["【完整复盘 · 牌局 %s】" % d["game_id"],
           "开局时间 %s（开局那台机器的时间）；%d 轮，%d 步%s" % (
               d["created"], d["rounds"], d["steps"], "；悔步 %d 次" % d["undos"] if d["undos"] else ""),
           "洗牌种子 %s，与开局时公布的指纹%s" % (d["seed"], "一致" if d["commit_ok"] else "不一致")]
    if d["aborted"]:
        out.append("这局中途作废，没有胜负")
    if d["result"]:
        out.append("结果：%s。胜者：%s" % (d["result"]["reason"], "、".join(d["result"]["winners"]) or "无"))
    out.append("\n【身份与战绩】")
    for p in d["players"]:
        s = p["stats"]
        out.append("%d号 %s · %s · %s%s ｜ 伤害%d 承伤%d 回复%d%s%s" % (
            p["seat"], p["name"], p["role"], p["general"] or "未选将", "" if p["alive"] else " ☠️", s["造成伤害"], s["受到伤害"], s["回复"],
            "　击倒：" + "、".join(s["击杀"]) if s["击杀"] else "",
            "　出杀：" + "、".join("%s×%d" % x for x in sorted(s["出杀"].items(), key=lambda x: -x[1])) if s["出杀"] else ""))
    out.append("\n【全部过程】")
    minds = list(d["thoughts"])
    for e in d["events"] + [{"n": 10 ** 9}]:
        while minds and minds[0]["after_event"] < e["n"]:
            t = minds.pop(0)
            if t["notes"].get("想法"):
                out.append("　　💭 %s 当时想：%s" % (t["name"], t["notes"]["想法"]))
        if "text" in e:
            out.append("%d. %s" % (e["n"], e["text"]))
    return "\n".join(out)
