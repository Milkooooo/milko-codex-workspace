"""规则单测：摆好局面，只跑一段结算，看结果对不对。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from sgs_engine.base import GameOver, Rng, Use  # noqa: E402
from sgs_engine.cards import build_deck  # noqa: E402
from sgs_engine.engine import Engine  # noqa: E402
from sgs_engine.generals import GENERALS  # noqa: E402


class Table:
    """测试桌：指定武将和身份，手牌全空，想要什么牌就从牌堆里拿。"""

    def __init__(self, generals, roles=None, mode="identity"):
        names = ["P%d" % i for i in range(1, len(generals) + 1)]
        cfg = {"players": names, "seed": "t", "mode": mode, "random_seats": False}
        if mode == "2v2":
            cfg["teams"] = [[names[0], names[3]], [names[1], names[2]]]
        elif mode == "doudizhu":
            cfg["landlord"] = names[0]
        else:
            roles = roles or ["主公"] + ["反贼"] * (len(names) - 2) + ["忠臣"]
            cfg["roles"] = [roles.count(r) for r in ("主公", "忠臣", "反贼", "内奸")]
            cfg["fixed_roles"] = dict(zip(names, roles))
        self.g = g = Engine(cfg)
        for p, name in zip(g.players, generals):
            g.picked[p.seat] = name
            g.reveal_general(p)
        self.p = g.players
        self.turn(1)
        self.asked = []

    def turn(self, seat, phase="出牌阶段"):
        self.g.turn_player, self.g.phase = self.g.P(seat), phase

    def find(self, name, suit=None, rank=None, zone="deck"):
        for c in sorted(self.g.cards.values(), key=lambda c: c.id):
            if c.name == name and (not suit or c.suit in suit) and (not rank or c.rank == rank) and self.g.loc[c.id][0] == zone:
                return c
        raise AssertionError("没有这张牌 %s" % name)

    def give(self, seat, name, suit=None, rank=None, zone="hand"):
        c = self.find(name, suit, rank)
        self.g._place(c, zone, self.g.P(seat), name if zone == "judge" else None)
        return c

    def equip(self, seat, name):
        return self.give(seat, name, zone="equip")

    def stack(self, *want):
        """把牌叠到牌堆顶，第一个写的最先翻出。"""
        cards = [self.find(*w) if isinstance(w, tuple) else self.find(w) for w in want]
        for c in reversed(cards):
            self.g._place(c, "deck")
        return cards

    def run(self, gen, *answers):
        """跑一段结算。answers 依次回答；写成 (座位, 回答) 会顺便核对问的是谁。没给够就都选不发动。"""
        todo, self.asked = list(answers), []
        try:
            req = next(gen)
            while True:
                self.asked.append(req)
                if todo:
                    a = todo.pop(0)
                    if isinstance(a, tuple):
                        assert req.seat == a[0], "问的是 %d 号：%s" % (req.seat, req.prompt)
                        a = a[1]
                else:
                    a = "pass"
                ok, err = req.normalize(a)
                assert err is None, "%s ← %s：%s" % (req.prompt, a, err)
                req = gen.send(ok)
        except StopIteration as e:
            assert not todo, "还有回答没用上：%s" % todo
            bad = self.g.audit()
            assert not bad, bad
            return e.value

    def play(self, seat, choice, *answers, **kw):
        """座位主动做一件事，先走一遍正式的合法性检查。"""
        p = self.g.P(seat)
        a = dict({"choice": choice if isinstance(choice, str) else "card:%d" % choice.id}, **{
            k: [x.id if hasattr(x, "id") else x for x in v] for k, v in kw.items()})
        from sgs_engine.base import Req, opt
        ok, err = Req(seat, "play", "", self.g.play_options(p) + [opt("end", "")], check=lambda x: self.g.play_check(p, x)).normalize(a)
        if err:
            raise ValueError(err)
        return self.run(self.g.do_play(p, ok), *answers)

    def ids(self, seat):
        return [o["id"] for o in self.g.play_options(self.g.P(seat))]


def card(c):
    return "card:%d" % c.id


class TestDeck(unittest.TestCase):
    def test_counts(self):
        d = build_deck()
        self.assertEqual(len(d), 160)
        self.assertEqual(len(build_deck(False)), 108)
        self.assertEqual({s: sum(c.suit == s for c in d) for s in "♠♥♣♦"}, {s: 40 for s in "♠♥♣♦"})
        self.assertEqual([c.id for c in d], list(range(1, 161)))


class TestSha(unittest.TestCase):
    def test_hit_dodge_and_quota(self):
        t = Table(["张辽", "许褚", "典韦"])
        a, b = t.give(1, "杀"), t.give(1, "杀")
        s = t.give(2, "闪")
        t.play(1, a, (2, card(s)), targets=[2])
        self.assertEqual(t.p[1].hp, 4)
        self.assertNotIn(card(b), t.ids(1))         # 一回合一张
        t.p[0].t = {}
        t.play(1, b, targets=[3])
        self.assertEqual(t.p[2].hp, 3)

    def test_distance_and_horses(self):
        t = Table(["张辽"] + ["许褚", "典韦", "徐晃", "甘宁"])
        g = t.g
        self.assertEqual([g.distance(t.p[0], q) for q in t.p[1:]], [1, 2, 2, 1])
        t.equip(2, "绝影")
        self.assertEqual(g.distance(t.p[0], t.p[1]), 2)
        t.equip(1, "赤兔")
        self.assertEqual(g.distance(t.p[0], t.p[1]), 1)
        t.p[1].alive = False
        self.assertEqual(g.distance(t.p[0], t.p[2]), 1)

    def test_wine_guding_and_lion(self):
        t = Table(["张辽", "许褚", "典韦"])
        t.equip(1, "古锭刀")
        t.play(1, t.give(1, "酒"))
        t.play(1, t.give(1, "杀"), targets=[2])
        self.assertEqual(t.p[1].hp, 1)              # 1 + 酒 + 古锭刀
        t.p[0].t = {}
        t.equip(3, "白银狮子")
        t.play(1, t.give(1, "酒"))
        t.play(1, t.give(1, "杀"), targets=[3])
        self.assertEqual(t.p[2].hp, 3)

    def test_armor(self):
        t = Table(["张飞", "许褚", "典韦"])
        t.equip(2, "仁王盾")
        t.play(1, t.give(1, "杀", "♠♣"), targets=[2])
        self.assertEqual(t.p[1].hp, 4)
        t.play(1, t.give(1, "杀", "♥♦"), targets=[2])
        self.assertEqual(t.p[1].hp, 3)
        t.equip(3, "藤甲")
        t.play(1, t.give(1, "杀"), targets=[3])
        self.assertEqual(t.p[2].hp, 4)
        t.play(1, t.give(1, "火杀"), targets=[3])
        self.assertEqual(t.p[2].hp, 2)
        t.equip(1, "青釭剑")
        t.play(1, t.give(1, "杀", "♠♣"), targets=[2])
        self.assertEqual(t.p[1].hp, 2)

    def test_bagua(self):
        t = Table(["张飞", "许褚", "典韦"])
        t.equip(2, "八卦阵")
        t.stack(("桃", "♥"))
        t.play(1, t.give(1, "杀"), "八卦阵", targets=[2])
        self.assertEqual(t.p[1].hp, 4)
        t.stack(("雷杀", "♠"))
        t.play(1, t.give(1, "杀"), "八卦阵", targets=[2])
        self.assertEqual(t.p[1].hp, 3)

    def test_weapons(self):
        t = Table(["张飞", "许褚", "典韦"])
        axe = t.equip(1, "贯石斧")
        x, y, s, d = t.give(1, "桃"), t.give(1, "闪"), t.give(1, "杀"), t.give(2, "闪")
        t.play(1, s, card(d), {"choice": "ok", "cards": [x.id, y.id]}, targets=[2])
        self.assertEqual(t.p[1].hp, 3)
        t.g._place(axe, "discard")
        t.equip(1, "寒冰剑")
        a, b = t.give(2, "桃"), t.give(2, "酒")
        t.play(1, t.give(1, "杀"), "yes", targets=[2])
        self.assertEqual((t.p[1].hp, t.p[1].hand), (3, []))
        self.assertEqual({t.g.loc[c.id][0] for c in (a, b)}, {"discard"})

    def test_qinglong_and_qilin(self):
        t = Table(["张辽", "许褚", "典韦"])
        w = t.equip(1, "青龙偃月刀")
        a, b, d = t.give(1, "杀"), t.give(1, "杀"), t.give(2, "闪")
        t.play(1, a, (2, card(d)), (1, card(b)), targets=[2])
        self.assertEqual((t.p[1].hp, t.p[0].hand), (3, []))
        t.g._place(w, "discard")
        t.equip(1, "麒麟弓")
        h = t.equip(3, "的卢")
        t.p[0].t = {}
        t.play(1, t.give(1, "杀"), card(h), targets=[3])
        self.assertEqual((t.p[2].hp, t.p[2].equip), (3, {}))

    def test_fangtian_zhangba_zhuque(self):
        t = Table(["张辽", "许褚", "典韦", "徐晃"])
        w = t.equip(1, "方天画戟")
        s, extra = t.give(1, "杀"), t.give(1, "桃")
        with self.assertRaises(ValueError):
            t.play(1, s, targets=[2, 3])
        t.g._place(extra, "discard")
        t.play(1, s, targets=[2, 3, 4])
        self.assertEqual([p.hp for p in t.p[1:]], [3, 3, 3])
        t.g._place(w, "discard")
        w = t.equip(1, "丈八蛇矛")
        t.p[0].t = {}
        t.play(1, "丈八蛇矛", cards=[t.give(1, "桃"), t.give(1, "闪")], targets=[2])
        self.assertEqual(t.p[1].hp, 2)
        t.g._place(w, "discard")
        t.equip(1, "朱雀羽扇")
        t.equip(3, "藤甲")
        t.p[0].t = {}
        t.play(1, t.give(1, "杀"), "yes", targets=[3])
        self.assertEqual(t.p[2].hp, 1)

    def test_cixiong(self):
        t = Table(["张飞", "甄姬", "典韦"])
        t.equip(1, "雌雄双股剑")
        c = t.give(2, "桃")
        t.play(1, t.give(1, "杀"), (1, "yes"), (2, "draw"), targets=[2])
        self.assertEqual((len(t.p[0].hand), t.p[1].hp), (1, 2))
        t.play(1, t.give(1, "杀"), (1, "yes"), (2, {"choice": "drop", "cards": [c.id]}), targets=[2])
        self.assertEqual(t.g.loc[c.id][0], "discard")
        self.assertNotIn("雌雄", "".join(r.prompt for r in t.asked[2:]))

    def test_chain(self):
        t = Table(["张飞", "许褚", "典韦", "徐晃"])
        for s in (2, 3):
            t.p[s - 1].chained = True
        t.play(1, t.give(1, "雷杀"), targets=[2])
        self.assertEqual([p.hp for p in t.p[1:]], [3, 3, 4])
        self.assertFalse(t.p[1].chained or t.p[2].chained)


class TestTricks(unittest.TestCase):
    def test_wuxie_chain(self):
        t = Table(["张辽", "许褚", "典韦"])
        a, b, x = t.give(2, "无懈可击"), t.give(1, "无懈可击"), t.give(2, "桃")
        trick = t.give(1, "过河拆桥")
        t.play(1, trick, (1, "pass"), (2, card(a)), (1, card(b)), targets=[2])
        self.assertEqual(t.p[1].hand, [])           # 反制成功，桃被拆
        self.assertEqual(t.g.loc[x.id][0], "discard")

    def test_snatch_hidden_and_range(self):
        t = Table(["张辽", "许褚", "典韦", "徐晃", "甘宁"])
        c = t.give(2, "桃")
        t.give(3, "桃")
        k = t.give(1, "顺手牵羊")
        with self.assertRaises(ValueError):
            t.play(1, k, targets=[3])
        t.play(1, k, targets=[2])
        self.assertIn(c, t.p[0].hand)
        self.assertEqual(t.g.known[c.id], {2})
        self.assertNotIn("桃", t.g.events[-1]["text"])

    def test_blind_steal_blurs_memory(self):
        """亮过的牌留在手里时大家都记得；被人盲抽一张后，旁人就不能确定它还在不在了。"""
        seen = set()
        for seed in range(12):          # 两种抽法都要碰到：抽走亮过的那张、抽走另一张
            t = Table(["张辽", "许褚", "典韦"])
            t.g.rng = Rng(str(seed))
            shown, other = t.give(2, "桃"), t.give(2, "闪")
            t.g.known[shown.id] = {1, 3}
            t.play(1, t.give(1, "顺手牵羊"), targets=[2])
            got = t.p[0].hand[0]
            self.assertEqual(t.g.known[got.id], {2})
            if got is other:
                self.assertEqual(t.g.known[shown.id], {1})      # 抽牌的人还能确定，旁人不能
            seen.add(got.id)
        self.assertEqual(len(seen), 2)

    def test_duel(self):
        t = Table(["张辽", "吕布", "典韦"])
        a, b = t.give(2, "杀"), t.give(1, "杀")
        t.play(1, t.give(1, "决斗"), (2, card(a)), (1, card(b)), targets=[2])
        self.assertEqual((t.p[0].hp, t.p[1].hp, t.p[0].hand), (3, 4, []))   # 吕布无双：要两张杀，一张不够

    def test_aoe(self):
        t = Table(["张辽", "许褚", "典韦", "贾诩"])
        d = t.give(2, "杀")
        t.equip(3, "藤甲")
        t.play(1, t.give(1, "南蛮入侵", "♠♣"), (2, card(d)))
        self.assertEqual([p.hp for p in t.p], [4, 4, 4, 3])
        t.play(1, t.give(1, "万箭齐发"))
        self.assertEqual([p.hp for p in t.p], [4, 3, 4, 2])     # 红色锦囊对贾诩有效

    def test_harvest_peach_garden_draw2(self):
        t = Table(["张辽", "许褚", "典韦"])
        t.p[1].hp = 2
        t.play(1, t.give(1, "桃园结义"))
        self.assertEqual(t.p[1].hp, 3)
        a, b, c = t.stack("桃", "闪", "酒")
        t.play(1, t.give(1, "五谷丰登"), (1, card(b)), (2, card(a)))
        self.assertEqual((t.p[0].hand, t.p[1].hand, t.p[2].hand), ([b], [a], [c]))
        t.play(1, t.give(1, "无中生有"))
        self.assertEqual(len(t.p[0].hand), 3)

    def test_borrow(self):
        t = Table(["张辽", "许褚", "典韦", "徐晃"])
        w = t.equip(2, "青釭剑")
        s = t.give(2, "杀")
        k = t.give(1, "借刀杀人")
        t.play(1, k, (2, card(s)), targets=[2, 3])
        self.assertEqual(t.p[2].hp, 3)
        t.play(1, t.give(1, "借刀杀人"), targets=[2, 3])
        self.assertIn(w, t.p[0].hand)

    def test_fire_attack(self):
        t = Table(["张辽", "许褚", "典韦"])
        a, b = t.give(2, "桃", "♥"), t.give(1, "闪", "♥")
        t.play(1, t.give(1, "火攻"), (1, {"choice": "ok", "cards": [b.id]}), targets=[2])
        self.assertEqual((t.p[1].hp, t.p[1].hand, t.p[0].hand), (3, [a], []))

    def test_delayed(self):
        t = Table(["张辽", "许褚", "典韦"])
        t.play(1, t.give(1, "乐不思蜀"), targets=[2])
        t.play(1, t.give(1, "兵粮寸断"), targets=[2])
        t.turn(2)
        t.stack(("杀", "♠"), ("桃", "♥"))               # 兵粮后放先判
        skip = set()
        t.run(t.g.ph_judge(t.p[1], skip))
        self.assertEqual((skip, t.p[1].judge), ({"摸牌"}, []))

    def test_lightning(self):
        t = Table(["张辽", "许褚", "典韦"])
        k = t.give(1, "闪电")
        t.play(1, k)
        t.stack(("桃", "♥"))
        t.run(t.g.ph_judge(t.p[0], set()))
        self.assertEqual(t.p[1].judge[0][0], k)
        t.turn(2)
        t.stack(("乐不思蜀", "♠", 6))
        t.run(t.g.ph_judge(t.p[1], set()))
        self.assertEqual((t.p[1].hp, t.g.loc[k.id][0]), (1, "discard"))


class TestSkills(unittest.TestCase):
    def test_all_generals_have_code(self):
        src = ""
        for name in ("engine.py", "base.py", "skills.py"):
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sgs_engine", name), encoding="utf-8") as f:
                src += f.read()
        for g in GENERALS.values():
            for s in g[3]:
                self.assertIn('"%s' % s, src, s)          # 技能名要在结算代码里出现

    def test_wei(self):
        t = Table(["张飞", "曹操", "司马懿", "夏侯惇"])
        s = t.give(1, "杀")
        t.play(1, s, "yes", targets=[2])
        self.assertIn(s, t.p[1].hand)                       # 奸雄
        x = t.give(1, "桃")
        t.equip(1, "赤兔")
        t.play(1, t.give(1, "杀"), "hand", targets=[3])
        self.assertIn(x, t.p[2].hand)                       # 反馈
        t.g._place(x, "discard")
        t.stack(("雷杀", "♠"))
        t.play(1, t.give(1, "杀"), "yes", (1, "hurt"), targets=[4])
        self.assertEqual((t.p[3].hp, t.p[0].hp), (3, 3))    # 刚烈

    def test_guicai_tiandu_luoshen(self):
        t = Table(["司马懿", "郭嘉", "甄姬"])
        fix = t.give(1, "桃", "♥")
        t.turn(2)
        t.give(2, "乐不思蜀", zone="judge")
        a = t.stack(("杀", "♠"))[0]
        skip = set()
        t.run(t.g.ph_judge(t.p[1], skip), (1, {"choice": "ok", "cards": [fix.id]}))
        self.assertEqual((skip, t.p[1].hand, t.g.loc[a.id][0]), (set(), [fix], "discard"))
        t.turn(3)
        x, y, z = t.stack(("杀", "♠"), ("雷杀", "♣"), ("闪", "♦"))
        t.run(t.g.ph_prepare(t.p[2], set()), "yes", "yes", "yes")
        self.assertEqual((t.p[2].hand, t.g.loc[z.id][0]), ([x, y], "discard"))

    def test_yiji_jieming_fangzhu(self):
        t = Table(["张飞", "郭嘉", "荀彧", "曹丕"])
        a, b = t.stack("桃", "闪")
        t.play(1, t.give(1, "杀"), "yes", {"choice": "ok", "cards": [a.id], "targets": [3]}, {"choice": "ok", "targets": [2]}, targets=[2])
        self.assertEqual((t.p[2].hand, t.p[1].hand), ([a], [b]))
        t.equip(1, "赤兔")
        t.play(1, t.give(1, "杀"), {"choice": "ok", "targets": [1]}, targets=[3])
        self.assertEqual(len(t.p[0].hand), 4)
        t.play(1, t.give(1, "杀"), {"choice": "ok", "targets": [1]}, targets=[4])
        self.assertEqual((len(t.p[0].hand), t.p[0].flipped), (5, True))

    def test_tuxi_luoyi_yingzi(self):
        t = Table(["张辽", "许褚", "周瑜"])
        a, b = t.give(2, "桃"), t.give(3, "闪")
        t.run(t.g.ph_draw(t.p[0], set()), {"choice": "ok", "targets": [2, 3]})
        self.assertEqual(set(t.p[0].hand), {a, b})
        t.turn(2)
        t.run(t.g.ph_draw(t.p[1], set()), "yes")
        self.assertEqual(len(t.p[1].hand), 1)
        t.play(2, t.give(2, "杀"), targets=[3])
        self.assertEqual(t.p[2].hp, 1)
        t.turn(3)
        t.run(t.g.ph_draw(t.p[2], set()))
        self.assertEqual(len(t.p[2].hand), 3)

    def test_hujia_jijiang(self):
        t = Table(["曹操", "许褚", "张飞"])
        d = t.give(2, "闪")
        t.turn(3)
        t.play(3, t.give(3, "杀"), (1, "护驾"), (2, card(d)), targets=[1])
        self.assertEqual(t.p[0].hp, 4)
        t = Table(["刘备", "许褚", "关羽"])
        r = t.give(3, "桃", "♥")
        t.play(1, "激将", (3, {"choice": "武圣", "cards": [r.id]}), targets=[2])
        self.assertEqual((t.p[1].hp, t.p[0].t["杀"]), (3, 1))
        self.assertEqual(GENERALS["曹操"][3][1], "护驾")
        t = Table(["张飞", "曹操", "许褚"])
        self.assertNotIn("护驾", t.p[1].skills)             # 不是主公就没有主公技

    def test_rende_guanxing_kongcheng(self):
        t = Table(["刘备", "诸葛亮", "关羽"])
        t.p[0].hp = 2
        c = [t.give(1, "杀") for _ in range(3)]
        t.play(1, "仁德", cards=c[:1], targets=[3])
        self.assertEqual(t.p[0].hp, 2)
        t.play(1, "仁德", cards=c[1:2], targets=[3])
        self.assertEqual(t.p[0].hp, 3)
        self.assertNotIn(card(c[2]), [o["id"] for o in t.g.play_options(t.p[0]) if 2 in o.get("targets", {}).get("from", [])])
        t.turn(2)
        a, b, d = t.stack("桃", "闪", "酒")
        t.run(t.g.ph_prepare(t.p[1], set()), {"choice": "ok", "cards": [d.id, a.id]})
        self.assertEqual(t.g.top(2), [d, a])
        self.assertIs(t.g.deck[0], b)

    def test_shu(self):
        t = Table(["马超", "黄月英", "赵云", "魏延"])
        d = t.give(2, "闪")
        t.stack(("桃", "♥"))
        t.play(1, t.give(1, "杀"), "yes", targets=[2])
        self.assertEqual((t.p[1].hp, t.p[1].hand), (2, [d]))        # 铁骑
        t.turn(2)
        n = len(t.p[1].hand)
        t.play(2, t.give(2, "无中生有"))
        self.assertEqual(len(t.p[1].hand), n + 3)                   # 集智
        t.turn(3)
        s = t.give(3, "闪")
        t.play(3, "龙胆", cards=[s], targets=[2])
        self.assertEqual(t.p[1].hp, 1)
        t.turn(4)
        t.p[3].hp = 2
        t.play(4, t.give(4, "杀"), targets=[1])
        self.assertEqual(t.p[3].hp, 3)                              # 狂骨

    def test_wu(self):
        t = Table(["孙权", "甘宁", "吕蒙", "黄盖"], ["主公", "忠臣", "反贼", "反贼"])
        c = [t.give(1, "杀"), t.give(1, "闪")]
        t.play(1, "制衡", cards=c)
        self.assertEqual(len(t.p[0].hand), 2)
        self.assertNotIn("制衡", t.ids(1))
        t.p[0].hp = 0
        peach = t.give(2, "桃")
        for x in list(t.p[0].hand):
            t.g._place(x, "discard")
        t.run(t.g.dying(t.p[0], None), (2, card(peach)))
        self.assertEqual(t.p[0].hp, 2)                              # 救援
        t.turn(2)
        x = t.give(3, "桃")
        t.play(2, "奇袭", cards=[t.give(2, "杀", "♠")], targets=[3])
        self.assertEqual(t.g.loc[x.id][0], "discard")
        t.turn(3)
        for _ in range(6):
            t.give(3, "闪")
        t.run(t.g.ph_discard(t.p[2], set()), "yes")
        self.assertEqual(len(t.p[2].hand), 6)                       # 克己
        t.turn(4)
        t.play(4, "苦肉")
        self.assertEqual((t.p[3].hp, len(t.p[3].hand)), (3, 2))

    def test_wu_women_and_luxun(self):
        t = Table(["张飞", "大乔", "陆逊", "孙尚香"])
        d = t.give(2, "闪", "♦")
        t.play(1, t.give(1, "杀"), {"choice": "ok", "cards": [d.id], "targets": [3]}, targets=[2])
        self.assertEqual((t.p[1].hp, t.p[2].hp), (3, 2))            # 流离
        k = t.give(1, "乐不思蜀")
        t.give(3, "桃")
        with self.assertRaises(ValueError):
            t.play(1, k, targets=[3])                               # 谦逊
        t.turn(3)
        for x in list(t.p[2].hand):
            t.g._place(x, "discard")
        t.play(3, t.give(3, "桃"))
        self.assertEqual((t.p[2].hp, len(t.p[2].hand)), (3, 1))     # 连营
        t.turn(4)
        t.equip(4, "赤兔")
        t.play(4, t.give(4, "大宛"))
        self.assertEqual(len(t.p[3].hand), 2)                       # 枭姬
        t.p[0].hp = 3
        t.play(4, "结姻", cards=list(t.p[3].hand), targets=[1])
        self.assertEqual(t.p[0].hp, 4)

    def test_fanjian(self):
        t = Table(["周瑜", "许褚", "典韦"])
        c = t.give(1, "桃", "♥")
        t.play(1, "反间", (2, "suit:♠"), targets=[2])
        self.assertEqual((t.p[1].hp, t.p[1].hand), (3, [c]))

    def test_qun(self):
        t = Table(["吕布", "华佗", "貂蝉", "典韦", "许褚"])
        a = t.give(2, "闪", "♦")
        t.play(1, t.give(1, "杀"), (2, card(a)), targets=[2])
        self.assertEqual(t.p[1].hp, 2)                              # 无双，一张闪不够
        t.p[1].hp = 0
        r = t.give(2, "闪", "♥")
        t.run(t.g.dying(t.p[1], None), {"choice": "急救", "cards": [r.id]})
        self.assertEqual(t.p[1].hp, 1)
        t.turn(2)
        t.play(2, "青囊", cards=[t.give(2, "杀")], targets=[2])
        self.assertEqual(t.p[1].hp, 2)
        t.turn(3)
        t.play(3, "离间", cards=[t.give(3, "杀")], targets=[5, 4])
        self.assertEqual((t.p[3].hp, t.p[4].hp), (3, 4))
        t.run(t.g.ph_end(t.p[2], set()))
        self.assertEqual(len(t.p[2].hand), 1)                       # 闭月

    def test_shensu_jushou_qiangxi(self):
        t = Table(["夏侯渊", "曹仁", "典韦", "徐晃", "甘宁"])
        skip = set()
        t.run(t.g.ph_judge(t.p[0], skip), {"choice": "ok", "targets": [3]})
        self.assertEqual((t.p[2].hp, skip), (3, {"摸牌"}))
        t.turn(2)
        t.run(t.g.ph_end(t.p[1], set()), "yes")
        self.assertEqual((len(t.p[1].hand), t.p[1].flipped), (3, True))
        t.turn(3)
        t.play(3, "强袭:体力", targets=[2])
        self.assertEqual((t.p[2].hp, t.p[1].hp), (2, 3))
        self.assertNotIn("强袭:体力", t.ids(3))
        t.turn(4)
        b = t.give(4, "杀", "♠")
        t.play(4, "断粮", cards=[b], targets=[1])                   # 距离 2 也行
        self.assertEqual(t.p[0].judge, [[b, "兵粮寸断"]])

    def test_quhu_tianyi(self):
        t = Table(["荀彧", "许褚", "太史慈", "徐晃"])
        k, two = t.give(1, "闪", "♥", 13), t.give(2, "闪", "♥", 2)      # 各自只有一张手牌，拼点不用问
        t.p[1].max_hp = 5
        t.p[1].hp = 5
        t.play(1, "驱虎", {"choice": "ok", "targets": [3]}, targets=[2])
        self.assertEqual(t.p[2].hp, 3)
        self.assertEqual({t.g.loc[c.id][0] for c in (k, two)}, {"discard"})
        t.turn(3)
        t.give(3, "杀", "♦", 13)
        t.give(4, "闪", "♦", 2)
        a, b = t.give(3, "杀"), t.give(3, "杀")
        kk = t.find("杀", "♦", 13, "hand")
        t.play(3, "天义", {"choice": "ok", "cards": [kk.id]}, targets=[4])
        t.play(3, a, targets=[1, 2])
        t.play(3, b, targets=[4])
        self.assertEqual((t.p[0].hp, t.p[1].hp, t.p[3].hp), (2, 4, 3))

    def test_liegong_wolong_pangtong(self):
        t = Table(["黄忠", "许褚", "卧龙诸葛亮", "庞统"])
        d = t.give(2, "闪")
        t.play(1, t.give(1, "杀"), "yes", targets=[2])
        self.assertEqual((t.p[1].hp, t.p[1].hand), (3, [d]))
        b = t.give(3, "杀", "♠")
        t.play(1, t.give(1, "过河拆桥"), (3, {"choice": "看破", "cards": [b.id]}), targets=[2])
        self.assertEqual(t.p[1].hand, [d])
        self.assertEqual(t.g.armor(t.p[2]), "八卦阵")
        t.turn(4)
        c = t.give(4, "杀", "♣")
        t.play(4, "连环", cards=[c], targets=[1, 2])
        self.assertTrue(t.p[0].chained and t.p[1].chained)
        t.p[3].hp = 0
        t.run(t.g.dying(t.p[3], None), "yes")
        self.assertEqual((t.p[3].hp, len(t.p[3].hand)), (3, 3))

    def test_yinghun_luanji_mengjin(self):
        t = Table(["孙坚", "袁绍", "庞德", "许褚"])
        t.p[0].hp -= 2
        x, y = t.stack("桃", "闪")
        t.run(t.g.ph_prepare(t.p[0], set()), {"choice": "ok", "targets": [4]}, "give", {"choice": "ok", "cards": [x.id]})
        self.assertEqual(t.p[3].hand, [y])
        self.assertEqual(len(t.p[3].hand), 1)
        t.turn(2)
        a, b, c = t.give(2, "桃", "♥"), t.give(2, "闪", "♥"), t.give(2, "闪", "♦")
        with self.assertRaises(ValueError):
            t.play(2, "乱击", cards=[a, c])
        hp = [p.hp for p in t.p]
        for x in list(t.p[3].hand):
            t.g._place(x, "discard")
        t.play(2, "乱击", cards=[a, b])
        self.assertEqual([p.hp for p in t.p], [hp[0] - 1, hp[1], hp[2] - 1, hp[3] - 1])
        t.turn(3)
        d, e = t.give(4, "闪"), t.give(4, "桃")
        t.play(3, t.give(3, "杀"), (4, card(d)), (3, "hand"), targets=[4])
        self.assertEqual(t.g.loc[e.id][0], "discard")

    def test_xueyi_only_for_lord(self):
        t = Table(["袁绍", "吕布", "貂蝉", "许褚"])
        self.assertEqual(t.g.hand_limit(t.p[0]), 4 + 4)
        t = Table(["吕布", "袁绍", "貂蝉", "许褚"])
        self.assertEqual(t.g.hand_limit(t.p[1]), 4)

    def test_jiaxu(self):
        t = Table(["贾诩", "许褚", "典韦", "华佗"])
        t.p[1].hp = 1
        peach = t.give(4, "桃")
        s = t.give(4, "杀")
        t.play(1, "乱武", (4, {"choice": card(s), "targets": [1]}))
        self.assertFalse(t.p[1].alive)                              # 完杀：华佗有桃也救不了
        self.assertIn(peach, t.p[3].hand)
        self.assertEqual((t.p[0].hp, t.p[2].hp), (2, 3))
        self.assertNotIn("乱武", t.ids(1))
        t.turn(3)
        k = t.give(3, "决斗", "♠♣")
        with self.assertRaises(ValueError):
            t.play(3, k, targets=[1])                               # 帷幕


class TestDeath(unittest.TestCase):
    def test_rewards(self):
        t = Table(["张飞", "许褚", "典韦", "徐晃"], ["主公", "忠臣", "反贼", "反贼"])
        t.p[2].hp = 1
        t.equip(1, "麒麟弓")
        t.play(1, t.give(1, "杀"), targets=[3])
        self.assertEqual(len(t.p[0].hand), 3)
        t.p[1].hp = 1
        t.play(1, t.give(1, "杀"), targets=[2])
        self.assertEqual((t.p[0].hand, t.p[0].equip), ([], {}))     # 主公误杀忠臣

    def test_xingshang(self):
        t = Table(["张飞", "曹丕", "典韦", "徐晃"], ["主公", "忠臣", "反贼", "反贼"])
        t.p[2].hp = 1
        a, b = t.give(3, "桃园结义"), t.equip(3, "赤兔")
        t.equip(1, "麒麟弓")
        t.play(1, t.give(1, "杀"), "pass", "yes", targets=[3])
        self.assertEqual(set(t.p[1].hand), {a, b})
        self.assertNotIn(1, t.g.known[a.id])
        self.assertIn(1, t.g.known[b.id])

    def win(self, roles, dead):
        t = Table(["张飞", "许褚", "典韦", "徐晃"], roles)
        with self.assertRaises(GameOver) as e:
            for s in dead:
                t.run(t.g.die(t.p[s - 1], None))
        return [p.name for p in e.exception.winners]

    def test_win(self):
        r = ["主公", "忠臣", "反贼", "内奸"]
        self.assertEqual(self.win(r, [1]), ["P3"])
        self.assertEqual(self.win(r, [2, 3, 1]), ["P4"])
        self.assertEqual(self.win(r, [4, 3]), ["P1", "P2"])
        self.assertEqual(self.win(r, [3, 1]), ["P3"])               # 忠臣还在，内奸不算单挑

    def test_2v2(self):
        t = Table(["张飞", "许褚", "典韦", "徐晃"], mode="2v2")
        self.assertEqual([p.role for p in t.p], ["甲队", "乙队", "乙队", "甲队"])
        t.run(t.g.die(t.p[1], t.p[0]))
        self.assertEqual((len(t.p[2].hand), len(t.p[0].hand)), (1, 0))
        with self.assertRaises(GameOver) as e:
            t.run(t.g.die(t.p[2], t.p[0]))
        self.assertEqual([p.name for p in e.exception.winners], ["P1", "P4"])

    def test_equip_as_sha_range(self):
        """关羽拿自己的武器当杀，就不能再享受这把武器的距离。"""
        t = Table(["关羽", "许褚", "典韦", "徐晃", "甘宁"])
        w = t.equip(1, "麒麟弓")
        with self.assertRaises(ValueError):
            t.play(1, "武圣", cards=[w], targets=[3])
        t.play(1, "武圣", cards=[w], targets=[2])
        self.assertEqual(t.p[1].hp, 3)

    def test_use_repr(self):
        d = build_deck()
        u = Use("杀", d[:2], "丈八蛇矛")
        self.assertEqual((u.suit, u.color), (None, "black"))


if __name__ == "__main__":
    unittest.main()
