"""界限突破、一将成名、移动版新将、谋攻篇和斗地主的技能结算。

Engine 在各个时机调用这里的 s_ 开头的方法。提问单的 tone 说明这件事对目标是好是坏，给托管大脑参考。
"""
from .base import PASS, Req, Use, opt
from .cards import BASIC, DELAYED, INSTANT, SHA, SUITS, TRICKS, WEAPONS, slot_of
from .generals import short

SLOTS = ("weapon", "armor", "plus", "minus")
KINDS = ("基本", "锦囊", "装备")
NEW_CONVERT = {"武圣·界": "杀", "龙胆·界": "杀", "龙胆·界:桃": "桃", "龙胆·界:酒": "酒", "乡害": "酒"}
NEW_FN = {"仁德·界": "rende_new", "义绝": "yijue", "荐言": "jianyan", "机捷": "jijie", "制衡·界": "zhiheng_new", "攻心": "gongxin",
          "苦肉·界": "kurou_new", "反间·界": "fanjian_new", "国色·界:乐": "guose_new", "国色·界:解": "guose_new",
          "结姻·界:弃": "jieyin_new", "结姻·界:装": "jieyin_new", "慎行": "shenxing", "纵玄": "zongxuan", "青囊·界": "qingnang_new",
          "势斩": "shizhan", "明鉴": "mingjian", "品第": "pindi", "矫诏": "jiaozhao", "忠鉴": "zhongjian", "安恤": "anxu",
          "除害": "chuhai", "睦阵:给": "muzhen", "睦阵:装": "muzhen", "戎备": "rongbei", "连诛": "lianzhu", "镇围": "zhenwei"}


def kind_of(name):
    return "基本" if name in BASIC else "锦囊" if name in TRICKS else "装备"


def ids(cards):
    return [c.id for c in cards]


def texts(cards):
    return "、".join(c.text for c in cards)


class Skills:
    # ================= 小工具 =================
    def say(self, p, skill, tail="", **kw):
        self.emit("技能", "%s 发动【%s】%s" % (p.name, short(skill), tail), seat=p.seat, **kw)

    def seats(self, start, include=True, ok=None):
        return [q.seat for q in self.order(start, include) if ok is None or ok(q)]

    def top_most(self, p, key):
        """p 的这一项是不是全场最多（并列也算）。"""
        value = {"hand": lambda q: len(q.hand), "hp": lambda q: q.hp, "equip": lambda q: len(q.equip)}[key]
        return value(p) == max(value(q) for q in self.alive())

    def note_skip(self, p, phase):
        p.t.setdefault("跳过", []).append(phase)

    def fetch(self, want):
        """从牌堆随机找一张符合条件的牌，牌堆没有就找弃牌堆。"""
        for zone in (self.deck, self.discard):
            ok = sorted((c for c in zone if want(c)), key=lambda c: c.id)
            if ok:
                return self.rng.pick(ok)
        return None

    def obtain(self, p, cards, why):
        """从牌堆（只有本人知道）或弃牌堆（大家看得到）拿牌。"""
        open_ = [c for c in cards if self.loc[c.id][0] == "discard"]
        dark = [c for c in cards if c not in open_]
        if dark:
            self.emit("获得", "%s 从牌堆获得 %d 张牌（%s）" % (p.name, len(dark), why),
                      {p.seat: "你从牌堆得到 %s（%s）" % ("、".join("%s(%d)" % (c.text, c.id) for c in dark), why)},
                      "%s 从牌堆得到 %s（%s）" % (p.name, texts(dark), why), seat=p.seat)
            yield from self.move(dark, "hand", p, seen={p.seat})
        if open_:
            self.emit("获得", "%s 从弃牌堆获得 %s（%s）" % (p.name, texts(open_), why), seat=p.seat)
            yield from self.move(open_, "hand", p)

    def hand_over(self, p, q, cards, why, public=False):
        """p 把牌交给 q。从装备区给的牌大家看得到。"""
        if not cards:
            return
        shown = [c for c in cards if public or self.loc[c.id][0] != "hand"]
        dark = [c for c in cards if c not in shown]
        if shown:
            self.emit("技能", "%s 把 %s 交给 %s（%s）" % (p.name, texts(shown), q.name, why), seat=p.seat)
            yield from self.move(shown, "hand", q)
        if dark:
            names = "、".join("%s(%d)" % (c.text, c.id) for c in dark)
            self.emit("技能", "%s 把 %d 张手牌交给 %s（%s）" % (p.name, len(dark), q.name, why),
                      {p.seat: "你把 %s 交给了 %s（%s）" % (names, q.name, why), q.seat: "%s 交给你 %s（%s）" % (p.name, names, why)},
                      "%s 把 %s 交给 %s（%s）" % (p.name, names, q.name, why), seat=p.seat)
            yield from self.move(dark, "hand", q, seen={p.seat, q.seat})

    def set_equip(self, p, q, c, why):
        """把装备牌直接放进 q 的空栏（不算使用）。"""
        self.emit("装备", "%s 把 %s 放进%s装备区（%s）" % (p.name, c.text, "自己的" if p is q else " %s 的" % q.name, why), seat=q.seat, card=c.name)
        yield from self.move([c], "equip", q)

    def show(self, p, cards, why):
        self.emit("展示", "%s 展示了 %s（%s）" % (p.name, texts(cards), why), seat=p.seat)
        for c in cards:
            if self.loc[c.id] == ("hand", p.seat):
                self.known[c.id] = {r.seat for r in self.players} - {p.seat}

    def choose(self, p, skill, prompt, options, optional=True, **ctx):
        """在几个选项里选一个，返回回答。只剩一个必选项时不问。"""
        options = options + ([PASS] if optional else [])
        if len(options) == 1 and "cards" not in options[0] and "targets" not in options[0]:
            return {"choice": options[0]["id"]}
        return (yield Req(p.seat, "option", prompt, options, skill=skill, **ctx))

    def choose_people(self, p, skill, prompt, seats, most, **ctx):
        if not seats or most < 1:
            return []
        a = yield Req(p.seat, "target", prompt, [opt("ok", "选择目标", targets=seats, tmin=1, tmax=min(most, len(seats))), PASS],
                      skill=skill, **ctx)
        return [self.P(s) for s in a.get("targets", [])]

    def lose_max(self, p, why):
        p.max_hp -= 1
        p.hp = min(p.hp, p.max_hp)
        self.emit("体力上限", "%s 减 1 点体力上限，现在 %d/%d（%s）" % (p.name, p.hp, p.max_hp, why), seat=p.seat, hp=p.hp)

    def swap_skill(self, p, old, new):
        p.skills = [s for s in p.skills if s not in old] + list(new)

    def unlock(self, p):
        """体力减少后，黠慧锁住的牌解开。"""
        for i in [i for i, seat in self.locked.items() if seat == p.seat]:
            del self.locked[i]

    def lianzhu_seat(self, p):
        """p 的连诛牌现在在谁手里。"""
        if self.lianzhu and self.lianzhu[1] == p.seat:
            zone, seat = self.loc[self.lianzhu[0]]
            if zone == "hand" and seat != p.seat:
                return seat
        return None

    def barred(self, p, q):
        """才识、明伐的限制：不能对自己或不能对别人用牌。"""
        return bool(p.t.get("禁己") if p is q else p.t.get("禁外"))

    def tokens(self, p):
        """公开可见的标记，给视野用。"""
        out = []
        for name, cards in sorted(p.pile.items()):
            out.append("%s：%s" % (name, texts(cards)) if name == "醇" else "扣着的牌（%s）%d 张" % (name, len(cards)))
        m = p.marks
        if m.get("上限"):
            out.append("手牌上限%+d" % m["上限"])
        if m.get("矫诏"):
            out.append("矫诏已升 %d 级" % m["矫诏"])
        if m.get("明伐"):
            out.append("明伐牌：%s" % self.cards[m["明伐"]].text)
        if m.get("固营"):
            out.append("固营 %d 次" % m["固营"])
        if m.get("谦逊"):
            out.append("谦逊记录：%s" % "、".join(m["谦逊"]))
        if m.get("裸衣"):
            out.append("裸衣生效中")
        if m.get("明鉴"):
            out.append("明鉴：下回合手牌上限和【杀】次数+%d" % m["明鉴"])
        if p.t.get("封技"):
            out.append("本回合非锁定技失效")
        if p.t.get("禁手牌"):
            out.append("本回合不能用手牌")
        return out                      # 被【黠慧】锁住几张不能公开，否则等于告诉别人摸到的是黑牌

    # ================= 失去或得到牌之后 =================
    def after_move(self, cards, zone, p, how, lost):
        if zone == "hand":
            for q, hs, es in lost:
                if q is not p and self.has(q, "黠慧"):
                    self.locked.update({c.id: p.seat for c in hs + es if c.color == "black" and self.loc[c.id] == ("hand", p.seat)})
        for q, hs, es in lost:
            n = len(hs) + len(es)
            q.t["失去"] = q.t.get("失去", 0) + n
            if not q.alive:
                continue
            if hs and not q.hand and self.has(q, "连营·界"):
                who = yield from self.choose_people(q, "连营·界", "连营：失去了最后的手牌，让至多 %d 人各摸一张牌？" % len(hs),
                                                    self.seats(q), len(hs), tone="好", want="牌")
                if who:
                    self.say(q, "连营·界", "，让 %s 各摸一张牌" % "、".join(r.name for r in who))
                    for r in who:
                        self.mark(q, r, 0, 0.6)
                        yield from self.draw(r, 1, "连营")
            if es and q.alive and self.has(q, "旋风"):
                yield from self.xuanfeng(q)
            if how == "弃" and q.alive and self.has(q, "纵玄"):
                yield from self.zongxuan_back(q, [c for c in hs + es if self.loc[c.id][0] == "discard"])
            tp = self.turn_player
            used = isinstance(how, Use)
            if q.alive and q is not tp and used and hs and self.has(q, "涯角"):
                yield from self.yajiao(q, kind_of(how.name))
            if q.alive and tp and q is not tp and tp.alive and n == 1 and (used or how == "弃") and self.has(q, "固营") and not q.t.get("固营"):
                yield from self.guying(q, tp, (hs + es)[0])
        if zone == "hand" and p.alive and how not in ("摸牌", "开局") and self.has(p, "清俭") and p.hand and not p.t.get("清俭"):
            got = yield from self.ask_cards(p, "清俭", "清俭：把哪些手牌扣在武将牌上？当前回合结束时分给别人", p.hand, 1, len(p.hand), optional=True)
            if got:
                p.t["清俭"] = True
                self.say(p, "清俭", "，把 %d 张手牌扣在武将牌上" % len(got))
                yield from self.move(got, "pile", p, seen={p.seat}, as_name="清俭")
        if zone == "equip" and p.alive and self.has(p, "除害") and len(p.equip) >= 3:
            self.swap_skill(p, ("除害", "乡害"), ["彰名"])
            self.say(p, "除害", "，使命成功！体力回满，失去【乡害】，获得【彰名】")
            self.heal(p, p.lost, "除害")

    def xuanfeng(self, q):
        if any(r.hp <= 0 and r.alive for r in self.players):
            return
        hit = []
        for i in range(2):
            seats = self.seats(q, False, lambda r: self.mine(r) and (len(hit) < 2 or r in hit))
            r = yield from self.ask_target(q, "旋风", "旋风：弃置谁的牌？（第 %d 张，共两张）" % (i + 1), seats, tone="坏")
            if not r:
                return
            hit.append(r)
            c, _h = yield from self.pick_from(q, r, "旋风", act="弃")
            if c:
                self.say(q, "旋风", "，弃置 %s 一张牌" % r.name)
                self.mark(q, r, 0.8)
                yield from self.drop(r, [c], "旋风")
            if not q.alive:
                return

    def zongxuan_back(self, q, cards):
        if not cards:
            return
        a = yield Req(q.seat, "cards", "纵玄：把哪些弃掉的牌放回牌堆顶？先写的在上面", [opt("ok", "放回牌堆顶", cards=ids(cards), cmin=1, cmax=len(cards)), PASS],
                      skill="纵玄", cards=[c.to_dict() for c in cards])
        if a["choice"] == "ok":
            self.say(q, "纵玄", "，把 %s 放回牌堆顶" % texts(self.cards[i] for i in a["cards"]))
            self.put_back(a["cards"])

    def yajiao(self, q, kind):
        if not (yield from self.may(q, "涯角", "是否亮出牌堆顶一张牌？", tone="好")):
            return
        c = self.top(1)[0]
        yield from self.move([c], "process")
        self.say(q, "涯角", "，亮出 %s" % c.text)
        if c.kind == kind:
            r = yield from self.ask_target(q, "涯角", "涯角：把 %s 交给谁？" % c.text, self.seats(q), tone="好", want="牌")
            if r:
                self.emit("获得", "%s 得到 %s（涯角）" % (r.name, c.text), seat=r.seat)
                self.mark(q, r, 0, 0.6)
                yield from self.move([c], "hand", r)
        else:
            seats = self.seats(q, False, lambda r: self.in_range(r, q) and (self.mine(r) or r.judge))
            r = yield from self.ask_target(q, "涯角", "涯角：弃置谁区域里的一张牌？", seats, tone="坏")
            if r:
                x, _h = yield from self.pick_from(q, r, "涯角", "hej", act="弃")
                if x:
                    self.mark_take(q, r, x)
                    yield from self.drop(r, [x], "涯角")
        self.settle(c)

    def guying(self, q, tp, c):
        q.t["固营"] = True
        q.marks["固营"] = q.marks.get("固营", 0) + 1
        options = []
        if self.all_cards(tp):
            options.append(opt("give", "随机交给 %s 一张牌" % q.name))
        if self.loc[c.id][0] in ("process", "discard"):
            options.append(opt("back", "让 %s 拿回 %s" % (q.name, c.text)))
        if not options:
            return
        self.say(q, "固营")
        a = yield from self.choose(tp, "固营", "固营：%s 失去了一张牌，你要选一项" % q.name, options, optional=False, source=q.seat)
        if a["choice"] == "give":
            x = self.rng.pick(sorted(self.all_cards(tp), key=lambda k: k.id))
            yield from self.gain(q, tp, x, self.loc[x.id][0] == "hand", "固营")
        elif slot_of(c.name):
            yield from self.use_equip(q, c)
        else:
            self.emit("获得", "%s 拿回了 %s（固营）" % (q.name, c.text), seat=q.seat)
            yield from self.move([c], "hand", q)

    # ================= 回合各阶段 =================
    def s_begin(self, p):
        """回合开始，翻面跳过的回合不算。"""
        p.marks.pop("裸衣", None)
        k = p.marks.pop("明鉴", 0)
        if k:
            p.t["上限"], p.t["多杀"] = k, k

    def s_skip(self, p, phase, key):
        """奋励：某项全场最多时可以跳过对应阶段。"""
        if not self.has(p, "奋励") or not self.top_most(p, key) or (key == "equip" and not p.equip):
            return False
        if (yield from self.may(p, "奋励", "是否跳过%s阶段？" % phase, phase=phase)):
            self.say(p, "奋励", "，跳过%s阶段" % phase)
            return True
        return False

    def s_prepare(self, p):
        if self.has(p, "跋扈"):
            yield from self.draw(p, 1, "跋扈")
        k = p.marks.pop("固营", 0)
        if k and self.has(p, "固营"):
            yield from self.must_drop(p, k, "固营")
        if self.has(p, "勤学"):
            yield from self.qinxue(p)
        if self.has(p, "观星·界"):
            if (yield from self.stargaze(p, 3 if len(self.alive()) < 4 else 5)) == 0:
                p.t["再观星"] = True
        if self.has(p, "洛神·界"):
            while p.alive and (yield from self.may(p, "洛神·界", "是否判定？黑色归你，还能继续", tone="好")):
                c = yield from self.do_judge(p, "洛神")
                if c.color != "black":
                    self.settle(c)
                    break
                if self.loc[c.id][0] == "process":
                    yield from self.move([c], "hand", p)
                    p.t.setdefault("免计", []).append(c.id)

    def qinxue(self, p):
        if len(p.hand) - p.hp < 2:
            return
        self.say(p, "勤学", "，觉醒")
        self.swap_skill(p, ("勤学",), ["攻心"])
        self.lose_max(p, "勤学")
        a = yield from self.choose(p, "勤学", "勤学：选一项", ([opt("heal", "回复 1 点体力")] if p.lost else []) + [opt("draw", "摸两张牌")], optional=False)
        if a["choice"] == "heal":
            self.heal(p, 1, "勤学")
        else:
            yield from self.draw(p, 2, "勤学")

    def s_judge(self, p):
        loose = [c for c in p.hand if c.id not in self.locked]
        if self.has(p, "飞扬") and p.judge and len(loose) >= 2:
            options = [opt("card:%d" % c.id, "弃两张手牌，去掉判定区的【%s】" % n, cards=ids(loose), cmin=2) for c, n in p.judge]
            a = yield from self.choose(p, "飞扬", "飞扬：要去掉判定区的牌吗？", options, judges=[n for _, n in p.judge])
            if a["choice"] != "pass":
                self.say(p, "飞扬")
                yield from self.drop(p, [self.cards[i] for i in a["cards"]], "飞扬")
                yield from self.drop(p, [self.cards[int(a["choice"][5:])]], "飞扬")

    def s_draw(self, p, n):
        """摸牌阶段开始。返回要摸几张，负数表示不摸了。"""
        if self.has(p, "才识"):
            options = [opt("limit", "手牌上限+1，本回合不能对其他角色使用牌")]
            if p.lost:
                options.append(opt("heal", "回复 1 点体力，本回合不能对自己使用牌"))
            a = yield from self.choose(p, "才识", "才识：选一项？", options)
            if a["choice"] == "limit":
                self.say(p, "才识", "，手牌上限+1，本回合不能对其他角色使用牌")
                p.marks["上限"], p.t["禁外"] = p.marks.get("上限", 0) + 1, True
            elif a["choice"] == "heal":
                self.say(p, "才识")
                p.t["禁己"] = True
                self.heal(p, 1, "才识")
        if self.has(p, "恂恂"):
            cards = self.top(4)
            a = yield Req(p.seat, "arrange", "恂恂：牌堆顶从上到下是 %s。两张放回顶上，两张放到底" % "、".join("%s(%d)" % (c.text, c.id) for c in cards),
                          [opt("ok", "cards 是放回牌堆顶的两张，先写的在上面", cards=ids(cards), cmin=2, cmax=2, arrange=ids(cards)), PASS],
                          skill="恂恂", cards=[c.to_dict() for c in cards])
            if a["choice"] == "ok":
                self.put_back(a["cards"], a["bottom"])
                self.emit("技能", "%s 发动【恂恂】，两张放在牌堆顶，两张放到牌堆底" % p.name,
                          {p.seat: "你【恂恂】后，牌堆顶是 %s" % texts(self.cards[i] for i in a["cards"])},
                          "%s【恂恂】：顶 %s；底 %s" % (p.name, texts(self.cards[i] for i in a["cards"]), texts(self.cards[i] for i in a["bottom"])))
        if self.has(p, "裸衣·界"):
            cards = self.top(3)
            yield from self.move(cards, "process")
            self.say(p, "裸衣·界", "，亮出 %s" % texts(cards))
            good = [c for c in cards if c.kind == "基本" or c.name in WEAPONS or c.name == "决斗"]
            stop = yield from self.may(p, "裸衣·界", "放弃摸牌，获得 %s，直到下回合开始【杀】和【决斗】伤害+1？" % (texts(good) or "0 张牌"), gain=len(good))
            if stop:
                p.marks["裸衣"] = True
                self.emit("获得", "%s 放弃摸牌，获得 %s" % (p.name, texts(good) or "0 张牌"), seat=p.seat)
                if good:
                    yield from self.move(good, "hand", p)
            for c in cards:
                self.settle(c)
            if stop:
                return -1
        if self.has(p, "英姿·界"):
            n += 1
        if self.has(p, "突袭·界"):
            seats = self.seats(p, False, lambda q: q.hand)
            who = yield from self.choose_people(p, "突袭·界", "突袭：少摸几张牌，改拿几个人的各一张手牌？", seats, n, tone="坏")
            if who:
                self.say(p, "突袭·界", "，少摸 %d 张牌" % len(who))
                for q in who:
                    if q.hand:
                        self.mark(p, q, 0.8)
                        yield from self.gain(p, q, self.rng.pick(sorted(q.hand, key=lambda c: c.id)), True, "突袭")
                n -= len(who)
        return n

    def s_play_start(self, p):
        cid = p.marks.pop("明伐", None)
        if cid and self.has(p, "明伐") and self.loc[cid] in (("hand", p.seat), ("equip", p.seat)):
            c = self.cards[cid]
            q = yield from self.ask_target(p, "明伐", "明伐：用 %s 和谁拼点？点数还会+2" % c.text, self.seats(p, False, lambda r: r.hand), tone="坏", rank=c.rank)
            if q:
                self.say(p, "明伐", "，和 %s 拼点" % q.name)
                self.mark(p, q, 0.5)
                if (yield from self.pindian(p, q, "明伐", card=c)):
                    x, hidden = yield from self.pick_from(p, q, "明伐")
                    if x:
                        yield from self.gain(p, q, x, hidden, "明伐")
                    y = self.fetch(lambda k: k.rank == c.rank - 1) if c.rank > 1 and p.alive else None
                    if y:
                        yield from self.obtain(p, [y], "明伐")
                else:
                    p.t["禁外"] = True
        if p.alive and self.has(p, "谦逊·谋") and p.marks.get("谦逊"):
            options = []
            for name in p.marks["谦逊"]:
                if name in DELAYED:
                    options.append(opt("移:" + name, "移去记录【%s】" % name))
                    continue
                t = self.trick_targets(p, name, None)
                if t is not None and name != "无懈可击":
                    extra = {"targets": t[0], "tmin": t[1], "tmax": t[2]} if t[2] else {}
                    if name == "借刀杀人":
                        extra["pairs"] = self.borrow_pairs(p, None)
                    options.append(opt("用:" + name, "移去记录，视为使用【%s】" % name, use=name, **extra))

            def check(a):
                if a["choice"] == "用:借刀杀人":
                    return self.borrow_check(p, None, *map(self.P, a["targets"]))
            if options:
                a = yield Req(p.seat, "option", "谦逊：移去一个记录？", options + [PASS], check=check, skill="谦逊·谋")
                if a["choice"] != "pass":
                    name = a["choice"][2:]
                    p.marks["谦逊"] = [x for x in p.marks["谦逊"] if x != name]
                    self.say(p, "谦逊·谋", "，移去记录【%s】" % name)
                    if a["choice"].startswith("用:"):
                        yield from self.use_trick(p, Use(name, [], "谦逊", p), [self.P(s) for s in a.get("targets", [])])

    def s_end(self, p):
        for q in self.order(p, False):
            if p.alive and p.t.get("造成伤害") and q.alive and self.has(q, "诛害") and self.can_be_sha(p) and not q.t.get("禁外"):
                got = yield from self.ask_card(q, "杀", "诛害：%s 本回合造成过伤害，对其使用【杀】？" % p.name, verb="使用", skill="诛害", target=p.seat)
                if got:
                    yield from self.use_sha(q, got, [p])
        if not p.alive:
            return
        if self.has(p, "闭月·界") and (yield from self.may(p, "闭月·界", "是否摸 %d 张牌？" % (1 if p.hand else 2))):
            yield from self.draw(p, 1 if p.hand else 2, "闭月")
        if p.t.get("再观星") and self.has(p, "观星·界"):
            yield from self.stargaze(p, 3 if len(self.alive()) < 4 else 5)
        if self.has(p, "勤学"):
            yield from self.qinxue(p)
        if self.has(p, "秉壹") and p.hand and (len({c.color for c in p.hand}) == 1 or len({c.kind for c in p.hand}) == 1):
            who = yield from self.choose_people(p, "秉壹", "秉壹：展示所有手牌，让至多 %d 人各摸一张牌？" % len(p.hand), self.seats(p), len(p.hand), tone="好", want="牌")
            if who:
                self.show(p, p.hand, "秉壹")
                for q in who:
                    self.mark(p, q, 0, 0.6)
                    yield from self.draw(q, 1, "秉壹")
        if self.has(p, "直言"):
            q = yield from self.ask_target(p, "直言", "直言：让谁摸一张牌并展示？", self.seats(p), tone="好", want="牌")
            if q:
                self.say(p, "直言", "，让 %s 摸一张牌" % q.name)
                self.mark(p, q, 0, 0.6)
                c = self.top(1)[0]
                self.emit("获得", "%s 摸到 %s（直言）" % (q.name, c.text), seat=q.seat)
                yield from self.move([c], "hand", q)
                if slot_of(c.name) and q.alive and self.loc[c.id] == ("hand", q.seat):
                    yield from self.use_equip(q, c)
                    self.heal(q, 1, "直言", src=p)
        if self.has(p, "醇醪") and not p.pile.get("醇"):
            sha = [c for c in p.hand if c.name in SHA]
            if sha:
                got = yield from self.ask_cards(p, "醇醪", "醇醪：把哪些【杀】放在武将牌上当“醇”？", sha, 1, len(sha), optional=True)
                if got:
                    self.say(p, "醇醪", "，放上 %s" % texts(got))
                    yield from self.move(got, "pile", p, as_name="醇")
        if self.has(p, "明伐") and self.all_cards(p):
            got = yield from self.ask_cards(p, "明伐", "明伐：展示一张牌，下个出牌阶段可以用它拼点？", self.all_cards(p), 1, optional=True)
            if got:
                self.show(p, got, "明伐")
                p.marks["明伐"] = got[0].id
        if self.has(p, "合援") and p.marks.get("镇围"):
            yield from self.heyuan(p)

    def s_over(self, p):
        """回合结束时。p 可能已经阵亡。"""
        if p.alive and self.has(p, "平寇") and p.t.get("跳过"):
            x = len(p.t["跳过"])
            who = yield from self.choose_people(p, "平寇", "平寇：对至多 %d 名其他角色各造成 1 点伤害？" % x, self.seats(p, False), x, tone="坏")
            if who:
                self.say(p, "平寇", "，目标 %s" % "、".join(q.name for q in who))
                for q in who:
                    yield from self.damage(p, q, 1, why="平寇")
                c = self.fetch(lambda k: k.kind == "装备")
                if c and p.alive:
                    yield from self.obtain(p, [c], "平寇")
        if p.alive and self.has(p, "博图") and len(self.suits_gone) == 4:
            turn, used = p.marks.get("博图", (0, 0))
            used = used if turn == self.round else 0
            if used < min(3, len(self.alive())) and (yield from self.may(p, "博图", "四种花色齐了，是否获得一个额外的回合？", tone="好")):
                p.marks["博图"] = (self.round, used + 1)
                self.say(p, "博图")
                self.extra.append(p)
        for q in self.order(p, False):
            if q.alive and self.has(q, "连营·谋"):
                n = min(5, q.t.get("失去", 0) + 1)
                if (yield from self.may(q, "连营·谋", "是否看牌堆顶 %d 张牌并分配？" % n, tone="好")):
                    yield from self.yiji(q, n, "连营")
        for q in list(self.players):
            back = q.pile.get("谦逊")
            if back and q.alive:
                self.emit("获得", "%s 拿回扣着的 %d 张牌（谦逊）" % (q.name, len(back)), {q.seat: "你拿回 %s（谦逊）" % texts(back)},
                          "%s 拿回 %s（谦逊）" % (q.name, texts(back)), seat=q.seat)
                yield from self.move(back, "hand", q, seen={q.seat})
            if q.pile.get("清俭") and q.alive:
                yield from self.qingjian_out(q)

    def qingjian_out(self, q):
        cards, given = list(q.pile["清俭"]), 0
        while cards and self.order(q, False):
            a = yield Req(q.seat, "give", "清俭：把扣着的牌分给其他角色（可以分几次给）",
                          [opt("ok", "分牌", cards=ids(cards), cmin=1, cmax=len(cards), targets=self.seats(q, False))], skill="清俭",
                          cards=[c.to_dict() for c in cards])
            give, r = [self.cards[i] for i in a["cards"]], self.P(a["targets"][0])
            cards = [c for c in cards if c not in give]
            given += len(give)
            names = texts(give)
            self.emit("技能", "%s 把 %d 张【清俭】牌给了 %s" % (q.name, len(give), r.name),
                      {q.seat: "你把 %s 给了 %s" % (names, r.name), r.seat: "你得到【清俭】牌：%s" % names}, "%s 把 %s 给了 %s" % (q.name, names, r.name))
            self.mark(q, r, 0, 0.6 * len(give))
            yield from self.move(give, "hand", r, seen={q.seat, r.seat})
        if given > 1:
            yield from self.draw(q, 1, "清俭")

    # ================= 伤害前后 =================
    def s_bonus(self, src, q, use, spread):
        """伤害加成。"""
        n = 0
        if use and not spread:
            n += bool((use.is_sha or use.name == "决斗") and src.marks.get("裸衣"))
            n += bool(use.is_sha and use.suit == "♥" and q.t.get("义绝") == src.seat)
            n += bool(getattr(use, "lihuo", False) and q.chained)
        return n

    def yaowu(self, src, q, use):
        who = src if use.color == "red" else q
        if who and who.alive:
            self.emit("技能", "%s 的【耀武】：%s 摸一张牌" % (q.name, who.name), seat=q.seat)
            yield from self.draw(who, 1, "耀武")

    def wangxi(self, p, q, better):
        """p 发动忘隙，对方是 q。"""
        name = "忘隙·界" if better else "忘隙"
        if not (p.alive and q.alive):
            return
        if better:
            if (yield from self.may(p, name, "摸两张牌，再交给 %s 一张？" % q.name, target=q.seat, tone="好")):
                self.say(p, name)
                yield from self.draw(p, 2, "忘隙")
                got = yield from self.ask_cards(p, "忘隙", "忘隙：交给 %s 哪张牌？" % q.name, self.all_cards(p), 1, target=q.seat)
                yield from self.hand_over(p, q, got, "忘隙")
        elif (yield from self.may(p, name, "和 %s 各摸一张牌？" % q.name, target=q.seat, tone="好")):
            self.say(p, name)
            yield from self.draw(p, 1, "忘隙")
            yield from self.draw(q, 1, "忘隙")

    def s_dealt(self, src, q, n, use):
        """src 造成伤害后。"""
        src.t["造成伤害"] = True
        sha = use is not None and use.is_sha
        if self.has(src, "潜心") and src.lost:
            self.say(src, "潜心", "，觉醒，获得【荐言】")
            self.swap_skill(src, ("潜心",), ["荐言"])
            self.lose_max(src, "潜心")
        if q is src or not q.alive:
            return
        if self.lianzhu_seat(src) == q.seat:
            c = self.cards[self.lianzhu[0]]
            if (yield from self.may(src, "连诛", "是否拿回 %s？" % c.text, tone="好")):
                yield from self.gain(src, q, c, False, "连诛")
        for better in (False, True):
            if self.has(src, "忘隙·界" if better else "忘隙"):
                for _ in range(n):
                    yield from self.wangxi(src, q, better)
        if sha and src.alive and self.has(src, "利驭") and (self.all_cards(q) or q.judge):
            c, hidden = yield from self.pick_from(src, q, "利驭", "hej", optional=True)
            if c:
                self.say(src, "利驭")
                equip = c.kind == "装备"
                yield from self.gain(src, q, c, hidden, "利驭")
                if hidden:
                    self.show(src, [c], "利驭")
                if not equip:
                    yield from self.draw(q, 1, "利驭")
                else:
                    seats = self.seats(q, False, lambda r: r is not src and self.can_be_sha(r))
                    r = yield from self.ask_target(q, "利驭", "利驭：选一个人，视为 %s 对其使用【决斗】" % src.name, seats, optional=False, tone="坏")
                    if r and src.alive:
                        yield from self.use_trick(src, Use("决斗", [], "利驭", src), [r])
        if sha and src.alive and q.alive and self.has(src, "趫猛") and (self.all_cards(q) or q.judge):
            c, _h = yield from self.pick_from(src, q, "趫猛", "hej", optional=True, act="弃")
            if c:
                self.say(src, "趫猛")
                horse = slot_of(c.name) in ("plus", "minus")
                yield from self.drop(q, [c], "趫猛")
                if horse and self.loc[c.id][0] == "discard":
                    yield from self.obtain(src, [c], "趫猛")
        if src.alive and q.alive and self.has(src, "彰名") and not src.t.get("彰名"):
            src.t["彰名"] = True
            self.say(src, "彰名")
            kinds = list(KINDS)
            loose = [c for c in q.hand if c.id not in self.locked]
            if loose:
                c = self.rng.pick(sorted(loose, key=lambda k: k.id))
                kinds.remove(c.kind)
                yield from self.drop(q, [c], "彰名")
            elif q.hand:
                kinds = []
            got = [c for c in (self.fetch(lambda k, w=w: k.kind == w) for w in kinds) if c]
            if got and src.alive:
                src.t.setdefault("免计", []).extend(ids(got))
                yield from self.obtain(src, got, "彰名")
        if src.alive and src.t.get("除害") == q.seat and self.turn_player is src and self.phase == "出牌阶段":
            c = self.fetch(lambda k: slot_of(k.name) and slot_of(k.name) not in src.equip)
            if c:
                yield from self.set_equip(src, src, c, "除害")

    def s_hurt(self, src, q, n, use):
        """q 受到伤害后（还活着）。"""
        other = src if src and src is not q and src.alive else None
        if self.has(q, "奸雄·界"):
            got = [c for c in use.subs if self.loc[c.id][0] == "process"] if use else []
            if (yield from self.may(q, "奸雄·界", "是否%s摸一张牌？" % ("获得 %s 并" % texts(got) if got else ""), tone="好")):
                self.say(q, "奸雄·界", "，获得 %s" % texts(got) if got else "")
                if got:
                    yield from self.move(got, "hand", q)
                yield from self.draw(q, 1, "奸雄")
        for _ in range(n):
            if not q.alive:
                return
            if self.has(q, "反馈·界") and other and other.alive and self.all_cards(other):
                c, hidden = yield from self.pick_from(q, other, "反馈", optional=True)
                if c:
                    yield from self.gain(q, other, c, hidden, "反馈")
            if self.has(q, "刚烈·界") and other and other.alive and (yield from self.may(q, "刚烈·界", "是否判定？红色伤害 %s，黑色弃其一张牌" % other.name, target=other.seat, tone="坏")):
                c = yield from self.do_judge(q, "刚烈·界")
                red = c.color == "red"
                self.settle(c)
                if red:
                    yield from self.damage(q, other, 1, why="刚烈", blame=0.2)
                elif other.alive and self.mine(other):
                    x, _h = yield from self.pick_from(q, other, "刚烈", act="弃")
                    if x:
                        yield from self.drop(other, [x], "刚烈")
            if q.alive and self.has(q, "遗计·界") and (yield from self.may(q, "遗计·界", "是否摸两张牌，再把至多两张手牌交给别人？", tone="好")):
                self.say(q, "遗计·界")
                yield from self.draw(q, 2, "遗计")
                left = 2
                while left and q.hand and self.order(q, False):
                    a = yield Req(q.seat, "give", "遗计：还可以把 %d 张手牌交给别人" % left,
                                  [opt("ok", "给牌", cards=ids(q.hand), cmin=1, cmax=min(left, len(q.hand)), targets=self.seats(q, False)), PASS], skill="遗计·界")
                    if a["choice"] == "pass":
                        break
                    left -= len(a["cards"])
                    r = self.P(a["targets"][0])
                    self.mark(q, r, 0, 0.6 * len(a["cards"]))
                    yield from self.hand_over(q, r, [self.cards[i] for i in a["cards"]], "遗计")
            for better in (False, True):
                if other and self.has(q, "忘隙·界" if better else "忘隙"):
                    yield from self.wangxi(q, other, better)
        if q.alive and self.has(q, "恢拓"):
            r = yield from self.ask_target(q, "恢拓", "恢拓：让谁判定？红色回复 1 点体力，黑色摸 %d 张牌" % n, self.seats(q), tone="好", want="血")
            if r:
                self.say(q, "恢拓", "，让 %s 判定" % r.name)
                self.mark(q, r, 0, 0.8)
                c = yield from self.do_judge(r, "恢拓")
                red = c.color == "red"
                self.settle(c)
                if red:
                    self.heal(r, 1, "恢拓", src=q)
                else:
                    yield from self.draw(r, n, "恢拓")
        if q.alive and self.has(q, "殚心"):
            options = [opt("draw", "摸一张牌")]
            if q.marks.get("矫诏", 0) < 2:
                options.append(opt("up", "把【矫诏】升一级：" + ("可以声明普通锦囊" if not q.marks.get("矫诏") else "改为由你声明")))
            a = yield from self.choose(q, "殚心", "殚心：选一项？", options)
            if a["choice"] == "draw":
                yield from self.draw(q, 1, "殚心")
            elif a["choice"] == "up":
                q.marks["矫诏"] = q.marks.get("矫诏", 0) + 1
                self.say(q, "殚心", "，【矫诏】升到 %d 级" % q.marks["矫诏"])

    def zhaxiang(self, p, n):
        for _ in range(n):
            yield from self.draw(p, 3, "诈降")
            if p.alive and self.turn_player is p and self.phase == "出牌阶段":
                p.t["多杀"], p.t["诈降"] = p.t.get("多杀", 0) + 1, True

    def s_dying(self, q):
        for r in self.order(self.turn_player):
            if r.alive and self.has(r, "急援") and (yield from self.may(r, "急援", "让濒死的 %s 摸一张牌？" % q.name, target=q.seat)):
                self.say(r, "急援")
                self.mark(r, q, 0, 0.8)
                yield from self.draw(q, 1, "急援")
        if self.has(q, "兴衰") and "兴衰" not in q.used_limit and any(r.kingdom == "魏" for r in self.order(q, False)):
            if (yield from self.may(q, "兴衰", "是否发动限定技，请其他魏势力角色救你？", tone="好")):
                q.used_limit.add("兴衰")
                self.say(q, "兴衰")
                helped = []
                for r in self.order(q, False):
                    if r.kingdom == "魏" and (yield from self.may(r, "兴衰", "让 %s 回复 1 点体力，之后你受到 1 点伤害？" % q.name, target=q.seat, helper=q.seat)):
                        self.mark(r, q, 0, 2)
                        self.heal(q, 1, "兴衰", src=r)
                        helped.append(r)
                for r in helped:
                    if r.alive:
                        yield from self.damage(None, r, 1, why="兴衰")

    def zhuiyi(self, q, src):
        r = yield from self.ask_target(q, "追忆", "追忆：你阵亡了，让谁摸三张牌并回复 1 点体力？", self.seats(q, False, lambda x: x is not src), tone="好", want="血")
        if r:
            self.say(q, "追忆", "，对象是 %s" % r.name)
            yield from self.draw(r, 3, "追忆")
            self.heal(r, 1, "追忆", src=q)

    def faen(self, q):
        """有人翻回正面或横置后。"""
        for r in self.order(self.turn_player or q):
            if q.alive and self.has(r, "法恩") and (yield from self.may(r, "法恩", "让 %s 摸一张牌？" % ("自己" if r is q else q.name), target=q.seat)):
                self.say(r, "法恩")
                self.mark(r, q, 0, 0.5)
                yield from self.draw(q, 1, "法恩")

    # ================= 杀 =================
    def lihuo(self, p, use, targets):
        if use.name == "杀" and self.has(p, "疠火"):
            if (yield from self.may(p, "疠火", "把这张【杀】改成火【杀】？", target=targets[0].seat)):
                use.name, use.skill, use.lihuo = "火杀", use.skill or "疠火", True

    def s_sha(self, p, use):
        """出杀时的强化。返回厉勇加的伤害。"""
        if use.suit == "♣" and self.has(p, "彰名"):
            use.no_reply = True
        if use.color == "red" and p.t.get("诈降"):
            use.no_dodge = True
        if p.t.pop("厉勇", None):
            use.no_reply = True
            self.say(p, "厉勇", "，这张【杀】不能被响应且伤害+1")
            return 1
        return 0

    def s_sha_done(self, p, use, targets, fierce):
        if use.name == "火杀" and use.dealt >= 2 and p.alive and self.has(p, "疠火"):
            yield from self.lose_hp(p, use.dealt // 2, "疠火")
        if fierce:
            for q in targets:
                if q.alive and p.alive:
                    yield from self.lose_hp(p, 1, "厉勇")

    def tieqi(self, p, q):
        """界铁骑。返回 True 表示目标不能出闪。"""
        if not (yield from self.may(p, "铁骑·界", "让 %s 的非锁定技失效，并判定？" % q.name, target=q.seat, tone="坏")):
            return False
        self.say(p, "铁骑·界", "，%s 的非锁定技本回合失效" % q.name)
        q.t["封技"] = True
        c = yield from self.do_judge(p, "铁骑·界")
        suit = c.suit
        self.settle(c)
        pay = [x for x in self.mine(q) if x.suit == suit]
        if pay:
            got = yield from self.ask_cards(q, "铁骑", "铁骑：弃一张 %s 牌，否则不能使用【闪】" % suit, pay, 1, optional=True, source=p.seat)
            if got:
                yield from self.drop(q, got, "铁骑")
                return False
        self.emit("效果", "%s 不能使用【闪】" % q.name)
        return True

    # ================= 锦囊 =================
    def struck(self, use, p, q, sole):
        """锦囊对 q 生效时。p 为 None 是判定区的牌。"""
        if q is p or not q.alive:
            return
        if sole and q.hand and self.has(q, "谦逊·界") and (yield from self.may(q, "谦逊·界", "【%s】对你生效，把所有手牌扣到武将牌上，回合结束拿回？" % use.name, trick=use.name)):
            self.say(q, "谦逊·界", "，扣下 %d 张手牌" % len(q.hand))
            yield from self.move(list(q.hand), "pile", q, seen={q.seat}, as_name="谦逊")
        if q.alive and self.has(q, "谦逊·谋") and use.name not in q.marks.get("谦逊", ()):
            q.marks["谦逊"] = q.marks.get("谦逊", []) + [use.name]
            self.say(q, "谦逊·谋", "，记录【%s】" % use.name)
            cards = self.all_cards(q)
            if cards:
                most = min(5, len(q.marks["谦逊"]))
                got = yield from self.ask_cards(q, "谦逊·谋", "谦逊：把至多 %d 张牌扣在武将牌上，回合结束拿回？" % most, cards, 1, most, optional=True, trick=use.name)
                if got:
                    self.say(q, "谦逊·谋", "，扣下 %d 张牌" % len(got))
                    yield from self.move(got, "pile", q, seen={q.seat}, as_name="谦逊")

    def fenwei(self, p, use, targets):
        """奋威：多目标锦囊可以被作废一部分目标。"""
        def ok(q):
            return not (use.color == "black" and self.has(q, "帷幕"))
        hit = {"铁索连环": targets, "南蛮入侵": self.order(p, False), "万箭齐发": self.order(p, False), "五谷丰登": self.order(p),
               "桃园结义": [q for q in self.order(p) if q.lost]}.get(use.name, ())
        hit = [q for q in hit if ok(q)]
        if len(hit) < 2:
            return
        for r in self.order(self.turn_player):
            if self.has(r, "奋威") and "奋威" not in r.used_limit:
                who = yield from self.choose_people(r, "奋威", "奋威（限定技）：让【%s】对哪些人无效？" % use.name, [q.seat for q in hit], len(hit),
                                                    trick=use.name, source=p.seat)
                if who:
                    r.used_limit.add("奋威")
                    use.void = {q.seat for q in who} | set(use.void)
                    for q in who:
                        self.mark(r, q, 0, 0.8)
                    self.say(r, "奋威", "，【%s】对 %s 无效" % (use.name, "、".join(q.name for q in who)))

    def jizhi_new(self, p):
        if (yield from self.may(p, "集智·界", "是否摸一张牌？")):
            got = yield from self.draw(p, 1, "集智")
            if got and got[0].kind == "基本" and self.loc[got[0].id] == ("hand", p.seat) and self.turn_player is p:
                if (yield from self.may(p, "集智·界", "弃掉 %s，换本回合手牌上限+1？" % got[0].text, card=got[0].id, step=2)):
                    yield from self.drop(p, got, "集智")
                    p.t["上限"] = p.t.get("上限", 0) + 1

    def borrow_pairs(self, p, color):
        return [[q.seat, self.sha_targets(q)] for q in self.order(p, False) if "weapon" in q.equip and self.sha_targets(q)
                and not (color == "black" and self.has(q, "帷幕"))]

    def borrow_check(self, p, color, q, r):
        if q is p or "weapon" not in q.equip or (color == "black" and self.has(q, "帷幕")):
            return "第一个目标要是装备了武器的其他角色"
        if r.seat not in self.sha_targets(q):
            return "%s 的攻击范围够不到 %s" % (q.name, r.name)

    # ================= 出牌阶段能做什么 =================
    def new_options(self, p, out, mine, hand):
        t, others = p.t, self.seats(p, False)
        loose = [c for c in mine if self.loc[c.id][0] == "hand"]

        def add(oid, label, **kw):
            out.append(opt(oid, "%s：%s" % (short(oid), label), use="技能", **kw))

        for o in self.card_ways(p, "桃"):
            if o["id"] == "龙胆·界:桃" and p.lost and not t.get("禁己"):
                out.append(dict(o, use="桃"))
        for o in self.card_ways(p, "酒"):
            if o["id"] in ("龙胆·界:酒", "乡害") and not t.get("喝过酒") and not t.get("禁己"):
                out.append(dict(o, use="酒"))
        note = t.get("矫诏牌")
        if note and self.loc[note[0]] == ("hand", p.seat) and self.cards[note[0]] in hand:
            self.jiaozhao_option(p, note, out)

        if self.has(p, "仁德·界") and p.hand:
            seats = [s for s in others if s not in t.get("仁德人", ())]
            if seats:
                add("仁德·界", "把手牌交给一个人（每人每回合一次）", cards=ids(p.hand), cmin=1, cmax=len(p.hand), targets=seats)
        if self.has(p, "义绝") and mine and not t.get("义绝用过"):
            seats = self.seats(p, False, lambda q: q.hand)
            if seats:
                add("义绝", "弃一张牌，让对方展示一张手牌", cards=ids(mine), targets=seats)
        if self.has(p, "荐言") and not t.get("荐言"):
            add("荐言", "声明类别或颜色，亮出牌堆第一张符合的牌给男性角色")
        if self.has(p, "机捷") and not t.get("机捷"):
            add("机捷", "看牌堆底一张牌，交给一名角色")
        if self.has(p, "制衡·界") and mine and not t.get("制衡"):
            add("制衡·界", "弃几张摸几张，弃光手牌多摸一张", cards=ids(mine), cmin=1, cmax=len(mine))
        if self.has(p, "攻心") and not t.get("攻心"):
            seats = self.seats(p, False, lambda q: q.hand)
            if seats:
                add("攻心", "看一个人的手牌", targets=seats)
        if self.has(p, "苦肉·界") and mine and not t.get("苦肉"):
            add("苦肉·界", "弃一张牌，失去1点体力", cards=ids(mine))
        if self.has(p, "反间·界") and p.hand and not t.get("反间"):
            add("反间·界", "展示一张手牌交给对方，弃同花色牌或掉1点体力", cards=ids(p.hand), targets=others)
        if self.has(p, "国色·界") and not t.get("国色"):
            red = [c for c in hand + list(p.equip.values()) if c.suit == "♦"]
            place = self.trick_targets(p, "乐不思蜀", "red")
            if red and place:
                add("国色·界:乐", "♦牌当【乐不思蜀】使用，然后摸一张", cards=ids(red), targets=place[0])
            stuck = self.seats(p, True, lambda q: any(n == "乐不思蜀" for _, n in q.judge))
            pay = [c for c in mine if c.suit == "♦"]
            if pay and stuck:
                add("国色·界:解", "弃一张♦牌，弃掉一张场上的【乐不思蜀】，然后摸一张", cards=ids(pay), targets=stuck)
        if self.has(p, "结姻·界") and not t.get("结姻"):
            men = self.seats(p, False, lambda q: q.gender == "男")
            if men and loose:
                add("结姻·界:弃", "弃一张手牌，两人中体力高的摸一张，低的回复1点", cards=ids(loose), targets=men)
            gear = [c for c in mine if slot_of(c.name)]
            room = [s for s in men if any(slot_of(c.name) not in self.P(s).equip for c in gear)]
            if gear and room:
                add("结姻·界:装", "把一张装备放进对方的空栏，两人中体力高的摸一张，低的回复1点", cards=ids(gear), targets=room)
        if self.has(p, "慎行") and len(mine) >= 2 and t.get("慎行", 0) < p.hp:
            add("慎行", "弃两张摸一张，颜色不同就摸两张", cards=ids(mine), cmin=2)
        if self.has(p, "纵玄") and not t.get("纵玄"):
            add("纵玄", "摸一张牌，再把一张牌放到牌堆顶")
        if self.has(p, "青囊·界") and loose and not t.get("青囊黑"):
            hurt = self.seats(p, True, lambda q: q.lost and q.seat not in t.get("青囊人", ()))
            if hurt:
                add("青囊·界", "弃一张手牌，治疗一人，弃红色牌还能接着用", cards=ids(loose), targets=hurt)
        if self.has(p, "势斩") and t.get("势斩", 0) < 2:
            add("势斩", "让一个人视为对你使用【决斗】", targets=others)
        if self.has(p, "明鉴") and p.hand and not t.get("明鉴"):
            add("明鉴", "把所有手牌交给一个人，其下回合手牌上限和【杀】次数+1", targets=others)
        if self.has(p, "品第"):
            pay = [c for c in mine if c.kind not in t.get("品第类", ())]
            seats = [s for s in others if s not in t.get("品第人", ())]
            if pay and seats:
                n = len(t.get("品第人", ())) + 1
                add("品第", "弃一张牌，让一个人摸 %d 张或弃 %d 张" % (n, n), cards=ids(pay), targets=seats)
        if self.has(p, "矫诏") and p.hand and not t.get("矫诏"):
            near = min((self.distance(p, q) for q in self.order(p, False)), default=0)
            seats = self.seats(p, False, lambda q: self.distance(p, q) == near)
            kw = {} if p.marks.get("矫诏", 0) >= 2 else {"targets": seats}
            add("矫诏", "展示一张手牌，" + ("由你声明它当什么牌" if not kw else "让最近的人声明它当什么牌"), cards=ids(p.hand), **kw)
        if self.has(p, "忠鉴") and p.hand and t.get("忠鉴", 0) < (2 if t.get("忠鉴两次") else 1):
            seats = self.seats(p, False, lambda q: len(q.hand) > max(0, q.hp))
            if seats:
                add("忠鉴", "展示一张手牌，再翻开对方几张手牌来比", cards=ids(p.hand), targets=seats)
        if self.has(p, "安恤") and not t.get("安恤") and len({len(self.P(s).hand) for s in others}) > 1:
            add("安恤", "选两个手牌数不同的人，少的拿多的一张", targets=others, tmin=2)
        if self.has(p, "除害") and not t.get("除害用过"):
            seats = self.seats(p, False, lambda q: q.hand)
            if seats:
                add("除害", "摸一张牌，然后拼点", targets=seats)
        if self.has(p, "睦阵"):
            seats = self.seats(p, False, lambda q: q.equip)
            own = self.all_cards(p)
            if seats and len(own) >= 2 and not t.get("睦阵:给"):
                add("睦阵:给", "给对方两张牌，拿走其装备区一张牌", cards=ids(own), cmin=2, targets=seats)
            gear = [c for c in own if slot_of(c.name)]
            seats = self.seats(p, False, lambda q: q.hand and any(slot_of(c.name) not in q.equip for c in gear))
            if gear and seats and not t.get("睦阵:装"):
                add("睦阵:装", "把装备放进对方的空栏，拿其一张手牌", cards=ids(gear), targets=seats)
        if self.has(p, "戎备") and "戎备" not in p.used_limit:
            seats = self.seats(p, True, lambda q: len(q.equip) < 4)
            if seats:
                add("戎备", "限定技，给一个人的空装备栏全装满", targets=seats)
        if self.has(p, "连诛") and not t.get("连诛") and self.all_cards(p):
            add("连诛", "展示一张牌交给对方，对其用牌不限距离和次数", cards=ids(self.all_cards(p)), targets=others)
        if self.has(p, "镇围") and not t.get("镇围"):
            add("镇围", "和一个人同时弃牌比多少", targets=others)

    def new_check(self, p, ch, subs, tg):
        """出牌阶段新技能的细查。"""
        if ch in ("结姻·界:装", "睦阵:装") and slot_of(subs[0].name) in tg[0].equip:
            return "%s 的这个装备栏已经有牌了" % tg[0].name
        if ch == "安恤" and len(tg[0].hand) == len(tg[1].hand):
            return "这两个人的手牌数一样，不能选"
        if ch == "矫诏:用" and p.t["矫诏牌"][1] == "借刀杀人":
            return self.borrow_check(p, self.cards[p.t["矫诏牌"][0]].color, *tg)
        if ch == "矫诏:用" and p.t["矫诏牌"][1] in SHA and not self.sha_quota(p) and [q.seat for q in tg] != [self.lianzhu_seat(p)]:
            return "这回合不能再出【杀】了"
        return None

    # ================= 主动技能 =================
    def sk_rende_new(self, p, ch, subs, tg):
        q = tg[0]
        p.t.setdefault("仁德人", []).append(q.seat)
        before = p.t.get("仁德", 0)
        p.t["仁德"] = before + len(subs)
        self.mark(p, q, 0, 0.6 * len(subs))
        yield from self.hand_over(p, q, subs, "仁德")
        if before < 2 <= p.t["仁德"] and p.alive:
            options = []
            seats = self.sha_targets(p)
            if seats:
                options += [opt("用:" + n, "视为使用【%s】" % n, targets=seats, use="杀") for n in SHA]
            if p.lost:
                options.append(opt("用:桃", "视为使用【桃】，回复 1 点体力", use="桃"))
            if not p.t.get("喝过酒"):
                options.append(opt("用:酒", "视为使用【酒】，下一张【杀】伤害+1", use="酒"))
            a = (yield from self.choose(p, ch, "仁德：给出了两张牌，可以视为使用一张基本牌", options)) if options else {"choice": "pass"}
            if a["choice"] == "pass":
                return
            name = a["choice"][2:]
            if name in SHA:
                yield from self.use_sha(p, Use(name, [], "仁德", p), [self.P(a["targets"][0])])
                return
            self.emit("使用", "%s 视为使用【%s】（仁德）" % (p.name, name), seat=p.seat, card=name)
            if name == "桃":
                self.heal(p, 1, "仁德")
            else:
                p.t["喝过酒"], p.t["酒"] = True, 1

    def sk_yijue(self, p, ch, subs, tg):
        p.t["义绝用过"], q = True, tg[0]
        self.say(p, ch, "，对象是 %s" % q.name)
        self.mark(p, q, 0.6)
        yield from self.drop(p, subs, ch)
        if not q.hand:
            return
        c = (yield from self.ask_cards(q, "义绝", "义绝：展示一张手牌。黑色则本回合不能用手牌；红色会被 %s 拿走" % p.name, q.hand, 1, source=p.seat))[0]
        self.show(q, [c], "义绝")
        if c.color == "black":
            q.t["禁手牌"], q.t["封技"], q.t["义绝"] = True, True, p.seat
            self.emit("效果", "%s 本回合不能使用或打出手牌，非锁定技失效" % q.name)
            return
        if (yield from self.may(p, "义绝", "是否获得 %s？" % c.text, tone="好")):
            yield from self.gain(p, q, c, False, "义绝")
        if q.alive and q.lost and (yield from self.may(p, "义绝", "让 %s 回复 1 点体力？" % q.name, target=q.seat, step=2)):
            self.mark(p, q, 0, 1.5)
            self.heal(q, 1, "义绝", src=p)

    def sk_jianyan(self, p, ch, subs, tg):
        p.t[ch] = True
        a = yield from self.choose(p, ch, "荐言：声明什么？", [opt(x, x) for x in KINDS + ("红色", "黑色")], optional=False)
        want = a["choice"]
        self.say(p, ch, "，声明 %s" % want)

        def ok(c):
            return c.kind == want if want in KINDS else (c.color == "red") == (want == "红色")
        self.top(1)
        c = next((x for x in reversed(self.deck) if ok(x)), None)
        if not c:
            self.emit("效果", "牌堆里没有符合的牌")
            return
        yield from self.move([c], "process")
        self.emit("展示", "【荐言】亮出 %s" % c.text)
        q = yield from self.ask_target(p, ch, "荐言：把 %s 交给哪名男性角色？" % c.text, self.seats(p, True, lambda r: r.gender == "男"), optional=False, tone="好", want="牌")
        if q:
            self.emit("获得", "%s 得到 %s（荐言）" % (q.name, c.text), seat=q.seat)
            self.mark(p, q, 0, 0.6)
            yield from self.move([c], "hand", q)
        self.settle(c)

    def sk_jijie(self, p, ch, subs, tg):
        p.t[ch] = True
        self.top(1)
        c = self.deck[0]
        self.emit("技能", "%s 发动【机捷】，看了牌堆底一张牌" % p.name, {p.seat: "你【机捷】看到牌堆底是 %s(%d)" % (c.text, c.id)}, "%s【机捷】看到 %s" % (p.name, c.text))
        q = yield from self.ask_target(p, ch, "机捷：把 %s 交给谁？" % c.text, self.seats(p), optional=False, tone="好", want="牌", card=c.to_dict())
        self.emit("获得", "%s 得到牌堆底的一张牌（机捷）" % q.name, {q.seat: "你得到 %s(%d)（机捷）" % (c.text, c.id), p.seat: "你把 %s 给了 %s" % (c.text, q.name)},
                  "%s 得到 %s（机捷）" % (q.name, c.text), seat=q.seat)
        self.mark(p, q, 0, 0.6)
        yield from self.move([c], "hand", q, seen={p.seat, q.seat})
        if q is not p and self.has(p, "急援") and (yield from self.may(p, "急援", "让 %s 再摸一张牌？" % q.name, target=q.seat)):
            self.say(p, "急援")
            yield from self.draw(q, 1, "急援")

    def sk_zhiheng_new(self, p, ch, subs, tg):
        p.t["制衡"] = True
        more = bool(p.hand) and all(c in subs for c in p.hand)
        self.say(p, ch)
        yield from self.drop(p, subs, "制衡")
        yield from self.draw(p, len(subs) + more, "制衡")

    def sk_gongxin(self, p, ch, subs, tg):
        p.t[ch], q = True, tg[0]
        self.look(p, q, ch)
        red = [c for c in q.hand if c.suit == "♥"]
        if not red:
            return
        options = [opt("弃", "展示并弃置一张♥牌", cards=ids(red)), opt("顶", "展示一张♥牌，放到牌堆顶", cards=ids(red))]
        a = yield from self.choose(p, ch, "攻心：%s 的手牌是 %s" % (q.name, texts(q.hand)), options, target=q.seat, cards=[c.to_dict() for c in q.hand])
        if a["choice"] == "pass":
            return
        c = self.cards[a["cards"][0]]
        self.show(q, [c], ch)
        self.mark(p, q, 1)
        if a["choice"] == "弃":
            yield from self.drop(q, [c], ch)
        else:
            self.emit("技能", "%s 把 %s 放到牌堆顶" % (p.name, c.text))
            yield from self.move([c], "deck")

    def look(self, p, q, why):
        """p 看 q 的全部手牌。"""
        names = "、".join("%s(%d)" % (c.text, c.id) for c in q.hand) or "没有牌"
        self.emit("技能", "%s 看了 %s 的手牌（%s）" % (p.name, q.name, why), {p.seat: "你看到 %s 的手牌：%s" % (q.name, names)},
                  "%s 看到 %s 的手牌：%s" % (p.name, q.name, names), seat=p.seat)
        for c in q.hand:
            self.known.setdefault(c.id, set()).add(p.seat)

    def sk_kurou_new(self, p, ch, subs, tg):
        p.t["苦肉"] = True
        self.say(p, ch)
        yield from self.drop(p, subs, "苦肉")
        yield from self.lose_hp(p, 1, "苦肉")

    def sk_fanjian_new(self, p, ch, subs, tg):
        p.t["反间"], q, c = True, tg[0], subs[0]
        self.show(p, [c], "反间")
        self.mark(p, q, 0.8)
        yield from self.hand_over(p, q, [c], "反间", public=True)
        if not q.alive:
            return
        same = [x for x in q.hand if x.suit == c.suit and x.id not in self.locked]
        a = yield from self.choose(q, ch, "反间：展示手牌并弃掉所有 %s 牌（%d 张），或失去 1 点体力" % (c.suit, len(same)),
                                   [opt("drop", "弃掉所有 %s 牌" % c.suit), opt("lose", "失去 1 点体力")], optional=False, source=p.seat, count=len(same))
        if a["choice"] == "drop":
            self.show(q, q.hand, "反间")
            yield from self.drop(q, same, "反间")
        else:
            yield from self.lose_hp(q, 1, "反间")

    def sk_guose_new(self, p, ch, subs, tg):
        p.t["国色"] = True
        if ch.endswith("乐"):
            yield from self.use_trick(p, Use("乐不思蜀", subs, "国色", p), tg)
        else:
            q = tg[0]
            self.say(p, ch, "，去掉 %s 判定区的【乐不思蜀】" % q.name)
            self.mark(p, q, 0, 1.5)
            yield from self.drop(p, subs, "国色")
            yield from self.move([next(c for c, n in q.judge if n == "乐不思蜀")], "discard")
        if p.alive:
            yield from self.draw(p, 1, "国色")

    def sk_jieyin_new(self, p, ch, subs, tg):
        p.t["结姻"], q = True, tg[0]
        self.say(p, ch, "，对象是 %s" % q.name)
        self.mark(p, q, 0, 1.2)
        if ch.endswith("弃"):
            yield from self.drop(p, subs, "结姻")
        else:
            yield from self.set_equip(p, q, subs[0], "结姻")
        if p.alive and q.alive and p.hp != q.hp:
            high, low = (p, q) if p.hp > q.hp else (q, p)
            yield from self.draw(high, 1, "结姻")
            self.heal(low, 1, "结姻", src=p)

    def sk_shenxing(self, p, ch, subs, tg):
        p.t[ch] = p.t.get(ch, 0) + 1
        self.say(p, ch)
        yield from self.drop(p, subs, ch)
        yield from self.draw(p, 1 if subs[0].color == subs[1].color else 2, ch)

    def sk_zongxuan(self, p, ch, subs, tg):
        p.t[ch] = True
        self.say(p, ch)
        yield from self.draw(p, 1, ch)
        cards = self.all_cards(p)
        if cards:
            c = (yield from self.ask_cards(p, "纵玄", "纵玄：把哪张牌放到牌堆顶？", cards, 1, put=True))[0]
            open_ = self.loc[c.id][0] == "equip"
            self.emit("技能", "%s 把%s放到牌堆顶" % (p.name, " %s " % c.text if open_ else "一张手牌"), {p.seat: "你把 %s 放到牌堆顶" % c.text},
                      "%s 把 %s 放到牌堆顶" % (p.name, c.text))
            yield from self.move([c], "deck", seen={p.seat})

    def sk_qingnang_new(self, p, ch, subs, tg):
        q = tg[0]
        p.t.setdefault("青囊人", []).append(q.seat)
        if subs[0].color == "black":
            p.t["青囊黑"] = True
        self.say(p, ch, "，治疗 %s" % ("自己" if q is p else q.name))
        self.mark(p, q, 0, 1.5)
        yield from self.drop(p, subs, "青囊")
        self.heal(q, 1, "青囊", src=p)

    def sk_shizhan(self, p, ch, subs, tg):
        p.t[ch], q = p.t.get(ch, 0) + 1, tg[0]
        self.say(p, ch, "，%s 视为对其使用【决斗】" % q.name)
        self.mark(p, q, 0.6)
        if self.can_be_sha(p):
            use = Use("决斗", [], "势斩", q)
            if (yield from self.lands(use, q, p, sole=True)):
                yield from self.duel_forced(q, p, use)

    def sk_mingjian(self, p, ch, subs, tg):
        p.t[ch], q = True, tg[0]
        self.mark(p, q, 0, 0.5 * len(p.hand))
        yield from self.hand_over(p, q, list(p.hand), ch)
        q.marks[ch] = q.marks.get(ch, 0) + 1

    def sk_pindi(self, p, ch, subs, tg):
        q = tg[0]
        p.t.setdefault("品第类", []).append(subs[0].kind)
        p.t.setdefault("品第人", []).append(q.seat)
        n = len(p.t["品第人"])
        self.say(p, ch, "，对象是 %s" % q.name)
        yield from self.drop(p, subs, ch)
        a = yield from self.choose(p, ch, "品第：让 %s 怎么做？" % q.name, [opt("draw", "摸 %d 张牌" % n), opt("drop", "弃 %d 张牌" % n)], optional=False, target=q.seat)
        if a["choice"] == "draw":
            self.mark(p, q, 0, 0.6 * n)
            yield from self.draw(q, n, ch)
        else:
            self.mark(p, q, 0.6 * n)
            yield from self.must_drop(q, n, ch)
        if q.alive and q.lost and p.alive and not p.chained:
            yield from self.chain(p)

    def sk_jiaozhao(self, p, ch, subs, tg):
        p.t[ch], c = True, subs[0]
        level = p.marks.get("矫诏", 0)
        self.show(p, [c], ch)
        names = BASIC + (INSTANT if level else ())
        who = p if level >= 2 else tg[0]
        a = yield from self.choose(who, ch, "矫诏：%s 本阶段可以把 %s 当什么牌用？（不能对自己用）" % (p.name, c.text), [opt(n, n) for n in names],
                                   optional=False, owner=p.seat)
        self.emit("技能", "%s 声明【%s】，%s 本阶段可以把 %s 当【%s】使用" % (who.name, a["choice"], p.name, c.text, a["choice"]))
        p.t["矫诏牌"] = [c.id, a["choice"]]

    def jiaozhao_option(self, p, note, out):
        c, name = self.cards[note[0]], note[1]
        label = "矫诏：%s 当【%s】使用" % (c.text, name)
        if name in SHA:
            seats = self.sha_seats(p, [Use(name, [c], "矫诏", p)])
            if seats:
                out.append(opt("矫诏:用", label, targets=seats, use="杀", card=c.id, acts_as=name))
        elif name in INSTANT and name not in ("无懈可击", "无中生有"):
            t = self.trick_targets(p, name, c.color, [c.id])
            if name in ("桃园结义", "五谷丰登") and not self.order(p, False):
                t = None
            if t:
                extra = {}
                if t[2]:
                    seats = [s for s in t[0] if s != p.seat or name == "借刀杀人"]
                    extra = {"targets": seats, "tmin": t[1], "tmax": min(t[2], len(seats))}
                    if not seats:
                        return
                if name == "借刀杀人":
                    extra["pairs"] = self.borrow_pairs(p, c.color)
                out.append(opt("矫诏:用", label, use=name, **extra))

    def sk_zhongjian(self, p, ch, subs, tg):
        p.t[ch], q, c = p.t.get(ch, 0) + 1, tg[0], subs[0]
        n = min(len(q.hand), len(q.hand) - max(0, q.hp))
        self.show(p, [c], ch)
        pool = sorted(q.hand, key=lambda x: x.id)
        seen = []
        for _ in range(n):
            x = self.rng.pick(pool)
            pool.remove(x)
            seen.append(x)
        self.show(q, seen, ch)
        self.mark(p, q, 0.4)
        color, rank = any(x.color == c.color for x in seen), any(x.rank == c.rank for x in seen)
        if rank:
            p.t["忠鉴两次"] = True
            self.emit("效果", "点数相同，%s 本回合【忠鉴】可以用两次" % p.name)
        if color:
            options = [opt("draw", "摸一张牌")] + ([opt("drop", "弃置 %s 一张牌" % q.name)] if self.mine(q) else [])
            a = yield from self.choose(p, ch, "忠鉴：颜色相同，选一项", options, optional=False, target=q.seat)
            if a["choice"] == "draw":
                yield from self.draw(p, 1, ch)
            else:
                x, _h = yield from self.pick_from(p, q, ch, act="弃")
                if x:
                    self.mark(p, q, 1)
                    yield from self.drop(q, [x], ch)
        if not color and not rank:
            p.marks["上限"] = p.marks.get("上限", 0) - 1
            self.emit("效果", "颜色点数都不同，%s 的手牌上限-1" % p.name)

    def sk_anxu(self, p, ch, subs, tg):
        p.t[ch] = True
        low, high = sorted(tg, key=lambda q: len(q.hand))
        c = self.rng.pick(sorted(high.hand, key=lambda x: x.id))
        self.say(p, ch, "，%s 获得 %s 的一张手牌 %s" % (low.name, high.name, c.text))
        self.mark(p, low, 0, 1)
        self.mark(p, high, 1)
        yield from self.move([c], "hand", low)
        if c.suit != "♠" and p.alive:
            yield from self.draw(p, 1, ch)

    def sk_chuhai(self, p, ch, subs, tg):
        p.t["除害用过"], q = True, tg[0]
        self.say(p, ch, "，要和 %s 拼点" % q.name)
        self.mark(p, q, 0.6)
        yield from self.draw(p, 1, ch)
        if not p.hand or not q.hand or not p.alive:
            return
        if (yield from self.pindian(p, q, ch, bonus=max(0, 4 - len(p.equip)))):
            p.t[ch] = q.seat
            if q.hand:
                self.look(p, q, ch)
                got = [c for c in (self.fetch(lambda k, w=w: k.kind == w) for w in KINDS if any(x.kind == w for x in q.hand)) if c]
                if got:
                    yield from self.obtain(p, got, ch)
        elif self.point <= 6 and ch in p.skills:
            self.swap_skill(p, (ch,), [])
            self.say(p, ch, "，使命失败，失去此技能")

    def sk_muzhen(self, p, ch, subs, tg):
        p.t[ch], q = True, tg[0]
        if ch.endswith("给"):
            yield from self.hand_over(p, q, subs, "睦阵")
            if q.equip and p.alive:
                c, _h = yield from self.pick_from(p, q, "睦阵", "e")
                if c:
                    self.mark(p, q, 0.6)
                    yield from self.gain(p, q, c, False, "睦阵")
        else:
            yield from self.set_equip(p, q, subs[0], "睦阵")
            if q.hand and p.alive:
                self.mark(p, q, 0.4)
                yield from self.gain(p, q, self.rng.pick(sorted(q.hand, key=lambda c: c.id)), True, "睦阵")

    def sk_rongbei(self, p, ch, subs, tg):
        p.used_limit.add(ch)
        q = tg[0]
        self.say(p, ch, "，给 %s 装满装备" % ("自己" if q is p else q.name))
        self.mark(p, q, 0, 2)
        for slot in SLOTS:
            if q.alive and slot not in q.equip:
                c = self.fetch(lambda k: slot_of(k.name) == slot)
                if c:
                    yield from self.use_equip(q, c)

    def sk_lianzhu(self, p, ch, subs, tg):
        p.t[ch], c, q = True, subs[0], tg[0]
        self.lianzhu = (c.id, p.seat)
        self.show(p, [c], ch)
        self.mark(p, q, 0.5)
        yield from self.hand_over(p, q, [c], ch, public=True)
        while self.loc[c.id] == ("hand", q.seat) and q is not p and q.alive and p.alive:
            self.locked[c.id] = q.seat
            rest = [x for x in self.all_cards(q) if x is not c]
            up = self.order(q)[-1]
            options = [opt("draw", "让 %s 摸两张牌" % p.name)]
            if rest:
                options.insert(0, opt("give", "交给 %s 另一张牌，再把 %s 传给上家 %s" % (p.name, c.text, up.name), cards=ids(rest)))
            a = yield from self.choose(q, ch, "连诛：你拿着 %s，选一项" % c.text, options, optional=False, source=p.seat, up=up.seat)
            if a["choice"] == "draw":
                yield from self.draw(p, 2, ch)
                return
            yield from self.hand_over(q, p, [self.cards[a["cards"][0]]], ch)
            if self.loc[c.id] == ("hand", q.seat):
                yield from self.hand_over(q, up, [c], ch, public=True)
            q = up

    def sk_zhenwei(self, p, ch, subs, tg):
        p.t[ch], q = True, tg[0]
        self.say(p, ch, "，和 %s 同时决定弃牌" % q.name)
        self.mark(p, q, 0.6)
        pals = [r for r in self.order(p, False) if r.seat in p.marks.get("合援", ()) and r is not q]
        picks = []
        for r in [p, q] + pals:         # 先后各自决定，都定了再一起亮，互相看不到
            got = []
            if self.mine(r):
                side = "弃得越多越容易赢" if r is p else "弃的比 %s 多才能挡住" % p.name if r is q else "你弃的算 %s 弃的" % p.name
                got = yield from self.ask_cards(r, ch, "镇围：弃几张牌？比张数和花色数，%s。不弃就选不发动" % side, self.mine(r), 1, len(self.mine(r)), optional=True,
                                                owner=p.seat, target=q.seat)
            picks.append(got or [])
        for r, got in zip([p, q] + pals, picks):
            if got:
                yield from self.drop(r, got, ch)
            else:
                self.emit("弃牌", "%s 没有弃牌（镇围）" % r.name, seat=r.seat)
        ours, theirs = picks[0] + [c for g in picks[2:] for c in g], picks[1]
        x = (len(ours) >= len(theirs)) + (len({c.suit for c in ours}) >= len({c.suit for c in theirs}))
        done = []
        while x and p.alive:
            options = [opt(k, v) for k, v in (("damage", "对 %s 造成 1 点伤害" % q.name), ("draw", "摸三张牌")) if k not in done and (k == "draw" or q.alive)]
            if not options:
                break
            a = yield from self.choose(p, ch, "镇围：还可以执行 %d 项" % x, options, target=q.seat, tone="坏")
            if a["choice"] == "pass":
                break
            done.append(a["choice"])
            x -= 1
            if a["choice"] == "damage":
                yield from self.damage(p, q, 1, why=ch)
            else:
                yield from self.draw(p, 3, ch)
        p.marks["镇围"] = [len(picks[0]), done[-1] if done else None]

    def heyuan(self, p):
        n, last = p.marks["镇围"]
        used = p.marks.setdefault("合援", [])
        mine = self.mine(p)
        seats = self.seats(p, True, lambda q: q.lost and q.seat not in used)
        if not last or len(mine) < n or not seats:
            return
        what = "摸三张牌" if last == "draw" else "受到 1 点伤害"
        extra = dict(cards=ids(mine), cmin=n) if n else {}
        a = yield Req(p.seat, "target", "合援：弃 %d 张牌，让一名受伤的角色%s？" % (n, what), [opt("ok", "选择目标", targets=seats, **extra), PASS],
                      skill="合援", tone="好" if last == "draw" else "坏", want="牌")
        if a["choice"] == "pass":
            return
        q = self.P(a["targets"][0])
        used.append(q.seat)
        self.say(p, "合援", "，让 %s %s" % (q.name, what))
        yield from self.drop(p, [self.cards[i] for i in a.get("cards", [])], "合援")
        if last == "draw":
            self.mark(p, q, 0, 1)
            yield from self.draw(q, 3, "合援")
        else:
            self.mark(p, q, 1)
            yield from self.damage(None, q, 1, why="合援")


__all__ = ["NEW_CONVERT", "NEW_FN", "SUITS", "Skills"]
