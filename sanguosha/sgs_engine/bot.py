"""托管大脑：只吃“某个座位的视野 + 这一步的提问单”，给出一个回答。

它不认识任何具体人物，也没有预设人设。可以用三个 0 到 1 的旋钮微调：
激进（越高越爱主动动手）、留牌（越高越舍不得交牌）、随性（越高越不按最优来）。
"""
from .cards import DELAYED, SHA, WEAPONS

KEEP = {"桃": 9, "无懈可击": 6.5, "闪": 6, "酒": 5, "无中生有": 8, "顺手牵羊": 6, "过河拆桥": 5.5, "乐不思蜀": 6.5,
        "兵粮寸断": 5.5, "南蛮入侵": 5, "万箭齐发": 5.5, "决斗": 4.5, "火杀": 4.4, "雷杀": 4.3, "杀": 4.2, "桃园结义": 3,
        "五谷丰登": 3, "借刀杀人": 3, "火攻": 2.5, "铁索连环": 2, "闪电": 1.5}
GEAR = {"诸葛连弩": 5, "青釭剑": 6, "麒麟弓": 5, "贯石斧": 6, "寒冰剑": 5.5, "古锭刀": 5.5, "丈八蛇矛": 5, "青龙偃月刀": 5.5,
        "方天画戟": 4.5, "朱雀羽扇": 5, "雌雄双股剑": 5, "八卦阵": 8, "仁王盾": 8, "白银狮子": 5, "藤甲": 5.5}


class Mind:
    def __init__(self, view, rng, style):
        self.v, self.rng = view, rng
        style = style or {}
        self.bold = float(style.get("激进", 0.5))
        self.save = float(style.get("留牌", 0.5))
        self.noise = float(style.get("随性", 0.3))
        self.me = view["me"]
        self.seat = self.me["seat"]
        self.pl = {p["seat"]: p for p in view["players"]}
        self.my = self.pl[self.seat]
        self.hand = {c["id"]: c for c in self.me["hand"]}
        self.cards = dict(self.hand)
        for c in self.my["equips"].values():
            self.cards[c["id"]] = c
        self.turn = view["turn_seat"] == self.seat
        self.att = self.attitudes()

    # ---------- 看人 ----------
    def attitudes(self):
        """对每个活人的态度：1 是自己人，-1 是敌人，0 是不知道。只根据公开行为推断。"""
        v, role = self.v, self.me["role"]
        out = {}
        if v["mode"] == "2v2":
            for s, p in self.pl.items():
                out[s] = 1.0 if p["role"] == role else -1.0
            return out
        lord = next((s for s, p in self.pl.items() if p["role"] == "主公"), None)
        loyal = {s: 0.0 for s in self.pl}
        for s, p in self.pl.items():
            if p["role"] in ("主公", "忠臣"):
                loyal[s] = 3.0
            elif p["role"] == "反贼":
                loyal[s] = -3.0
        fixed = {s for s, p in self.pl.items() if p["role"] and s != self.seat}
        for r in v["ledger"]:
            if r["to"] == lord and r["from"] not in fixed:
                loyal[r["from"]] += r["friendly"] * 0.7 - r["hostile"] * 0.8
        first = dict(loyal)
        for r in v["ledger"]:
            a, b = r["from"], r["to"]
            if b == lord or a in fixed or a == self.seat or b == self.seat and role != "忠臣":
                continue
            w = max(-1.0, min(1.0, first[b] / 2.0)) if b in fixed or abs(first[b]) > 0.5 else 0.0
            loyal[a] += (r["friendly"] - r["hostile"]) * 0.35 * w
        left = v["role_left"]
        bad = left["反贼"] + left["内奸"] * 0.5
        good = max(0, left["忠臣"])
        tilt = -0.25 * (bad - good) / max(1.0, bad + good)
        for s, p in self.pl.items():
            if s == self.seat or not p["alive"]:
                continue
            x = max(-1.0, min(1.0, loyal[s] / 2.0))
            if role in ("主公", "忠臣"):
                out[s] = 1.0 if s == lord else (x if abs(x) > 0.15 else tilt)
                if left["反贼"] + left["内奸"] >= len([q for q in self.pl.values() if q["alive"]]) - 1 - (role == "忠臣"):
                    out[s] = 1.0 if s == lord else -1.0     # 忠臣已经死光，剩下都是敌人
            elif role == "反贼":
                out[s] = -1.0 if s == lord else (-x if abs(x) > 0.15 else 0.2)
            else:
                out[s] = self.spy(s, lord, x, left)
        for r in v["ledger"]:       # 别人怎么对我，也会记着
            if r["to"] == self.seat and r["from"] in out and self.pl[r["from"]]["role"] is None:
                out[r["from"]] = max(-1.0, min(1.0, out[r["from"]] - 0.12 * r["hostile"] + 0.12 * r["friendly"]))
        out[self.seat] = 1.0
        return out

    def spy(self, s, lord, x, left):
        """内奸：先帮弱势一边维持平衡，最后单挑主公。"""
        alive = [p for p in self.pl.values() if p["alive"]]
        if len(alive) == 2:
            return -1.0
        rebels, loyal = left["反贼"], left["忠臣"]
        if s == lord:
            return 0.8 if rebels else 0.35
        if rebels == 0:
            return -0.8
        lean = 1.0 if rebels > loyal + 1 else (0.4 if rebels >= loyal else -0.6)
        return x * lean if abs(x) > 0.15 else -0.05

    def foe(self, s, margin=None):
        margin = 0.35 - 0.3 * self.bold if margin is None else margin
        return s != self.seat and self.att.get(s, 0) < -margin

    def friend(self, s):
        return s == self.seat or self.att.get(s, 0) > 0.45

    def worth(self, s):
        """打这个人的价值。"""
        p = self.pl[s]
        w = -self.att.get(s, 0) * 4
        if p["hp"] <= 1:
            w += 1.6 * (w > 0)
        elif p["hp"] == 2:
            w += 0.7 * (w > 0)
        if p["hand_count"] <= 1:
            w += 0.6 * (w > 0)
        return w

    # ---------- 看牌 ----------
    def keep(self, cid):
        """这张牌留在手里的价值。"""
        c = self.cards[cid]
        n = c["name"]
        if n in GEAR or c["kind"] == "装备":
            in_use = any(x["id"] == cid for x in self.my["equips"].values())
            base = GEAR.get(n, 4) + (1.5 if in_use else -1.5)
            if "枭姬" in self.my["skills"] and in_use:
                base = 1
            if n == "白银狮子" and in_use and self.my["hp"] < self.my["max_hp"]:
                base = 0.5
            return base
        base = KEEP.get(n, 3)
        same = [i for i in sorted(self.hand) if self.hand[i]["name"] == n or (n in SHA and self.hand[i]["name"] in SHA)]
        if cid in same and n not in ("桃", "无中生有"):
            base -= 1.1 * same.index(cid)
        if n == "桃" and self.my["hp"] <= 2:
            base += 2
        if n in ("闪", "酒") and self.my["hp"] <= 2:
            base += 1.5
        return base

    def cheapest(self, ids, n):
        return sorted(ids, key=lambda i: (self.keep(i), i))[:n]

    def count(self, names):
        return sum(c["name"] in names for c in self.hand.values())

    def jitter(self):
        return (self.rng.random() - 0.5) * 3.0 * self.noise


def any_legal(req, rng, tries=400):
    """随便挑一个合法回答。托管和测试兜底用。"""
    for _ in range(tries):
        o = rng.choice(req.options)
        ans = {"choice": o["id"]}
        for key in ("cards", "targets"):
            if key in o:
                spec = o[key]
                ans[key] = rng.sample(spec["from"], rng.randint(spec["min"], min(spec["max"], len(spec["from"]))))
        ok, err = req.normalize(ans)
        if not err:
            return ok
    raise RuntimeError("找不到合法回答：%s" % req.prompt)


def decide(view, rng, style=None):
    req = view["pending"]
    m = Mind(view, rng, style)
    fn = {"play": play, "respond": respond, "wuxie": wuxie, "save": save, "yesno": yesno, "target": target, "cards": cards,
          "pick": pick, "option": option, "general": general, "arrange": arrange, "give": give}[req["kind"]]
    return fn(m, req)


def _opt(req, oid):
    return next((o for o in req["options"] if o["id"] == oid), None)


PASS = {"choice": "pass"}


def general(m, req):
    def score(o):
        skills = o["label"].split("·")[1].split("/")
        s = m.rng.random() * 3
        role = m.me["role"]
        if role == "主公":
            s += 1.5 * any(x in ("护驾", "激将", "救援", "颂威", "血裔") for x in skills)
        if role in ("忠臣", "主公"):
            s += any(x in ("急救", "青囊", "仁德", "结姻", "遗计", "节命") for x in skills)
        if role == "反贼":
            s += any(x in ("咆哮", "铁骑", "无双", "突袭", "苦肉", "离间", "烈弓", "强袭") for x in skills)
        return s
    return {"choice": max(req["options"], key=score)["id"]}


def use_any(m, req):
    """在可用的出牌办法里挑最不心疼的。"""
    best, cost = None, 1e9
    for o in req["options"]:
        if o["id"].startswith("card:"):
            c = m.keep(int(o["id"][5:]))
            a = {"choice": o["id"]}
        elif "cards" in o and o["id"] not in ("ok",):
            ids = o["cards"]["from"]
            if req["context"].get("card") == "借刀杀人":     # 拿自己的装备当杀可能就够不着人了
                ids = [i for i in ids if i in m.hand]
            if len(ids) < o["cards"]["min"]:
                continue
            pickd = m.cheapest(ids, o["cards"]["min"])
            c = sum(m.keep(i) for i in pickd) + 0.4
            a = {"choice": o["id"], "cards": pickd}
        else:
            continue
        if c < cost:
            best, cost = a, c
    return best, cost


def respond(m, req):
    c = req["context"]
    src = c.get("source")
    if c.get("helper"):
        if not m.friend(c["helper"]):
            return PASS
        if _opt(req, "八卦阵"):
            return {"choice": "八卦阵"}
        return use_any(m, req)[0] or PASS
    if c["need"] == "闪":
        if _opt(req, "八卦阵"):
            return {"choice": "八卦阵"}
        ways, cost = use_any(m, req)
        n_dodge = m.count(("闪",)) + (m.count(SHA) if "龙胆" in m.my["skills"] else 0)
        if ways and c.get("left", 1) > n_dodge and "倾国" not in m.my["skills"]:
            ways = None                      # 无双要两张，凑不齐就不白费
        if ways and not (m.my["hp"] >= 4 and cost > 7 and m.save > 0.7):
            return ways
        if _opt(req, "护驾"):
            return {"choice": "护驾"}
        return PASS
    ways, cost = use_any(m, req)
    if c.get("card") == "借刀杀人":
        if m.foe(c["target"], 0.0) and ways:
            return ways
        return ways if ways and not m.friend(c["target"]) and "诸葛连弩" == m.my["equips"].get("武器", {}).get("name") else PASS
    if c.get("skill") == "青龙偃月刀":
        return ways if ways and m.foe(c["target"], 0.0) else PASS
    if c.get("card") == "决斗" and src and m.friend(src) and m.my["hp"] > 2 and m.pl[src]["hp"] <= 2:
        return PASS
    if ways and not (m.my["hp"] >= 4 and cost > 7):
        return ways
    if _opt(req, "激将"):
        return {"choice": "激将"}
    return PASS


HARMFUL = ("过河拆桥", "顺手牵羊", "决斗", "借刀杀人", "南蛮入侵", "万箭齐发", "火攻", "乐不思蜀", "兵粮寸断", "闪电", "铁索连环")


def wuxie(m, req):
    c = req["context"]
    tgt, src, trick = c["target"], c["source"], c["trick"]
    if c["depth"]:
        # 有人抵消了锦囊：被抵消的那张如果是自己人的，就帮忙抵消回去
        return use_any(m, req)[0] if src and m.foe(src, 0.5) and m.rng.random() < 0.5 - 0.3 * m.save else PASS
    if tgt is None:
        return PASS
    mine = tgt == m.seat
    p = m.pl[tgt]
    need = {"乐不思蜀": 7, "兵粮寸断": 6, "决斗": 5, "南蛮入侵": 4, "万箭齐发": 4, "顺手牵羊": 5, "过河拆桥": 4, "火攻": 3,
            "借刀杀人": 3, "闪电": 3, "铁索连环": 1}.get(trick, 3)
    if trick in HARMFUL:
        if mine:
            score = need
            if trick in ("南蛮入侵", "万箭齐发", "决斗"):
                has = m.count(SHA if trick != "万箭齐发" else ("闪",))
                score = 2 if has and trick != "决斗" else need + (4 if m.my["hp"] <= 1 else 1)
        elif m.friend(tgt):
            score = need * m.att[tgt] - 1 + (4 if p["hp"] <= 1 and trick in ("决斗", "南蛮入侵", "万箭齐发", "火攻") else 0)
            if trick in ("过河拆桥", "顺手牵羊") and p["judge_zone"] and src and m.friend(src):
                score = 0
        else:
            return PASS
        if src and src != tgt and m.friend(src) and m.att[src] > 0.8 and not mine:
            score -= 3
    else:
        if not m.foe(tgt, 0.4):
            return PASS
        score = {"无中生有": 5, "桃园结义": 4 if p["hp"] <= 1 else 1, "五谷丰登": 1}.get(trick, 1)
    if score + m.jitter() < 3.5 + 1.5 * m.save:
        return PASS
    return use_any(m, req)[0] or PASS


def save(m, req):
    tgt, need = req["context"]["target"], req["context"]["need"]
    ways, _ = use_any(m, req)
    if not ways:
        return PASS
    if tgt == m.seat:
        return ways
    p, role = m.pl[tgt], m.me["role"]
    if m.v["mode"] != "2v2" and p["role"] == "主公":
        if role == "忠臣":
            return ways
        if role == "内奸" and sum(q["alive"] for q in m.pl.values()) > 2:
            return ways
        return PASS
    if role == "内奸" and m.v["role_left"]["反贼"] == 0:
        return PASS
    enough = need <= m.count(("桃",)) + (2 if "急救" in m.my["skills"] else 0)
    if m.att.get(tgt, 0) > 0.55 - 0.1 * (1 - m.save) and enough and m.my["hp"] >= 2:
        return ways
    return PASS


def yesno(m, req):
    c, s = req["context"], req["context"]["skill"]
    yes = {"choice": "yes"}
    if s in ("刚烈", "雌雄双股剑", "铁骑", "烈弓", "奸雄", "遗计", "洛神", "涅槃", "行殇", "朱雀羽扇", "英姿", "闭月", "集智",
             "连营", "枭姬", "天妒", "克己"):
        return yes
    if s == "颂威":
        return yes if m.friend(c["target"]) else PASS
    if s == "寒冰剑":
        return yes if m.pl[c["target"]]["hp"] > 1 and m.pl[c["target"]]["hand_count"] >= 2 and m.rng.random() < 0.4 else PASS
    if s == "裸衣":
        near = [p for p in m.pl.values() if p.get("in_my_range") and m.foe(p["seat"])]
        return yes if near and m.count(SHA + ("决斗",)) else PASS
    if s == "据守":
        return yes if not m.my["flipped"] and (len(m.hand) <= 2 or m.my["hp"] <= 2) else PASS
    return yes if m.rng.random() < 0.6 else PASS


def target(m, req):
    c, o = req["context"], _opt(req, "ok")
    s, seats = c["skill"], o["targets"]["from"]
    foes = sorted((x for x in seats if m.foe(x, 0.15)), key=m.worth, reverse=True)
    pals = sorted((x for x in seats if m.friend(x)), key=lambda x: -m.att[x])
    if s == "神速":
        if not foes:
            return PASS
        a = {"choice": "ok", "targets": foes[:1]}
        if c["step"] == 1:
            blocked = any(j["acts_as"] in DELAYED for j in m.my["judge_zone"])
            return a if blocked or len(m.hand) >= 3 or m.pl[foes[0]]["hp"] <= 1 else PASS
        a["cards"] = m.cheapest(o["cards"]["from"], 1)
        return a if len(m.hand) <= m.my["hp"] and not m.count(SHA) else PASS
    if s == "突袭":
        return {"choice": "ok", "targets": foes[:o["targets"]["max"]]} if len(foes) >= 2 else PASS
    if s == "流离":
        ids = m.cheapest(o["cards"]["from"], 1)
        hand_first = [i for i in ids if i in m.hand] or m.cheapest([i for i in o["cards"]["from"] if i in m.hand], 1)
        t = foes or [x for x in seats if not m.friend(x)]
        return {"choice": "ok", "cards": hand_first, "targets": t[:1]} if t and hand_first and not (
            m.count(("闪",)) and m.rng.random() < 0.4) else PASS
    if s == "放逐":
        down = [x for x in pals if m.pl[x]["flipped"]]
        if down:
            return {"choice": "ok", "targets": down[:1]}
        t = [x for x in foes if not m.pl[x]["flipped"]]
        return {"choice": "ok", "targets": t[:1]} if t and c["x"] <= 2 else PASS
    if s == "节命":
        room = sorted((x for x in seats if m.friend(x)), key=lambda x: m.pl[x]["hand_count"] - min(5, m.pl[x]["max_hp"]))
        return {"choice": "ok", "targets": room[:1]} if room else PASS
    if s == "英魂":
        t = foes if foes and m.rng.random() < 0.6 or not pals else pals
        t = t or foes
        return {"choice": "ok", "targets": t[:1]} if t else PASS
    if s == "驱虎":
        return {"choice": "ok", "targets": [max(seats, key=m.worth)]}
    return PASS if _opt(req, "pass") else {"choice": "ok", "targets": seats[:1]}


def cards(m, req):
    c, o = req["context"], _opt(req, "ok")
    s, ids, n = c["skill"], o["cards"]["from"], o["cards"]["min"]
    if s == "鬼才":
        good = _judge_good(c["reason"], c["judge"])
        want = m.friend(c["target"])
        if c["target"] != m.seat and not want and not m.foe(c["target"], 0.3):
            return PASS
        if good is None or good == want:
            return PASS
        fix = [i for i in ids if _judge_good(c["reason"], m.cards[i]) == want]
        return {"choice": "ok", "cards": m.cheapest(fix, 1)} if fix and m.keep(m.cheapest(fix, 1)[0]) < 8 else PASS
    if s == "拼点":
        ranks = {i: _rank(m.cards[i]) for i in ids}
        best = max(ids, key=lambda i: ranks[i] * 0.5 - m.keep(i) * 0.4)
        return {"choice": "ok", "cards": [best]}
    if s == "火攻" and _opt(req, "pass"):
        pay = m.cheapest(ids, 1)
        return {"choice": "ok", "cards": pay} if m.keep(pay[0]) < 7 or m.pl[c["target"]]["hp"] <= 1 else PASS
    if s == "贯石斧":
        pay = m.cheapest(ids, 2)
        t = m.pl[c["target"]]
        return {"choice": "ok", "cards": pay} if t["hp"] <= 2 or sum(map(m.keep, pay)) < 9 else PASS
    return {"choice": "ok", "cards": m.cheapest(ids, n)}


def _rank(c):
    return {"A": 1, "J": 11, "Q": 12, "K": 13}.get(c["rank"]) or int(c["rank"])


def _judge_good(reason, c):
    """这个判定结果对判定的人是不是好事。"""
    red = c["suit"] in "♥♦"
    if reason == "乐不思蜀":
        return c["suit"] == "♥"
    if reason == "兵粮寸断":
        return c["suit"] == "♣"
    if reason == "闪电":
        return not (c["suit"] == "♠" and 2 <= _rank(c) <= 9)
    if reason in ("八卦阵", "铁骑"):
        return red
    if reason == "洛神":
        return not red
    if reason == "刚烈":
        return c["suit"] != "♥"
    return None


def pick(m, req):
    c, options = req["context"], req["options"]
    if c["skill"] == "五谷丰登":
        want = {"桃": 9, "无中生有": 8, "无懈可击": 7, "乐不思蜀": 7, "顺手牵羊": 6.5}
        return {"choice": max(options, key=lambda o: want.get(o["label"].split(" ")[-1], KEEP.get(o["label"].split(" ")[-1], GEAR.get(
            o["label"].split(" ")[-1], 4))) + m.jitter())["id"]}
    t = m.pl[c["target"]]
    if m.friend(c["target"]):
        bad = [o for o in options if o["label"].startswith("判定区") and "闪电" not in o["label"]]
        if bad:
            return {"choice": bad[0]["id"]}
        if _opt(req, "pass"):
            return PASS
        lion = [o for o in options if "白银狮子" in o["label"] and t["hp"] < t["max_hp"]]
        return {"choice": (lion or [o for o in options if o["id"] == "hand"] or options)[0]["id"]}

    def score(o):
        if o["id"] == "pass":
            return 0
        if o["id"] == "hand":
            return 5 + (2 if t["hand_count"] <= 1 else 0)
        if o["label"].startswith("判定区"):
            return -5
        n = o["label"].split(" ")[-1]
        if "枭姬" in t["skills"]:
            return 1
        if n == "白银狮子" and t["hp"] < t["max_hp"]:
            return 2
        return GEAR.get(n, 5.5) - (0.5 if n in WEAPONS else 0)
    return {"choice": max(options, key=lambda o: score(o) + m.jitter())["id"]}


def option(m, req):
    c, s = req["context"], req["context"]["skill"]
    if s == "刚烈":
        o = _opt(req, "drop")
        if o:
            ids = m.cheapest(o["cards"]["from"], 2)
            if m.my["hp"] <= 2 or sum(map(m.keep, ids)) < 9:
                return {"choice": "drop", "cards": ids}
        return {"choice": "hurt"}
    if s == "雌雄双股剑":
        o = _opt(req, "drop")
        return {"choice": "drop", "cards": m.cheapest(o["cards"]["from"], 1)} if o and not m.friend(c["source"]) else {"choice": "draw"}
    if s == "反间":
        return {"choice": m.rng.choice(req["options"])["id"]}
    if s == "英魂":
        return {"choice": "give" if m.friend(c["target"]) else "take"}
    if s == "乱武":
        ways = [o for o in req["options"] if o["id"] != "lose"]
        for o in ways:
            t = sorted(o["targets"]["from"], key=m.worth, reverse=True)
            if t and (not m.friend(t[0]) or m.my["hp"] <= 1):
                a = {"choice": o["id"], "targets": t[:1]}
                if "cards" in o:
                    a["cards"] = m.cheapest(o["cards"]["from"], o["cards"]["min"])
                    if any(i not in m.hand for i in a["cards"]):
                        continue
                return a
        return {"choice": "lose"}
    return {"choice": req["options"][0]["id"]}


def arrange(m, req):
    """观星：把有用的留在顶上，没用的放到底。"""
    left = sorted(req["context"]["cards"], key=lambda c: -KEEP.get(c["name"], GEAR.get(c["name"], 4)))
    top = []
    for j in reversed(m.my["judge_zone"]):
        ok = next((c for c in reversed(left) if _judge_good(j["acts_as"], c)), None)
        if ok:
            left.remove(ok)
            top.append(ok)
        else:
            break
    good = [c for c in left if KEEP.get(c["name"], GEAR.get(c["name"], 4)) >= 4][:2]
    return {"choice": "ok", "cards": [c["id"] for c in top + good]}


def give(m, req):
    o = _opt(req, "ok")
    ids, seats = o["cards"]["from"], o["targets"]["from"]
    pals = sorted((s for s in seats if s != m.seat and m.friend(s)), key=lambda s: m.pl[s]["hand_count"])
    if len(ids) == 2 and pals and len(m.hand) >= m.my["hp"] + 1:
        return {"choice": "ok", "cards": ids, "targets": pals[:1]}
    return {"choice": "ok", "cards": ids, "targets": [m.seat]}


# ================= 出牌阶段 =================
def play(m, req):
    best, top = {"choice": "end"}, 0.0
    over = len(m.hand) - (m.me["hand_limit"] or 0)
    for o in req["options"]:
        if o["id"] == "end":
            continue
        for a, s in _plans(m, o, over):
            if s <= 0:
                continue
            s += m.jitter()
            if s > top:
                best, top = a, s
    return best


def _plans(m, o, over):
    use, oid = o.get("use"), o["id"]
    T = o.get("targets", {}).get("from", [])
    cid = int(oid[5:]) if oid.startswith("card:") else None
    foes = sorted((s for s in T if m.foe(s)), key=m.worth, reverse=True)
    pals = [s for s in T if m.friend(s) and s != m.seat]
    a = {"choice": oid}
    cost = 0.0
    if "cards" in o and use != "技能":
        ids = _pick_cards(m, o)
        if ids is None:
            return
        a["cards"] = ids
        cost = max(0.0, (sum(map(m.keep, ids)) - 5 * len(ids)) * 0.6) + 0.3

    if use == "杀":
        if not foes:
            return
        t = [s for s in foes if not _blocked(m, s, o, cid)][:o["targets"]["max"]]
        if t:
            endless = "咆哮" in m.my["skills"] or m.my["equips"].get("武器", {}).get("name") == "诸葛连弩"
            hold = 1.5 * m.save if m.count(SHA) == 1 and not endless and m.my["hp"] <= 2 else 0
            yield dict(a, targets=t), 4.5 + 2 * m.bold + 0.4 * m.worth(t[0]) - cost - hold
    elif use == "桃":
        if m.my["hp"] <= 2 or over > 0 or (m.my["max_hp"] - m.my["hp"] >= 2 and m.save < 0.7):
            yield a, 9
    elif use == "酒":
        w = m.my["equips"].get("武器", {}).get("name")
        near = [p for p in m.pl.values() if p.get("in_my_range") and m.foe(p["seat"]) and p["alive"]]
        fresh = m.me["turn"].get("杀", 0) == 0
        if near and fresh and m.count(SHA) and (m.count(("酒",)) > 1 or m.my["hp"] > 1):
            weak = min(p["hand_count"] for p in near)
            yield a, 7.6 if weak <= 1 or over > 0 or w == "贯石斧" else 2 + 3 * m.bold
    elif use == "装备":
        n = m.cards[cid]["name"]
        slot = next((k for k, c in m.my["equips"].items() if _same_slot(c["name"], n)), None)
        if slot is None:
            if not (n == "藤甲" and m.my["chained"]):
                yield a, 8.5
        elif "枭姬" in m.my["skills"]:
            yield a, 8.5
        elif GEAR.get(n, 4) > GEAR.get(m.my["equips"][slot]["name"], 4):
            yield a, 6
    elif use == "重铸":
        yield a, 3.2
    elif use == "无中生有":
        yield a, 10
    elif use == "桃园结义":
        s = sum(m.att.get(p["seat"], 0) for p in m.pl.values() if p["alive"] and p["hp"] < p["max_hp"])
        yield a, 1.5 * s + (1 if over > 0 else 0)
    elif use == "五谷丰登":
        yield a, 2.5 + sum(m.att.get(p["seat"], 0) for p in m.pl.values() if p["alive"]) * 0.8
    elif use in ("南蛮入侵", "万箭齐发"):
        s = 0.0
        for p in m.pl.values():
            if p["alive"] and p["seat"] != m.seat and p["equips"].get("防具", {}).get("name") != "藤甲":
                w = -m.att.get(p["seat"], 0)
                s += w * (2.2 if p["hp"] <= 1 else 1) * (0.5 if p["hand_count"] >= 4 else 1)
                if w < 0 and p["hp"] <= 1 and p["role"] == "主公":
                    s -= 6
        yield a, 1.0 + 1.7 * s - cost
    elif use in ("过河拆桥", "顺手牵羊"):
        extra = 0.8 if use == "顺手牵羊" else 0
        for s in pals:
            if any(j["acts_as"] != "闪电" for j in m.pl[s]["judge_zone"]):
                yield dict(a, targets=[s]), 7 + extra - cost
        for s in foes:
            p = m.pl[s]
            if p["hand_count"] or p["equips"]:
                yield dict(a, targets=[s]), 6 + extra + 0.3 * m.worth(s) - cost
    elif use == "决斗":
        for s in foes:
            edge = m.count(SHA) - m.pl[s]["hand_count"] * 0.35 - (2 if "无双" in m.pl[s]["skills"] else 0)
            if m.my["hp"] > 1 or edge > 0:
                yield dict(a, targets=[s]), 3.6 + edge + 0.4 * m.worth(s) + m.bold - cost
    elif use == "借刀杀人":
        for q, reach in o.get("pairs", []):
            for r in reach:
                if r != m.seat and m.foe(r) and not (m.friend(q) and m.pl[q]["hand_count"] < 2):
                    yield dict(a, targets=[q, r]), 4 + 0.3 * m.worth(r)
    elif use == "火攻":
        for s in foes:
            if len(m.hand) >= 3:
                fire = 2 if m.pl[s]["equips"].get("防具", {}).get("name") == "藤甲" else 0
                yield dict(a, targets=[s]), 3 + fire + 0.4 * m.worth(s) - cost
    elif use == "铁索连环":
        t = [s for s in foes if not m.pl[s]["chained"]][:2] or []
        t += [s for s in [m.seat] + pals if s in T and m.pl[s]["chained"]][:2 - len(t)]
        if t:
            yield dict(a, targets=t), 2.8 + 0.6 * len(t) - cost
    elif use in ("乐不思蜀", "兵粮寸断"):
        for s in foes:
            p = m.pl[s]
            if not p["flipped"]:
                yield dict(a, targets=[s]), 6 + 0.4 * p["hand_count"] + 0.3 * m.worth(s) - cost
    elif use == "闪电":
        yield a, 0.6 if over > 0 else 0
    elif use == "技能":
        for x in _skill(m, o, a, foes, pals, over):
            yield x


def _same_slot(x, y):
    from .cards import slot_of
    return slot_of(x) == slot_of(y)


def _blocked(m, s, o, cid):
    """这张杀明显打不动对方的防具。"""
    arm = m.pl[s]["equips"].get("防具", {}).get("name")
    if m.my["equips"].get("武器", {}).get("name") == "青釭剑" or arm not in ("仁王盾", "藤甲"):
        return False
    if arm == "藤甲":
        return cid is None or m.cards[cid]["name"] == "杀"
    return cid is not None and m.cards[cid]["suit"] in "♠♣"


def _pick_cards(m, o):
    ids, n = o["cards"]["from"], o["cards"]["min"]
    if o["id"] == "乱击":
        best = None
        for suit in "♠♥♣♦":
            same = m.cheapest([i for i in ids if m.cards[i]["suit"] == suit], 2)
            if len(same) == 2 and (best is None or sum(map(m.keep, same)) < sum(map(m.keep, best))):
                best = same
        return best
    hand = [i for i in ids if i in m.hand]      # 装备参与转化可能改变距离，托管只用手牌
    return m.cheapest(hand, n) if len(hand) >= n else None


def _skill(m, o, a, foes, pals, over):
    oid = o["id"]
    ids = o.get("cards", {}).get("from", [])
    hp = m.my["hp"]
    if oid == "仁德":
        given = m.me["turn"].get("仁德", 0)
        if pals and (over > 0 or (given < 2 and hp < m.my["max_hp"] and len(m.hand) >= 2)):
            need = max(over, 2 - given if hp < m.my["max_hp"] else 0, 1)
            to = max(pals, key=lambda s: m.att[s] * 3 - m.pl[s]["hand_count"])
            yield dict(a, cards=m.cheapest(ids, min(need, len(ids))), targets=[to]), 3.4
    elif oid == "制衡":
        junk = [i for i in ids if i in m.hand and m.keep(i) < 5.2]
        if junk:
            yield dict(a, cards=junk), 2.2 + 0.4 * len(junk)
    elif oid == "苦肉":
        crazy = m.my["equips"].get("武器", {}).get("name") == "诸葛连弩" and foes_near(m)
        if hp > (1 if crazy or m.count(("桃", "酒")) else 2) and len(m.hand) <= hp + 1:
            yield a, 5 if crazy else 2.5 + m.bold
    elif oid == "反间":
        if foes:
            yield dict(a, targets=foes[:1]), 4.5 - (2 if m.count(("桃",)) and len(m.hand) <= 2 else 0)
    elif oid == "结姻":
        t = sorted(pals, key=lambda s: m.pl[s]["hp"])
        if t and (over > 0 or hp < m.my["max_hp"] or m.pl[t[0]]["hp"] <= 2):
            yield dict(a, cards=m.cheapest(ids, 2), targets=t[:1]), 6
    elif oid == "青囊":
        t = sorted([s for s in o["targets"]["from"] if m.friend(s)], key=lambda s: (m.pl[s]["hp"], s != m.seat))
        if t:
            yield dict(a, cards=m.cheapest(ids, 1), targets=t[:1]), 7
    elif oid == "离间":
        pay = m.cheapest([i for i in ids if i in m.hand] or ids, 1)
        t = [s for s in foes if m.pl[s]["hand_count"] or "空城" not in m.pl[s]["skills"]]
        if len(t) >= 2 and m.keep(pay[0]) < 7:
            yield dict(a, cards=pay, targets=[t[1], t[0]]), 6.5
    elif oid.startswith("强袭"):
        if foes and (oid.endswith("武器") or hp >= 3 or (hp >= 2 and m.pl[foes[0]]["hp"] <= 1)):
            b = dict(a, targets=foes[:1])
            if ids:
                b["cards"] = m.cheapest([i for i in ids if i in m.hand], 1)
                if not b["cards"]:
                    return
            yield b, 5 if ids else 3.5 + m.bold
    elif oid == "驱虎":
        if foes and max(_rank(c) for c in m.hand.values()) >= 10:
            yield dict(a, targets=foes[:1]), 5
    elif oid == "天义":
        if foes and max(_rank(c) for c in m.hand.values()) >= 10 and m.count(SHA):
            yield dict(a, targets=foes[:1]), 6.2 + m.bold
    elif oid == "乱武":
        others = [p for p in m.pl.values() if p["alive"] and p["seat"] != m.seat]
        s = sum(-m.att.get(p["seat"], 0) * (2 if p["hp"] <= 1 else 1) for p in others)
        yield a, 1.5 * s


def foes_near(m):
    return any(p.get("in_my_range") and m.foe(p["seat"]) for p in m.pl.values() if p["alive"])
