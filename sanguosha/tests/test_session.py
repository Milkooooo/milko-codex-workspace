"""存档、视野隔离、整局自动对打和命令行测试。"""
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from sgs_engine import bot, handle, render  # noqa: E402
from sgs_engine.session import Session  # noqa: E402
from sgs_engine.views import visible_events  # noqa: E402

NAMES = list("甲乙丙丁戊己庚辛壬癸")
FACE = re.compile(r"[♠♥♣♦](?:10|[2-9AJQK]) [^\s、，；（）()　]+")


def dump(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True)


def step(s, rng):
    a = bot.decide(s.view(s.req.seat), rng)
    s._feed(a if not s.req.normalize(a)[1] else bot.any_legal(s.req, rng), 0)


def exchange(g, a, b):
    """把两张牌在牌局里对调位置，不触发任何结算。"""
    where = {}
    for c in (a, b):
        zone, seat = g.loc[c.id]
        box = g.P(seat).hand if zone == "hand" else g.deck if zone == "deck" else next(x for x in g.P(seat).pile.values() if c in x)
        where[c.id] = (box, box.index(c))
    (ba, ia), (bb, ib) = where[a.id], where[b.id]
    ba[ia], bb[ib] = b, a
    g.loc[a.id], g.loc[b.id] = g.loc[b.id], g.loc[a.id]


class TestIsolation(unittest.TestCase):
    def check_blind(self, s, rng):
        """换掉某人不该知道的牌和身份，他的视野必须一个字都不变。"""
        g = s.engine
        for me in g.players:
            mate = [p for p in g.players if g.mode != "identity" and g.share and p.role == me.role]
            hidden = [c for p in g.players if p is not me for k, v in [("", p.hand)] + sorted(p.pile.items()) for c in v
                      if k != "醇" and not (p in mate and not k) and me.seat not in g.known.get(c.id, ())]
            pool = hidden + g.deck
            if not hidden or len(pool) < 2:
                continue
            before = dump(s.view(me.seat))
            a = rng.choice(hidden)
            b = rng.choice([c for c in pool if c is not a])
            exchange(g, a, b)
            self.assertEqual(before, dump(s.view(me.seat)))
            exchange(g, a, b)
            veiled = [p for p in g.players if p is not me and not p.revealed]
            if len(veiled) >= 2 and not g.over:
                p, q = rng.sample(veiled, 2)
                p.role, q.role = q.role, p.role
                g.watch.cache = None                            # 逼公开印象重新算一遍
                self.assertEqual(before, dump(s.view(me.seat)))
                p.role, q.role = q.role, p.role
                g.watch.cache = None

    def test_views_do_not_depend_on_secrets(self):
        for seed in range(24):
            rng = random.Random(seed)
            mode, n = ("2v2", 4) if seed % 4 == 0 else ("identity", 5 + seed % 5)
            s = Session.create({"players": NAMES[:n], "seed": seed, "mode": mode})
            while s.req:
                step(s, rng)
                if s.engine.phase != "选将" and rng.random() < 0.2:
                    self.check_blind(s, rng)

    def test_new_versions_do_not_leak(self):
        """新武将和斗地主也一样：扣在武将牌上的、被锁住的、只给一个人看过的，别人都不能知道。"""
        piles = 0
        for seed in range(20):
            rng = random.Random(seed)
            mode, n = [("doudizhu", 3), ("identity", 8), ("2v2", 4), ("identity", 6)][seed % 4]
            s = Session.create({"players": NAMES[:n], "seed": "new%d" % seed, "mode": mode, "edition": ["新版", "界限", "混战"][seed % 3]})
            while s.req:
                step(s, rng)
                busy = any(k != "醇" for p in s.engine.players for k in p.pile)
                piles += busy
                if s.engine.phase != "选将" and rng.random() < (0.8 if busy else 0.12):
                    self.check_blind(s, rng)
        self.assertGreater(piles, 5)

    def test_public_log_never_names_hidden_cards(self):
        checked = 0
        for seed in range(30):
            rng = random.Random(seed)
            s = Session.create({"players": NAMES[:8], "seed": "log%d" % seed, "edition": ["经典", "新版", "混战"][seed % 3]})
            while s.req:
                step(s, rng)
            for e in s.engine.events:
                if e["full"] == e["text"] or "行殇" in e["text"]:
                    continue
                checked += 1
                self.assertEqual(FACE.findall(e["text"]), [], e)
                self.assertNotIn("=反贼", e["text"])
        self.assertGreater(checked, 500)

    def test_public_board_is_same_for_everyone(self):
        """叙述者会照着公开牌桌念，所以谁来看都要一字不差，不能夹带看的人自己的暗身份。"""
        for seed, mode, n in ((1, "identity", 8), (2, "identity", 5), (3, "2v2", 4)):
            s, rng = Session.create({"players": NAMES[:n], "seed": seed, "mode": mode}), random.Random(seed)
            while s.req:
                boards = {render.board(s.view(p)) for p in range(n + 1)}
                self.assertEqual(len(boards), 1)
                texts = {dump([e["text"] for e in visible_events(s.engine, p)[-3:]]) for p in range(n + 1)}
                self.assertEqual(len(texts), 1)
                step(s, rng)

    def test_pending_only_for_owner(self):
        s = Session.create({"players": NAMES[:5], "seed": 3})
        rng = random.Random(3)
        for _ in range(120):
            if not s.req:
                break
            for p in [0] + [p.seat for p in s.engine.players]:
                v = s.view(p)
                self.assertEqual(v["pending"] is not None, p == s.req.seat)
                if p != s.req.seat and s.req.kind not in ("play", "general"):
                    self.assertEqual(v["waiting"], "等其他人响应")
            step(s, rng)

    def test_brain_gets_plain_copy(self):
        got = []

        def brain(view):
            got.append(view)
            ok = bot.decide(view, random.Random(1))
            view["players"][0]["hp"] = -99          # 乱改自己拿到的拷贝，不影响牌局
            return ok
        s = Session.create({"players": NAMES[:4], "seed": 5})
        s.brains = {p.seat: brain for p in s.engine.players}
        s.advance()
        self.assertTrue(s.finished() and got)
        self.assertEqual(s.engine.audit(), [])


class TestSaves(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "a.sgs")
        self.addCleanup(self.dir.cleanup)

    def new(self, **kw):
        r = handle(dict(dict(cmd="new", save=self.path, players=NAMES[:8], me="甲", seed="save"), **kw))
        self.assertTrue(r["ok"], r)
        return r

    def drive(self, r, rng, n=10 ** 6):
        while not r["finished"] and n:
            n -= 1
            if r["your_turn"]:
                r = handle({"cmd": "act", "save": self.path, "answer": bot.decide(r["view"], rng)})
            else:
                r = handle({"cmd": "run", "save": self.path})
            self.assertTrue(r["ok"], r)
        return r

    def test_full_games_through_files(self):
        """每一步都存盘再读盘，一路打完并核对复盘。"""
        for seed in range(12):
            rng = random.Random(seed)
            mode = {"mode": "2v2", "players": NAMES[:4]} if seed % 3 == 0 else {}
            r = self.drive(self.new(seed=seed, overwrite=True, **mode), rng)
            rep = handle({"cmd": "replay", "save": self.path})["replay"]
            self.assertTrue(rep["commit_ok"] and rep["result"])
            self.assertEqual(rep["result"], r["view"]["over"])
            c = handle({"cmd": "check", "save": self.path, "stamp": r["stamp"]})
            self.assertTrue(c["match"])

    def test_resume_is_identical(self):
        s = Session.create({"players": NAMES[:8], "seed": 11, "manual": ["甲"]})
        rng = random.Random(1)
        for i in range(400):
            if not s.req:
                break
            step(s, rng)
            if i % 25 == 0:
                s.save(self.path)
                t = Session.load(self.path)
                self.assertEqual(s.state_hash(), t.state_hash())
                for p in range(9):
                    self.assertEqual(dump(s.view(p)), dump(t.view(p)))

    def test_file_is_sealed_and_guarded(self):
        self.drive(self.new(), random.Random(2), 5)
        with open(self.path, encoding="utf-8") as f:
            text = f.read()
        for word in ("反贼", "忠臣", "内奸", "♠", "seed", "闪"):
            self.assertNotIn(word, text)
        doc = json.loads(text)
        raw = doc["sealed"]
        doc["sealed"] = raw[:40] + ("A" if raw[40] != "A" else "B") + raw[41:]
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(doc, f)
        self.assertIn("改动或损坏", handle({"cmd": "view", "save": self.path})["error"])
        with open(self.path, "w") as f:
            f.write(text[:50])
        self.assertIn("存档损坏", handle({"cmd": "view", "save": self.path})["error"])
        self.assertIn("找不到", handle({"cmd": "view", "save": self.path + "x"})["error"])

    def test_bad_answers_change_nothing(self):
        r = self.drive(self.new(), random.Random(2), 3)
        with open(self.path, "rb") as f:
            before = f.read()
        for bad in ({"choice": "没有这个"}, {"choice": 5}, {"cards": [1]}, "??", {"choice": "end", "targets": [1]}, 3, None,
                    {"choice": "end", "hack": 1}):
            out = handle({"cmd": "act", "save": self.path, "answer": bad})
            self.assertFalse(out["ok"], bad)
        other = next(p["name"] for p in r["view"]["players"] if p["name"] != "甲")
        self.assertIn("没有轮到", handle({"cmd": "act", "save": self.path, "seat": other, "answer": "end"})["error"])
        with open(self.path, "rb") as f:
            self.assertEqual(before, f.read())

    def test_undo_abort_replay_lock(self):
        r0 = self.drive(self.new(), random.Random(4), 4)
        self.assertIn("还没结束", handle({"cmd": "replay", "save": self.path})["error"])
        self.drive(r0, random.Random(9), 1)
        r = handle({"cmd": "undo", "save": self.path})
        self.assertEqual((r["step"], r["stamp"]), (r0["step"], r0["stamp"]))
        self.assertEqual(dump(r["view"]), dump(r0["view"]))
        self.assertTrue(handle({"cmd": "check", "save": self.path, "step": r0["step"], "stamp": r0["stamp"]})["match"])
        self.assertFalse(handle({"cmd": "check", "save": self.path, "step": r0["step"], "stamp": "000000"})["match"])
        self.assertTrue(handle({"cmd": "abort", "save": self.path})["ok"])
        self.assertEqual(handle({"cmd": "replay", "save": self.path})["replay"]["undos"], 1)

    def test_no_overwrite_by_accident(self):
        self.new()
        self.assertIn("已经有这个存档", handle({"cmd": "new", "save": self.path, "players": NAMES[:8]})["error"])

    def test_multi_answers_stop_on_change(self):
        r = self.drive(self.new(), random.Random(2), 3)
        while not (r["your_turn"] and r["view"]["pending"]["kind"] == "play"):
            r = self.drive(r, random.Random(2), 1)
        out = handle({"cmd": "act", "save": self.path, "answers": ["end", "end", "end"]})
        self.assertEqual(out["done"], 1)
        self.assertIn("停下", out["notice"])

    def test_config_errors(self):
        for bad, word in (({"players": ["甲"]}, "2 到 10"), ({"players": ["甲", "甲"]}, "重复"), ({"players": "甲"}, "列表"),
                          ({"roles": [1, 1, 1, 1]}, "roles"), ({"mode": "2v2"}, "四个人"), ({"fixed_generals": {"甲": "没这个人"}}, "还没有"),
                          ({"choices": 9}, "不够分"), ({"fixed_roles": {"甲": "主公", "乙": "主公"}}, "太多"), ({"me": "路人"}, "不在场")):
            r = handle(dict({"cmd": "new", "save": self.path + "2", "players": NAMES[:8]}, **bad))
            self.assertFalse(r["ok"], bad)
            self.assertIn(word, r["error"])
            self.assertFalse(os.path.exists(self.path + "2"))

    def test_options(self):
        r = self.new(roles=[1, 3, 3, 1], fixed_roles={"甲": "主公"}, fixed_generals={"甲": "曹丕", "乙": "郭嘉"}, random_seats=False)
        me = r["view"]["me"]
        self.assertEqual((me["seat"], me["role"], r["view"]["players"][0]["general"]), (1, "主公", "曹丕"))
        r = self.new(free_pick=True, overwrite=True)
        self.assertGreater(len(r["view"]["me"]["draft"]), 20)
        r = handle({"cmd": "control", "save": self.path, "seat": "乙", "mode": "manual", "auto": False})
        self.assertIn("由外面回答", r["text"])
        r = self.new(mode="2v2", players=NAMES[:4], teams=[["甲", "乙"], ["丙", "丁"]], overwrite=True)
        self.assertEqual({p["name"]: p["role"] for p in r["view"]["players"]}["乙"], r["view"]["me"]["role"])


class TestBrains(unittest.TestCase):
    GOOD = """
import random
from sgs_engine import bot
def think(view):
    n = dict(view["notes"]); n["次数"] = n.get("次数", 0) + 1; n["想法"] = view["me"]["name"] + "的第%d个念头" % n["次数"]
    assert "engine" not in view and all(p["role"] is None or p["role"] in ("主公", "甲队", "乙队") or p["name"] == view["me"]["name"]
                                        or not p["alive"] for p in view["players"])
    return bot.decide(view, random.Random(3)), n
BRAINS = {"*": think}
"""

    def test_file_brains_and_notes(self):
        with tempfile.TemporaryDirectory() as d:
            f, b = os.path.join(d, "a.sgs"), os.path.join(d, "b.py")
            with open(b, "w", encoding="utf-8") as fh:
                fh.write(self.GOOD)
            base = {"save": f, "brains": b}
            r = handle(dict(base, cmd="new", players=NAMES[:5], me="甲", seed=2))
            self.assertTrue(r["ok"], r)
            rng, tried = random.Random(1), False
            while not r["finished"]:
                a = bot.decide(r["view"], rng) if r["your_turn"] else None
                if a and not tried:
                    tried = True
                    self.assertIn("要带上 brains", handle({"cmd": "act", "save": f, "answer": a})["error"])
                self.assertNotIn("念头", dump(r))           # 笔记不会漏进真人看到的内容
                r = handle(dict(base, cmd="act", answer=a) if a else dict(base, cmd="run"))
                self.assertTrue(r["ok"], r)
            s = Session.load(f)
            self.assertTrue(s.thoughts and all(n["次数"] > 1 for n in s.notes.values()))
            self.assertIn("💭", render.replay(s.replay()))

    def test_bad_brains(self):
        for code, word in (("BRAINS = {'*': lambda v: 'nope'}", "不合法"), ("BRAINS = {'*': lambda v: 1/0}", "出错"),
                           ("BRAINS = {'路人': print}", "不在场"), ("x = 1", "BRAINS"), ("(", "载入失败")):
            with tempfile.TemporaryDirectory() as d:
                b = os.path.join(d, "b.py")
                with open(b, "w", encoding="utf-8") as fh:
                    fh.write(code)
                r = handle({"cmd": "new", "save": os.path.join(d, "a.sgs"), "brains": b, "players": NAMES[:5], "me": "甲",
                            "fixed_roles": {"乙": "主公"}})
                self.assertIn(word, r.get("error", ""), code)
                self.assertFalse(os.path.exists(os.path.join(d, "a.sgs")))


class TestCli(unittest.TestCase):
    def run_cli(self, *args, **kw):
        env = dict(os.environ, PYTHONIOENCODING="ascii", PYTHONDONTWRITEBYTECODE="1")
        p = subprocess.run([sys.executable, os.path.join(ROOT, "sgs.py")] + list(args), capture_output=True, env=env, timeout=30, **kw)
        return p.returncode, p.stdout.decode("utf-8")

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "x.sgs")
            code, out = self.run_cli("new", "--save", f, "--players", "甲，乙,丙,丁,戊", "--me", "甲", "--seed", "1")
            self.assertEqual(code, 0, out)
            self.assertIn("【公开牌桌】", out)
            code, out = self.run_cli("view", "--save", f, "--json-out")
            r = json.loads(out)
            while not r["your_turn"]:
                self.fail("开局后应该轮到真人")
            pick = r["view"]["pending"]["options"][0]["id"]
            code, out = self.run_cli("act", "--save", f, "--choice", pick)
            self.assertEqual(code, 0, out)
            code, out = self.run_cli("act", "--save", f, "--json", "{坏的")
            self.assertEqual(code, 2)
            code, out = self.run_cli("rules", "曹丕")
            self.assertIn("放逐", out)
            lines = "\n".join(json.dumps(x) for x in ({"cmd": "view", "save": f}, {"cmd": "?"})) + "\n坏行\n"
            code, out = self.run_cli("serve", input=lines.encode("utf-8"))
            rows = [json.loads(x) for x in out.splitlines()]
            self.assertEqual([x["ok"] for x in rows], [True, False, False])


class TestSelfPlay(unittest.TestCase):
    def test_random_and_bot_games_finish(self):
        """乱打和托管各打一批，每一步都查牌张守恒；托管不许给出不合法的回答。"""
        for seed in range(150):
            rng = random.Random(seed)
            n = 2 + seed % 9
            s = Session.create({"players": NAMES[:n], "seed": seed, "mode": "2v2" if n == 4 and seed % 2 else "identity"})
            wild = seed % 3 == 0
            for _ in range(20000):
                if not s.req:
                    break
                a = bot.any_legal(s.req, rng) if wild else bot.decide(s.view(s.req.seat), rng)
                self.assertIsNone(s.req.normalize(a)[1], a)
                s._feed(a, 0)
                self.assertEqual(s.engine.audit(), [])
            self.assertIsNotNone(s.engine.over)


if __name__ == "__main__":
    unittest.main()
