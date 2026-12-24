"""牌局流程与全部结算。每次需要有人拿主意就 yield 一张 Req，外面把回答送回来再继续。"""
from .base import ALL, PASS, Base, GameOver, Req, Rng, Use, opt
from .cards import DELAYED, INSTANT, RANK_TEXT, SHA, SUITS, WEAPONS, slot_of
from .generals import GENERALS, LORD_SKILLS, STANDARD, person, short
from .skills import NEW_CONVERT, NEW_FN, Skills

ROLE_SETS = {   # 主公、忠臣、反贼、内奸
    2: (1, 0, 1, 0), 3: (1, 0, 1, 1), 4: (1, 1, 1, 1), 5: (1, 1, 2, 1), 6: (1, 1, 3, 1), 7: (1, 2, 3, 1),
    8: (1, 2, 4, 1), 9: (1, 3, 4, 1), 10: (1, 3, 4, 2),
}
ROLE_NAMES = ("主公", "忠臣", "反贼", "内奸")
# 出牌阶段的转化：技能 -> 当作什么牌
CONVERT = {"武圣": "杀", "龙胆": "杀", "丈八蛇矛": "杀", "激将": "杀", "奇袭": "过河拆桥", "国色": "乐不思蜀",
           "断粮": "兵粮寸断", "火计": "火攻", "连环": "铁索连环", "乱击": "万箭齐发", **NEW_CONVERT}


def arrange(cfg):
    """定座次和身份。主公永远坐 1 号位先出牌。返回 [(名字, 身份)]。"""
    rng = Rng(cfg["seed"] + "|座次")
    names = list(cfg["players"])
    if cfg.get("mode") == "2v2":
        teams = cfg.get("teams")
        if not teams:
            rng.shuffle(names)
            teams = [names[:2], names[2:]]
        else:
            teams = [list(t) for t in teams]
            if cfg.get("random_seats", True):
                rng.shuffle(teams)
                for t in teams:
                    rng.shuffle(t)
        a, b = teams
        return [(a[0], "甲队"), (b[0], "乙队"), (b[1], "乙队"), (a[1], "甲队")]
    if cfg.get("mode") == "doudizhu":
        lord = cfg.get("landlord")
        if lord is None:
            lord = rng.pick(names)
        rest = [n for n in names if n != lord]
        if cfg.get("random_seats", True):
            rng.shuffle(rest)
        return [(lord, "地主")] + [(n, "农民") for n in rest]
    if cfg.get("random_seats", True):
        rng.shuffle(names)
    counts = cfg.get("roles") or ROLE_SETS[len(names)]
    bag = [r for r, n in zip(ROLE_NAMES, counts) for _ in range(n)]
    fixed = dict(cfg.get("fixed_roles") or {})
    for r in fixed.values():
        bag.remove(r)
    rng.shuffle(bag)
    pairs = [(n, fixed[n] if n in fixed else bag.pop()) for n in names]
    i = next(k for k, x in enumerate(pairs) if x[1] == "主公")
    return pairs[i:] + pairs[:i]


class Engine(Skills, Base):
    def __init__(self, cfg):
        pairs = arrange(cfg)
        Base.__init__(self, dict(cfg, players=[n for n, _ in pairs]))
        self.mode = cfg.get("mode", "identity")
        for p, (_, role) in zip(self.players, pairs):
            p.role = role
            p.revealed = self.mode != "identity" or role == "主公"
        self.share = cfg.get("share_hands", self.mode == "2v2")     # 队友能不能互看手牌
        self.extra = []         # 等着执行的额外回合
        self.draft = {}         # 座位 -> 候选武将（只给本人看）
        self.picked = {}        # 选了但还没亮的武将

    # ================= 总流程 =================
    def run(self):
        try:
            yield from self.setup()
            p = self.players[0]
            self.round = 1
            while True:
                yield from self.turn(p)
                while self.extra:
                    q = self.extra.pop(0)
                    if q.alive:
                        self.emit("回合", "%s 获得一个额外的回合" % q.name, seat=q.seat)
                        yield from self.turn(q)
                q = self.order(p, include=False)[0]
                if q.seat <= p.seat:
                    self.round += 1
                p = q
        except GameOver as e:
            self.phase = "已结束"
            self.over = {"winners": [p.name for p in e.winners], "reason": e.reason,
                         "roles": {p.name: p.role for p in self.players}}
            self.emit("结束", "牌局结束：%s。%s" % (
                e.reason, "胜者：" + "、".join(p.name for p in e.winners) if e.winners else "没有胜者"))

    def setup(self):
        cfg = self.cfg
        self.emit("开局", "座次：" + "，".join("%d号 %s" % (p.seat, p.name) for p in self.players))
        if self.mode == "2v2":
            self.emit("身份", "甲队：%s；乙队：%s" % tuple(
                "、".join(p.name for p in self.players if p.role == t) for t in ("甲队", "乙队")))
        elif self.mode == "doudizhu":
            self.emit("身份", "地主：%s；农民：%s" % tuple(
                "、".join(p.name for p in self.players if p.role == t) for t in ("地主", "农民")))
        else:
            self.emit("身份", "%s 亮出身份：【主公】，其他人各拿到一张暗的身份牌" % self.players[0].name,
                      {p.seat: "你的身份是【%s】" % p.role for p in self.players},
                      "身份：" + "，".join("%s=%s" % (p.name, p.role) for p in self.players))

        fixed = cfg.get("fixed_generals") or {}
        pool = [g for g in (cfg.get("pool") or list(GENERALS)) if g not in fixed.values()]
        self.rng.shuffle(pool)
        met = {person(g) for g in fixed.values()}       # 同一个人只留一个版本
        if cfg.get("free_pick"):
            pool = [g for g in pool if person(g) not in met]
        else:
            pool = [g for g in pool if not (person(g) in met or met.add(person(g)))]
        for p in self.players:
            if p.name in fixed:
                self.draft[p.seat] = [fixed[p.name]]
        n = cfg.get("choices", 3)
        lord = next((p for p in self.players if p.is_lord and p.seat not in self.draft), None)
        if lord and not cfg.get("free_pick"):
            mine = [g for g in pool if GENERALS[g][4]][:3]
            mine += [g for g in pool if g not in mine][:max(0, max(n, 5) - len(mine))]
            pool = [g for g in pool if g not in mine]
            self.draft[lord.seat] = mine
        self.phase = "选将"
        for p in self.players:      # 主公先选先亮，其他人暗选后一起亮
            if p.seat not in self.draft:
                taken = {person(g) for g in self.picked.values()}
                more = n + 2 if p.role == "地主" else n
                if cfg.get("free_pick"):
                    self.draft[p.seat] = [g for g in pool if person(g) not in taken]
                else:
                    self.draft[p.seat], pool = pool[:more], pool[more:]
            options = [opt("general:" + g, "%s（%s·%s·%d血）" % (g, GENERALS[g][0], "/".join(map(short, GENERALS[g][3])), GENERALS[g][2]))
                       for g in self.draft[p.seat]]
            if len(options) == 1:
                g = self.draft[p.seat][0]
            else:
                a = yield Req(p.seat, "general", "选择你的武将", options, role=p.role)
                g = a["choice"][8:]
            self.picked[p.seat] = g
            if p.is_lord:
                self.reveal_general(p)
        for p in self.players:
            if p.general is None:
                self.reveal_general(p)
        self.phase = "发牌"
        self.rng.shuffle(self.deck)
        extra = self.mode == "2v2" and cfg.get("balance_2v2", True) and cfg.get("seat4_extra", True)
        for p in self.players:
            yield from self.draw(p, 5 if extra and p.seat == 4 else 4, "起始手牌", how="开局")

    def reveal_general(self, p):
        g = self.picked[p.seat]
        p.general = g
        p.kingdom, p.gender, p.max_hp, skills, _ = GENERALS[g]
        p.skills = [s for s in skills if s not in LORD_SKILLS or p.is_lord]
        if p.is_lord and len(self.players) >= 5:
            p.max_hp += 1
        if p.role == "地主":
            p.max_hp += 1
            p.skills += ["飞扬", "跋扈"]
        p.hp = p.max_hp
        self.emit("亮将", "%s 选择了 %s（%s，%d 血）" % (p.name, g, p.kingdom, p.hp), seat=p.seat, general=g)

    def turn(self, p):
        if self.cfg.get("pace") == "turn":      # 固定停在两个回合之间，和谁手里有什么牌无关，停的位置不会漏底
            yield Req(p.seat, "pause", "要轮到 %s 了" % p.name, [opt("ok", "继续")])
        self.turn_player, self.phase = p, "回合开始"
        self.turn_no += 1
        self.suits_gone = set()
        for q in self.players:
            q.t = {}
        if p.flipped:
            yield from self.flip(p, "，跳过这个回合")
            return
        self.emit("回合", "—— 第 %d 轮 · %s 的回合 ——" % (self.round, p.name), seat=p.seat)
        skip = set()
        self.s_begin(p)
        gone = 0
        for step in (self.ph_prepare, self.ph_judge, self.ph_draw, self.ph_play, self.ph_discard, self.ph_end):
            n = len(self.events)
            yield from step(p, skip)
            if step == self.ph_discard:             # 弃牌阶段扔掉几张【杀】，大家都看得见
                gone = sum(self.cards[i].name in SHA for e in self.events[n:] if e["type"] == "弃牌" and e["data"].get("seat") == p.seat
                           for i in e["data"]["cards"])
            if not p.alive:
                break
        self.watch.turn(self, p, "出牌" not in skip, gone)
        yield from self.s_over(p)
        for q in self.players:
            q.t = {}

    # ================= 各阶段 =================
    def ph_prepare(self, p, skip):
        self.phase = "准备阶段"
        yield from self.s_prepare(p)
        if not p.alive:
            return
        if self.has(p, "英魂") and p.lost:
            x = p.lost
            q = yield from self.ask_target(p, "英魂", "英魂：选择一名其他角色",
                                           [r.seat for r in self.order(p, False)])
            if q:
                a = yield Req(p.seat, "option", "英魂：让 %s 怎么做？" % q.name,
                              [opt("give", "摸 %d 张，再弃 1 张" % x), opt("take", "摸 1 张，再弃 %d 张" % x)],
                              skill="英魂", target=q.seat, x=x)
                get, lose = (x, 1) if a["choice"] == "give" else (1, x)
                self.emit("技能", "%s 对 %s 发动【英魂】：摸 %d 张，弃 %d 张" % (p.name, q.name, get, lose))
                self.mark(p, q, *((0, 1) if get >= lose else (1, 0)))
                yield from self.draw(q, get, "英魂")
                yield from self.must_drop(q, lose, "英魂")
        if self.has(p, "观星"):
            yield from self.stargaze(p, min(5, len(self.alive())))
        if self.has(p, "洛神"):
            while p.alive and (yield from self.may(p, "洛神", "是否判定？黑色归你，还能继续")):
                c = yield from self.do_judge(p, "洛神")
                if c.color != "black":
                    self.settle(c)
                    break
                if self.loc[c.id][0] == "process":
                    yield from self.move([c], "hand", p)

    def stargaze(self, p, n):
        """观星。返回放回牌堆顶的张数，没发动返回 None。"""
        cards = self.top(n)
        ids = [c.id for c in cards]
        a = yield Req(p.seat, "arrange", "观星：牌堆顶从上到下是 %s" % "、".join("%s(%d)" % (c.text, c.id) for c in cards),
                      [opt("ok", "排好顺序：cards 从上到下放牌堆顶，剩下的放牌堆底", cards=ids, cmin=0, cmax=len(ids), arrange=ids),
                       PASS], skill="观星", cards=[c.to_dict() for c in cards])
        if a["choice"] != "ok":
            return None
        self.put_back(a["cards"], a["bottom"])
        t, b = (["%s" % self.cards[i].text for i in a[k]] for k in ("cards", "bottom"))
        self.emit("技能", "%s 发动【观星】，%d 张放在牌堆顶，%d 张放到牌堆底" % (p.name, len(t), len(b)),
                  {p.seat: "你【观星】后，牌堆顶：%s；牌堆底：%s" % ("、".join(t) or "无", "、".join(b) or "无")},
                  "%s【观星】：顶 %s；底 %s" % (p.name, "、".join(t) or "无", "、".join(b) or "无"))
        return len(t)

    def put_back(self, top, bottom=()):
        """按顺序放回牌堆：top 第一张在最上面。"""
        for i in reversed(top):
            self._place(self.cards[i], "deck")
        for i in bottom:
            self._place(self.cards[i], "deck", bottom=True)

    def ph_judge(self, p, skip):
        self.phase = "判定阶段"
        yield from self.s_judge(p)
        if self.has(p, "神速"):
            q = yield from self.ask_target(p, "神速", "神速：跳过判定和摸牌阶段，视为对谁使用一张【杀】？",
                                           self.sha_targets(p, far=True), step=1)
            if q:
                skip.add("摸牌")
                self.emit("技能", "%s 发动【神速】，跳过判定和摸牌阶段" % p.name)
                yield from self.use_sha(p, Use("杀", [], "神速", p), [q])
                return
        for c, name in list(reversed(p.judge)):
            if not p.alive:
                return
            if self.loc[c.id] != ("judge", p.seat):
                continue
            use = Use(name, [c])
            blocked = yield from self.ask_wuxie(use, None, p)
            if not p.alive:
                return
            if blocked:
                self.emit("无效", "%s 判定区的【%s】被抵消" % (p.name, name))
                if name == "闪电":
                    yield from self.pass_lightning(p, c)
                else:
                    yield from self.move([c], "discard")
                continue
            yield from self.move([c], "process")
            yield from self.struck(use, None, p, True)
            j = yield from self.do_judge(p, name)
            suit, rank = j.suit, j.rank
            self.settle(j)
            if name == "闪电":
                if suit == "♠" and 2 <= rank <= 9:
                    self.emit("效果", "闪电劈中了 %s" % p.name)
                    yield from self.damage(None, p, 3, use, "雷电", why="闪电")
                    self.cleanup(use)
                else:
                    yield from self.pass_lightning(p, c)
            else:
                self.settle(c)
                ok, phase = ("♥", "出牌") if name == "乐不思蜀" else ("♣", "摸牌")
                if suit != ok:
                    skip.add(phase)
                    self.emit("效果", "【%s】生效，%s 跳过%s阶段" % (name, p.name, phase))
                else:
                    self.emit("效果", "【%s】没有生效" % name)

    def pass_lightning(self, p, c):
        for q in self.order(p, False):
            if any(n == "闪电" for _, n in q.judge) or (self.has(q, "帷幕") and c.color == "black"):
                continue
            self.emit("效果", "【闪电】移到了 %s 的判定区" % q.name)
            yield from self.move([c], "judge", q, as_name="闪电")
            return
        if self.loc[c.id][0] != "judge":
            yield from self.move([c], "judge", p, as_name="闪电")

    def ph_draw(self, p, skip):
        self.phase = "摸牌阶段"
        if "摸牌" in skip or (yield from self.s_skip(p, "摸牌", "hand")):
            self.note_skip(p, "摸牌")
            return
        n = 2
        if self.mode == "2v2" and self.cfg.get("balance_2v2", True) and self.turn_no == 1:
            n = 1
        n = yield from self.s_draw(p, n)
        if n < 0 or not p.alive:
            return
        if self.has(p, "突袭"):
            seats = [q.seat for q in self.order(p, False) if q.hand]
            if seats:
                a = yield Req(p.seat, "target", "突袭：放弃摸牌，改拿一到两名角色的各一张手牌？",
                              [opt("ok", "发动突袭", targets=seats, tmin=1, tmax=min(2, len(seats))), PASS], skill="突袭")
                if a["choice"] == "ok":
                    self.emit("技能", "%s 发动【突袭】" % p.name)
                    for s in a["targets"]:
                        q = self.P(s)
                        if q.hand:
                            self.mark(p, q, 0.8)
                            yield from self.gain(p, q, self.rng.pick(sorted(q.hand, key=lambda c: c.id)), True, "突袭")
                    return
        if self.has(p, "英姿") and (yield from self.may(p, "英姿", "是否多摸一张？")):
            n += 1
        if self.has(p, "裸衣") and (yield from self.may(p, "裸衣", "少摸一张，本回合【杀】和【决斗】伤害+1？")):
            n -= 1
            p.t["裸衣"] = True
            self.emit("技能", "%s 发动【裸衣】" % p.name)
        yield from self.draw(p, n, how="摸牌")

    def ph_play(self, p, skip):
        self.phase = "出牌阶段"
        if "出牌" in skip or (yield from self.s_skip(p, "出牌", "hp")):
            self.note_skip(p, "出牌")
            return
        if self.has(p, "神速"):
            eq = [c.id for c in self.mine(p) if c.kind == "装备"]
            seats = self.sha_targets(p, far=True)
            if eq and seats:
                a = yield Req(p.seat, "target", "神速：跳过出牌阶段并弃一张装备牌，视为使用一张【杀】？",
                              [opt("ok", "发动神速", cards=eq, targets=seats), PASS], skill="神速", step=2)
                if a["choice"] == "ok":
                    self.emit("技能", "%s 发动【神速】，跳过出牌阶段" % p.name)
                    yield from self.drop(p, [self.cards[a["cards"][0]]], "神速")
                    yield from self.use_sha(p, Use("杀", [], "神速", p), [self.P(a["targets"][0])])
                    return
        yield from self.s_play_start(p)
        while p.alive:
            a = yield Req(p.seat, "play", "出牌阶段：想做什么？", self.play_options(p) + [opt("end", "结束出牌阶段")],
                          check=lambda ans: self.play_check(p, ans))
            if a["choice"] == "end":
                break
            yield from self.do_play(p, a)
        self.lianzhu = None

    def ph_discard(self, p, skip):
        self.phase = "弃牌阶段"
        if (yield from self.s_skip(p, "弃牌", "equip")):
            self.note_skip(p, "弃牌")
            return
        mine = [c for c in self.counted(p) if c.id not in self.locked]
        over = min(len(mine), len(self.counted(p)) - self.hand_limit(p))
        if over <= 0:
            return
        if self.has(p, "克己") and not p.t.get("用过杀"):
            if (yield from self.may(p, "克己", "是否跳过弃牌阶段？")):
                self.emit("技能", "%s 发动【克己】，跳过弃牌阶段" % p.name)
                self.note_skip(p, "弃牌")
                return
        cards = yield from self.ask_cards(p, "弃牌", "弃牌阶段：手牌上限 %d，要弃 %d 张" % (self.hand_limit(p), over), mine, over)
        yield from self.drop(p, cards)
        if len(cards) >= 2 and self.has(p, "旋风"):
            yield from self.xuanfeng(p)

    def ph_end(self, p, skip):
        self.phase = "结束阶段"
        if self.has(p, "闭月") and (yield from self.may(p, "闭月", "是否摸一张牌？")):
            yield from self.draw(p, 1, "闭月")
        if self.has(p, "据守") and (yield from self.may(p, "据守", "摸三张牌然后翻面？")):
            yield from self.draw(p, 3, "据守")
            yield from self.flip(p)
        yield from self.s_end(p)

    # ================= 判定 / 伤害 / 濒死 =================
    def settle(self, c):
        if self.loc[c.id][0] == "process":
            self._place(c, "discard")

    def do_judge(self, p, reason):
        c = self.top(1)[0]
        yield from self.move([c], "process")
        self.emit("判定", "%s 进行【%s】判定，翻出 %s" % (p.name, reason, c.text), seat=p.seat, reason=reason, card=c.id)
        for q in self.order(self.turn_player):
            better = self.has(q, "鬼才·界")
            pool = self.free(q) + (list(q.equip.values()) if better else [])
            if pool and (better or self.has(q, "鬼才")):
                got = yield from self.ask_cards(q, "鬼才", "鬼才：%s 的【%s】判定是 %s，%s改判？" % (
                    p.name, reason, c.text, "用一张牌" if better else "用手牌"), pool, 1, optional=True, target=p.seat, reason=reason, judge=c.to_dict())
                if got:
                    self.emit("改判", "%s 发动【鬼才】，把判定牌换成 %s" % (q.name, got[0].text), seat=q.seat)
                    yield from self.move(got, "process", how=Use(got[0].name, got, "鬼才", q))
                    self._place(c, "discard")
                    c = got[0]
        self.emit("判定结果", "%s 的【%s】判定结果：%s" % (p.name, reason, c.text), seat=p.seat, reason=reason, card=c.id)
        if p.alive and self.has(p, "天妒") and (yield from self.may(p, "天妒", "是否拿走判定牌 %s？" % c.text)):
            self.emit("技能", "%s 发动【天妒】，拿走 %s" % (p.name, c.text))
            yield from self.move([c], "hand", p)
        if p.alive and p.kingdom == "魏" and c.color == "black":
            for q in self.alive():
                if q is not p and self.has(q, "颂威"):
                    if (yield from self.may(p, "颂威", "是否让 %s 摸一张牌？" % q.name, target=q.seat)):
                        self.mark(p, q, 0, 0.5)
                        yield from self.draw(q, 1, "颂威")
        return c

    def flip(self, p, tail=""):
        p.flipped = not p.flipped
        self.emit("翻面", "%s 的武将牌翻到%s%s" % (p.name, "背面" if p.flipped else "正面", tail), seat=p.seat)
        if not p.flipped:
            yield from self.faen(p)

    def lose_hp(self, p, n, why):
        p.hp -= n
        self.emit("失去体力", "%s 失去 %d 点体力，现在 %d/%d（%s）" % (p.name, n, p.hp, p.max_hp, why), seat=p.seat, n=n, hp=p.hp)
        self.unlock(p)
        if p.hp <= 0:
            yield from self.dying(p, None)
        if p.alive and self.has(p, "诈降"):
            yield from self.zhaxiang(p, n)

    def damage(self, src, q, n, use=None, nature=None, why="", no_armor=False, spread=False, blame=1.0):
        if not q.alive:
            return
        if src is not None and not src.alive:
            src = None
        if src and not spread and use and (use.is_sha or use.name == "决斗") and src.t.get("裸衣"):
            n += 1
        if src:
            n += self.s_bonus(src, q, use, spread)
        arm = None if no_armor else self.armor(q)
        if arm == "藤甲" and nature == "火焰":
            n += 1
            self.emit("效果", "%s 的【藤甲】遇火，伤害+1" % q.name)
        if arm == "白银狮子" and n > 1:
            n = 1
            self.emit("效果", "%s 的【白银狮子】把伤害减到 1 点" % q.name)
        chained = q.chained and nature is not None
        if chained:
            q.chained = False
        near = bool(src) and self.distance(src, q) <= 1
        if use and use.is_sha and self.has(q, "耀武"):
            yield from self.yaowu(src, q, use)
        q.hp -= n
        self.unlock(q)
        if use:
            use.dealt += n
        self.stats[q.seat]["受到伤害"] += n
        if src:
            self.stats[src.seat]["造成伤害"] += n
            if not spread:
                self.mark(src, q, blame * n)
        self.emit("伤害", "%s%s受到 %d 点%s伤害，现在 %d/%d%s" % (
            q.name, "因%s" % src.name if src and src is not q else "", n, nature or "", q.hp, q.max_hp,
            "（%s）" % why if why else ""), seat=q.seat, source=src.seat if src else None, n=n, hp=q.hp)
        if q.hp <= 0:
            yield from self.dying(q, src)
        if src and src.alive and self.has(src, "狂骨") and near:
            self.heal(src, n, "狂骨")
        if src and src.alive:
            yield from self.s_dealt(src, q, n, use)
        if q.alive:
            yield from self.after_hurt(src, q, n, use)
        if chained and not spread:
            for r in self.order(self.turn_player):
                if r.chained and r.alive:
                    yield from self.damage(src, r, n, use, nature, why="铁索传导", spread=True)

    def after_hurt(self, src, q, n, use):
        if self.has(q, "奸雄") and use:
            got = [c for c in use.subs if self.loc[c.id][0] == "process"]
            if got and (yield from self.may(q, "奸雄", "是否获得 %s？" % "、".join(c.text for c in got))):
                self.emit("技能", "%s 发动【奸雄】，获得 %s" % (q.name, "、".join(c.text for c in got)))
                yield from self.move(got, "hand", q)
        if self.has(q, "反馈") and src and src is not q and src.alive and self.all_cards(src):
            c, hidden = yield from self.pick_from(q, src, "反馈", optional=True)
            if c:
                yield from self.gain(q, src, c, hidden, "反馈")
        if self.has(q, "刚烈") and src and src.alive and (yield from self.may(q, "刚烈", "是否判定？", target=src.seat)):
            c = yield from self.do_judge(q, "刚烈")
            suit = c.suit
            self.settle(c)
            if suit != "♥" and src.alive:
                options = [opt("hurt", "受到 1 点伤害")]
                loose = [c.id for c in src.hand if c.id not in self.locked]
                if len(loose) >= 2:
                    options.insert(0, opt("drop", "弃两张手牌", cards=loose, cmin=2))
                a = yield Req(src.seat, "option", "刚烈：弃两张手牌，或受到 %s 造成的 1 点伤害" % q.name, options,
                              skill="刚烈", source=q.seat)
                if a["choice"] == "drop":
                    yield from self.drop(src, [self.cards[i] for i in a["cards"]], "刚烈")
                else:
                    yield from self.damage(q, src, 1, why="刚烈", blame=0.2)
        for _ in range(n):
            if q.alive and self.has(q, "遗计") and (yield from self.may(q, "遗计", "是否看牌堆顶两张并分配？")):
                yield from self.yiji(q)
        if q.alive and self.has(q, "放逐") and q.lost:
            r = yield from self.ask_target(q, "放逐", "放逐：让谁摸 %d 张牌并翻面？" % q.lost,
                                           [x.seat for x in self.order(q, False)], x=q.lost)
            if r:
                self.emit("技能", "%s 对 %s 发动【放逐】" % (q.name, r.name))
                self.mark(q, r, *((0, 1) if r.flipped else (1, 0)))
                yield from self.draw(r, q.lost, "放逐")
                yield from self.flip(r)
        for _ in range(n):
            if q.alive and self.has(q, "节命"):
                seats = [x.seat for x in self.alive() if len(x.hand) < min(5, x.max_hp)]
                r = yield from self.ask_target(q, "节命", "节命：让谁把手牌补到体力上限（最多 5 张）？", seats)
                if not r:
                    break
                self.emit("技能", "%s 对 %s 发动【节命】" % (q.name, r.name))
                self.mark(q, r, 0, 1)
                yield from self.draw(r, min(5, r.max_hp) - len(r.hand), "节命")
        if q.alive:
            yield from self.s_hurt(src, q, n, use)

    def yiji(self, q, n=2, skill="遗计"):
        """看牌堆顶几张牌并分给任意角色。"""
        cards = self.top(n)
        for c in cards:
            self._place(c, "process")
        names = "、".join("%s(%d)" % (c.text, c.id) for c in cards)
        self.emit("技能", "%s 发动【%s】，看了牌堆顶 %d 张牌" % (q.name, skill, n), {q.seat: "你【%s】看到：%s" % (skill, names)},
                  "%s【%s】看到：%s" % (q.name, skill, names))
        rest = list(cards)
        while rest:
            a = yield Req(q.seat, "give", "%s：把哪些牌给谁？（可以分%s次给，也可以给自己）" % (skill, "两" if n == 2 else "几"),
                          [opt("ok", "分牌", cards=[c.id for c in rest], cmin=1, cmax=len(rest),
                               targets=[x.seat for x in self.order(q)])], skill=skill, cards=[c.to_dict() for c in rest])
            give, r = [self.cards[i] for i in a["cards"]], self.P(a["targets"][0])
            rest = [c for c in rest if c not in give]
            names = "、".join(c.text for c in give)
            self.emit("技能", "%s 把 %d 张【%s】牌给了 %s" % (q.name, len(give), skill, "自己" if r is q else r.name),
                      {q.seat: "你把 %s 给了 %s" % (names, "自己" if r is q else r.name),
                       r.seat: "你得到【%s】牌：%s" % (skill, names)},
                      "%s 把 %s 给了 %s" % (q.name, names, r.name))
            self.mark(q, r, 0, 0.6 * len(give))
            yield from self.move(give, "hand", r, seen={q.seat, r.seat})

    def dying(self, q, src):
        self.emit("濒死", "%s 濒死（体力 %d），需要 %d 个【桃】" % (q.name, q.hp, 1 - q.hp), seat=q.seat)
        if self.has(q, "涅槃") and "涅槃" not in q.used_limit:
            if (yield from self.may(q, "涅槃", "是否发动限定技？")):
                q.used_limit.add("涅槃")
                self.emit("技能", "%s 发动限定技【涅槃】" % q.name)
                cards = self.all_cards(q) + [c for c, _ in q.judge]
                yield from self.move(cards, "discard")
                q.flipped = q.chained = False
                yield from self.draw(q, 3, "涅槃")
                q.hp = min(3, q.max_hp)
                self.emit("回复", "%s 体力回复到 %d/%d" % (q.name, q.hp, q.max_hp), seat=q.seat, hp=q.hp)
                return
        yield from self.s_dying(q)
        if q.hp > 0 or not q.alive:
            return
        tp = self.turn_player
        for r in self.order(tp):
            banned = tp.alive and self.has(tp, "完杀") and r is not tp and r is not q
            while q.hp <= 0 and r.alive:
                options = [] if banned else self.card_ways(r, "桃") + (self.card_ways(r, "酒") if r is q else [])
                wine = r.pile.get("醇") if self.has(r, "醇醪") else None
                if wine:
                    options.append(opt("醇醪", "醇醪：移去一张“醇”，视为%s使用【酒】" % ("你" if r is q else q.name), cards=[c.id for c in wine]))
                if not options:
                    break
                a = yield Req(r.seat, "save", "%s 濒死，体力 %d，还差 %d 个【桃】。救不救？" % (
                    "你" if r is q else q.name, q.hp, 1 - q.hp), options + [PASS], target=q.seat, need=1 - q.hp)
                if a["choice"] == "pass":
                    break
                if a["choice"] == "醇醪":
                    c = self.cards[a["cards"][0]]
                    self.emit("救援", "%s 移去一张“醇”（%s），视为%s使用【酒】" % (r.name, c.text, "自己" if r is q else q.name), seat=r.seat, target=q.seat)
                    self.mark(r, q, 0, 2)
                    yield from self.move([c], "discard")
                    self.heal(q, 1, src=r)
                    continue
                use = self.make_use(r, "桃", a)
                self.emit("救援", "%s 对 %s 使用 %s" % (r.name, "自己" if r is q else q.name, use.text), seat=r.seat, target=q.seat)
                self.mark(r, q, 0, 2)
                yield from self.move(use.subs, "process", how=use)
                boost = q.is_lord and self.has(q, "救援") and r is not q and r.kingdom == "吴" and use.name == "桃"
                self.heal(q, 2 if boost else 1, "救援" if boost else "", src=r)
                self.cleanup(use)
            if q.hp > 0:
                return
        yield from self.die(q, src)

    def die(self, q, src):
        q.alive, q.revealed, q.chained, q.flipped = False, True, False, False
        q.t = {}
        self.emit("阵亡", "%s 阵亡，身份是【%s】%s" % (q.name, q.role, "，由 %s 击倒" % src.name if src else ""),
                  seat=q.seat, source=src.seat if src else None, role=q.role)
        if src:
            self.stats[src.seat]["击杀"].append(q.name)
        self.check_win()
        if self.has(q, "追忆"):
            yield from self.zhuiyi(q, src)
        for r in self.order(q):
            if self.has(r, "行殇") and self.all_cards(q) and (yield from self.may(r, "行殇", "是否获得 %s 的所有牌？" % q.name)):
                hand, eq = list(q.hand), list(q.equip.values())
                self.emit("技能", "%s 发动【行殇】，获得 %s 的 %d 张手牌%s" % (
                    r.name, q.name, len(hand), "和 " + "、".join(c.text for c in eq) if eq else ""),
                    {r.seat: "你【行殇】得到：%s" % "、".join("%s(%d)" % (c.text, c.id) for c in hand + eq)},
                    "%s【行殇】得到：%s" % (r.name, "、".join(c.text for c in hand + eq)))
                yield from self.move(hand, "hand", r, seen={r.seat, q.seat})
                yield from self.move(eq, "hand", r)
        rest = self.all_cards(q) + [c for c, _ in q.judge] + [c for v in q.pile.values() for c in v]
        if rest:
            self.emit("弃牌", "%s 的牌进入弃牌堆：%s" % (q.name, "、".join(c.text for c in rest)))
            yield from self.move(rest, "discard")
        q.buried = True
        if self.mode == "2v2":
            mate = next((r for r in self.alive() if r.role == q.role), None)
            if mate:
                yield from self.draw(mate, 1, "队友阵亡")
        elif self.mode == "doudizhu":
            for r in self.alive():
                if r.role == q.role:
                    a = yield Req(r.seat, "option", "队友阵亡，选一项", [opt("draw", "摸两张牌")] + (
                        [opt("heal", "回复 1 点体力")] if r.lost else []), skill="共苦")
                    if a["choice"] == "heal":
                        self.heal(r, 1, "共苦")
                    else:
                        yield from self.draw(r, 2, "共苦")
        elif src and src.alive:
            if q.role == "反贼":
                yield from self.draw(src, 3, "击倒反贼")
            elif q.role == "忠臣" and src.is_lord:
                self.emit("惩罚", "主公误杀忠臣，弃置所有牌")
                yield from self.drop(src, self.all_cards(src))

    def check_win(self):
        live = self.alive()
        if self.mode != "identity":
            teams = {p.role for p in live}
            if len(teams) == 1:
                t = teams.pop()
                raise GameOver([p for p in self.players if p.role == t], "%s获胜" % t)
            return
        if not self.players[0].alive:
            if len(live) == 1 and live[0].role == "内奸":
                raise GameOver(live, "内奸单挑成功，内奸获胜")
            raise GameOver([p for p in self.players if p.role == "反贼"], "主公阵亡，反贼获胜")
        if not any(p.role in ("反贼", "内奸") for p in live):
            raise GameOver([p for p in self.players if p.role in ("主公", "忠臣")], "反贼和内奸全部出局，主公与忠臣获胜")

    # ================= 出牌的办法 =================
    def card_ways(self, p, need):
        """p 手上有哪些牌能当 need 用。"""
        names = SHA if need == "杀" else (need,)
        hand = self.free(p)
        every = hand + list(p.equip.values())
        out = [opt("card:%d" % c.id, "%s(%d)" % (c.text, c.id)) for c in hand if c.name in names]
        conv = []
        if need == "杀":
            for skill in ("武圣", "武圣·界"):
                if self.has(p, skill):
                    conv.append((skill, [c for c in every if c.color == "red" and c.name not in SHA], 1))
            for skill in ("龙胆", "龙胆·界"):
                if self.has(p, skill):
                    conv.append((skill, [c for c in hand if c.name == "闪"], 1))
            if self.weapon(p) == "丈八蛇矛":
                conv.append(("丈八蛇矛", hand, 2))
        elif need == "闪":
            if self.has(p, "倾国"):
                conv.append(("倾国", [c for c in hand if c.color == "black"], 1))
            for skill in ("龙胆", "龙胆·界"):
                if self.has(p, skill):
                    conv.append((skill, [c for c in hand if c.name in SHA], 1))
        elif need == "桃":
            if self.has(p, "急救") and p is not self.turn_player:
                conv.append(("急救", [c for c in every if c.color == "red" and c.name != "桃"], 1))
            if self.has(p, "龙胆·界"):
                conv.append(("龙胆·界:桃", [c for c in hand if c.name == "酒"], 1))
        elif need == "酒":
            if self.has(p, "乡害"):
                conv.append(("乡害", [c for c in hand if c.kind == "装备"], 1))
            if self.has(p, "龙胆·界"):
                conv.append(("龙胆·界:酒", [c for c in hand if c.name == "桃"], 1))
        elif need == "无懈可击":
            if self.has(p, "看破"):
                conv.append(("看破", [c for c in hand if c.color == "black" and c.name != need], 1))
        for skill, cards, n in conv:
            if len(cards) >= n:
                out.append(opt(skill, "%s：%s当【%s】" % (short(skill), "两张手牌" if n == 2 else "一张牌", need),
                               cards=[c.id for c in cards], cmin=n))
        return out

    def make_use(self, p, need, a):
        if a["choice"].startswith("card:"):
            c = self.cards[int(a["choice"][5:])]
            return Use(c.name, [c], None, p)
        name = CONVERT[a["choice"]] if a["choice"] in ("乡害", "龙胆·界:酒") else need
        return Use(name, [self.cards[i] for i in a["cards"]], short(a["choice"]), p)

    def note_sha(self, p):
        if self.turn_player is p and self.phase == "出牌阶段":
            p.t["用过杀"] = True

    def ask_card(self, p, need, prompt, helper=None, no_armor=False, check=None, verb="打出", **ctx):
        """要 p 交出一张【杀】或【闪】。返回 Use（牌已在处理区）或 None。"""
        tried = set()
        while p.alive:
            options = self.card_ways(p, need)
            if need == "闪" and not no_armor and self.armor(p) == "八卦阵" and "八卦阵" not in tried:
                options.insert(0, opt("八卦阵", "发动八卦阵判定，红色算出闪"))
            lord_skill, kingdom = ("护驾", "魏") if need == "闪" else ("激将", "蜀")
            if not helper and self.has(p, lord_skill) and lord_skill not in tried and any(
                    q.kingdom == kingdom for q in self.order(p, False)):
                options.append(opt(lord_skill, "%s：请其他%s势力角色替你出【%s】" % (lord_skill, kingdom, need)))
            if not options:
                return None
            a = yield Req(p.seat, "respond", prompt, options + [PASS], check=check and (
                lambda ans: None if ans["choice"] in ("pass", "八卦阵", "护驾", "激将") else check(self.make_use(p, need, ans))),
                need=need, helper=helper.seat if helper else None, **ctx)
            pick = a["choice"]
            if pick == "pass":
                return None
            if pick == "八卦阵":
                tried.add(pick)
                self.emit("技能", "%s 发动【八卦阵】" % p.name)
                c = yield from self.do_judge(p, "八卦阵")
                red = c.color == "red"
                self.settle(c)
                if red:
                    self.emit("打出", "%s 的【八卦阵】判红，视为%s【闪】" % (p.name, verb))
                    return Use("闪", [], "八卦阵", p)
                continue
            if pick in ("护驾", "激将"):
                tried.add(pick)
                use = yield from self.call_help(p, need, pick, kingdom, ctx, check)
                if use:
                    return use
                continue
            use = self.make_use(p, need, a)
            self.emit("打出", "%s %s了 %s" % (p.name, verb, use.text), seat=p.seat, card=use.name)
            if need == "杀":
                self.note_sha(p)
            yield from self.move(use.subs, "process", how=use)
            return use
        return None

    def call_help(self, p, need, skill, kingdom, ctx, check=None):
        self.emit("技能", "%s 发动【%s】，向%s势力求一张【%s】" % (p.name, skill, kingdom, need))
        for q in self.order(p, False):
            if q.kingdom != kingdom or not p.alive:
                continue
            use = yield from self.ask_card(q, need, "%s：是否替 %s 出一张【%s】？" % (skill, p.name, need), helper=p, **ctx)
            if use:
                self.mark(q, p, 0, 1)
                use.user = p
                if need == "杀":
                    self.note_sha(p)
                return use
        self.emit("技能", "没有人响应【%s】" % skill)
        return None

    def ask_wuxie(self, use, src, tgt, mute=None, depth=0):
        """依次问有无懈可击的人。返回 True 表示 use 对 tgt 被抵消。"""
        if use.no_wuxie:
            return False
        mute = set() if mute is None else mute
        what = "%s的【%s】" % (src.name if src else "判定区", use.name) + ("（对 %s）" % tgt.name if tgt else "")
        while True:
            hit = None
            for q in self.order(self.turn_player):
                if q.seat in mute:
                    continue
                options = self.card_ways(q, "无懈可击")
                if not options:
                    continue
                more = [opt("pass_all", "这张牌后面也不再问我")] if use.name in ("南蛮入侵", "万箭齐发", "五谷丰登", "桃园结义") else []
                a = yield Req(q.seat, "wuxie", "%s 即将生效，要用【无懈可击】吗？" % what, options + [PASS] + more,
                              trick=use.name, source=src.seat if src else None, target=tgt.seat if tgt else None, depth=depth)
                if a["choice"] == "pass_all":
                    mute.add(q.seat)
                elif a["choice"] != "pass":
                    hit = self.make_use(q, "无懈可击", a)
                    break
            if not hit:
                return False
            q = hit.user
            self.emit("无懈可击", "%s 使用 %s，抵消 %s" % (q.name, hit.text, what), seat=q.seat, target=tgt.seat if tgt else None)
            if depth == 0 and tgt and use.name not in ("无中生有", "桃园结义", "五谷丰登", "闪电"):
                self.mark(q, tgt, 0, 1)
            yield from self.move(hit.subs, "process", how=hit)
            yield from self.jizhi(q)
            again = yield from self.ask_wuxie(hit, q, None, depth=depth + 1)
            self.cleanup(hit)
            if not again:
                return True
            self.emit("无效", "%s 的【无懈可击】被抵消" % q.name)

    def jizhi(self, p):
        if self.has(p, "集智·界") and p.alive:
            yield from self.jizhi_new(p)
        if self.has(p, "集智") and p.alive and (yield from self.may(p, "集智", "是否摸一张牌？")):
            yield from self.draw(p, 1, "集智")

    # ================= 杀 =================
    def can_be_sha(self, q):
        return not (self.has(q, "空城") and not q.hand)

    def sha_targets(self, p, without=(), far=False, use=None):
        """p 能对哪些座位出杀。use 是准备用的那张【杀】，有些技能只对特定花色放宽距离。"""
        if p.t.get("禁外"):
            return []
        far = far or p.t.get("天义") == "赢" or (self.has(p, "咆哮·界") and p.t.get("用过杀"))
        if use and ((use.suit == "♦" and self.has(p, "武圣·界")) or (use.color == "red" and p.t.get("诈降"))):
            far = True
        free = self.lianzhu_seat(p)
        return [q.seat for q in self.order(p, False)
                if self.can_be_sha(q) and (far or q.seat == free or self.in_range(p, q, without))]

    def sha_quota(self, p, without=()):
        """出牌阶段还能不能主动出杀。"""
        if p.t.get("天义") == "输":
            return False
        if self.has(p, "咆哮") or self.has(p, "咆哮·界") or self.weapon(p, without) == "诸葛连弩":
            return True
        return p.t.get("杀", 0) < 1 + (p.t.get("天义") == "赢") + p.t.get("多杀", 0) + self.has(p, "跋扈")

    def sha_seats(self, p, uses, without=()):
        """出牌阶段主动出杀能选的座位，uses 是可能的几种用法。次数用完后只剩连诛的目标。"""
        ok = set()
        for u in uses:
            ok.update(self.sha_targets(p, without, use=u))
        if not self.sha_quota(p, without):
            ok &= {self.lianzhu_seat(p)} if p.t.get("天义") != "输" else set()
        return [q.seat for q in self.order(p, False) if q.seat in ok]

    def sha_max(self, p, sub_ids):
        n = 1 + (p.t.get("天义") == "赢")
        if self.weapon(p, sub_ids) == "方天画戟" and p.hand and {c.id for c in p.hand} <= set(sub_ids):
            n += 2
        return n

    def use_sha(self, p, use, targets):
        if use.name == "杀" and self.weapon(p) == "朱雀羽扇":
            if (yield from self.may(p, "朱雀羽扇", "把这张【杀】改成火【杀】？", target=targets[0].seat)):
                use.name, use.skill = "火杀", use.skill or "朱雀羽扇"
        yield from self.lihuo(p, use, targets)
        self.emit("使用", "%s 对 %s 使用 %s%s" % (p.name, "、".join(q.name for q in targets), use.text,
                                              "（%s）" % use.skill if use.skill else ""),
                  seat=p.seat, targets=[q.seat for q in targets], card=use.name)
        self.note_sha(p)
        drunk = p.t.pop("酒", 0)
        fierce = self.s_sha(p, use)
        yield from self.move([c for c in use.subs if self.loc[c.id][0] != "process"], "process", how=use)
        final = []
        for q in [x for x in self.order(p, False) if x in targets]:
            self.stats[p.seat]["出杀"][q.name] = self.stats[p.seat]["出杀"].get(q.name, 0) + 1
            self.mark(p, q, 0.6)
            q = yield from self.liuli(p, q)
            if q not in final:
                final.append(q)
        for q in final:
            if p.alive and q.alive:
                if fierce:
                    q.t["封技"] = True
                yield from self.sha_effect(p, use, q, drunk + fierce)
        self.cleanup(use)
        yield from self.s_sha_done(p, use, final, fierce)

    def liuli(self, p, q):
        if not self.has(q, "流离") or not self.mine(q):
            return q

        def reach(ids=()):
            return [r.seat for r in self.order(q, False) if r is not p and self.can_be_sha(r) and self.in_range(q, r, ids)]
        seats = reach()
        if not seats:
            return q

        def check(a):
            if a["choice"] == "ok" and a["targets"][0] not in reach(a["cards"]):
                return "弃掉这张装备后就够不着这个人了"
        a = yield Req(q.seat, "target", "流离：%s 对你出【杀】，弃一张牌转给别人？" % p.name,
                      [opt("ok", "弃一张牌并选择新目标", cards=[c.id for c in self.mine(q)], targets=seats), PASS],
                      check=check, skill="流离", source=p.seat)
        if a["choice"] == "pass":
            return q
        r = self.P(a["targets"][0])
        self.emit("技能", "%s 发动【流离】，把【杀】转给 %s" % (q.name, r.name))
        self.mark(q, r, 0.6)
        yield from self.drop(q, [self.cards[a["cards"][0]]], "流离")
        return r

    def sha_effect(self, p, use, q, drunk):
        w = self.weapon(p)
        no_armor, no_dodge = w == "青釭剑", use.no_reply or use.no_dodge
        if w == "雌雄双股剑" and p.gender != q.gender and (yield from self.may(p, w, "让 %s 弃一张手牌或让你摸一张？" % q.name)):
            options = [opt("draw", "让 %s 摸一张牌" % p.name)]
            loose = [c for c in q.hand if c.id not in self.locked]
            if loose:
                options.insert(0, opt("drop", "弃一张手牌", cards=[c.id for c in loose]))
            a = (yield Req(q.seat, "option", "雌雄双股剑：弃一张手牌，或让 %s 摸一张牌" % p.name, options,
                           skill=w, source=p.seat)) if loose else {"choice": "draw"}
            if a["choice"] == "drop":
                yield from self.drop(q, [self.cards[a["cards"][0]]], w)
            else:
                yield from self.draw(p, 1, w)
        if self.has(p, "铁骑") and (yield from self.may(p, "铁骑", "判定，红色则 %s 不能出【闪】？" % q.name)):
            c = yield from self.do_judge(p, "铁骑")
            no_dodge = no_dodge or c.color == "red"
            self.settle(c)
        if self.has(p, "铁骑·界"):
            no_dodge = (yield from self.tieqi(p, q)) or no_dodge
        if self.has(p, "烈弓") and self.turn_player is p and self.phase == "出牌阶段" and (
                len(q.hand) >= p.hp or len(q.hand) <= self.attack_range(p)):
            if (yield from self.may(p, "烈弓", "让 %s 不能出【闪】？" % q.name)):
                self.emit("技能", "%s 发动【烈弓】，%s 不能使用【闪】" % (p.name, q.name))
                no_dodge = True
        if not q.alive or not p.alive:
            return
        arm = None if no_armor else self.armor(q)
        if (arm == "仁王盾" and use.color == "black") or (arm == "藤甲" and use.name == "杀"):
            self.emit("无效", "%s 的【%s】挡住了这张【%s】" % (q.name, arm, use.name))
            return
        need = 2 if self.has(p, "无双") else 1
        dodged = not no_dodge
        for i in range(need if dodged else 0):
            tail = "（%s 有无双，这是第 %d 张，共需 2 张）" % (p.name, i + 1) if need == 2 else ""
            got = yield from self.ask_card(q, "闪", "%s 对你使用 %s，出【闪】吗？%s" % (p.name, use.text, tail), no_armor=no_armor,
                                           verb="使用", source=p.seat, card=use.name, damage=1 + drunk, left=need - i)
            if not got:
                dodged = False
                break
            self.cleanup(got)
        if dodged:
            self.emit("无效", "%s 的【%s】被抵消" % (p.name, use.name))
            if not (yield from self.after_dodge(p, use, q)):
                return
        if not q.alive or not p.alive:
            return
        w = self.weapon(p)
        if w == "寒冰剑" and self.all_cards(q) and (yield from self.may(p, w, "不造成伤害，改为弃 %s 两张牌？" % q.name, target=q.seat)):
            for _ in range(2):
                c, _h = yield from self.pick_from(p, q, w, act="弃")
                if c:
                    yield from self.drop(q, [c], w)
            return
        if w == "麒麟弓" and ("plus" in q.equip or "minus" in q.equip):
            a = yield Req(p.seat, "pick", "麒麟弓：射掉 %s 的一匹坐骑？" % q.name,
                          [opt("card:%d" % q.equip[s].id, q.equip[s].text) for s in ("plus", "minus") if s in q.equip] + [PASS],
                          skill=w, target=q.seat)
            if a["choice"] != "pass":
                yield from self.drop(q, [self.cards[int(a["choice"][5:])]], w)
        n = 1 + drunk
        if w == "古锭刀" and not q.hand:
            n += 1
            self.emit("效果", "【古锭刀】：%s 没有手牌，伤害+1" % q.name)
        yield from self.damage(p, q, n, use, use.nature, why=use.name, no_armor=no_armor)

    def after_dodge(self, p, use, q):
        """杀被闪抵消后。返回 True 表示依然命中。"""
        if self.has(p, "厉勇") and self.turn_player is p and self.phase == "出牌阶段":
            p.t["厉勇"] = True
        if self.has(p, "猛进") and self.all_cards(q):
            c, _h = yield from self.pick_from(p, q, "猛进", optional=True, act="弃")
            if c:
                self.emit("技能", "%s 发动【猛进】" % p.name)
                yield from self.drop(q, [c], "猛进")
        w = self.weapon(p)
        if w == "贯石斧":
            cards = [c for c in self.mine(p) if c.name != "贯石斧"]
            if len(cards) >= 2:
                got = yield from self.ask_cards(p, w, "贯石斧：弃两张牌，让这张【杀】依然命中？", cards, 2, optional=True, target=q.seat)
                if got:
                    yield from self.drop(p, got, w)
                    return True
        elif w == "青龙偃月刀" and self.can_be_sha(q):
            again = yield from self.ask_card(p, "杀", "青龙偃月刀：继续对 %s 出【杀】？" % q.name, verb="使用", skill=w, target=q.seat)
            if again:
                yield from self.use_sha(p, again, [q])
        return False

    # ================= 锦囊 =================
    def trick_targets(self, p, name, color, sub_ids=()):
        """返回 (可选目标, 最少, 最多)；不需要指定目标返回 ([], 0, 0)；不能用返回 None。"""
        def ok(q):
            return not (color == "black" and self.has(q, "帷幕")) and not (q is p and p.t.get("禁己"))
        others = [] if p.t.get("禁外") else [q for q in self.order(p, False) if ok(q)]
        far = self.has(p, "奇才") or self.has(p, "奇才·界")
        free = self.lianzhu_seat(p)
        everyone = [q for q in ([p] if p.t.get("禁外") else self.order(p)) if ok(q)]
        if name == "过河拆桥":
            t = [q for q in others if self.all_cards(q) or q.judge]
        elif name == "顺手牵羊":
            t = [q for q in others if (self.all_cards(q) or q.judge) and not self.has(q, "谦逊")
                 and (far or q.seat == free or self.distance(p, q, sub_ids) <= 1)]
        elif name == "决斗":
            t = [q for q in others if self.can_be_sha(q)]
        elif name == "火攻":
            t = [q for q in everyone if any(c.id not in sub_ids for c in q.hand)]
        elif name == "借刀杀人":
            t = [q for q in others if "weapon" in q.equip and self.sha_targets(q)]
            if not t:
                return None
            return [q.seat for q in self.alive()], 2, 2
        elif name == "铁索连环":
            return ([q.seat for q in everyone], 1, min(2, len(everyone))) if everyone else None
        elif name == "乐不思蜀":
            t = [q for q in others if not self.has(q, "谦逊") and all(n != name for _, n in q.judge)]
        elif name == "兵粮寸断":
            reach = 2 if self.has(p, "断粮") else 1
            t = [q for q in others if all(n != name for _, n in q.judge) and (far or q.seat == free or self.distance(p, q, sub_ids) <= reach)]
        elif name == "闪电":
            return ([], 0, 0) if ok(p) and all(n != name for _, n in p.judge) else None
        elif name in ("南蛮入侵", "万箭齐发"):
            return ([], 0, 0) if others else None
        elif name == "无中生有":
            return None if p.t.get("禁己") else ([], 0, 0)
        else:
            return [], 0, 0
        return ([q.seat for q in t], 1, 1) if t else None

    def use_trick(self, p, use, targets):
        name = use.name
        what = "" if not targets else "对 %s " % "、".join("自己" if q is p else q.name for q in targets)
        self.emit("使用", "%s %s使用 %s%s" % (p.name, what, use.text, "（%s）" % use.skill if use.skill else ""),
                  seat=p.seat, targets=[q.seat for q in targets], card=name)
        if name in DELAYED:
            q = targets[0] if targets else p
            if name == "闪电":
                self.bolts[use.subs[0].id] = p.seat
            self.mark(p, q, 1.5)
            yield from self.move(use.subs, "judge", q, as_name=name, how=use)
            return
        yield from self.move(use.subs, "process", how=use)
        if use.suit == "♣" and self.has(p, "彰名"):
            use.no_wuxie = use.no_reply = True
        yield from self.jizhi(p)
        yield from self.fenwei(p, use, targets)
        yield from getattr(self, "tk_" + TRICK_FN[name])(p, use, targets)
        self.cleanup(use)

    def lands(self, use, p, q, mute=None, sole=False):
        """锦囊对 q 是否真的生效：先看有没有被奋威作废，再问无懈可击，最后处理谦逊。"""
        if q.seat in use.void:
            self.emit("无效", "【%s】对 %s 无效" % (use.name, q.name))
            return False
        if (yield from self.ask_wuxie(use, p, q, mute)):
            return False
        yield from self.struck(use, p, q, sole)
        return q.alive

    def tk_aoe(self, p, use, targets):
        need = "杀" if use.name == "南蛮入侵" else "闪"
        mute = set()
        sole = len(self.alive()) == 2
        for q in self.order(p, False):
            if not q.alive or (use.color == "black" and self.has(q, "帷幕")):
                continue
            if self.armor(q) == "藤甲":
                self.emit("无效", "%s 的【藤甲】挡住了【%s】" % (q.name, use.name))
                continue
            if not (yield from self.lands(use, p, q, mute, sole)):
                continue
            got = None if use.no_reply else (yield from self.ask_card(q, need, "%s 的【%s】：打出一张【%s】吗？" % (p.name, use.name, need),
                                           source=p.seat, card=use.name, damage=1))
            if got:
                self.cleanup(got)
            else:
                yield from self.damage(p, q, 1, use, why=use.name, blame=0.3)

    def tk_draw2(self, p, use, targets):
        if (yield from self.lands(use, p, p, sole=True)):
            yield from self.draw(p, 2, "无中生有")

    def tk_peach(self, p, use, targets):
        mute = set()
        for q in self.order(p):
            if q.hp < q.max_hp and not (use.color == "black" and self.has(q, "帷幕")) and not self.barred(p, q):
                if (yield from self.lands(use, p, q, mute)):
                    self.heal(q, 1, "桃园结义")

    def tk_harvest(self, p, use, targets):
        pool = self.top(len(self.alive()))
        yield from self.move(pool, "process")
        self.emit("效果", "【五谷丰登】亮出：%s" % "、".join("%s(%d)" % (c.text, c.id) for c in pool))
        mute = set()
        for q in self.order(p):
            if not q.alive or not pool or (use.color == "black" and self.has(q, "帷幕")) or self.barred(p, q):
                continue
            if not (yield from self.lands(use, p, q, mute)):
                continue
            if len(pool) == 1:
                c = pool[0]
            else:
                a = yield Req(q.seat, "pick", "五谷丰登：选一张牌", [opt("card:%d" % c.id, c.text) for c in pool], skill="五谷丰登")
                c = self.cards[int(a["choice"][5:])]
            pool.remove(c)
            self.emit("获得", "%s 拿走了 %s" % (q.name, c.text), seat=q.seat)
            yield from self.move([c], "hand", q)
        for c in pool:
            self.settle(c)

    def tk_dismantle(self, p, use, targets):
        q = targets[0]
        if not (yield from self.lands(use, p, q, sole=True)):
            return
        c, _h = yield from self.pick_from(p, q, use.name, "hej", act="弃")
        if c:
            self.mark_take(p, q, c)
            yield from self.drop(q, [c], use.name)

    def tk_snatch(self, p, use, targets):
        q = targets[0]
        if not (yield from self.lands(use, p, q, sole=True)):
            return
        c, hidden = yield from self.pick_from(p, q, use.name, "hej")
        if c:
            self.mark_take(p, q, c)
            yield from self.gain(p, q, c, hidden, use.name)

    def mark_take(self, p, q, c):
        name = next((n for x, n in q.judge if x is c), None)
        if name == "闪电":                          # 闪电谁都怕，拆掉它算不上多大的人情
            line = [r.seat for r in self.order(q)[1:3]]
            deep = 0.1 if p.seat in line[:1] else 0.25 if p.seat in line else 0.5       # 下一个就劈到自己，拆它多半是自保
            if self.bolts.get(c.id) == q.seat:      # 人家自己挂的，本来就不怕
                deep = min(deep, 0.15)
            self.mark(p, q, 0, 0.4, face=1.2, deep=deep)
        elif name:
            self.mark(p, q, 0, 1.5 if name == "乐不思蜀" else 1.2)
        else:
            self.mark(p, q, 1)

    def tk_duel(self, p, use, targets):
        q = targets[0]
        self.mark(p, q, 0.8)
        if (yield from self.lands(use, p, q, sole=True)):
            yield from self.duel(p, q, use)

    def duel(self, p, q, use):
        """p 对 q 决斗，q 先出杀。"""
        me, foe = q, p
        while me.alive and foe.alive:
            for i in range(2 if self.has(foe, "无双") else 1):
                got = None if use.no_reply and me is not use.user else (yield from self.ask_card(me, "杀", "与 %s 决斗，打出【杀】吗？%s" % (
                    foe.name, "（对方有无双，这是第 %d 张，共需 2 张）" % (i + 1) if self.has(foe, "无双") else ""),
                    source=foe.seat, card="决斗", damage=1, starter=p.seat))
                if not got:
                    yield from self.damage(foe, me, 1, use, why="决斗", blame=0.5 if foe is p else 0.1)
                    return
                if use.skill != "势斩" and (me is not p or use.skill == "离间"):       # 明明可以认输却选择接着打，也是一种态度
                    self.watch.act(self, me, foe, h=0.45 if use.skill == "离间" else 0.25, force=True)
                self.cleanup(got)
            me, foe = foe, me

    def tk_fire(self, p, use, targets):
        q = targets[0]
        if not (yield from self.lands(use, p, q, sole=True)) or not q.hand:
            return
        got = yield from self.ask_cards(q, "火攻", "火攻：展示一张手牌", q.hand, 1, source=p.seat)
        c = got[0]
        self.known[c.id] = {r.seat for r in self.players} - {q.seat}
        self.emit("展示", "%s 展示了 %s" % (q.name, c.text), seat=q.seat)
        same = [x for x in p.hand if x.suit == c.suit and x is not c and x.id not in self.locked]
        if not same:
            return
        pay = yield from self.ask_cards(p, "火攻", "火攻：弃一张 %s 手牌，对 %s 造成 1 点火焰伤害？" % (c.suit, q.name), same, 1,
                                        optional=True, target=q.seat)
        if pay:
            yield from self.drop(p, pay, "火攻")
            yield from self.damage(p, q, 1, use, "火焰", why="火攻")

    def tk_chain(self, p, use, targets):
        for q in targets:
            if q.alive and (yield from self.lands(use, p, q, sole=len(targets) == 1)):
                yield from self.chain(q)

    def chain(self, q):
        q.chained = not q.chained
        self.emit("铁索", "%s 的武将牌%s" % (q.name, "横置" if q.chained else "重置"), seat=q.seat)
        if q.chained:
            yield from self.faen(q)

    def tk_borrow(self, p, use, targets):
        q, r = targets
        if not (yield from self.lands(use, p, q, sole=True)):
            return

        def check(u):
            if r.seat not in self.sha_targets(q, [c.id for c in u.subs]):
                return "用掉这张装备后就够不着目标了"
        got = None
        if r.alive and r.seat in self.sha_targets(q):
            got = yield from self.ask_card(q, "杀", "借刀杀人：对 %s 使用【杀】，否则武器归 %s" % (r.name, p.name),
                                           check=check, verb="使用", card="借刀杀人", source=p.seat, target=r.seat)
        if got:
            self.mark(p, r, 0.5)
            yield from self.use_sha(q, got, [r])
        elif "weapon" in q.equip and p.alive:
            self.mark(p, q, 0.6)
            yield from self.gain(p, q, q.equip["weapon"], False, "借刀杀人")

    # ================= 出牌阶段 =================
    def play_options(self, p):
        out = []
        wine = self.has(p, "乡害")
        for c in self.free(p):
            tag = "%s(%d)" % (c.text, c.id)
            if c.name in SHA:
                seats = self.sha_seats(p, [Use(c.name, [c], None, p)])
                if seats:
                    out.append(opt("card:%d" % c.id, tag, targets=seats, tmin=1, tmax=min(len(seats), self.sha_max(p, [c.id])), use="杀"))
            elif c.name == "桃":
                if p.hp < p.max_hp and not p.t.get("禁己"):
                    out.append(opt("card:%d" % c.id, tag + " 回复1点体力", use="桃"))
            elif c.name == "酒":
                if not p.t.get("喝过酒") and not p.t.get("禁己"):
                    out.append(opt("card:%d" % c.id, tag + " 下一张杀伤害+1", use="酒"))
            elif slot_of(c.name):
                if wine or p.t.get("禁己"):
                    continue
                old = p.equip.get(slot_of(c.name))
                out.append(opt("card:%d" % c.id, "%s 装备%s" % (tag, "，换下 " + old.text if old else ""), use="装备"))
            elif c.name in INSTANT + DELAYED and c.name != "无懈可击":
                t = self.trick_targets(p, c.name, c.color, [c.id])
                if t:
                    extra = {"targets": t[0], "tmin": t[1], "tmax": t[2]} if t[2] else {}
                    label = tag
                    if c.name == "借刀杀人":
                        label += "（目标按顺序写：谁的刀、杀谁）"
                        extra["pairs"] = self.borrow_pairs(p, c.color)
                    out.append(opt("card:%d" % c.id, label, use=c.name, **extra))
                if c.name == "铁索连环":
                    out.append(opt("recast:%d" % c.id, tag + " 重铸，换一张牌", use="重铸"))
        mine, hand = self.mine(p), self.free(p)
        usable = hand + list(p.equip.values())

        def ids(cards):
            return [c.id for c in cards]
        if self.sha_quota(p) or self.lianzhu_seat(p):
            for o in self.card_ways(p, "杀"):
                if o["id"].startswith("card:"):
                    continue
                subs = [self.cards[i] for i in o["cards"]["from"]]
                red = [c for c in subs if c.color == "red"][:2]
                seats = self.sha_seats(p, [Use("杀", [c], o["id"], p) for c in subs] if o["cards"]["min"] == 1 else [
                    Use("杀", red if len(red) == 2 else [], o["id"], p)])
                if seats:
                    last = len(p.hand) == o["cards"]["min"]     # 可能是最后的手牌，方天画戟能多指定
                    most = self.sha_max(p, ids(p.hand) if last else [])
                    out.append(dict(opt(o["id"], o["label"], targets=seats, tmin=1, tmax=min(len(seats), most), use="杀"),
                                    cards=o["cards"]))
            seats = self.sha_seats(p, [None])
            if seats and self.has(p, "激将") and not p.t.get("激将无人") and any(q.kingdom == "蜀" for q in self.order(p, False)):
                out.append(opt("激将", "激将：请其他蜀势力角色替你出【杀】", targets=seats, tmin=1,
                               tmax=min(len(seats), self.sha_max(p, [])), use="杀"))
        for skill, cards, n, color in (
                ("奇袭", [c for c in usable if c.color == "black" and c.name != "过河拆桥"], 1, "black"),
                ("国色", [c for c in usable if c.suit == "♦"], 1, "red"),
                ("断粮", [c for c in usable if c.color == "black" and c.kind != "锦囊"], 1, "black"),
                ("火计", [c for c in hand if c.color == "red" and c.name != "火攻"], 1, "red"),
                ("连环", [c for c in hand if c.suit == "♣" and c.name != "铁索连环"], 1, "black"),
                ("乱击", hand, 2, None)):
            if not self.has(p, skill) or len(cards) < n:
                continue
            if skill == "乱击" and not any(sum(c.suit == s for c in cards) > 1 for s in SUITS):
                continue
            t = self.trick_targets(p, CONVERT[skill], color)
            if t:
                o = opt(skill, "%s：当【%s】使用" % (skill, CONVERT[skill]), cards=ids(cards), cmin=n, use=CONVERT[skill])
                if t[2]:
                    o["targets"] = {"from": t[0], "min": t[1], "max": t[2]}
                out.append(o)
            if skill == "连环":
                out.append(opt("连环重铸", "连环：重铸一张♣手牌，换一张牌", cards=ids(cards), use="重铸"))

        others = [q.seat for q in self.order(p, False)]
        if self.has(p, "仁德") and p.hand:
            out.append(opt("仁德", "仁德：把手牌交给别人", cards=ids(p.hand), cmin=1, cmax=len(p.hand), targets=others, use="技能"))
        if self.has(p, "制衡") and mine and not p.t.get("制衡"):
            out.append(opt("制衡", "制衡：弃几张摸几张", cards=ids(mine), cmin=1, cmax=len(mine), use="技能"))
        if self.has(p, "苦肉"):
            out.append(opt("苦肉", "苦肉：失去1点体力，摸两张牌", use="技能"))
        if self.has(p, "反间") and p.hand and not p.t.get("反间"):
            out.append(opt("反间", "反间：让对方猜花色", targets=others, use="技能"))
        loose = [c for c in p.hand if c.id not in self.locked]
        if self.has(p, "结姻") and len(loose) >= 2 and not p.t.get("结姻"):
            men = [q.seat for q in self.order(p, False) if q.gender == "男" and q.hp < q.max_hp]
            if men:
                out.append(opt("结姻", "结姻：弃两张手牌，两人各回复1点体力", cards=ids(loose), cmin=2, targets=men, use="技能"))
        if self.has(p, "青囊") and loose and not p.t.get("青囊"):
            hurt = [q.seat for q in self.order(p) if q.hp < q.max_hp]
            if hurt:
                out.append(opt("青囊", "青囊：弃一张手牌，治疗一人", cards=ids(loose), targets=hurt, use="技能"))
        if self.has(p, "离间") and mine and not p.t.get("离间"):
            men = [q.seat for q in self.order(p, False) if q.gender == "男"]
            if len(men) >= 2:
                out.append(opt("离间", "离间：弃一张牌，第一个人视为对第二个人决斗，第二个人先出杀", cards=ids(mine), targets=men,
                               tmin=2, use="技能"))
        if self.has(p, "强袭") and not p.t.get("强袭"):
            near = [q.seat for q in self.order(p, False) if self.in_range(p, q)]
            arms = [c.id for c in mine if c.name in WEAPONS]
            if near:
                out.append(opt("强袭:体力", "强袭：失去1点体力，造成1点伤害", targets=near, use="技能"))
                if arms:
                    out.append(opt("强袭:武器", "强袭：弃一张武器牌，造成1点伤害", cards=arms, targets=near, use="技能"))
        if self.has(p, "驱虎") and p.hand and not p.t.get("驱虎"):
            big = [q.seat for q in self.order(p, False) if q.hp > p.hp and q.hand]
            if big:
                out.append(opt("驱虎", "驱虎：和体力比你多的人拼点", targets=big, use="技能"))
        if self.has(p, "天义") and p.hand and not p.t.get("天义"):
            t = [q.seat for q in self.order(p, False) if q.hand]
            if t:
                out.append(opt("天义", "天义：拼点，赢了强化【杀】", targets=t, use="技能"))
        if self.has(p, "乱武") and "乱武" not in p.used_limit:
            out.append(opt("乱武", "乱武（限定技）：所有其他人出【杀】或掉血", use="技能"))
        self.new_options(p, out, mine, hand)
        return out

    def play_check(self, p, a):
        """选项范围之外还要细查的规则。"""
        ch, subs, tg = a["choice"], a.get("cards", []), a.get("targets", [])
        if ch.startswith("card:"):
            c = self.cards[int(ch[5:])]
            if c.name == "借刀杀人":
                return self.borrow_check(p, c.color, self.P(tg[0]), self.P(tg[1]))
            return None
        if CONVERT.get(ch) == "杀":
            if ch == "激将":
                return None
            if not self.sha_quota(p, subs) and tg != [self.lianzhu_seat(p)]:
                return "用掉这张武器后，这回合不能再出【杀】了"
            ok = self.sha_targets(p, subs, use=Use("杀", [self.cards[i] for i in subs], ch, p))
            far = [s for s in tg if s not in ok]
            if far:
                return "用这样的牌出【杀】够不着 %s" % "、".join(self.P(s).name for s in far)
            if len(tg) > self.sha_max(p, subs):
                return "这张【杀】最多指定 %d 个目标" % self.sha_max(p, subs)
        elif ch == "乱击":
            if self.cards[subs[0]].suit != self.cards[subs[1]].suit:
                return "乱击要两张花色相同的手牌"
        elif ch in ("断粮", "奇袭"):
            t = self.trick_targets(p, CONVERT[ch], "black", subs)
            if not t or tg[0] not in t[0]:
                return "用掉这张装备后够不着这个人"
        elif ch == "强袭:武器":
            if not self.in_range(p, self.P(tg[0]), subs):
                return "弃掉这把武器后够不着这个人"
        elif ch == "离间":
            if not self.can_be_sha(self.P(tg[1])):
                return "第二个人有【空城】，不能成为决斗目标"
        else:
            return self.new_check(p, ch, [self.cards[i] for i in subs], [self.P(s) for s in tg])
        return None

    def do_play(self, p, a):
        ch, tg = a["choice"], [self.P(s) for s in a.get("targets", [])]
        subs = [self.cards[i] for i in a.get("cards", [])]
        if ch.startswith("recast:") or ch == "连环重铸":
            c = subs[0] if subs else self.cards[int(ch[7:])]
            self.emit("重铸", "%s 重铸了 %s" % (p.name, c.text), seat=p.seat)
            yield from self.move([c], "discard")
            yield from self.draw(p, 1, "重铸")
            return
        if ch.startswith("card:"):
            c = self.cards[int(ch[5:])]
            use = Use(c.name, [c], None, p)
        elif ch in CONVERT:
            if ch == "激将":
                use = yield from self.call_help(p, "杀", ch, "蜀", {"target": tg[0].seat, "source": p.seat})
                if not use:
                    p.t["激将无人"] = True
                    return
                tg = [q for q in tg if q.alive]
                if not tg or not p.alive:
                    self.cleanup(use)
                    return
                use.skill = ch
            else:
                use = Use(CONVERT[ch], subs, short(ch), p)
        elif ch == "矫诏:用":
            use = Use(p.t["矫诏牌"][1], [self.cards[p.t.pop("矫诏牌")[0]]], "矫诏", p)
        else:
            yield from getattr(self, "sk_" + SKILL_FN[ch])(p, ch, subs, tg)
            return
        if use.is_sha:
            p.t["杀"] = p.t.get("杀", 0) + 1
            yield from self.use_sha(p, use, tg)
        elif use.name == "桃":
            self.emit("使用", "%s 使用 %s" % (p.name, use.text), seat=p.seat, card="桃")
            yield from self.move(use.subs, "process", how=use)
            self.heal(p, 1)
            self.cleanup(use)
        elif use.name == "酒":
            self.emit("使用", "%s 使用 %s，本回合下一张【杀】伤害+1" % (p.name, use.text), seat=p.seat, card="酒")
            p.t["喝过酒"], p.t["酒"] = True, 1
            yield from self.move(use.subs, "process", how=use)
            self.cleanup(use)
        elif slot_of(use.name):
            yield from self.use_equip(p, use.subs[0])
        else:
            yield from self.use_trick(p, use, tg)

    # ================= 主动技能 =================
    def use_equip(self, p, c):
        """使用一张装备牌，同一栏的旧装备进弃牌堆。"""
        self.emit("装备", "%s 装备了 %s" % (p.name, c.text), seat=p.seat, card=c.name)
        yield from self.move([c], "process", how=Use(c.name, [c], None, p))
        old = p.equip.get(slot_of(c.name))
        if old:
            yield from self.move([old], "discard")
        if p.alive and self.loc[c.id][0] == "process" and slot_of(c.name) not in p.equip:
            yield from self.move([c], "equip", p)
        self.settle(c)

    def must_drop(self, q, n, why):
        cards = self.mine(q)
        if not cards or n <= 0:
            return
        n = min(n, len(cards))
        got = cards if n == len(cards) else (yield from self.ask_cards(q, why, "%s：弃 %d 张牌" % (why, n), cards, n))
        yield from self.drop(q, got, why)

    def pindian(self, p, q, why, card=None, bonus=0):
        """拼点，返回 p 是否赢。card 是 p 已经定好的牌，bonus 是 p 额外加的点数。p 的最终点数留在 self.point 里。"""
        a = card or (yield from self.ask_cards(p, "拼点", "%s：和 %s 拼点，出一张手牌（点数大的赢）" % (why, q.name), p.hand, 1, target=q.seat))[0]
        b = (yield from self.ask_cards(q, "拼点", "%s：%s 找你拼点，出一张手牌（点数大的赢）" % (why, p.name), q.hand, 1, target=p.seat))[0]
        x, y = (min(13, c.rank + more + 2 * self.has(r, "明伐")) for c, r, more in ((a, p, bonus), (b, q, 0)))
        win = x > y
        self.point = x
        tail = "（点数算 %d 比 %d）" % (x, y) if (x, y) != (a.rank, b.rank) else ""
        self.emit("拼点", "拼点：%s 出 %s，%s 出 %s，%s%s" % (p.name, a.text, q.name, b.text, p.name + ("赢" if win else "没赢"), tail))
        yield from self.move([a], "discard")
        yield from self.move([b], "discard")
        return win

    def sk_rende(self, p, ch, subs, tg):
        q = tg[0]
        names = "、".join("%s(%d)" % (c.text, c.id) for c in subs)
        self.emit("技能", "%s 发动【仁德】，给了 %s %d 张手牌" % (p.name, q.name, len(subs)),
                  {p.seat: "你【仁德】给了 %s：%s" % (q.name, names), q.seat: "%s【仁德】给了你：%s" % (p.name, names)},
                  "%s【仁德】给了 %s：%s" % (p.name, q.name, names))
        self.mark(p, q, 0, 0.6 * len(subs))
        yield from self.move(subs, "hand", q, seen={p.seat, q.seat})
        before = p.t.get("仁德", 0)
        p.t["仁德"] = before + len(subs)
        if before < 2 <= p.t["仁德"]:
            self.heal(p, 1, "仁德")

    def sk_zhiheng(self, p, ch, subs, tg):
        p.t[ch] = True
        self.emit("技能", "%s 发动【制衡】" % p.name)
        yield from self.drop(p, subs, "制衡")
        yield from self.draw(p, len(subs), "制衡")

    def sk_kurou(self, p, ch, subs, tg):
        self.emit("技能", "%s 发动【苦肉】" % p.name)
        yield from self.lose_hp(p, 1, "苦肉")
        yield from self.draw(p, 2, "苦肉")

    def sk_fanjian(self, p, ch, subs, tg):
        p.t[ch], q = True, tg[0]
        self.emit("技能", "%s 对 %s 发动【反间】" % (p.name, q.name))
        self.mark(p, q, 0.5)
        a = yield Req(q.seat, "option", "反间：猜一种花色，猜错受到 1 点伤害", [opt("suit:" + s, s) for s in SUITS], skill="反间", source=p.seat)
        suit = a["choice"][5:]
        c = self.rng.pick(sorted(p.hand, key=lambda x: x.id))
        self.emit("展示", "%s 猜 %s，拿到并展示 %s" % (q.name, suit, c.text), seat=q.seat)
        yield from self.move([c], "hand", q)
        if c.suit != suit:
            yield from self.damage(p, q, 1, why="反间")

    def sk_jieyin(self, p, ch, subs, tg):
        p.t[ch] = True
        self.emit("技能", "%s 对 %s 发动【结姻】" % (p.name, tg[0].name))
        self.mark(p, tg[0], 0, 1.5)
        yield from self.drop(p, subs, ch)
        self.heal(p, 1, ch)
        self.heal(tg[0], 1, ch, src=p)

    def sk_qingnang(self, p, ch, subs, tg):
        p.t[ch] = True
        self.emit("技能", "%s 对 %s 发动【青囊】" % (p.name, "自己" if tg[0] is p else tg[0].name))
        self.mark(p, tg[0], 0, 1.5)
        yield from self.drop(p, subs, ch)
        self.heal(tg[0], 1, ch, src=p)

    def sk_lijian(self, p, ch, subs, tg):
        p.t[ch] = True
        a, b = tg
        self.emit("技能", "%s 发动【离间】，%s 视为对 %s 使用【决斗】" % (p.name, a.name, b.name))
        self.mark(p, a, 0.7)
        self.mark(p, b, 0.7)
        yield from self.drop(p, subs, ch)
        use = Use("决斗", [], "离间", a)
        use.no_wuxie = True
        if a.alive and b.alive:
            yield from self.duel_forced(a, b, use)

    def duel_forced(self, a, b, use):
        keep = {k: list(v) for k, v in self.ledger.items() if k in ((a.seat, b.seat), (b.seat, a.seat))}
        self.watch.shut = {a.seat, b.seat}
        try:                # 被离间打起来的伤害不算两人之间的敌意
            yield from self.duel(a, b, use)
        finally:
            self.watch.shut = ()
            for k in ((a.seat, b.seat), (b.seat, a.seat)):
                if k in keep:
                    self.ledger[k] = keep[k]
                else:
                    self.ledger.pop(k, None)

    def sk_qiangxi(self, p, ch, subs, tg):
        p.t["强袭"] = True
        self.emit("技能", "%s 对 %s 发动【强袭】" % (p.name, tg[0].name))
        if subs:
            yield from self.drop(p, subs, "强袭")
        else:
            yield from self.lose_hp(p, 1, "强袭")
        if p.alive:
            yield from self.damage(p, tg[0], 1, why="强袭")

    def sk_quhu(self, p, ch, subs, tg):
        p.t[ch], q = True, tg[0]
        self.emit("技能", "%s 对 %s 发动【驱虎】" % (p.name, q.name))
        self.mark(p, q, 0.5)
        if (yield from self.pindian(p, q, ch)):
            seats = [r.seat for r in self.order(q, False) if self.in_range(q, r)]
            r = yield from self.ask_target(p, ch, "驱虎：让 %s 伤害谁？" % q.name, seats, optional=False, source=q.seat)
            if r:
                self.mark(p, r, 0.8)
                yield from self.damage(q, r, 1, why="驱虎", blame=0)
        else:
            yield from self.damage(q, p, 1, why="驱虎", blame=0)

    def sk_tianyi(self, p, ch, subs, tg):
        p.t[ch] = "拼点中"
        self.emit("技能", "%s 对 %s 发动【天义】" % (p.name, tg[0].name))
        self.mark(p, tg[0], 0.3)
        p.t[ch] = "赢" if (yield from self.pindian(p, tg[0], ch)) else "输"

    def sk_luanwu(self, p, ch, subs, tg):
        p.used_limit.add(ch)
        self.emit("技能", "%s 发动限定技【乱武】" % p.name)
        for q in self.order(p, False):
            if not q.alive or not p.alive:
                continue
            rest = self.order(q, False)
            near = min(self.distance(q, r) for r in rest)

            def seats(ids=()):
                return [r.seat for r in rest if r.alive and self.distance(q, r) == near and r.seat in self.sha_targets(q, ids)]
            ways = []
            if seats():
                for o in self.card_ways(q, "杀"):
                    ways.append(dict(o, targets={"from": seats(), "min": 1, "max": 1}))

            def check(a):
                if a["choice"] != "lose" and a["targets"][0] not in seats(a.get("cards", [])):
                    return "用掉这张装备后够不着这个人"
            a = {"choice": "lose"}
            if ways:
                a = yield Req(q.seat, "option", "乱武：对距离最近的角色使用【杀】，或失去 1 点体力",
                              ways + [opt("lose", "失去 1 点体力")], check=check, skill=ch, source=p.seat)
            if a["choice"] == "lose":
                yield from self.lose_hp(q, 1, ch)
            else:
                yield from self.use_sha(q, self.make_use(q, "杀", a), [self.P(a["targets"][0])])


TRICK_FN = {"过河拆桥": "dismantle", "顺手牵羊": "snatch", "决斗": "duel", "借刀杀人": "borrow", "无中生有": "draw2",
            "南蛮入侵": "aoe", "万箭齐发": "aoe", "五谷丰登": "harvest", "桃园结义": "peach", "火攻": "fire", "铁索连环": "chain"}
SKILL_FN = {"仁德": "rende", "制衡": "zhiheng", "苦肉": "kurou", "反间": "fanjian", "结姻": "jieyin", "青囊": "qingnang",
            "离间": "lijian", "强袭:体力": "qiangxi", "强袭:武器": "qiangxi", "驱虎": "quhu", "天义": "tianyi", "乱武": "luanwu", **NEW_FN}
__all__ = ["ALL", "Engine", "RANK_TEXT", "ROLE_NAMES", "ROLE_SETS", "STANDARD"]
