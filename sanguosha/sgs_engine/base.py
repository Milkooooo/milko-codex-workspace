"""底层：随机数、玩家、提问单、牌的移动、战报。所有牌只有 Base._place 能挪动。"""
import hashlib

from .cards import MINUS_HORSES, PLUS_HORSES, SHA, SLOT_TEXT, WEAPONS, build_deck, slot_of
from .generals import AUTO_SKILLS, GENERALS, LOCKED, short
from .reason import Watcher

ALL = "all"          # 所有人都看得到
BLACK_WHITE = {"♠": "black", "♣": "black", "♥": "red", "♦": "red"}
COLOR_TEXT = {"red": "红色", "black": "黑色", None: "无色"}


class GameOver(Exception):
    def __init__(self, winners, reason):
        Exception.__init__(self, reason)
        self.winners, self.reason = winners, reason


class Rng:
    """自带的随机数，同一个种子在任何机器、任何 Python 版本上结果都一样。"""

    def __init__(self, seed):
        self.seed, self.n = str(seed), 0

    def below(self, k):
        limit = (1 << 64) - (1 << 64) % k
        while True:
            h = hashlib.sha256(("%s|%d" % (self.seed, self.n)).encode("utf-8")).digest()
            self.n += 1
            v = int.from_bytes(h[:8], "big")
            if v < limit:
                return v % k

    def shuffle(self, items):
        for i in range(len(items) - 1, 0, -1):
            j = self.below(i + 1)
            items[i], items[j] = items[j], items[i]

    def pick(self, items):
        return items[self.below(len(items))]


class Player:
    def __init__(self, seat, name):
        self.seat, self.name = seat, name
        self.role = self.general = self.kingdom = self.gender = None
        self.hp = self.max_hp = 0
        self.skills = []
        self.hand, self.equip, self.judge = [], {}, []   # judge 里是 [牌, 当作什么]
        self.alive, self.flipped, self.chained, self.revealed = True, False, False, False
        self.auto = True
        self.buried = False         # 阵亡且牌已清理完
        self.used_limit = set()     # 已发动的限定技
        self.t = {}                 # 本回合标记
        self.marks = {}             # 跨回合的标记
        self.pile = {}              # 武将牌上的牌：名目 -> [牌]

    @property
    def is_lord(self):
        return self.role == "主公"

    @property
    def lost(self):
        return max(0, self.max_hp - self.hp)


class Use:
    """一次用牌：可能是实体牌，也可能是用别的牌转化出来的。"""

    def __init__(self, name, subs=(), skill=None, user=None):
        self.name, self.subs, self.skill, self.user = name, list(subs), skill, user
        colors = {c.color for c in self.subs}
        self.suit = self.subs[0].suit if len(self.subs) == 1 else None
        self.color = colors.pop() if len(colors) == 1 else None
        self.no_wuxie = self.no_reply = self.no_dodge = False   # 不能被无懈 / 不能被响应 / 不能出闪
        self.void = ()          # 对哪些座位无效
        self.dealt = 0          # 已经造成的伤害

    @property
    def is_sha(self):
        return self.name in SHA

    @property
    def nature(self):
        return {"火杀": "火焰", "雷杀": "雷电", "火攻": "火焰", "闪电": "雷电"}.get(self.name)

    @property
    def text(self):
        if self.skill is None and len(self.subs) == 1 and self.subs[0].name == self.name:
            return self.subs[0].text
        if not self.subs:
            return "【%s】" % self.name
        return "%s 当【%s】" % ("、".join(c.text for c in self.subs), self.name)


def opt(oid, label, cards=None, cmin=1, cmax=None, targets=None, tmin=1, tmax=None, **extra):
    """一个可选项。cards/targets 给出允许选的范围和数量。"""
    o = {"id": oid, "label": label}
    if cards is not None:
        o["cards"] = {"from": list(cards), "min": cmin, "max": cmin if cmax is None else cmax}
    if targets is not None:
        o["targets"] = {"from": list(targets), "min": tmin, "max": tmin if tmax is None else tmax}
    o.update(extra)
    return o


PASS = opt("pass", "不出 / 不发动")


class Req:
    """一张提问单：只问一个座位，列出它此刻全部合法的选择。"""

    def __init__(self, seat, kind, prompt, options, check=None, **context):
        self.seat, self.kind, self.prompt = seat, kind, prompt
        self.options, self.check, self.context = options, check, context

    def to_dict(self):
        return {"seat": self.seat, "kind": self.kind, "prompt": self.prompt,
                "options": self.options, "context": self.context}

    def normalize(self, ans):
        """检查回答是否合法。返回 (整理后的回答, 错误说明)。"""
        if isinstance(ans, str):
            ans = {"choice": ans}
        if not isinstance(ans, dict) or "choice" not in ans:
            return None, "回答里要有 choice"
        extra = set(ans) - {"choice", "cards", "targets", "bottom"}
        if extra:
            return None, "看不懂的字段：%s" % "、".join(sorted(map(str, extra)))
        o = next((x for x in self.options if x["id"] == ans["choice"]), None)
        if o is None:
            return None, "没有这个选项：%s。可选：%s" % (ans["choice"], "、".join(x["id"] for x in self.options))
        out = {"choice": o["id"]}
        for key, word in (("cards", "牌"), ("targets", "目标")):
            got, spec = ans.get(key), o.get(key)
            if spec is None:
                if got:
                    return None, "“%s”不需要选%s" % (o["label"], word)
                continue
            if not got and len(spec["from"]) == spec["min"]:
                got = list(spec["from"])       # 只有唯一选法时可以省略
            got = list(got or [])
            if any(isinstance(x, bool) or not isinstance(x, int) for x in got):
                return None, "%s要用编号" % word
            if len(set(got)) != len(got):
                return None, "%s重复了" % word
            bad = [x for x in got if x not in spec["from"]]
            if bad:
                return None, "%s %s 不能选。可选：%s" % (word, bad, spec["from"])
            if not spec["min"] <= len(got) <= spec["max"]:
                return None, "“%s”要选 %d 到 %d 个%s，现在选了 %d 个" % (
                    o["label"], spec["min"], spec["max"], word, len(got))
            out[key] = got
        if o.get("arrange"):
            every, top = o["arrange"], out.get("cards", [])
            bottom = ans.get("bottom")
            if bottom is None:
                bottom = [x for x in every if x not in top]
            if not isinstance(bottom, list) or sorted(top + bottom) != sorted(every):
                return None, "cards 是放回牌堆顶的顺序，bottom 是放到牌堆底的顺序，合起来要正好是这几张：%s" % every
            out["bottom"] = bottom
        elif ans.get("bottom"):
            return None, "这一步用不到 bottom"
        if self.check:
            err = self.check(out)
            if err:
                return None, err
        return out, None


class Base:
    def __init__(self, config):
        self.cfg = config
        self.rng = Rng(config["seed"])
        self.players = [Player(i + 1, n) for i, n in enumerate(config["players"])]
        for p in self.players:
            p.auto = config.get("auto", True)
        self.cards = {c.id: c for c in build_deck(config.get("junzheng", True), config.get("card_counts"))}
        self.deck = list(self.cards.values())          # 末尾是牌堆顶
        self.loc = {c.id: ("deck", None) for c in self.deck}
        self.discard, self.process = [], []
        self.locked = {}              # 编号 -> 座位：这张手牌不能使用、打出、弃置（黠慧）
        self.lianzhu = None           # 正在传的连诛牌：(编号, 董白的座位)
        self.suits_gone = set()       # 本回合进入弃牌堆的花色
        self.known = {}               # 手牌里被别人知道的牌：编号 -> 知道的座位
        self.events, self.step = [], 0
        self.round, self.turn_no = 0, 0
        self.turn_player, self.phase = None, "准备开局"
        self.over = None
        self.ledger = {}              # (甲, 乙) -> [公开敌意, 公开善意]
        self.watch = Watcher()        # 公开行为的流水账，只记大家都看得到的事
        self.bolts = {}               # 闪电的牌编号 -> 是谁挂的
        self.hunches = {}             # 座位 -> 外面替他补的直觉，只有本人看得到
        self.stats = {p.seat: {"造成伤害": 0, "受到伤害": 0, "回复": 0, "出杀": {}, "击杀": []} for p in self.players}

    # ---------- 查询 ----------
    def P(self, seat):
        return self.players[seat - 1]

    def alive(self):
        return [p for p in self.players if p.alive]

    def order(self, start, include=True):
        """从 start 开始按座次排列的存活角色。"""
        i, n = start.seat - 1, len(self.players)
        ring = [self.players[(i + k) % n] for k in range(n)]
        return [p for p in ring if p.alive and (include or p is not start)]

    def has(self, p, skill):
        """锁定技以外的技能会被封住（铁骑、义绝、厉勇）。"""
        return skill in p.skills and not (p.t.get("封技") and skill not in LOCKED)

    def free(self, p):
        """能使用、打出的手牌。"""
        return [] if p.t.get("禁手牌") else [c for c in p.hand if c.id not in self.locked]

    def mine(self, p):
        """能弃置的手牌和装备。"""
        return [c for c in p.hand if c.id not in self.locked] + list(p.equip.values())

    def armor(self, p):
        if "armor" in p.equip:
            return p.equip["armor"].name
        return "八卦阵" if self.has(p, "八阵") else None

    def weapon(self, p, without=()):
        c = p.equip.get("weapon")
        return c.name if c and c.id not in without else None

    def attack_range(self, p, without=()):
        return WEAPONS.get(self.weapon(p, without), 1)

    def distance(self, a, b, without=()):
        if a is b:
            return 0
        ring = self.alive()
        if a not in ring or b not in ring:
            return 99
        gap = abs(ring.index(a) - ring.index(b))
        d = min(gap, len(ring) - gap)
        if "plus" in b.equip:
            d += 1
        if "minus" in a.equip and a.equip["minus"].id not in without:
            d -= 1
        d -= self.has(a, "马术") + self.has(a, "义从")
        if b.hp <= 2 and self.has(b, "义从"):
            d += 1
        return max(1, d)

    def in_range(self, a, b, without=()):
        return a is not b and self.distance(a, b, without) <= self.attack_range(a, without)

    def hand_limit(self, p):
        n = max(0, p.max_hp if self.has(p, "英姿·界") else p.hp)
        n += p.marks.get("上限", 0) + p.t.get("上限", 0)
        n -= sum(1 for q in self.alive() if q is not p and self.has(q, "乡害"))
        if p.is_lord and self.has(p, "血裔"):
            n += 2 * sum(1 for q in self.alive() if q is not p and q.kingdom == "群")
        return max(0, n)

    def counted(self, p):
        """算进手牌上限的手牌。"""
        skip = set(p.t.get("免计", ()))
        return [c for c in p.hand if c.id not in skip and not (c.color == "black" and self.has(p, "黠慧"))]

    def all_cards(self, p):
        return p.hand + list(p.equip.values())

    # ---------- 战报 ----------
    def emit(self, kind, public, private=None, full=None, **data):
        """public 所有人可见；private 是 {座位: 只给他看的版本}；full 只在赛后复盘出现。"""
        private = {str(k): v for k, v in (private or {}).items()}
        self.events.append({"n": len(self.events) + 1, "step": self.step, "type": kind, "text": public,
                            "private": private, "full": full or public, "data": data})

    def mark(self, a, b, hostile=0, kind=0, **depth):
        """公开行为账：谁对谁做过敌对或帮忙的事。只记所有人都看得到的行为。

        depth 可以带 face / deep：同一件好事，只看表面值多少、想深一层值多少。
        """
        if a is None or a is b:
            return
        row = self.ledger.setdefault((a.seat, b.seat), [0, 0])
        row[0] += hostile
        row[1] += kind
        self.watch.act(self, a, b, h=hostile, k=kind, **depth)

    def talk(self, p, d):
        """公开表态：d 里可以有 text（原话）、claim（自称身份）、doubt / trust（怀疑 / 相信哪些座位）。"""
        bits = ["自称" + d["claim"]] if d.get("claim") else []
        bits += ["%s %s" % (w, "、".join(self.P(s).name for s in d[k])) for k, w in (("doubt", "怀疑"), ("trust", "相信")) if d.get(k)]
        if d.get("why"):
            bits.append("理由：" + d["why"])
        text = "%s 说：“%s”" % (p.name, d["text"]) if d.get("text") else "%s 公开表态" % p.name
        self.emit("发言", text + ("（%s）" % "；".join(bits) if d.get("text") and bits else "：" + "；".join(bits) if bits else ""), seat=p.seat)
        if d.get("claim"):
            self.watch.act(self, p, p, claim=d["claim"])
        for k, v in (("doubt", -1), ("trust", 1)):
            for s in d.get(k, ()):
                self.watch.act(self, p, self.P(s), say=v)

    # ---------- 牌的移动 ----------
    def _place(self, c, zone, p=None, as_name=None, bottom=False):
        oz, seat = self.loc[c.id]
        if oz == "hand":
            self.P(seat).hand.remove(c)
            self.known.pop(c.id, None)
            self.locked.pop(c.id, None)
        elif oz == "equip":
            del self.P(seat).equip[slot_of(c.name)]
        elif oz == "judge":
            self.P(seat).judge = [x for x in self.P(seat).judge if x[0] is not c]
        elif oz == "pile":
            q = self.P(seat)
            q.pile = {k: [x for x in v if x is not c] for k, v in q.pile.items() if v != [c]}
        else:
            {"deck": self.deck, "discard": self.discard, "process": self.process}[oz].remove(c)
        if zone == "hand":
            p.hand.append(c)
        elif zone == "equip":
            assert slot_of(c.name) not in p.equip
            p.equip[slot_of(c.name)] = c
        elif zone == "judge":
            p.judge.append([c, as_name or c.name])
        elif zone == "pile":
            p.pile.setdefault(as_name, []).append(c)
        elif zone == "deck" and bottom:
            self.deck.insert(0, c)
        else:
            {"deck": self.deck, "discard": self.discard, "process": self.process}[zone].append(c)
        if zone == "discard":
            self.suits_gone.add(c.suit)
        self.loc[c.id] = (zone, p.seat if p else None)

    def move(self, cards, zone, p=None, seen=ALL, as_name=None, how=None):
        """挪牌并处理“失去牌时”的技能。seen 是看得到这些牌的座位，ALL 表示公开。

        how 说明原因：一次用牌（使用或打出）、"弃"（弃置）、"摸牌"（摸牌阶段）、"开局"，其他不用写。
        """
        cards = list(cards)
        lost_hand, lost_equip, lost = [], [], {}
        for c in cards:
            oz, seat = self.loc[c.id]
            if oz in ("hand", "equip"):
                lost.setdefault(seat, ([], []))[oz == "equip"].append(c)
            if oz == "hand":
                q = self.P(seat)
                if q not in lost_hand:
                    lost_hand.append(q)
                if seen != ALL:     # 旁人不知道少的是哪张，原先记住的牌也不能再确定
                    for x in q.hand:
                        if x.id in self.known:
                            self.known[x.id] &= set(seen)
            elif oz == "equip":
                lost_equip.append((self.P(seat), c))
        for c in cards:
            self._place(c, zone, p, as_name)
            if zone == "hand":
                seats = {q.seat for q in self.players} if seen == ALL else set(seen)
                self.known[c.id] = seats - {p.seat}
        for q, c in lost_equip:
            if q.alive and c.name == "白银狮子" and 0 < q.hp < q.max_hp:
                self.heal(q, 1, "【白银狮子】离场")
            if q.alive and self.has(q, "枭姬"):
                if (yield from self.may(q, "枭姬", "失去了【%s】，是否摸两张牌？" % c.name)):
                    yield from self.draw(q, 2, "枭姬")
        for q in lost_hand:
            if q.alive and not q.hand and self.has(q, "连营"):
                if (yield from self.may(q, "连营", "失去了最后一张手牌，是否摸一张？")):
                    yield from self.draw(q, 1, "连营")
        yield from self.after_move(cards, zone, p, how, [(self.P(s), a, b) for s, (a, b) in lost.items()])

    def after_move(self, cards, zone, p, how, lost):
        """给新技能留的口子，见 skills.py。"""
        return
        yield

    def top(self, n):
        """从牌堆顶拿 n 张的引用（不移动），不够就洗弃牌堆。"""
        if len(self.deck) < n and self.discard:
            old = list(self.discard)
            self.rng.shuffle(old)
            for c in old:
                self._place(c, "deck", bottom=True)
            self.emit("洗牌", "牌堆不够了，弃牌堆 %d 张重新洗入牌堆" % len(old))
        if len(self.deck) < n:
            raise GameOver([], "牌堆和弃牌堆都摸空了，平局")
        return self.deck[-n:][::-1] if n else []

    def draw(self, p, n, why="", how=None):
        if n <= 0 or not p.alive:
            return []
        cards = self.top(n)
        tail = "（%s）" % why if why else ""
        names = "、".join("%s(%d)" % (c.text, c.id) for c in cards)
        self.emit("摸牌", "%s 摸了 %d 张牌%s" % (p.name, n, tail),
                  {p.seat: "你摸了 %d 张牌%s：%s" % (n, tail, names)},
                  "%s 摸了 %d 张牌%s：%s" % (p.name, n, tail, names), seat=p.seat, count=n)
        yield from self.move(cards, "hand", p, seen={p.seat}, how=how)
        return cards

    def drop(self, p, cards, why=""):
        """公开弃置。"""
        cards = list(cards)
        if not cards:
            return
        self.emit("弃牌", "%s 弃置了 %s%s" % (p.name, "、".join(c.text for c in cards), "（%s）" % why if why else ""),
                  seat=p.seat, cards=[c.id for c in cards])
        yield from self.move(cards, "discard", how="弃")

    def cleanup(self, use):
        """结算完还留在处理区的牌进弃牌堆。"""
        for c in use.subs:
            if self.loc[c.id][0] == "process":
                self._place(c, "discard")

    def heal(self, p, n, why="", src=None):
        n = min(n, p.max_hp - p.hp)
        if n <= 0 or not p.alive:
            return
        p.hp += n
        self.stats[(src or p).seat]["回复"] += n
        self.emit("回复", "%s 回复 %d 点体力，现在 %d/%d%s" % (p.name, n, p.hp, p.max_hp, "（%s）" % why if why else ""),
                  seat=p.seat, n=n, hp=p.hp)

    # ---------- 提问 ----------
    def may(self, p, skill, prompt, **ctx):
        """问要不要发动某个技能或装备效果。"""
        if skill in AUTO_SKILLS and p.auto:
            return True
        a = yield Req(p.seat, "yesno", "%s：%s" % (short(skill), prompt),
                      [opt("yes", "发动" + short(skill)), PASS], skill=skill, **ctx)
        return a["choice"] == "yes"

    def ask_target(self, p, why, prompt, seats, optional=True, **ctx):
        if not seats:
            return None
        if not optional and len(seats) == 1:
            return self.P(seats[0])
        options = [opt("ok", "选择目标", targets=seats)] + ([PASS] if optional else [])
        a = yield Req(p.seat, "target", prompt, options, skill=why, **ctx)
        return self.P(a["targets"][0]) if a["choice"] == "ok" else None

    def ask_cards(self, p, why, prompt, cards, lo, hi=None, optional=False, **ctx):
        hi = lo if hi is None else hi
        ids = [c.id for c in cards]
        if not optional and len(ids) <= lo:
            return list(cards)          # 没得选，不用问
        options = [opt("ok", "选牌", cards=ids, cmin=lo, cmax=min(hi, len(ids)))] + ([PASS] if optional else [])
        a = yield Req(p.seat, "cards", prompt, options, skill=why, **ctx)
        return [self.cards[i] for i in a["cards"]] if a["choice"] == "ok" else None

    def pick_from(self, p, q, why, zones="he", optional=False, act="拿"):
        """p 从 q 的区域里挑一张：手牌只能盲抽，装备和判定区看得见。返回 (牌, 是否来自手牌)。act="弃" 表示要弃置它。"""
        options = []
        if "h" in zones and q.hand:
            options.append(opt("hand", "随机抽一张手牌（共 %d 张）" % len(q.hand)))
        if "e" in zones:
            options += [opt("card:%d" % c.id, "%s %s" % (SLOT_TEXT[s], c.text)) for s, c in sorted(q.equip.items())
                        if not (act == "弃" and s == "armor" and p is not q and self.has(q, "奇才·界"))]
        if "j" in zones:
            options += [opt("card:%d" % c.id, "判定区 %s" % n) for c, n in q.judge]
        if not options:
            return None, False
        if len(options) == 1 and not optional:
            choice = options[0]["id"]
        else:
            a = yield Req(p.seat, "pick", "%s：选择 %s 的一张牌" % (short(why), q.name), options + ([PASS] if optional else []),
                          skill=why, target=q.seat)
            choice = a["choice"]
        if choice == "pass":
            return None, False
        if choice == "hand":
            return self.rng.pick(sorted(q.hand, key=lambda c: c.id)), True
        return self.cards[int(choice[5:])], False

    def gain(self, p, q, c, from_hand, why):
        """p 获得 q 的一张牌。从手牌拿的只有两人知道是什么。"""
        if from_hand:
            text = "%s 获得了 %s 的一张手牌（%s）" % (p.name, q.name, why)
            who = "%s(%d)" % (c.text, c.id)
            self.emit("获得", text, {p.seat: "你从 %s 手里拿到 %s（%s）" % (q.name, who, why),
                                   q.seat: "你的 %s 被 %s 拿走了（%s）" % (who, p.name, why)},
                      "%s 从 %s 手里拿到 %s（%s）" % (p.name, q.name, who, why), seat=p.seat, source=q.seat)
            yield from self.move([c], "hand", p, seen={p.seat, q.seat})
        else:
            self.emit("获得", "%s 获得了 %s 的 %s（%s）" % (p.name, q.name, c.text, why), seat=p.seat, source=q.seat)
            yield from self.move([c], "hand", p)

    # ---------- 自检 ----------
    def audit(self):
        """牌张守恒：每张牌必须正好在一个地方。返回问题列表。"""
        seen = []
        zones = [("deck", None, self.deck), ("discard", None, self.discard), ("process", None, self.process)]
        for p in self.players:
            zones += [("hand", p.seat, p.hand), ("equip", p.seat, list(p.equip.values())),
                      ("judge", p.seat, [x[0] for x in p.judge])]
            zones += [("pile", p.seat, v) for v in p.pile.values()]
        bad = []
        for zone, seat, items in zones:
            for c in items:
                seen.append(c.id)
                if self.loc[c.id] != (zone, seat):
                    bad.append("%s 位置登记不符" % c.text)
        if sorted(seen) != sorted(self.cards):
            bad.append("牌数不对：场上 %d 张，应有 %d 张" % (len(seen), len(self.cards)))
        for p in self.players:
            if p.alive and p.hp > p.max_hp:
                bad.append("%s 体力超上限" % p.name)
            if p.alive and p.general and p.max_hp <= 0:
                bad.append("%s 体力上限到 0 还活着" % p.name)
            if p.buried and (p.hand or p.equip or p.judge or p.pile):
                bad.append("%s 阵亡后还有牌" % p.name)
        return bad


__all__ = ["ALL", "Base", "COLOR_TEXT", "GENERALS", "GameOver", "MINUS_HORSES", "PASS", "PLUS_HORSES", "Player",
           "Req", "Rng", "Use", "opt"]
