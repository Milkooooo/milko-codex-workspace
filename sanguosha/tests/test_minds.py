"""每个人各想各的：性子、交情、直觉、公开理由，以及内奸看不看得清局势。"""
import os
import random
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from test_rules import Table  # noqa: E402
from test_table import NAMES, Files  # noqa: E402
from sgs_engine import bot  # noqa: E402
from sgs_engine.reason import infer  # noqa: E402
from sgs_engine.session import Session  # noqa: E402
from sgs_engine.views import build_view  # noqa: E402

GENS = ["刘备", "张飞", "貂蝉", "徐晃", "马超", "大乔", "陆逊", "吕布"]
ROLES = ["主公", "反贼", "反贼", "反贼", "忠臣", "反贼", "忠臣", "内奸"]


def style(*names):
    return bot.full_style(bot.temper(names))


def table():
    t = Table(GENS, ROLES)
    t.g.round = 1
    return t


def lightning(owner=1, breaker=2):
    """1 号头上有闪电，某人把它拆了。"""
    t = table()
    c = t.give(1, "闪电", zone="judge")
    t.g.bolts[c.id if hasattr(c, "id") else c] = owner
    t.turn(breaker)
    t.play(breaker, t.give(breaker, "过河拆桥"), targets=[1])
    return t


class TestTempers(unittest.TestCase):
    def test_same_scene_different_minds(self):
        """同一件事，直肠子当成好人，老狐狸不上当。"""
        v = build_view(lightning().g, 4)
        plain, sly = infer(v, style("直肠子"))[2], infer(v, style("老狐狸"))[2]
        self.assertGreater(plain["忠臣"], plain["反贼"])
        self.assertGreater(sly["反贼"], sly["忠臣"])

    def test_lightning_depends_on_seat(self):
        deep = {}
        for who in (2, 3, 6):
            deep[who] = next(a for a in lightning(5, who).g.watch.acts if a["from"] == who)["deep"]
        self.assertLess(deep[2], deep[3])                   # 下一个就劈到自己，拆它多半是自保
        self.assertLess(deep[3], deep[6])
        own = next(a for a in lightning(1, 6).g.watch.acts if a["from"] == 6)["deep"]
        self.assertLess(own, deep[6])                       # 主公自己挂的，拆了更算不上人情

    def test_waiting_in_second_seat_is_normal(self):
        """2 号位第一轮没动主公，会想的人不当回事；够得着却把杀弃掉，才说明问题。"""
        def drop(seat, **row):
            t = table()
            before = infer(build_view(t.g, 5), style("老狐狸"))[seat]["反贼"]
            t.g.watch.turns.append(dict({"round": 1, "seat": seat, "played": True, "acted": False, "hit_lord": False,
                                         "swung": False, "dropped": 0}, **row))
            return before - infer(build_view(t.g, 5), style("老狐狸"))[seat]["反贼"]
        self.assertLess(drop(2), 0.02)
        self.assertGreater(drop(4, round=2, dropped=1), drop(4, round=2) + 0.02)

    def test_discarded_sha_is_noticed(self):
        """够得着主公，却把一手杀弃掉，大家都看得见。"""
        t, rng = table(), random.Random(1)
        shas = [t.give(2, "杀") for _ in range(7)]
        gen = t.g.turn(t.p[1])
        req = next(gen)
        try:
            while True:
                if req.kind == "play":
                    a = "end"
                elif req.kind == "cards" and t.g.phase == "弃牌阶段":
                    a = {"choice": "ok", "cards": [c.id for c in shas][:req.options[0]["cards"]["min"]]}
                else:
                    a = bot.any_legal(req, rng)
                ok, err = req.normalize(a)
                self.assertIsNone(err)
                req = gen.send(ok)
        except StopIteration:
            pass
        self.assertEqual(t.g.watch.turns[-1]["dropped"], 5)

    def test_stubborn_keeps_first_impression(self):
        t = table()
        t.g.mark(t.p[4], t.p[0], 0, 1.5)                    # 先帮主公
        for _ in range(2):
            t.g.mark(t.p[4], t.p[0], 1)                     # 后来又打主公
        v = build_view(t.g, 7)
        soft, hard = dict(bot.STYLE, 固执=0.0), dict(bot.STYLE, 固执=1.0)
        self.assertGreater(infer(v, hard)[5]["忠臣"], infer(v, soft)[5]["忠臣"])

    def test_follower_drifts_to_the_crowd(self):
        t = table()
        t.g.mark(t.p[4], t.p[0], 1)
        v = build_view(t.g, 7)
        own, crowd = infer(v, dict(bot.STYLE, 从众=0.0))[5]["反贼"], v["public_read"]["5"]["反贼"]
        led = infer(v, dict(bot.STYLE, 从众=1.0))[5]["反贼"]
        self.assertLess(abs(led - crowd), abs(own - crowd))

    def test_born_with(self):
        self.assertEqual(bot.born_with("甲"), bot.born_with("甲"))
        self.assertNotEqual(bot.born_with("甲"), bot.born_with("乙"))
        for n in NAMES:
            self.assertEqual(bot.full_style(bot.born_with(n)), dict(bot.full_style(None), **bot.born_with(n)))


class TestBonds(unittest.TestCase):
    def test_only_matters_when_unsure(self):
        t = table()
        t.g.cfg = dict(t.g.cfg, bonds={t.p[4].name: {t.p[1].name: 1.0}})
        v = build_view(t.g, 5)
        self.assertEqual(v["me"]["bonds"], {t.p[1].name: 1.0})
        self.assertEqual(build_view(t.g, 6)["me"]["bonds"], {})
        self.assertNotIn("bonds", str(build_view(t.g, 0)))
        cold = build_view(t.g, 5)
        cold["me"]["bonds"] = {}
        gap = bot.Mind(v, random.Random(1), None).att[2] - bot.Mind(cold, random.Random(1), None).att[2]
        self.assertGreater(gap, 0.1)
        for _ in range(4):
            t.g.mark(t.p[1], t.p[0], 1)                     # 当着面连打主公四下，交情也不好使了
        self.assertLess(bot.Mind(build_view(t.g, 5), random.Random(1), None).att[2], -0.4)


class TestSpy(unittest.TestCase):
    def scene(self, rebel_hp, loyal_hp, rebel_cards, loyal_cards):
        """两反两忠，人头一样多，只有本钱不一样。大家的身份已经打明白了。"""
        t = table()
        for s in (4, 6):
            t.p[s - 1].alive, t.p[s - 1].revealed, t.p[s - 1].hp = False, True, 0
        for s, hp, n in ((2, rebel_hp, rebel_cards), (3, rebel_hp, rebel_cards), (5, loyal_hp, loyal_cards), (7, loyal_hp, loyal_cards)):
            t.p[s - 1].hp = hp
            for _ in range(n):
                t.give(s, "闪")
        for s in (2, 3):
            t.g.mark(t.p[s - 1], t.p[0], 3)
        for s in (5, 7):
            t.g.mark(t.p[s - 1], t.p[0], 0, 3)
        t.g.round = 4
        return bot.Mind(build_view(t.g, 8), random.Random(1), None)

    def test_counts_strength_not_heads(self):
        weak, strong = self.scene(1, 3, 0, 4), self.scene(4, 1, 4, 0)
        self.assertLess(weak.balance(), 0)
        self.assertGreater(strong.balance(), 0)
        self.assertLess(weak.att[5], weak.att[2])           # 反贼快没了，内奸转头盯忠臣
        self.assertLess(strong.att[2], strong.att[5])
        self.assertIn("压忠臣", weak.plan)
        self.assertGreater(weak.att[1], 0)                  # 但主公还不能倒


class TestHunch(Files):
    def ready(self, hidden=False):
        """打到第二轮、还没完的一局，挑一对活着又没亮身份的托管。"""
        for i in range(30):
            r = self.drive(self.new(seed="h%d" % i), random.Random(i), lambda r: r["view"]["round"] >= 2)
            s = Session.load(self.path)
            live = [p for p in s.engine.players if p.alive and not p.revealed and p.name != "甲"]
            if r["finished"] or len(live) < 2 or not s.engine.P(s.seat_of("甲")).alive or hidden and s.engine.P(s.seat_of("甲")).revealed:
                continue
            for q in live[1:]:
                e = next((e for e in reversed(s.engine.events) if q.name in e["text"]), None)
                if e:
                    return r, s, live[0], q, e
        self.fail("没找到合适的局面")

    def test_hunch(self):
        _r, s, p, q, e = self.ready()
        before = {x.seat: infer(s.view(x.seat), style()) for x in s.engine.players if x.alive}
        looks = {x.seat: s.view(x.seat) for x in s.engine.players}
        lean = "反贼" if before[p.seat][q.seat]["反贼"] < 0.9 else "忠臣"
        base = dict(seat=p.name, about=q.name, lean=lean, because=e["n"])
        self.assertIn("记下了", self.go("hunch", **base)["text"])
        t = Session.load(self.path)
        self.assertEqual((s.stamp(), s.step), (t.stamp(), t.step))      # 牌局本身一点没变
        after = infer(t.view(p.seat), style())
        self.assertGreater(after[q.seat][lean], before[p.seat][q.seat][lean])
        for x in s.engine.players:
            if x is not p and x.seat != p.seat:
                self.assertEqual(looks[x.seat], t.view(x.seat))         # 别人不知道他心里嘀咕什么
        self.go("hunch", **dict(base, strength=0.2))                    # 对同一个人只留最新一条
        self.assertEqual(len(Session.load(self.path).view(p.seat)["me"]["hunches"]), 1)
        for bad in ({"because": "他昨天偷吃了我的蛋糕"}, {"because": 99999}, {"because": ""}, {"because": q.name}, {"about": p.name}, {"lean": "主公"},
                    {"strength": 3}, {"seat": "甲"}, {"about": "路人"}):
            self.go("hunch", False, **dict(base, **bad))

    def test_real_player_counts_half(self):
        _r, s, p, _q, _e = self.ready(hidden=True)
        n = next(e["n"] for e in reversed(s.engine.events) if "甲" in e["text"])
        self.go("hunch", seat=p.name, about="甲", lean="反贼", because=n, strength=1)
        self.assertEqual(Session.load(self.path).view(p.seat)["me"]["hunches"][0]["strength"], 0.5)

    def test_cannot_beat_plain_facts(self):
        t = table()
        for _ in range(3):
            t.g.mark(t.p[1], t.p[0], 1)
        t.g.hunches[5] = [{"about": 2, "lean": "忠臣", "strength": 1.0, "round": 1, "why": ""}]
        x = infer(build_view(t.g, 5), style())[2]
        self.assertGreater(x["反贼"], x["忠臣"])

    def test_replay_shows_it(self):
        _r, _s, p, q, e = self.ready()
        self.go("hunch", seat=p.name, about=q.name, lean="反贼", because=e["n"])
        self.go("abort")
        self.assertIn("总觉得 %s 像反贼" % q.name, str(self.go("replay")["replay"]["thoughts"]))

    def test_dead_man_still_has_to_answer(self):
        """真人阵亡时还有技能要选，不能说成旁观。"""
        _r, s, _p, _q, _e = self.ready()
        me = s.engine.P(s.seat_of("甲"))
        me.alive, s.req.seat, s.req.kind = False, me.seat, "target"
        self.assertFalse(s.watching())
        s.req.seat = next(p.seat for p in s.engine.players if p is not me and p.alive)
        self.assertTrue(s.watching())


class TestConfig(Files):
    def test_tempers_and_bonds(self):
        self.new(tempers={"乙": "直肠子", "丙": ["老狐狸", "记仇"]}, styles={"乙": {"激进": 0.1}}, bonds={"乙": {"甲": 0.8}})
        s = Session.load(self.path)
        at = {n: s.style_of(s.seat_of(n)) for n in "乙丙丁"}
        self.assertEqual((at["乙"]["激进"], at["乙"]["伪装"]), (0.1, bot.TEMPERS["直肠子"]["伪装"]))
        self.assertEqual((at["丙"]["推理"], at["丙"]["记仇"]), (0.95, 0.95))
        self.assertEqual(at["丁"], bot.born_with("丁"))
        for bad in ({"tempers": {"乙": "机灵鬼"}}, {"tempers": {"路人": "倔"}}, {"styles": {"乙": {"智商": 1}}}, {"styles": {"乙": {"推理": 2}}},
                    {"bonds": {"乙": {"乙": 1}}}, {"bonds": {"乙": {"甲": 5}}}):
            self.go("new", False, players=NAMES, me="甲", overwrite=True, **bad)
        self.assertIn("老狐狸", self.go("rules", name="性子")["text"])


class TestReasons(Files):
    def test_spoken_reason_is_public(self):
        """托管开口时说得出凭什么，而且说的是桌上发生过的事。"""
        said = 0
        for i in range(5):
            s = Session.create(dict(players=NAMES, seed="why%d" % i))
            s.advance(to_end=True)
            texts = [e["text"] for e in s.engine.events]
            for k, e in enumerate(s.engine.events):
                if e["type"] == "发言" and "理由：" in e["text"]:
                    why = e["text"].split("理由：")[1].rstrip("）").split("轮 ", 1)[-1][:60]
                    self.assertTrue(any(why in t for t in texts[:k]), why)
                    said += 1
        self.assertGreater(said, 3)

    def test_player_can_give_a_reason(self):
        r = self.drive(self.new(), random.Random(1), lambda r: r["view"]["round"] >= 2)
        who = next(p for p in r["view"]["players"] if p["name"] != "甲" and p["alive"] and not p["role"])
        s = Session.load(self.path)
        e = next(e for e in reversed(s.engine.events) if who["name"] in e["text"])
        r = self.go("say", text="你解释一下", doubt=[who["name"]], because=e["text"][:12])
        self.assertTrue(any("理由：" in x["text"] for x in r["events"]))
        self.go("say", False, text="我猜的", doubt=[who["name"]], because="根本没发生过的事")

    def test_guess_shows_your_own_face(self):
        r = self.drive(self.new(), random.Random(1), lambda r: r["view"]["round"] >= 2)
        g, s = self.go("guess"), Session.load(self.path)
        me = s.engine.P(s.seat_of("甲"))
        self.assertEqual(bool(g["me"]), me.alive and not me.revealed)
        if g["me"]:
            self.assertIn("旁观者眼里的你", g["text"])
        del r


if __name__ == "__main__":
    unittest.main()
