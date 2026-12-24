"""托管大脑：只吃“某个座位的视野 + 这一步的提问单”，给出一个回答。

它不认识任何具体人物，也没有预设人设。每个座位可以用几个 0 到 1 的旋钮微调（见 STYLE）。
身份推理在 reason.py，这里负责把“我觉得谁是什么”变成打法：反贼可以强攻也可以潜伏装忠，内奸会控场，忠臣有明有暗。
"""
import math

from .cards import DELAYED, SHA, WEAPONS, slot_of
from .generals import short
from .reason import ROLES, infer, lean, steady, weigh

STYLE = {
    "激进": 0.5,    # 越高越爱主动动手
    "留牌": 0.5,    # 越高越舍不得交牌
    "随性": 0.3,    # 越高越不按最优来
    "推理": 0.6,    # 越高越会算身份名额、看得出潜台词；0.35 以下只看表面
    "多疑": 0.4,    # 越高越不信示好和口头表态
    "记仇": 0.3,    # 越高越容易把私怨带进判断
    "伪装": 0.5,    # 越高越爱藏身份、演另一边的人
    "固执": 0.2,    # 越高越守着第一印象，后来的反证听不进去
    "从众": 0.3,    # 高过 0.3 就开始跟着桌上的风向走，自己少想
}
# 现成的性子。可以叠几个，同一个旋钮取平均；没写到的旋钮用默认值
TEMPERS = {
    "直肠子": {"推理": 0.4, "伪装": 0.05, "激进": 0.8, "多疑": 0.2},
    "老狐狸": {"推理": 0.95, "多疑": 0.7, "伪装": 0.9, "激进": 0.4, "从众": 0.0},
    "稳重": {"推理": 0.8, "激进": 0.3, "留牌": 0.7, "随性": 0.1},
    "冷静": {"推理": 0.9, "随性": 0.05, "记仇": 0.0, "从众": 0.0},
    "莽撞": {"推理": 0.2, "激进": 0.95, "留牌": 0.2, "随性": 0.5},
    "天真": {"推理": 0.3, "多疑": 0.05, "伪装": 0.15, "从众": 0.6},
    "多疑": {"多疑": 0.95, "激进": 0.45},
    "记仇": {"记仇": 0.95, "固执": 0.6},
    "倔": {"固执": 0.95, "从众": 0.0},
    "随大流": {"从众": 0.9, "固执": 0.1, "激进": 0.4},
    "戏精": {"伪装": 0.95, "随性": 0.5, "激进": 0.6},
    "乐子人": {"随性": 0.85, "激进": 0.65, "记仇": 0.5},
}

KEEP = {"桃": 9, "无懈可击": 6.5, "闪": 6, "酒": 5, "无中生有": 8, "顺手牵羊": 6, "过河拆桥": 5.5, "乐不思蜀": 6.5,
        "兵粮寸断": 5.5, "南蛮入侵": 5, "万箭齐发": 5.5, "决斗": 4.5, "火杀": 4.4, "雷杀": 4.3, "杀": 4.2, "桃园结义": 3,
        "五谷丰登": 3, "借刀杀人": 3, "火攻": 2.5, "铁索连环": 2, "闪电": 1.5}
GEAR = {"诸葛连弩": 5, "青釭剑": 6, "麒麟弓": 5, "贯石斧": 6, "寒冰剑": 5.5, "古锭刀": 5.5, "丈八蛇矛": 5, "青龙偃月刀": 5.5,
        "方天画戟": 4.5, "朱雀羽扇": 5, "雌雄双股剑": 5, "八卦阵": 8, "仁王盾": 8, "白银狮子": 5, "藤甲": 5.5}


def temper(names, base=None):
    """几个性子合成一套旋钮。"""
    names = [names] if isinstance(names, str) else list(names)
    out = dict(base or {})
    for k in STYLE:
        got = [TEMPERS[n][k] for n in names if k in TEMPERS[n]]
        if got:
            out[k] = sum(got) / len(got)
    return out


def born_with(name):
    """没人交代性格时，按名字固定给一套偏向：同一个人每局一样，不同的人不一样。"""
    return {k: round(STYLE[k] + (steady("性子", name, k) - 0.5) * 0.44, 2) for k in STYLE if k != "从众"}


def full_style(style):
    out = dict(STYLE)
    for k, v in (style or {}).items():
        if k in out:
            out[k] = max(0.0, min(1.0, float(v)))
    return out


def power(p):
    """一个人还有多少本钱，只看公开的东西。"""
    gear = p["equips"]
    w = p["hp"] + 0.4 * min(6, p["hand_count"]) + 0.8 * ("防具" in gear) + 0.5 * ("武器" in gear)
    return max(0.5, w - 0.5 * len([c for c in p["judge_zone"] if c.get("acts_as") != "闪电"]))


class Mind:
    def __init__(self, view, rng, style):
        self.v, self.rng = view, rng
        self.style = st = full_style(style)
        self.bold, self.save, self.noise = st["激进"], st["留牌"], st["随性"]
        self.me = view["me"]
        self.seat = self.me["seat"]
        self.pl = {p["seat"]: p for p in view["players"]}
        self.my = self.pl[self.seat]
        self.sk = {short(x) for x in self.my["skills"]}
        self.hand = {c["id"]: c for c in self.me["hand"]}
        self.cards = dict(self.hand)
        for c in self.my["equips"].values():
            self.cards[c["id"]] = c
        self.turn = view["turn_seat"] == self.seat
        self.lord = next((s for s, p in self.pl.items() if p["role"] == "主公"), None)
        self.plan, self.hiding, self.read = "", False, {}
        self.att = self.attitudes()

    # ---------- 看人 ----------
    def attitudes(self):
        """对每个活人的态度：1 是自己人，-1 是敌人，0 是不知道。只根据公开行为推断。"""
        v, role = self.v, self.me["role"]
        if v["mode"] != "identity":
            return {s: 1.0 if p["role"] == role else -1.0 for s, p in self.pl.items()}
        self.read = infer(v, self.style)
        self.scheme()
        left = v["role_left"]
        pool = {r: left[r] - (r == role) for r in ROLES}
        n = max(1, sum(pool.values()))
        prior = {r: pool[r] / n for r in ROLES}
        base = self.lean_to(role, prior, left)
        care = min(1.0, 0.18 + 0.1 * v["round"] + 0.3 * (self.bold - 0.5))     # 没证据时，前几轮先别急着下手
        out, bonds = {self.seat: 1.0}, self.me.get("bonds") or {}
        for s, p in self.pl.items():
            if s == self.seat or not p["alive"]:
                continue
            x = self.lean_to(role, self.read[s], left)
            if not p["role"]:
                x = base * care + (x - base) * 1.15
                x += self.grudge(s)
            if role in ("主公", "忠臣") and p["hp"] <= 1 and self.read[s].get("忠臣", 0) > 0.35 and not p["role"]:
                x = max(x, -0.1)            # 可能误杀忠臣，收手
            if not p["role"]:           # 交情只在拿不准的时候起作用：看清楚了就不讲情面
                x += 0.4 * bonds.get(p["name"], 0.0) * (1.0 - min(1.0, abs(x)))
            out[s] = max(-1.0, min(1.0, x))
        if self.hiding:
            self.disguise(out, prior)
        return out

    def lean_to(self, role, odds, left):
        """某人是各身份的概率为 odds 时，从我的身份出发该怎么看他。"""
        good, bad, spy = odds.get("忠臣", 0) + odds.get("主公", 0), odds.get("反贼", 0), odds.get("内奸", 0)
        if role in ("主公", "忠臣"):
            return good - bad - (0.5 if left["反贼"] else 1.0) * spy
        if role == "反贼":
            return bad - good - 0.3 * spy
        alive = sum(p["alive"] for p in self.pl.values())
        rebels = left["反贼"]
        if alive == 2:
            return -1.0
        if odds.get("主公"):
            return 0.75 if rebels else 0.35
        if not rebels:
            return -0.8
        tilt = self.balance()           # 哪边弱就帮哪边
        return tilt * (good - bad) - 0.25 * spy

    def balance(self):
        """内奸看两边的真实本钱，不只数人头：血、手牌、防具都算。正数是反贼占上风，该帮主公；负数该压忠臣。"""
        camp = {"反贼": 0.1, "忠臣": 0.1}
        for s, p in self.pl.items():
            if s == self.seat or not p["alive"]:
                continue
            w = power(p)
            if s == self.lord:
                camp["忠臣"] += 1.2 * w
            for r in ("反贼", "忠臣"):
                camp[r] += w * self.read.get(s, {}).get(r, 0.0)
        danger = max(0.0, 3.5 - self.pl[self.lord]["hp"] - 0.3 * self.pl[self.lord]["hand_count"])
        return max(-0.9, min(1.0, 1.3 * math.log(camp["反贼"] / camp["忠臣"]) + 0.35 + 0.3 * danger))

    def grudge(self, s):
        net = sum(r["friendly"] - r["hostile"] for r in self.v["ledger"] if r["from"] == s and r["to"] == self.seat)
        return max(-0.4, min(0.4, 0.3 * self.style["记仇"] * net))

    def scheme(self):
        """这一局的打法。同一局里不会变来变去，只会因为局势到了而收网。"""
        role, hide, v = self.me["role"], self.style["伪装"], self.v
        u = steady("打法", self.me["name"], role, sorted((p["name"], p["general"] or "") for p in self.pl.values()))
        lord, left = self.pl.get(self.lord), v["role_left"]
        if role == "反贼" and lord:
            total = v["role_total"]
            near = self.seat in (2, 3)
            if u >= 0.1 + 0.7 * hide - 0.25 * lean(self.my["general"]) - 0.3 * (self.bold - 0.5) + 0.15 * near:
                self.plan = "强攻主公"
                return
            face = (v.get("public_read") or {}).get(str(self.seat), {}).get("反贼", 0)
            start = total["反贼"] / max(1, len(self.pl) - 1)
            blown = face > start + 0.22
            ripe = (lord["hp"] <= 2 or lord["hp"] <= 3 and lord["hand_count"] <= 1 or v["round"] >= 3 + round(2 * hide)
                    or left["反贼"] <= max(1, total["反贼"] - 2))
            self.hiding = not blown and not ripe
            self.plan = "潜伏装忠，先不碰主公" if self.hiding else "身份藏不住了，翻脸" if blown else "时机到了，收网"
        elif role == "内奸":
            tilt = self.balance()
            if left["反贼"] == 0:
                self.plan = "清掉忠臣，留主公单挑"
            elif tilt < -0.25:
                self.plan = "反贼快不行了，掉头压忠臣"
            elif tilt > 0.6 and v["round"] > 1:
                self.plan = "主公要撑不住，先帮主公"
            else:
                self.plan = "装忠臣，压着强的一边" if u > 0.4 else "少出头，两边都别倒太快"
        elif role == "忠臣":
            self.plan = "明着护主" if u > 0.2 + 0.5 * hide else "先看清楚再站队"
        else:
            self.plan = "先稳住，看谁跳出来"

    def disguise(self, out, prior):
        """潜伏的反贼：不碰主公，不护同伙，专挑大家已经觉得像反贼、其实不是的人打。"""
        face = self.v.get("public_read") or {}
        for s in out:
            if s == self.seat:
                continue
            if s == self.lord:
                out[s] = -0.05
            elif self.pl[s]["role"]:
                continue
            elif out[s] > 0:
                out[s] *= 0.6
            elif face.get(str(s), {}).get("反贼", 0) > prior["反贼"] + 0.15 and self.read[s].get("反贼", 0) < 0.45:
                out[s] = min(out[s], -0.55)
            else:
                out[s] *= 0.7

    def foe(self, s, margin=None):
        if margin is None:
            margin = 0.35 - 0.3 * self.bold
            margin += 0.1 * (self.plan in ("先看清楚再站队", "少出头，两边都别倒太快"))
            if self.turn and self.v["round"] >= 2 and self.v["phase"] == "出牌阶段" and _over(self) > 0:
                margin *= 0.5           # 反正要弃牌，有几分怀疑就先打出去
        return s != self.seat and self.att.get(s, 0) < -margin

    def friend(self, s):
        return s == self.seat or self.att.get(s, 0) > 0.45

    def worth(self, s):
        """打这个人的价值。"""
        p = self.pl[s]
        w = -self.att.get(s, 0) * 4 + 0.8 * (self.me["role"] == "反贼" and s == self.lord and not self.hiding)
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
        if cid in self.hand and "乡害" in self.sk and c["kind"] == "装备":
            n = "酒"
        elif n in GEAR or c["kind"] == "装备":
            in_use = any(x["id"] == cid for x in self.my["equips"].values())
            base = GEAR.get(n, 4) + (1.5 if in_use else -1.5)
            if "枭姬" in self.sk and in_use:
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
        name, skills = o["id"][8:], o["label"].split("·")[1].split("/")
        s = m.rng.random() * 3
        role = m.me["role"]
        if role == "主公":
            s += 1.5 * any(x in ("护驾", "激将", "救援", "颂威", "血裔") for x in skills)
        if role in ("忠臣", "主公"):
            s += any(x in ("急救", "青囊", "仁德", "结姻", "遗计", "节命") for x in skills) - 0.6 * lean(name)
        if role == "反贼":
            s += any(x in ("咆哮", "铁骑", "无双", "突袭", "苦肉", "离间", "烈弓", "强袭") for x in skills)
            s += 0.6 * lean(name) * (1.6 - 1.4 * m.style["伪装"])       # 会演的反贼不挑一看就是反贼的武将
        return s
    return {"choice": max(req["options"], key=score)["id"]}


def use_any(m, req):
    """在可用的出牌办法里挑最不心疼的。"""
    best, cost = None, 1e9
    for o in req["options"]:
        if o["id"].startswith("card:"):
            c = m.keep(int(o["id"][5:]))
            a = {"choice": o["id"]}
        elif o["id"] == "醇醪":              # 用的是武将牌上的“醇”，不花手牌
            c, a = 1.0, {"choice": o["id"], "cards": o["cards"]["from"][:1]}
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
        n_dodge = m.count(("闪",)) + (m.count(SHA) if "龙胆" in m.sk else 0)
        if ways and c.get("left", 1) > n_dodge and "倾国" not in m.sk:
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
    if c.get("card") == "决斗" and src and m.v["mode"] == "identity":
        # 跟自己人（或者正在装自己人）打起来，血够就认输：硬拼等于告诉全桌我不怕伤他
        polite = src == m.lord and (m.hiding or m.me["role"] == "内奸") and m.my["hp"] > 2
        if polite or m.friend(src) and (m.my["hp"] > 2 or m.my["hp"] == 2 and m.pl[src]["hp"] <= 1):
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
                score = 2 if has and trick != "决斗" else need + {1: 4, 2: 1.5}.get(m.my["hp"], -1.5)
        elif m.friend(tgt):
            score = need * m.att[tgt] - 1 + (4 if p["hp"] <= 1 and trick in ("决斗", "南蛮入侵", "万箭齐发", "火攻") else 0)
            if trick in ("过河拆桥", "顺手牵羊") and p["judge_zone"] and src and m.friend(src):
                score = 0
            if tgt == m.lord and p["hp"] <= 2 and m.me["role"] in ("忠臣", "内奸") and trick in ("决斗", "南蛮入侵", "万箭齐发", "火攻"):
                score += 2
            if m.hiding and p["hp"] > 1:
                score -= 2                  # 潜伏时少替同伙出头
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
    if m.v["mode"] == "identity" and p["role"] == "主公":
        if role == "忠臣":
            return ways
        if role == "内奸" and sum(q["alive"] for q in m.pl.values()) > 2:
            return ways
        return PASS
    if m.v["mode"] == "identity" and role == "内奸" and m.v["role_left"]["反贼"] == 0:
        return PASS
    enough = need <= m.count(("桃",)) + (2 if "急救" in m.sk else 0)
    if m.att.get(tgt, 0) > 0.55 - 0.1 * (1 - m.save) and enough and m.my["hp"] >= 2:
        return ways
    return PASS


def yesno(m, req):
    c, s = req["context"], req["context"]["skill"]
    yes = {"choice": "yes"}
    if s in ("刚烈", "雌雄双股剑", "铁骑", "烈弓", "奸雄", "遗计", "洛神", "涅槃", "行殇", "朱雀羽扇", "英姿", "闭月", "集智",
             "连营", "枭姬", "天妒", "克己", "涯角", "洛神·界", "闭月·界", "博图", "连营·谋", "忘隙", "忘隙·界", "连诛", "奸雄·界", "遗计·界",
             "铁骑·界"):
        return yes
    if s == "集智·界":
        return yes if c.get("step") != 2 or _over(m) > 0 and m.keep(c["card"]) < 6 else PASS
    if s == "义绝":
        return yes if c.get("step") != 2 or m.friend(c["target"]) else PASS
    if s == "刚烈·界":
        return PASS if m.friend(c["target"]) else yes
    if s in ("急援", "法恩"):
        return yes if m.friend(c["target"]) else PASS
    if s == "兴衰":
        return yes if not c.get("helper") or m.friend(c["helper"]) and m.my["hp"] >= 2 else PASS
    if s == "裸衣·界":
        return yes if c["gain"] >= 2 or c["gain"] and m.count(SHA + ("决斗",)) else PASS
    if s == "奋励":
        busy = m.count(SHA) and foes_near(m) or m.count(("桃", "无中生有", "顺手牵羊", "过河拆桥"))
        return yes if c["phase"] == "弃牌" or c["phase"] == "出牌" and not busy or c["phase"] == "摸牌" and len(m.hand) >= 5 else PASS
    if s == "疠火":
        t = m.pl[c["target"]]
        return yes if t["equips"].get("防具", {}).get("name") == "藤甲" or t["chained"] and not m.my["chained"] else PASS
    if s == "谦逊·界":
        safe = c["trick"] in ("顺手牵羊", "过河拆桥", "火攻", "乐不思蜀") or c["trick"] == "决斗" and not m.count(SHA)
        return yes if safe else PASS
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
    if s == "明伐":
        return {"choice": "ok", "targets": foes[:1]} if foes and c["rank"] >= 8 else PASS
    if s == "奋威":
        harm = c["trick"] in HARMFUL
        t = [x for x in seats if (m.friend(x) if harm else m.foe(x, 0.3))]
        good = len(t) >= 2 and not (harm and c["source"] == m.seat) or harm and any(m.pl[x]["hp"] <= 1 for x in t)
        return {"choice": "ok", "targets": t[:o["targets"]["max"]]} if t and good else PASS
    if s == "利驭":
        return {"choice": "ok", "targets": [max(seats, key=m.worth)]}
    if s == "合援":
        t = pals if c["tone"] == "好" else foes
        a = {"choice": "ok", "targets": t[:1]}
        if "cards" in o:
            a["cards"] = m.cheapest(o["cards"]["from"], o["cards"]["min"])
            if sum(map(m.keep, a["cards"])) > 9:
                return PASS
        return a if t else PASS
    if s != "突袭" and c.get("tone"):
        most, must = o["targets"]["max"], not _opt(req, "pass")
        if c["tone"] == "坏":
            t = foes or (sorted(seats, key=m.worth, reverse=True)[:1] if must else [])
        else:
            hurt = c.get("want") == "血"
            t = sorted((x for x in seats if m.friend(x)), key=lambda x: (m.pl[x]["hp"] - m.pl[x]["max_hp"] * 0.3 if hurt else m.pl[x]["hand_count"], -m.att[x]))
            t = t or (sorted(seats, key=lambda x: -m.att.get(x, 0))[:1] if must else [])
        return {"choice": "ok", "targets": t[:most]} if t else PASS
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
    if s == "清俭":
        n = min(len(ids), _over(m))
        return {"choice": "ok", "cards": m.cheapest(ids, n)} if n > 0 and any(m.friend(x) for x in m.pl if x != m.seat) else PASS
    if s == "纵玄" and not c.get("put"):
        return PASS
    if s == "镇围":
        junk = [i for i in m.cheapest(ids, 4) if m.keep(i) < (4.6 if c["owner"] == m.seat else 3.6)]
        if c["owner"] not in (m.seat, None) and c["target"] != m.seat:
            junk = junk[:1] if m.friend(c["owner"]) else []
        return {"choice": "ok", "cards": junk[:3]} if junk else PASS
    if s == "铁骑":
        pay = m.cheapest(ids, 1)
        rest = sum(m.cards[i]["name"] == "闪" for i in m.hand if i != pay[0])
        return {"choice": "ok", "cards": pay} if rest and m.keep(pay[0]) < 7 or m.my["hp"] <= 1 and rest else PASS
    if s == "谦逊·谋":
        best = sorted(ids, key=lambda i: -m.keep(i))[:o["cards"]["max"]]
        return {"choice": "ok", "cards": best} if c["trick"] in ("顺手牵羊", "过河拆桥", "火攻", "乐不思蜀") else PASS
    if s == "醇醪":
        spare = m.cheapest(ids, max(0, len(ids) - 1)) or (ids if len(m.hand) > 2 else [])
        return {"choice": "ok", "cards": spare} if spare else PASS
    if s == "明伐":
        best = max(ids, key=lambda i: _rank(m.cards[i]) - 0.5 * m.keep(i))
        return {"choice": "ok", "cards": [best]} if _rank(m.cards[best]) >= 8 and m.keep(best) < 8 else PASS
    if s == "义绝":
        return {"choice": "ok", "cards": [min(ids, key=lambda i: m.keep(i) + (0 if m.cards[i]["suit"] in "♥♦" else 1.5))]}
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
    if reason in ("八卦阵", "铁骑", "恢拓"):
        return red
    if reason in ("铁骑·界", "刚烈·界"):
        return None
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
        if "枭姬" in t["skills"] or "旋风" in t["skills"]:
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
    got = _new_option(m, req, c, s)
    if got:
        return got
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


def _new_option(m, req, c, s):
    """新武将的选择题。不认识的返回 None，按老办法处理。"""
    def go(*order, **kw):
        for oid in order:
            if _opt(req, oid):
                return dict(kw, choice=oid)
        return None
    hp = m.my["hp"]
    if s == "固营":
        return go("back", "give")
    if s in ("勤学", "共苦"):
        return go("heal", "draw") if hp <= 2 else go("draw")
    if s == "飞扬":
        o = max(req["options"], key=lambda o: "乐不思蜀" in o["label"])
        pay = m.cheapest(o["cards"]["from"], 2) if "cards" in o else []
        return {"choice": o["id"], "cards": pay} if pay and "闪电" not in o["label"] and sum(map(m.keep, pay)) < 11 else PASS
    if s == "才识":
        return go("heal", "pass") if hp <= 2 else PASS
    if s == "殚心":
        return go("up", "draw") if len(m.hand) >= 3 and m.rng.random() < 0.6 else go("draw")
    if s == "荐言":
        return go("锦囊")
    if s == "攻心":
        o = _opt(req, "弃")
        return {"choice": "弃", "cards": o["cards"]["from"][:1]} if not m.friend(c["target"]) else PASS
    if s == "反间·界":
        return go("lose") if c["count"] >= 3 and hp >= 3 else go("drop") if hp <= 2 or c["count"] <= 2 else go("lose")
    if s == "品第":
        return go("draw") if m.friend(c["target"]) else go("drop")
    if s == "矫诏":
        if c["owner"] == m.seat or m.friend(c["owner"]):
            return go(*(("顺手牵羊", "过河拆桥", "决斗", "杀") if m.rng.random() < 0.6 else ("过河拆桥", "决斗", "杀")))
        return go("闪")
    if s == "忠鉴":
        return go("draw") if m.friend(c["target"]) else go("drop", "draw")
    if s == "连诛":
        o = _opt(req, "give")
        pay = m.cheapest(o["cards"]["from"], 1) if o else []
        if pay and m.keep(pay[0]) < 6 and not m.friend(c["source"]) and not m.friend(c["up"]):
            return {"choice": "give", "cards": pay}
        return go("draw")
    if s == "镇围":
        return go("damage", "draw") if not m.friend(c["target"]) else go("draw", "pass")
    if s == "仁德·界":
        if m.my["hp"] < m.my["max_hp"] and _opt(req, "用:桃"):
            return go("用:桃")
        o = _opt(req, "用:杀")
        t = sorted((x for x in (o["targets"]["from"] if o else []) if m.foe(x, 0.2)), key=m.worth, reverse=True)
        return {"choice": "用:杀", "targets": t[:1]} if t else PASS
    if s == "谦逊·谋":
        best, top = PASS, 3.0
        for o in req["options"]:
            for a, score in _plans(m, o, 0) if o.get("use") else ():
                if score > top:
                    best, top = a, score
        return best
    return None


def _over(m):
    """手牌比上限多几张。"""
    return m.me.get("hand_counted", len(m.hand)) - (m.me["hand_limit"] or 0)


def arrange(m, req):
    """观星：把有用的留在顶上，没用的放到底。"""
    left = sorted(req["context"]["cards"], key=lambda c: -KEEP.get(c["name"], GEAR.get(c["name"], 4)))
    if req["context"]["skill"] == "恂恂":
        return {"choice": "ok", "cards": [c["id"] for c in left[:2]]}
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
    o, skill = _opt(req, "ok"), req["context"]["skill"]
    ids, seats = o["cards"]["from"], o["targets"]["from"]
    pals = sorted((s for s in seats if s != m.seat and m.friend(s)), key=lambda s: m.pl[s]["hand_count"])
    if m.seat not in seats:             # 只能给别人
        if skill == "清俭":
            to = pals or sorted(seats, key=lambda s: -m.att.get(s, 0))
            return {"choice": "ok", "cards": ids[:o["cards"]["max"]], "targets": to[:1]}
        n = min(o["cards"]["max"], max(0, len(m.hand) - max(1, m.my["hp"])))
        return {"choice": "ok", "cards": m.cheapest(ids, n), "targets": pals[:1]} if pals and n else PASS
    if len(ids) >= 2 and pals and len(m.hand) >= m.my["hp"] + 1:
        return {"choice": "ok", "cards": ids[:2], "targets": pals[:1]}
    return {"choice": "ok", "cards": ids, "targets": [m.seat]}


# ================= 出牌阶段 =================
def play(m, req):
    best, top = {"choice": "end"}, 0.0
    over = _over(m)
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
        t = [s for s in foes if not _blocked(m, s, o, cid)][:o["targets"]["max"]]
        if t and "cards" in o and o["cards"]["min"] == 1 and any(not m.pl[s].get("in_my_range") for s in t):
            red = [i for i in o["cards"]["from"] if i in m.hand and m.cards[i]["suit"] in ("♥♦" if m.me["turn"].get("诈降") else "♦")]
            if red and ("武圣" in m.sk or m.me["turn"].get("诈降")):     # 够不着的人，得用对花色才杀得到
                a["cards"] = m.cheapest(red, 1)
            elif oid not in ("矫诏:用",):
                t = [s for s in t if m.pl[s].get("in_my_range")]
        if t:
            endless = "咆哮" in m.sk or m.my["equips"].get("武器", {}).get("name") == "诸葛连弩"
            hold = 1.5 * m.save if m.count(SHA) == 1 and not endless and m.my["hp"] <= 2 else 0
            yield dict(a, targets=t), 4.5 + 2 * m.bold + 0.4 * m.worth(t[0]) - cost - hold
    elif use == "桃":
        if m.my["hp"] <= 2 or over > 0 or (m.my["max_hp"] - m.my["hp"] >= 2 and m.save < 0.7):
            yield a, 9
    elif use == "酒":
        w = m.my["equips"].get("武器", {}).get("name")
        near = [p for p in m.pl.values() if p.get("in_my_range") and m.foe(p["seat"]) and p["alive"]]
        fresh = m.me["turn"].get("杀", 0) == 0 or "咆哮" in m.sk
        if near and fresh and m.count(SHA) and (m.count(("酒",)) > 1 or m.my["hp"] > 1):
            weak = min(p["hand_count"] for p in near)
            yield a, 7.6 if weak <= 1 or over > 0 or w == "贯石斧" else 2 + 3 * m.bold
    elif use == "装备":
        n = m.cards[cid]["name"]
        slot = next((k for k, c in m.my["equips"].items() if _same_slot(c["name"], n)), None)
        if slot is None:
            if not (n == "藤甲" and m.my["chained"]):
                yield a, 8.5
        elif "枭姬" in m.sk:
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
                if w < 0 and p["role"] == "主公":       # 群体锦囊最容易误伤主公
                    s -= 6 if p["hp"] <= 1 else 2.5 if p["hp"] == 2 else 1 if p["hand_count"] <= 1 else 0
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


    else:
        for x in _new_skill(m, oid, o, a, ids, foes, pals, over, hp):
            yield x


def _new_skill(m, oid, o, a, ids, foes, pals, over, hp):
    """新武将的主动技能。"""
    T = o.get("targets", {}).get("from", [])
    pay = m.cheapest([i for i in ids if i in m.hand] or ids, 1)
    cheap = m.keep(pay[0]) if pay else 0
    hurt = hp < m.my["max_hp"]
    if oid == "仁德·界":
        given = m.me["turn"].get("仁德", 0)
        if pals and (over > 0 or given < 2 and len(m.hand) >= 2 and (hurt or len(m.hand) > 3)):
            n = min(len(ids), max(over, 2 - given, 1))
            yield dict(a, cards=m.cheapest(ids, n), targets=[max(pals, key=lambda s: m.att[s] * 3 - m.pl[s]["hand_count"])]), 3.6
    elif oid == "义绝":
        t = [s for s in foes if m.pl[s].get("in_my_range")] or foes
        if t and cheap < 6:
            yield dict(a, cards=pay, targets=t[:1]), 5.5 if m.count(SHA) else 3
    elif oid == "荐言":
        if m.my["gender"] == "男" or any(m.friend(s) and p["gender"] == "男" for s, p in m.pl.items() if p["alive"]):
            yield a, 4
    elif oid == "机捷":
        yield a, 9
    elif oid == "制衡·界":
        junk = [i for i in ids if i in m.hand and m.keep(i) < 5.2]
        if junk:
            yield dict(a, cards=junk), 2.4 + 0.4 * len(junk)
    elif oid in ("攻心", "忠鉴", "除害", "镇围"):
        if foes and (oid != "除害" or max(_rank(c) for c in m.hand.values()) >= 5 if m.hand else True):
            yield dict(a, targets=foes[:1], **({"cards": pay} if ids else {})), 4.6 + 0.2 * m.worth(foes[0])
    elif oid == "苦肉·界":
        if hp > 2 or hp == 2 and m.count(("桃", "酒")):
            yield dict(a, cards=pay), 4.4 + m.bold
    elif oid == "反间·界":
        if foes:
            yield dict(a, cards=pay, targets=foes[:1]), 4.5
    elif oid == "国色·界:乐":
        t = [s for s in foes if not m.pl[s]["flipped"]]
        if t and cheap < 7:
            yield dict(a, cards=pay, targets=[max(t, key=lambda s: m.pl[s]["hand_count"] + m.worth(s))]), 7
    elif oid == "国色·界:解":
        t = [s for s in T if m.friend(s)]
        if t:
            yield dict(a, cards=pay, targets=t[:1]), 7.5
    elif oid.startswith("结姻·界"):
        t = sorted((s for s in pals if m.pl[s]["hp"] != hp), key=lambda s: m.pl[s]["hp"])
        t += [s for s in T if hurt and m.pl[s]["hp"] > hp and not m.friend(s)][:1]
        for s in t[:2]:
            use = pay
            if oid.endswith("装"):
                room = [i for i in ids if not any(_same_slot(m.cards[i]["name"], c["name"]) for c in m.pl[s]["equips"].values())]
                use = m.cheapest(room, 1)
                if not use or not m.friend(s):
                    continue
            yield dict(a, cards=use, targets=[s]), (6 if m.friend(s) else 4.5) - 0.3 * m.keep(use[0])
    elif oid == "慎行":
        junk = [i for i in m.cheapest(ids, 4) if m.keep(i) < 4.4 and i in m.hand]
        for x in junk[1:]:
            if (m.cards[x]["suit"] in "♥♦") != (m.cards[junk[0]]["suit"] in "♥♦"):
                yield dict(a, cards=[junk[0], x]), 3
                break
    elif oid == "纵玄":
        yield a, 4.5
    elif oid == "青囊·界":
        t = sorted((s for s in T if m.friend(s)), key=lambda s: (m.pl[s]["hp"], s != m.seat))
        red = [i for i in ids if m.cards[i]["suit"] in "♥♦" and m.keep(i) < 6.5]
        if t:
            yield dict(a, cards=m.cheapest(red, 1) or pay, targets=t[:1]), 7
    elif oid == "势斩":
        t = sorted(foes, key=lambda s: m.pl[s]["hand_count"])
        if t and m.count(SHA) >= 1 + m.pl[t[0]]["hand_count"] * 0.4 and hp > 1:
            yield dict(a, targets=t[:1]), 4 + m.bold
    elif oid == "明鉴":
        if pals and (over > 1 or len(m.hand) == 1):
            yield dict(a, targets=[max(pals, key=lambda s: m.att[s])]), 1.2
    elif oid == "品第":
        n = len(m.me["turn"].get("品第人", ())) + 1
        t = [s for s in foes if m.pl[s]["hand_count"] >= n] + pals
        if t and cheap < 5.5 + 0.4 * n:
            yield dict(a, cards=pay, targets=t[:1]), 4.2
    elif oid == "矫诏":
        if not T:
            yield dict(a, cards=pay), 5.5
        elif pals:
            yield dict(a, cards=pay, targets=pals[:1]), 5
    elif oid == "安恤":
        for low in sorted(pals, key=lambda s: m.pl[s]["hand_count"]):
            high = [s for s in foes if m.pl[s]["hand_count"] > m.pl[low]["hand_count"]]
            if high:
                yield dict(a, targets=[low, high[0]]), 6.5
                break
        rich = sorted(foes, key=lambda s: m.pl[s]["hand_count"])
        if len(rich) >= 2 and m.pl[rich[0]]["hand_count"] < m.pl[rich[-1]]["hand_count"]:
            yield dict(a, targets=[rich[0], rich[-1]]), 2.5
    elif oid == "睦阵:给":
        t = [s for s in foes if any(GEAR.get(c["name"], 5.5) >= 5.5 for c in m.pl[s]["equips"].values())]
        two = m.cheapest([i for i in ids if i in m.hand], 2)
        if t and len(two) == 2 and sum(map(m.keep, two)) < 7:
            yield dict(a, cards=two, targets=t[:1]), 3
    elif oid == "睦阵:装":
        for i in m.cheapest(ids, 3):
            t = [s for s in pals if s in T and not any(_same_slot(m.cards[i]["name"], c["name"]) for c in m.pl[s]["equips"].values())]
            if t and i in m.hand:
                yield dict(a, cards=[i], targets=t[:1]), 4.5
                break
    elif oid == "戎备":
        t = [s for s in T if m.friend(s) and len(m.pl[s]["equips"]) <= 1]
        if t:
            yield dict(a, targets=[min(t, key=lambda s: (s != m.seat, len(m.pl[s]["equips"])))]), 7
    elif oid == "连诛":
        black = [i for i in ids if m.cards[i]["suit"] in "♠♣" and i in m.hand]
        if foes:
            yield dict(a, cards=m.cheapest(black, 1) or pay, targets=foes[:1]), 5.5


# ================= 说出来的和心里想的 =================
def clues(view, s, see=1.0, trust=0.6):
    """某个人做过的事里，最能说明他身份的几件。返回 [(份量, 偏忠还是偏反, 轮次, 战报原文, 是不是本可以不接招, 战报编号)]。"""
    names = {p["seat"]: p["name"] for p in view["players"]}
    events = {e["n"]: e["text"] for e in view.get("events", ())}
    rows, kinds = [], {}
    for a in view.get("acts", ()):
        if a["from"] != s:
            continue
        one = {r: 0.0 for r in ROLES}
        weigh(one, a, kinds, trust, see=see)
        tilt = one["忠臣"] - one["反贼"]
        near = [n for n in (a["n"], a["n"] + 1, a["n"] - 1) if n in events and names[s] in events[n]]
        n = next((n for n in near if names[a["to"]] in events[n]), near[0] if near else None)
        if n and not (see < 0.35 and a.get("forced")):
            rows.append((abs(tilt), "偏忠" if tilt > 0 else "偏反", a["round"], events[n], bool(a.get("forced")), n))
    return sorted(rows, key=lambda x: -x[0])


def _why(view, s):
    top, seen = [], set()
    for w, side, rnd, text, forced, _n in clues(view, s):
        if w < 0.15 or text in seen or len(top) == 3:
            continue
        seen.add(text)
        top.append("第 %d 轮：%s（%s%s）" % (rnd, text, side, "，本来可以不接招" if forced else ""))
    return top


def guess(view):
    """替真人推一遍身份：每个没翻牌的人是各身份的可能性，附上最说明问题的几件事。"""
    style = dict(STYLE, 推理=1.0, 记仇=0, 随性=0, 伪装=0, 固执=0, 从众=0)
    odds = infer(view, style)
    return [{"seat": p["seat"], "name": p["name"], "general": p["general"],
             "odds": {r: round(x, 2) for r, x in odds[p["seat"]].items()}, "why": _why(view, p["seat"])}
            for p in view["players"] if p["seat"] != view["me"]["seat"] and not p["role"] and p["alive"]]


def image(view):
    """不知道我底牌的旁观者，此刻怎么看我。身份已经亮了就是 None。"""
    seat = view["me"]["seat"]
    odds = (view.get("public_read") or {}).get(str(seat))
    return {"odds": odds, "why": _why(view, seat)} if odds and view["me"]["alive"] else None


def thought(view, style=None):
    """默认托管此刻的盘算，写成一句话，赛后复盘才看得到。"""
    m = Mind(view, None, style)
    if view["mode"] != "identity":
        return "集中打最好打的那个"
    bits = ["我是%s，%s" % (m.me["role"], m.plan)]
    for r in ROLES:
        who = [(m.read[s].get(r, 0), m.pl[s]["name"]) for s in m.read if m.pl[s]["alive"] and not m.pl[s]["role"]]
        sure = ["%s %d%%" % (n, round(100 * x)) for x, n in sorted(who, reverse=True)[:3] if x >= 0.5]
        if sure:
            bits.append("像%s：%s" % (r, "、".join(sure)))
    return "；".join(bits)


def speak(view, rng, style=None):
    """回合末要不要公开表态。返回 {"claim","doubt","trust"} 里的几样，或者 None。只给立场，台词由外面写。"""
    if view["mode"] != "identity":
        return None
    m = Mind(view, rng, style)
    if rng.random() > 0.2 + 0.25 * m.bold + 0.1 * (view["round"] <= 2):
        return None
    role, left = m.me["role"], view["role_left"]
    prior = left["反贼"] / max(1, sum(left.values()) - 1)
    face = view.get("public_read") or {}
    who = [s for s, p in m.pl.items() if s != m.seat and p["alive"] and not p["role"]]
    said = {(a["to"], a["say"]) for a in view.get("acts", ()) if a["from"] == m.seat and a.get("say")}
    out = {}
    if role in ("主公", "忠臣"):
        bad = max(who, key=lambda s: m.read[s].get("反贼", 0), default=None)
        good = max(who, key=lambda s: m.read[s].get("忠臣", 0), default=None)
        if bad and m.read[bad].get("反贼", 0) > prior + 0.2:
            out["doubt"] = [bad]
        elif good and m.read[good].get("忠臣", 0) > 0.55:
            out["trust"] = [good]
    else:                               # 反贼和内奸：把脏水泼给大家已经起疑、但不是自己同伙的人
        mark = [s for s in who if not (role == "反贼" and m.read[s].get("反贼", 0) > 0.5)]
        t = max(mark, key=lambda s: face.get(str(s), {}).get("反贼", 0) + 0.2 * rng.random(), default=None)
        if t:
            out["doubt"] = [t]
    mine = any(a.get("claim") for a in view.get("acts", ()) if a["from"] == m.seat)
    if role != "主公" and not mine and rng.random() < (0.15 if role == "忠臣" else 0.35 * m.style["伪装"]):
        out["claim"] = "忠臣"
    if all((s, v) in said for k, v in (("doubt", -1), ("trust", 1)) for s in out.get(k, ())) and "claim" not in out:
        return None                     # 说过的话不重复
    side, who = ("偏反", out.get("doubt")) if out.get("doubt") else ("偏忠", out.get("trust"))
    if who:                             # 话要有出处：挑一件自己看得懂的公开的事当理由，骗人的也一样
        best = next((c for c in clues(view, who[0], m.style["推理"], 1 - m.style["多疑"]) if c[1] == side and c[0] >= 0.15
                     and sum(p["name"] in c[3] for p in m.pl.values()) > 1), None)
        if best:
            out["because"] = best[5]
    return out or None


def foes_near(m):
    return any(p.get("in_my_range") and m.foe(p["seat"]) for p in m.pl.values() if p["alive"])
