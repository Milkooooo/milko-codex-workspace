"""身份推理。只看公开行为，不碰任何暗牌和暗身份。

做法分三层：
1. 每个公开动作都问一句：如果他是忠臣 / 反贼 / 内奸，会不会这么做？打人要看当时大家觉得挨打的人是什么身份，
   当时谁都看不出来的，这一下就说明不了什么。
2. 身份有名额。把剩下的身份在没翻牌的人里全部排一遍，看每种排法有多说得通，所以“三个人都像忠臣，
   但只剩一个忠臣”会自动变成互相挤名额。自己知道自己是什么，先把自己那份扣掉。
3. 每个人推理的本事不同：想得浅的只看表面，多疑的不信示好和口头表态，记仇的会把私怨算进去。
   想得深的会替对方设身处地：他拆闪电是不是怕劈到自己？2 号位不跳是不是在等同伙？他没打主公，是不想打还是没牌？
4. 外面可以给某个人补一条“直觉”（hunch）。它只能推一把，压不过明摆着的事实。
"""
import hashlib
import math

ROLES = ("忠臣", "反贼", "内奸")
# 某身份的人对另一身份的人，从自己利益出发是什么态度：1 帮，-1 打
SIDE = {
    "忠臣": {"主公": 1.0, "忠臣": 1.0, "反贼": -1.0, "内奸": -0.7},
    "主公": {"主公": 1.0, "忠臣": 1.0, "反贼": -1.0, "内奸": -0.7},
    "反贼": {"主公": -1.0, "忠臣": -0.9, "反贼": 1.0, "内奸": -0.2},
    "内奸": {"主公": 0.25, "忠臣": -0.15, "反贼": -0.35, "内奸": -0.5},
}
# 选将本身透露的倾向：正数偏反贼，负数偏忠臣。只是一点点先入为主
LEAN = {
    "张飞": 0.8, "马超": 0.6, "吕布": 0.6, "黄盖": 0.7, "甘宁": 0.5, "许褚": 0.5, "黄忠": 0.6, "典韦": 0.6, "太史慈": 0.5, "魏延": 0.5,
    "张辽": 0.4, "貂蝉": 0.4, "贾诩": 0.6, "袁绍": 0.5, "颜良文丑": 0.5, "庞德": 0.5, "凌统": 0.3, "朱桓": 0.4, "谋朱然": 0.3, "董白": 0.3,
    "徐晃": 0.2, "吕蒙": 0.0, "周瑜": 0.1, "关羽": 0.2, "赵云": 0.0, "周处": 0.4, "公孙瓒": 0.2, "程普": 0.4, "徐庶": 0.0,
    "华佗": -0.7, "孙尚香": -0.4, "大乔": -0.2, "郭嘉": -0.3, "荀彧": -0.4, "刘备": -0.3, "诸葛亮": -0.2, "步练师": -0.4, "向宠": -0.4,
    "伊籍": -0.4, "顾雍": -0.3, "虞翻": -0.2, "曹叡": -0.2, "李典": -0.2, "华雄": -0.1, "羊祜": -0.2, "庞统": -0.2, "小乔": -0.3,
}


def insight(deep):
    """推理的旋钮换算成“看透几分”：0.3 以下只看表面，0.7 以上全看透。"""
    return max(0.0, min(1.0, (deep - 0.3) / 0.4))


def lean(general):
    if not general:
        return 0.0
    return LEAN.get(general, LEAN.get(general[1:] if general[0] in "界谋" else general, 0.0))


def posterior(score, quota):
    """score 是 {座位: {身份: 对数得分}}，quota 是 {身份: 剩几个名额}。返回每个座位是各身份的概率。

    等于把所有合法的身份排法列一遍再按得分加权，只是用动态规划算，不用真列出来。
    """
    seats = sorted(score)
    n = len(seats)
    if not n:
        return {}
    left = tuple(quota.get(r, 0) for r in ROLES)
    if sum(left) != n:          # 名额对不上（例如有人中途改过身份），退回到各看各的
        out = {}
        for s in seats:
            top = max(score[s].values())
            w = {r: math.exp(score[s][r] - top) for r in ROLES}
            t = sum(w.values())
            out[s] = {r: w[r] / t for r in ROLES}
        return out
    gain = []
    for s in seats:
        top = max(score[s].values())
        gain.append([math.exp(max(-30.0, score[s][r] - top)) for r in ROLES])

    def step(table, g):
        new = {}
        for used, w in table.items():
            for i in range(3):
                if used[i] < left[i]:
                    key = used[:i] + (used[i] + 1,) + used[i + 1:]
                    new[key] = new.get(key, 0.0) + w * g[i]
        return new
    front = [{(0, 0, 0): 1.0}]
    for g in gain:
        front.append(step(front[-1], g))
    back = [{(0, 0, 0): 1.0}]
    for g in reversed(gain):
        back.append(step(back[-1], g))
    back.reverse()
    out = {}
    for k, s in enumerate(seats):
        w = [0.0, 0.0, 0.0]
        for used, x in front[k].items():
            for i in range(3):
                rest = tuple(left[j] - used[j] - (j == i) for j in range(3))
                y = back[k + 1].get(rest)
                if y:
                    w[i] += x * gain[k][i] * y
        t = sum(w) or 1.0
        out[s] = {r: w[i] / t for i, r in enumerate(ROLES)}
    return out


class Watcher:
    """公开行为的流水账。每一笔都记下“当时大家怎么看这个目标”，事后翻账才不会马后炮。"""

    def __init__(self):
        self.acts, self.turns = [], []
        self.score = {}             # 旁观者眼里每个人的得分
        self.kind = {}              # 对主公示好的累计，封顶用
        self.shut = ()              # 这两个座位之间正在结算的事不代表当事人的意愿（例如被离间）
        self.cache = None

    def _score(self, g, p):
        if p.seat not in self.score:
            self.score[p.seat] = {r: 0.0 for r in ROLES}
        return self.score[p.seat]

    def reads(self, g):
        """旁观者此刻怎么看每个没翻牌的人。只用公开信息。"""
        if g.mode != "identity":
            return {}
        key = [(p.revealed, p.general) for p in g.players]      # 有人翻了身份或亮了武将，旧结论就作废
        if self.cache is None or self.cache[0] != key:
            score = {}
            for p in g.players:
                if not p.revealed:
                    x = lean(p.general) * 0.3
                    base = self._score(g, p)
                    score[p.seat] = {"忠臣": base["忠臣"] - x, "反贼": base["反贼"] + x, "内奸": base["内奸"]}
            total = {r: sum(p.role == r for p in g.players) for r in ROLES}
            for p in g.players:
                if p.revealed and p.role in total:
                    total[p.role] -= 1
            self.cache = (key, posterior(score, total))
        return self.cache[1]

    def look(self, g, q):
        if q.revealed:
            return {q.role: 1.0}
        return {r: round(x, 2) for r, x in self.reads(g)[q.seat].items()}

    def act(self, g, a, b, h=0, k=0, say=0, claim=None, force=False, face=None, deep=None):
        if g.mode != "identity" or (a and a.seat in self.shut and b.seat in self.shut and not force) or a is None or (a is b and not claim):
            return
        row = {"n": len(g.events), "round": g.round, "turn": g.turn_no, "from": a.seat, "to": b.seat,
               "h": round(h, 2), "k": round(k, 2), "read": self.look(g, b)}
        if face is not None:
            row.update(face=face, deep=deep)
        if say:
            row["say"] = say
        if claim:
            row["claim"] = claim
        if force:
            row["forced"] = True
        self.acts.append(row)
        if not a.revealed:
            weigh(self._score(g, a), row, self.kind)
        self.cache = None

    def turn(self, g, p, played, gone=0):
        """一个回合结束：他有机会动手的话，记一笔动没动过主公。"""
        if g.mode != "identity" or not p.alive or not g.round:
            return
        lord = next((q.seat for q in g.players if q.is_lord), None)
        mine = [x for x in self.acts if x["turn"] == g.turn_no and x["from"] == p.seat]
        near = bool(lord) and p.seat != lord and g.in_range(p, g.P(lord))
        row = {"round": g.round, "seat": p.seat, "played": bool(played), "acted": any(x["h"] or x["k"] for x in mine),
               "hit_lord": any(x["h"] and x["to"] == lord for x in mine),
               "swung": near and any(x["h"] >= 0.8 and x["to"] != lord for x in mine),       # 够得着主公，却把刀砍向别人
               "dropped": gone if near else 0}                                                  # 够得着主公，却把【杀】弃了
        self.turns.append(row)
        if not p.revealed:
            idle(self._score(g, p), row)
            self.cache = None


def weigh(score, act, kinds, trust=0.5, cap=1.5, see=0.6):
    """把一个动作记到动手的人头上。kinds 累计他对主公的示好：好话说多了不值钱，所以封顶。"""
    read = act["read"]
    want = {r: sum(p * SIDE[r].get(x, 0.0) for x, p in read.items()) for r in ROLES}
    if act.get("claim"):
        if act["claim"] in ROLES:
            score[act["claim"]] += 0.35 * trust
        return
    if act.get("say"):
        for r in ROLES:
            score[r] += 0.3 * trust * act["say"] * want[r]
        return
    if act["h"]:
        for r in ROLES:
            score[r] -= 0.95 * act["h"] * want[r]
    if act["k"]:
        amount = act["k"] if "face" not in act else act["face"] * (1 - insight(see)) + act["deep"] * insight(see)
        if "主公" in read:
            old = kinds.get(act["from"], 0.0)
            kinds[act["from"]] = old + amount
            amount = cap * (math.tanh((old + amount) / cap) - math.tanh(old / cap))
        for r in ROLES:
            score[r] += 0.8 * amount * want[r]


def idle(score, turn, faith=1.0, see=0.6):
    """有机会出牌却没碰主公，反贼的可能性小一点。

    只看表面的人：没打主公就是好人。想得深的人会问他有没有机会：第一轮不算数，2、3 号位先藏着很正常，
    手里没刀更怪不着他；够得着主公却把【杀】弃掉，或者拿刀去砍别人，才说明问题。
    """
    if not turn["played"] or turn["hit_lord"]:
        return
    first = turn["round"] <= 1
    face = 0.05 if first else 0.16
    chance = 0.3 if turn.get("dropped") else 0.2 if turn.get("swung") else 0.03
    if first:
        chance *= 0.15 if turn["seat"] in (2, 3) else 0.4
    n = insight(see)
    score["反贼"] -= faith * (face * (1 - n) + chance * n)
    if not turn["acted"] and not first:
        score["内奸"] += 0.08 * faith


def steady(*parts):
    """同一局里固定、换一局就变的随机数，0 到 1。"""
    text = "|".join(map(str, parts))
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF


def infer(view, style):
    """从某个座位的视野出发，推断每个人是各身份的概率。返回 {座位: {身份: 概率}}。"""
    me = view["me"]["seat"]
    players = {p["seat"]: p for p in view["players"]}
    deep, doubt = style["推理"], style["多疑"]
    old = view["me"].get("experience") or {}
    known = {s: p["role"] for s, p in players.items() if p["role"]}
    score, kinds, faith = {}, {}, {}
    for s, p in players.items():
        if s in known:
            continue
        x = lean(p["general"]) * 0.45 * deep
        score[s] = {"忠臣": -x, "反贼": x, "内奸": 0.0}
        past = old.get(p["name"]) or {}
        # 一起打过牌、知道他当反贼时爱装忠臣，就少信他几分
        faith[s] = 1.0 - 0.6 * (past.get("装忠", 0) / max(1, past.get("反贼", 0))) if past.get("反贼") else 1.0
        for r in ROLES:         # 想得越浅，越容易凭感觉看走眼
            score[s][r] += (steady("看走眼", view["me"]["name"], p["name"], p["general"], r) - 0.5) * 1.6 * (1.0 - deep)
    trust = max(0.0, 1.0 - doubt)
    stiff = 0.7 * style.get("固执", 0.2)
    for a in view.get("acts") or legacy_acts(view):
        s = a["from"]
        if s not in score:
            continue
        if deep < 0.35 and a.get("forced"):
            continue            # 想得浅的人看不出“明明可以认输”这层意思
        was = dict(score[s])
        weigh(score[s], a, kinds, trust, (0.6 + 1.4 * trust) * faith[s], deep)
        first = was["忠臣"] - was["反贼"]
        turned = score[s]["忠臣"] - score[s]["反贼"] - first
        if abs(first) > 0.5 and first * turned < 0:         # 和已有的印象对着干的证据，越固执越听不进去
            for r in ROLES:
                score[s][r] = was[r] + (score[s][r] - was[r]) * (1.0 - stiff)
    for t in view.get("turns", ()):
        if t["seat"] in score:
            idle(score[t["seat"]], t, faith[t["seat"]] * (0.4 + trust), deep)
    for h in view["me"].get("hunches") or ():
        if h["about"] in score:         # 直觉会过期，越久越淡
            score[h["about"]][h["lean"]] += h["strength"] * max(0.3, 1.0 - 0.15 * (view["round"] - h["round"]))
    left = dict(view["role_left"])
    if view["me"]["alive"] and view["me"]["role"] in left:
        left[view["me"]["role"]] -= 1
    out = posterior(score, left if deep >= 0.35 else {})
    herd, crowd = 0.9 * max(0.0, style.get("从众", 0.3) - 0.3), view.get("public_read") or {}
    if herd:                            # 耳根子软的人，大家怎么看他就怎么看
        for s in out:
            if str(s) in crowd:
                out[s] = {r: (1 - herd) * out[s][r] + herd * crowd[str(s)].get(r, 0.0) for r in ROLES}
    for s, r in known.items():
        out[s] = {r: 1.0}
    out.pop(me, None)
    return out


def legacy_acts(view):
    """视野里没有流水账时（旧程序生成的视野），用行为账凑合。"""
    role = {p["seat"]: p["role"] for p in view["players"]}
    return [{"from": r["from"], "to": r["to"], "h": r["hostile"], "k": r["friendly"], "read": {role[r["to"]]: 1.0}}
            for r in view.get("ledger", ()) if role.get(r["to"]) in SIDE]


__all__ = ["ROLES", "SIDE", "Watcher", "infer", "insight", "lean", "posterior", "steady"]
