"""身份推理、公开表态、节奏、经历档案、版本与玩法、旧存档兼容。"""
import json
import os
import random
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from test_rules import Table  # noqa: E402
from sgs_engine import bot, handle  # noqa: E402
from sgs_engine.generals import EDITIONS, GENERALS, edition_pool, person  # noqa: E402
from sgs_engine.reason import ROLES, infer, posterior  # noqa: E402
from sgs_engine.session import Session, SgsError  # noqa: E402
from sgs_engine.views import build_view  # noqa: E402

NAMES = list("甲乙丙丁戊己庚辛")
SHARP = dict(bot.STYLE, 推理=1.0)
ROLES8 = ["主公", "反贼", "忠臣", "忠臣", "反贼", "反贼", "反贼", "内奸"]
GENS8 = ["曹操", "张飞", "赵云", "黄月英", "孙尚香", "貂蝉", "夏侯惇", "司马懿"]


def table(roles=None):
    t = Table(GENS8, roles or ROLES8)
    t.g.round = 1
    return t


def read(t, eye, who, style=SHARP):
    return infer(build_view(t.g, eye), style)[who]


class TestReason(unittest.TestCase):
    def test_quota(self):
        """名额是硬的：几个人都像忠臣，也得挤那几个忠臣位子。"""
        rng = random.Random(1)
        for _ in range(200):
            left = {"忠臣": rng.randint(0, 2), "反贼": rng.randint(1, 4), "内奸": rng.randint(0, 1)}
            seats = range(1, sum(left.values()) + 1)
            out = posterior({s: {r: rng.uniform(-3, 3) for r in ROLES} for s in seats}, left)
            for r in ROLES:
                self.assertAlmostEqual(sum(x[r] for x in out.values()), left[r])
            for x in out.values():
                self.assertAlmostEqual(sum(x.values()), 1)
        same = posterior({s: {"忠臣": 2.0, "反贼": 0.0, "内奸": 0.0} for s in (1, 2, 3)}, {"忠臣": 1, "反贼": 2, "内奸": 0})
        self.assertAlmostEqual(same[1]["忠臣"], 1 / 3)

    def test_breaking_lightning_is_weak(self):
        """拆掉主公的闪电人人都乐意，不能当成忠臣的铁证。"""
        t = table()
        before = read(t, 1, 2)["忠臣"]
        self.assertLess(before, 2 / 7)                          # 张飞本来就更像反贼
        t.give(1, "闪电", zone="judge")
        t.turn(2)
        t.play(2, t.give(2, "过河拆桥"), targets=[1])
        after = read(t, 1, 2)
        self.assertLess(after["忠臣"] - before, 0.12)
        self.assertGreater(after["反贼"], after["忠臣"])

        t = table()
        t.turn(2)
        t.give(1, "桃")
        t.play(2, t.give(2, "过河拆桥"), targets=[1])              # 拆手牌就是敌意
        self.assertGreater(read(t, 1, 2)["反贼"], after["反贼"] + 0.1)

    def duel(self, fight):
        t = table()
        t.turn(6)
        for i in range(3 if fight else 0):
            t.give(2, "杀")
        t.give(1, "杀")
        t.give(1, "杀")
        before = read(t, 4, 2)["反贼"]
        pick = lambda q: next((o["id"] for o in q.options if o["id"].startswith("card:")), "pass")  # noqa: E731
        gen = t.g.do_play(t.p[5], {"choice": "离间", "cards": [t.give(6, "闪").id], "targets": [1, 2]})
        try:
            q = next(gen)
            while True:
                q = gen.send(q.normalize(pick(q) if q.seat == 1 or fight else "pass")[0])
        except StopIteration:
            pass
        return before, read(t, 4, 2)["反贼"], read(t, 4, 6)["反贼"], t

    def test_forced_duel(self):
        """被离间打主公不怪他，但明明可以认输还连着出杀，就有问题了。"""
        a0, a1, liar, t = self.duel(False)
        self.assertAlmostEqual(a0, a1, delta=0.06)              # 乖乖掉血的不加嫌疑
        b0, b1, _x, _t = self.duel(True)
        self.assertGreater(b1, b0 + 0.05)
        self.assertGreater(liar, 0.6)                           # 离间的人自己跑不掉
        shallow = dict(SHARP, 推理=0.2)
        self.assertLess(read(_t, 4, 2, shallow)["反贼"], b1)      # 想得浅的人看不出来
        del t

    def test_not_everyone_is_loyal(self):
        """两个忠臣名额，明着护主的有两个，剩下那个再会演也排不进去。"""
        t = table()
        for seat in (3, 4):
            t.turn(seat)
            t.g.mark(t.p[seat - 1], t.p[0], 0, 1.5)
            t.g.mark(t.p[seat - 1], t.p[4], 1)
        t.g.mark(t.p[1], t.p[0], 0, 0.4)
        self.assertLess(read(t, 1, 2)["忠臣"], 0.25)
        self.assertGreater(read(t, 1, 3)["忠臣"], 0.55)

    def test_reading_ignores_truth(self):
        """真实身份换来换去，别人眼里的他和公开印象都不变。"""
        t = table()
        t.g.mark(t.p[1], t.p[0], 1)
        a = build_view(t.g, 3)
        for i, r in zip((1, 4, 7), ("内奸", "反贼", "反贼")):
            t.p[i].role = r
        t.g.watch.cache = None                                  # 逼它重新算一遍
        b = build_view(t.g, 3)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        self.assertEqual(infer(a, SHARP), infer(b, SHARP))

    def test_experience_lowers_trust(self):
        t = table()
        t.g.mark(t.p[1], t.p[0], 0, 1.2)
        v = build_view(t.g, 1)
        naive = infer(v, SHARP)[2]["忠臣"]
        v["me"]["experience"] = {t.p[1].name: {"局数": 4, "反贼": 3, "装忠": 3}}
        self.assertLess(infer(v, SHARP)[2]["忠臣"], naive)


class TestTactics(unittest.TestCase):
    def views(self, hide, n=60):
        for i in range(n):
            t = Table(GENS8, ROLES8)
            for p in t.p:
                p.name = "%s%d" % (p.name, i)
            t.g.round = 1
            t.turn(6)
            yield t, bot.Mind(build_view(t.g, 6), random.Random(1), {"伪装": hide})

    def test_rebels_can_hide(self):
        """会演的反贼多半先潜伏，不碰主公；直肠子多半开局就冲。"""
        share = [sum(m.hiding for _t, m in self.views(h)) for h in (0.0, 1.0)]
        self.assertGreater(share[1], share[0] + 15)
        for t, m in self.views(1.0):
            if m.hiding:
                self.assertFalse(m.foe(1))
                t.p[0].hp = 1                                   # 主公快死了，收网
                self.assertTrue(bot.Mind(build_view(t.g, 6), random.Random(1), {"伪装": 1.0}).foe(1))
                break

    def test_hider_yields_to_lord(self):
        for t, m in self.views(1.0):
            if m.hiding:
                for i in range(2):
                    t.give(6, "杀")
                gen = t.g.do_play(t.p[0], {"choice": "card:%d" % t.give(1, "决斗").id, "targets": [6]})
                req = next(gen)
                self.assertEqual((req.seat, bot.decide(build_view(t.g, 6, req), random.Random(1), {"伪装": 1.0})["choice"]), (6, "pass"))
                return
        self.fail("一个潜伏的都没有")

    def test_one_plan_per_game(self):
        for t, m in self.views(0.5, 10):
            self.assertEqual({bot.Mind(build_view(t.g, 6), random.Random(k), {"伪装": 0.5}).plan for k in range(5)}, {m.plan})

    def test_saves_wuxie_when_healthy(self):
        """满血时不为一张【南蛮入侵】浪费【无懈可击】，快死了才用。"""
        t = table()
        c = t.give(4, "无懈可击")
        out = {}
        for hp in (3, 1):
            t.p[3].hp = hp
            gen = t.g.do_play(t.p[4], {"choice": "card:%d" % t.give(5, "南蛮入侵").id})
            t.turn(5)
            q = next(gen)
            while not (q.seat == 4 and q.kind == "wuxie" and q.context.get("target") == 4):
                q = gen.send(q.normalize("pass")[0])
            out[hp] = bot.decide(build_view(t.g, 4, q), random.Random(1), None)["choice"]
            gen.close()
        self.assertEqual(out, {3: "pass", 1: "card:%d" % c.id})


class Files(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "a.sgs")
        self.addCleanup(self.dir.cleanup)

    def go(self, cmd, good=True, **kw):
        r = handle(dict({"cmd": cmd, "save": self.path}, **kw))
        self.assertEqual(r["ok"], good, r)
        return r

    def new(self, **kw):
        return self.go("new", **dict(dict(players=NAMES, me="甲", seed="t", overwrite=True), **kw))

    def drive(self, r, rng, until=lambda r: False):
        while not r["finished"] and not until(r):
            r = self.go("act", answer=bot.decide(r["view"], rng)) if r["your_turn"] else self.go("run")
        return r


class TestTalk(Files):
    def test_say_changes_minds_not_cards(self):
        r = self.drive(self.new(), random.Random(1), lambda r: r["view"]["round"] >= 1)
        eye = next(p["seat"] for p in r["view"]["players"] if p["name"] != "甲" and p["alive"])
        s = Session.load(self.path)
        who = next(p for p in s.engine.players if p.seat != eye and p.name != "甲" and not p.revealed)
        me = s.seat_of("甲")
        before = infer(s.view(eye), SHARP)
        deck = [c.id for c in s.engine.deck]
        r = self.go("say", text="我是忠的，别打我", claim="忠臣", doubt=[who.name])
        self.assertTrue(any("我是忠的" in e["text"] for e in r["events"]))
        s = Session.load(self.path)
        self.assertEqual(deck, [c.id for c in s.engine.deck])
        after = infer(s.view(eye), SHARP)
        if me in after and s.view(eye)["players"][me - 1]["role"] is None:
            self.assertGreater(after[me]["忠臣"], before[me]["忠臣"])
            shy = infer(s.view(eye), dict(SHARP, 多疑=1.0))
            self.assertLess(shy[me]["忠臣"], after[me]["忠臣"])      # 多疑的人不信
        for bad in ({}, {"claim": "主公"}, {"doubt": ["路人"]}):
            self.go("say", False, **bad)
        self.assertIn("不能替它说", self.go("say", False, seat="乙", text="我是反贼")["error"])
        self.assertIn("旁观", self.go("say", False, seat=0, text="嘿")["error"])

    def test_bots_speak_only_from_their_view(self):
        """托管说什么只看它自己的视野：换掉别人的暗身份，它说的话不变。"""
        said = 0
        for i in range(40):
            t = table()
            t.g.mark(t.p[1], t.p[0], 1.5)
            t.g.mark(t.p[4], t.p[2], 1)
            a = bot.speak(build_view(t.g, 3), random.Random(i), None)
            t.p[1].role, t.p[7].role = t.p[7].role, t.p[1].role
            t.g.watch.cache = None
            self.assertEqual(a, bot.speak(build_view(t.g, 3), random.Random(i), None))
            said += bool(a)
        self.assertGreater(said, 5)

    def test_guess(self):
        r = self.drive(self.new(), random.Random(1), lambda r: r["view"]["round"] >= 2)
        g = self.go("guess")
        s = Session.load(self.path)
        for row in g["guess"]:
            self.assertFalse(s.engine.P(row["seat"]).revealed)
            self.assertAlmostEqual(sum(row["odds"].values()), 1, delta=0.03)
        self.go("guess", False, seat="乙")
        self.go("guess", False, seat=0)
        p, q = [x for x in s.engine.players if not x.revealed and x.name != "甲"][:2]
        v = s.view(s.seat_of("甲"))
        a = bot.guess(v)
        p.role, q.role = q.role, p.role
        self.assertEqual(a, bot.guess(s.view(s.seat_of("甲"))))
        del r


class TestPace(Files):
    def test_stops_between_turns(self):
        r, stops = self.new(pace="turn"), []
        rng = random.Random(3)
        while not r["finished"] and len(stops) < 25:
            if r["your_turn"]:
                r = self.go("act", answer=bot.decide(r["view"], rng))
            else:
                s = Session.load(self.path)
                stops.append(s.engine.turn_no)
                if not s.watching():
                    self.assertTrue(s.resting())                # 只停在两个回合之间，不会停在谁的响应上
                self.assertIsNone(r["view"]["pending"])
                r = self.go("run")
        self.assertEqual(len(stops), len(set(stops)))
        self.assertGreater(len(stops), 8)
        self.drive(r, rng)
        self.go("replay")

    def test_other_pace_rejected(self):
        self.go("new", False, players=NAMES, pace="慢")


class TestArchive(Files):
    def test_only_public_memories(self):
        box = os.path.join(self.dir.name, "经历")
        self.drive(self.new(), random.Random(1))
        self.assertEqual(self.go("archive", archive=box)["written"], 8)
        self.assertEqual(self.go("archive", archive=box)["written"], 0)      # 同一局不重复记
        self.assertEqual(len(os.listdir(box)), 8)
        for f in os.listdir(box):
            with open(os.path.join(box, f), encoding="utf-8") as fh:
                text = fh.read()
            for mark in "♠♥♣♦":
                self.assertNotIn(mark, text)
            self.assertNotIn("想法", text)
        r = self.new(archive=box, seed="next")
        self.assertEqual(r["view"]["me"]["experience"]["乙"]["局数"], 1)
        self.assertNotIn("甲", r["view"]["me"]["experience"])
        s = Session.load(self.path)
        self.assertEqual(s.view(0).get("me"), None)
        self.go("abort")
        self.assertIn("没有正常打完", self.go("archive", False, archive=box)["error"])
        with open(os.path.join(box, "甲.json"), "w") as fh:
            fh.write("[1]")
        self.assertIn("经历档案读不了", self.go("new", False, players=NAMES, overwrite=True, archive=box)["error"])


class TestVersions(Files):
    def new_bad(self, **kw):
        return self.go("new", False, **dict(dict(players=NAMES, overwrite=True), **kw))["error"]

    def test_editions(self):
        for name in EDITIONS:
            pool = edition_pool(name)
            self.assertEqual(len(pool), len(set(pool)))
            if name not in ("混战", "新版"):
                self.assertEqual(len({person(g) for g in pool}), len(pool), name)       # 这几个版本里同一个人只有一版
        self.assertIn("周处", edition_pool("新版"))
        self.assertIn("界孙尚香", edition_pool("界限"))
        self.assertNotIn("孙尚香", edition_pool("新版"))
        self.assertTrue(all(g in edition_pool("混战") for g in GENERALS))

    def test_same_person_once(self):
        """同一个人的新旧两版不会同时上场。"""
        for seed in range(40):
            s = Session.create({"players": NAMES, "seed": seed, "edition": "混战", "free_pick": seed % 2 == 0})
            rng = random.Random(seed)
            while s.req and s.req.kind == "general":
                s._feed(bot.any_legal(s.req, rng), 0)
            self.assertEqual(len({person(p.general) for p in s.engine.players}), 8)

    def test_modes_and_deck(self):
        r = self.new(mode="斗地主", players=NAMES[:3], landlord="乙", edition="界限")
        self.assertEqual({p["name"]: p["role"] for p in r["view"]["players"]}, {"甲": "农民", "乙": "地主", "丙": "农民"})
        self.drive(r, random.Random(1))
        self.go("new", False, players=NAMES, mode="斗地主", overwrite=True)
        self.go("new", False, players=NAMES[:3], mode="斗地主", landlord="丁", overwrite=True)
        self.assertIn("不能互看", self.new_bad(share_hands=True))
        for share in (True, False):                             # 斗地主的农民能不能互看手牌由开局选项定，地主永远看不到
            s = Session.create({"players": NAMES[:3], "mode": "doudizhu", "landlord": "甲", "share_hands": share, "seed": 2})
            rng = random.Random(2)
            while s.engine.phase in ("选将", "发牌"):
                s._feed(bot.any_legal(s.req, rng), 0)
            seat = {p.name: p.seat for p in s.engine.players}
            see = lambda a, b: bool(s.view(seat[a])["players"][seat[b] - 1]["known_hand"])  # noqa: E731
            self.assertEqual((see("乙", "丙"), see("甲", "乙"), see("乙", "甲")), (share, False, False))
        s = Session.create({"players": NAMES, "card_counts": {"闪电": 0, "桃": 20}, "seed": 1})
        n = [c.name for c in s.engine.cards.values()]
        self.assertEqual((n.count("闪电"), n.count("桃")), (0, 20))
        for bad in ({"没这牌": 1}, {"桃": -1}, {"杀": "多"}):
            with self.assertRaises(SgsError):
                Session.create({"players": NAMES, "card_counts": bad})

    def test_rules_lookup(self):
        for name in ("版本", "桌规", "来源", "新版", "界限", "斗地主", "2v2", "身份局", "界孙尚香", "周处", "结姻", "桃"):
            self.assertTrue(handle({"cmd": "rules", "name": name})["text"], name)
        self.assertIn("界孙尚香", handle({"cmd": "rules", "name": "孙尚香"})["text"])
        self.assertIn("放进其装备区", handle({"cmd": "rules", "name": "结姻"})["text"])          # 新旧两个版本都列出来

    def test_draft_shows_skill_text(self):
        from sgs_engine import render
        self.assertIn("〔", render.result(self.new(seed="d")).split("该你决定")[1])


class TestOldSaves(Files):
    def test_v1_save_loads_and_goes_on(self):
        """初版打到第三轮的存档，新版能原样接上并打完。"""
        shutil.copy(os.path.join(HERE, "data", "v1_save.json"), self.path)
        r = self.go("view")
        self.assertEqual(r["stamp"], V1_STAMP)
        r = self.drive(r, random.Random(1))
        self.assertTrue(self.go("replay")["replay"]["result"])

    def test_old_brains_still_work(self):
        """初版写法（只还回答，或回答加笔记）和新写法（再加一句表态）都认。"""
        def old(view):
            return bot.decide(view, random.Random(1))

        def noted(view):
            return bot.decide(view, random.Random(1)), {"想法": "嗯"}

        def new(view):
            return bot.decide(view, random.Random(1)), {"想法": "哦"}, {"text": "乙有问题", "doubt": ["乙"]}
        s = Session.create({"players": NAMES, "seed": 5})
        s.use_brains({"甲": old, "丙": noted, "*": new})
        s.advance()
        self.assertTrue(s.finished())
        self.assertTrue(any("乙有问题" in e["text"] for e in s.engine.events))


class TestExamples(Files):
    def test_example_brains(self):
        """样板大脑文件里的三个人物都能打完整局。"""
        import importlib.util
        spec = importlib.util.spec_from_file_location("ex", os.path.join(os.path.dirname(HERE), "examples", "brains_example.py"))
        ex = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ex)
        s = Session.create({"players": NAMES, "seed": 8, "edition": "新版"})
        s.use_brains({"甲": ex.grudge, "乙": ex.schemer, "丙": ex.schemer, "*": ex.careful})
        s.advance()
        self.assertTrue(s.finished())
        self.assertTrue(any("有点怪" in e["text"] for e in s.engine.events))

    def test_sample_configs(self):
        folder = os.path.join(os.path.dirname(HERE), "config")
        for f in sorted(os.listdir(folder)):
            with open(os.path.join(folder, f), encoding="utf-8") as fh:
                self.go("new", overwrite=True, **json.load(fh))


V1_STAMP = "8723d6"          # 初版程序存这个档时自己算出的校验码


if __name__ == "__main__":
    unittest.main()
