"""一局牌的外壳：开局、收回答、自动存档、读档、悔步、复盘。

存档只记“种子 + 每一步的回答”，读档时从头重放，所以任何一步停下都能原样接上。
"""
import base64
import hashlib
import json
import os
import random
import secrets
import time
import zlib

from . import bot
from .engine import ROLE_NAMES, ROLE_SETS, Engine
from .cards import build_deck
from .generals import EDITIONS, GENERALS, edition_pool, person
from .rulebook import MODE_IDS, MODES
from .views import build_view, visible_events

FORMAT = 1
HERE = os.path.dirname(os.path.abspath(__file__))


class SgsError(Exception):
    """给使用者看的错误。"""


def rules_fingerprint():
    """影响结算的源码指纹。局中改了规则代码，旧存档可能接不上。"""
    h = hashlib.sha256()
    for name in ("base.py", "cards.py", "engine.py", "generals.py", "skills.py"):
        with open(os.path.join(HERE, name), "rb") as f:
            h.update(f.read().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


def check_config(cfg):
    names = cfg.get("players")
    if not isinstance(names, list) or not all(isinstance(n, str) and n.strip() for n in names):
        raise SgsError("players 要是名字列表")
    if len(set(names)) != len(names):
        raise SgsError("玩家名字不能重复")
    if cfg.get("mode") in MODES:
        cfg["mode"] = MODES[cfg["mode"]]["id"]
    if cfg.setdefault("mode", "identity") not in MODE_IDS:
        raise SgsError("mode 只能是 identity（身份局）、2v2 或 doudizhu（斗地主）")
    if cfg["mode"] != "doudizhu" and cfg.get("landlord"):
        raise SgsError("landlord 只有斗地主才用")
    if cfg["mode"] == "identity" and cfg.get("share_hands"):
        raise SgsError("身份局不能互看手牌")
    if cfg["mode"] == "doudizhu":
        if len(names) != 3:
            raise SgsError("斗地主要正好三个人")
        if cfg.get("roles") or cfg.get("fixed_roles") or cfg.get("teams"):
            raise SgsError("斗地主不用写 roles / fixed_roles / teams，指定地主用 landlord")
        if cfg.get("landlord") not in [None] + names:
            raise SgsError("landlord 要是在场的人")
    elif cfg["mode"] == "2v2":
        if len(names) != 4:
            raise SgsError("2v2 要正好四个人")
        t = cfg.get("teams")
        if t and (len(t) != 2 or any(len(x) != 2 for x in t) or sorted(t[0] + t[1]) != sorted(names)):
            raise SgsError("teams 要写成 [[甲,乙],[丙,丁]]，并且正好是这四个人")
        if cfg.get("roles") or cfg.get("fixed_roles"):
            raise SgsError("2v2 没有身份牌，不用写 roles / fixed_roles")
    else:
        if len(names) not in ROLE_SETS:
            raise SgsError("身份局支持 2 到 10 人")
        roles = cfg.get("roles") or ROLE_SETS[len(names)]
        if len(roles) != 4 or sum(roles) != len(names) or roles[0] != 1 or any(
                not isinstance(x, int) or x < 0 for x in roles) or roles[2] + roles[3] == 0:
            raise SgsError("roles 依次是 [主公,忠臣,反贼,内奸] 的人数，主公必须 1 个，加起来等于总人数")
        fixed = cfg.get("fixed_roles") or {}
        for n, r in fixed.items():
            if n not in names or r not in ROLE_NAMES:
                raise SgsError("fixed_roles 里的 %s:%s 不对" % (n, r))
        for i, r in enumerate(ROLE_NAMES):
            if sum(x == r for x in fixed.values()) > roles[i]:
                raise SgsError("指定的%s太多了" % r)
    pool, edition = cfg.get("pool"), str(cfg.get("edition") or "").replace("版", "", 1) or None
    if edition == "新":
        edition = "新版"
    if edition is None:
        edition = {"standard": "标准", "all": "混战"}.get(pool if isinstance(pool, str) else "", "经典")
    if edition not in EDITIONS:
        raise SgsError("edition 只能是：%s" % "、".join(EDITIONS))
    if not isinstance(pool, list):
        if pool not in (None, "all", "standard"):
            raise SgsError("pool 只能是 all、standard 或武将名单；选版本请用 edition")
        pool = edition_pool({"standard": "标准", "all": "混战"}.get(pool, edition))
    cfg["edition"], cfg["pool"] = edition, pool
    cfg.setdefault("junzheng", EDITIONS[edition]["junzheng"])
    cfg.setdefault("seat4_extra", EDITIONS[edition]["seat4"])
    counts = cfg.get("card_counts") or {}
    known = {c.name for c in build_deck(cfg["junzheng"])}
    if any(k not in known or not isinstance(v, int) or not 0 <= v <= 60 for k, v in counts.items()):
        raise SgsError("card_counts 写成 {牌名: 张数}，只能写这副牌里有的牌：%s" % "、".join(sorted(known)))
    if len(build_deck(cfg["junzheng"], counts)) < len(names) * 8:
        raise SgsError("牌太少了，至少要 %d 张" % (len(names) * 8))
    if cfg.setdefault("pace", "ask") not in ("ask", "turn"):
        raise SgsError("pace 只能是 ask（轮到你才停）或 turn（每个人的回合结束都停一下）")
    cfg.setdefault("table_talk", True)
    check_minds(cfg, names)
    gens = cfg.get("fixed_generals") or {}
    unknown = [g for g in list(pool) + list(gens.values()) if g not in GENERALS]
    if unknown:
        raise SgsError("还没有这些武将：%s" % "、".join(unknown))
    if any(n not in names for n in gens) or len({person(g) for g in gens.values()}) != len(gens):
        raise SgsError("fixed_generals 里有不在场的人，或武将重复（同一个人的两个版本也算重复）")
    if len(set(pool)) != len(pool):
        raise SgsError("pool 里有重复武将")
    taken = {person(g) for g in gens.values()}
    free = len({person(g) for g in pool} - taken)
    need = len(names) - len(gens)
    more = {"identity": lambda k: max(k, 5) - k, "doudizhu": lambda k: 2, "2v2": lambda k: 0}[cfg["mode"]]

    def total(k):
        return need if cfg.get("free_pick") else need * k + (more(k) if need else 0)
    if "choices" not in cfg:            # 没写就给三个，不够分再往下减
        cfg["choices"] = next((k for k in (3, 2) if total(k) <= free), 1)
    n = cfg["choices"]
    if not isinstance(n, int) or n < 1:
        raise SgsError("choices 要是正整数")
    want = total(n)
    if free < want:
        raise SgsError("武将不够分：这样开局要 %d 名，池子里只有 %d 名。把 choices 调小，或换人多的版本" % (want, free))
    return cfg


def check_minds(cfg, names):
    """性子、旋钮、交情：写错字就直接说，别悄悄不起作用。"""
    for key in ("tempers", "styles", "bonds"):
        table = cfg.get(key) or {}
        if not isinstance(table, dict) or any(n not in names for n in table):
            raise SgsError("%s 要写成 {名字: ...}，名字得是在场的人" % key)
    for n, t in (cfg.get("tempers") or {}).items():
        odd = [x for x in ([t] if isinstance(t, str) else t) if x not in bot.TEMPERS]
        if odd:
            raise SgsError("没有这种性子：%s。现成的有：%s" % ("、".join(map(str, odd)), "、".join(bot.TEMPERS)))
    for n, t in (cfg.get("styles") or {}).items():
        odd = [k for k, x in t.items() if k not in bot.STYLE or not isinstance(x, (int, float)) or not 0 <= x <= 1]
        if odd:
            raise SgsError("%s 的旋钮不对：%s。旋钮有 %s，都是 0 到 1" % (n, "、".join(odd), "、".join(bot.STYLE)))
    for n, t in (cfg.get("bonds") or {}).items():
        if any(k not in names or k == n or not isinstance(x, (int, float)) or not -1 <= x <= 1 for k, x in t.items()):
            raise SgsError("%s 的交情写成 {别人的名字: -1 到 1}，正数是亲近，负数是不对付" % n)


class Session:
    def __init__(self):
        self.cfg, self.inputs, self.control, self.undos = None, [], {}, 0
        self.engine = self.gen = self.req = None
        self.game_id = self.commit = self.path = None
        self.aborted = False
        self.brains = {}                # 座位 -> 自定义大脑
        self.need_brains = False        # 这局开局时用了自定义大脑，之后每次都要带上
        self.notes, self.thoughts = {}, []      # 各座位的私人笔记，以及留给复盘的笔记变化
        self.bot_rng = random.Random()
        self.me = None
        self.created = None
        self.seen = {}                  # 座位 -> 已经给他看过的战报条数
        self.pondered = None            # 上次记盘算是哪个回合
        self.rested = None              # 已经在哪一步停过了（每回合停一下的节奏）

    # ---------- 开局与重放 ----------
    @classmethod
    def create(cls, cfg):
        s = cls()
        cfg = check_config(dict(cfg))
        cfg["seed"] = str(cfg.get("seed") or secrets.token_hex(16))
        s.game_id = secrets.token_hex(3)
        s.created = time.strftime("%Y-%m-%d %H:%M:%S")
        s.cfg = cfg
        s.commit = hashlib.sha256(("%s|%s" % (s.game_id, cfg["seed"])).encode()).hexdigest()
        s.restart([])
        manual = cfg.get("manual") or []
        for p in s.engine.players:
            s.control[p.seat] = "manual" if p.name in manual else "bot"
        unknown = [n for n in manual if n not in cfg["players"]]
        if unknown:
            raise SgsError("manual 里有不在场的人：%s" % "、".join(unknown))
        s.me = s.seat_of(manual[0]) if manual else None
        return s

    def restart(self, inputs):
        self.engine = Engine(self.cfg)
        self.gen = self.engine.run()
        self.inputs, self.req = [], None
        self.notes, self.thoughts = {}, []
        self._next(None)
        for row in inputs:
            if "auto" in row:
                self._auto(*row["auto"])
            elif "say" in row:
                self._say(*row["say"])
            elif "hunch" in row:
                self._hunch(*row["hunch"])
            else:
                if self.req is None or self.req.seat != row["s"]:
                    raise SgsError("存档接不上：第 %d 步对不上。多半是局中改过规则代码" % (self.engine.step + 1))
                self._feed(row["a"], row.get("m", 0), row.get("k"))

    def _next(self, ans):
        try:
            self.req = self.gen.send(ans)
        except StopIteration:
            self.req = None

    def _feed(self, ans, manual, notes=None):
        ans, err = self.req.normalize(ans)
        if err:
            raise SgsError(err)
        row = {"s": self.req.seat, "a": ans, "m": manual}
        if notes is not None and notes != self.notes.get(self.req.seat, {}):
            row["k"] = self.notes[self.req.seat] = notes
            self.thoughts.append({"after_event": len(self.engine.events), "name": self.engine.P(self.req.seat).name, "notes": notes})
        self.inputs.append(row)
        self.engine.step += 1
        self._next(ans)

    def _auto(self, seat, on):
        self.engine.P(seat).auto = bool(on)
        self.inputs.append({"auto": [seat, bool(on)]})

    def _say(self, seat, d):
        self.engine.talk(self.engine.P(seat), d)
        self.inputs.append({"say": [seat, d]})

    def _hunch(self, seat, d):
        mine = self.engine.hunches.setdefault(seat, [])
        mine[:] = [h for h in mine if h["about"] != d["about"]] + [d]      # 对同一个人只留最新的一条
        self.thoughts.append({"after_event": len(self.engine.events), "name": self.engine.P(seat).name,
                              "notes": {"想法": "总觉得 %s 像%s：%s" % (self.engine.P(d["about"]).name, d["lean"], d["why"])}})
        self.inputs.append({"hunch": [seat, d]})

    # ---------- 使用者操作 ----------
    def public_fact(self, because, who=None):
        """把“第几条战报”或战报里的一段原文，换成那条战报的公开文字。who 是必须出现在里面的名字。"""
        rows = self.engine.events
        if isinstance(because, int) or str(because).isdigit():
            n = int(because)
            hit = rows[n - 1] if 1 <= n <= len(rows) else None
        else:
            text = str(because).strip()
            hit = next((e for e in reversed(rows) if text and text in e["text"] and (who is None or who in e["text"])), None)
        if hit is None or who is not None and who not in hit["text"]:
            return None
        turn = next((a["round"] for a in self.engine.watch.acts if a["n"] in (hit["n"], hit["n"] - 1)), None)
        return ("第 %d 轮 " % turn if turn else "") + hit["text"][:90]

    def hunch(self, seat, d):
        """给一个托管的人补一条直觉。必须拿一条公开战报当依据，力度有上限，压不过明摆着的事实。"""
        if self.engine.mode != "identity":
            raise SgsError("这个玩法身份是公开的，不用猜")
        if self.finished():
            raise SgsError("牌局已经结束了")
        p, q = self.engine.P(seat), self.engine.P(self.seat_of(d.get("about")))
        if self.control[seat] != "bot":
            raise SgsError("%s 由外面回答，不用补直觉" % p.name)
        if not p.alive or not q.alive or q.revealed or p is q:
            raise SgsError("只能是活着的人，去猜另一个活着、还没亮身份的人")
        if d.get("lean") not in ROLE_NAMES[1:]:
            raise SgsError("lean（觉得他像什么）只能是忠臣、反贼或内奸")
        if sum(h["round"] == self.engine.round and h["about"] != q.seat for h in self.engine.hunches.get(seat, ())) >= 2:
            raise SgsError("%s 这一轮已经有两条直觉了，下一轮再说" % p.name)
        text = str(d.get("because") or "").strip()
        why = self.public_fact(text, q.name) if text.isdigit() or len(text) >= 4 else None      # 光写个名字不算依据
        if not why:
            raise SgsError("because 要写一条提到 %s 的公开战报（抄一段原文，或写第几条）。没有依据的直觉不收" % q.name)
        try:
            force = float(d.get("strength", 0.6))
        except (TypeError, ValueError):
            force = -1
        if not 0 < force <= 1:
            raise SgsError("strength（多强烈）要在 0 到 1 之间")
        if self.control[q.seat] == "manual":        # 真人的底牌外面的人知道，猜他时说话份量减半
            force /= 2
        self._hunch(seat, {"about": q.seat, "lean": d["lean"], "strength": round(force, 2), "round": self.engine.round, "why": why})

    def style_of(self, seat):
        """这个座位的旋钮：没交代性格的按名字给一套，写了性子的按性子，单独写的旋钮最优先。"""
        name = self.engine.P(seat).name
        kinds, own = (self.cfg.get("tempers") or {}).get(name), (self.cfg.get("styles") or {}).get(name)
        if not kinds and not own:
            return bot.born_with(name)
        return dict(bot.temper(kinds or []), **(own or {}))

    def stance(self, d, strict=True):
        """整理一次公开表态，名字换成座位号。strict 为假时，提到已经阵亡的人就当没说。"""
        if not isinstance(d, dict):
            raise SgsError("发言要写成字典")
        out = {}
        if d.get("text"):
            out["text"] = str(d["text"]).strip()[:200]
        if d.get("claim"):
            if d["claim"] not in ROLE_NAMES[1:]:
                raise SgsError("claim（自称身份）只能是忠臣、反贼或内奸")
            out["claim"] = d["claim"]
        for k in ("doubt", "trust"):
            who = d.get(k) or []
            seats = sorted({self.seat_of(x) for x in (who if isinstance(who, list) else [who])})
            gone = [s for s in seats if not self.engine.P(s).alive]
            if gone and strict:
                raise SgsError("不用对已经阵亡的人表态")
            seats = [s for s in seats if s not in gone]
            if seats:
                out[k] = seats
        if d.get("because") and ("doubt" in out or "trust" in out):
            why = self.public_fact(d["because"])
            if why:
                out["why"] = why
            elif strict:
                raise SgsError("because 要是一条公开战报：抄一段原文，或写第几条")
        if not out and not strict:
            return None
        if not out:
            raise SgsError("发言是空的：写 text，或者 claim / doubt / trust 至少一样")
        return out

    def say(self, seat, d):
        if self.finished():
            raise SgsError("牌局已经结束了")
        if not self.engine.P(seat).alive:
            raise SgsError("%s 已经阵亡，不能再在牌桌上表态" % self.engine.P(seat).name)
        self._say(seat, self.stance(d))

    def seat_of(self, who):
        for p in self.engine.players:
            if who == p.name or str(who) == str(p.seat):
                return p.seat
        raise SgsError("没有这个人：%s" % who)

    def answer(self, seat, ans):
        if self.aborted or self.req is None:
            raise SgsError("牌局已经结束了")
        if self.req.seat != seat:
            raise SgsError("现在没有轮到 %s 做决定" % self.engine.P(seat).name)
        self._feed(ans, 1)

    @property
    def step(self):
        """对外的步号：手动回答过几次。不用内部步数，免得别人从跳号里看出有人被问过无懈可击。"""
        return sum(1 for r in self.inputs if r.get("m"))

    def resting(self):
        """正停在两个回合之间。"""
        return self.req is not None and self.req.kind == "pause"

    def watching(self):
        """手动操作的人都阵亡了，只剩旁观。"""
        seats = [p for p in self.engine.players if self.control[p.seat] == "manual"]
        if self.req is not None and not self.resting() and self.control[self.req.seat] == "manual":
            return False                # 人没了，但还有一个阵亡时发动的技能等他选
        return bool(seats) and not any(p.alive for p in seats) and not self.finished()

    def use_brains(self, table):
        """table 是 {名字: 函数}，"*" 代表其余托管座位。函数收到一份视野，返回回答，或 (回答, 新笔记)。"""
        names = {p.name: p.seat for p in self.engine.players}
        odd = [n for n in table if n != "*" and n not in names]
        if odd:
            raise SgsError("大脑文件里有不在场的人：%s" % "、".join(odd))
        self.brains = {seat: table.get(n, table.get("*")) for n, seat in names.items() if n in table or "*" in table}
        self.need_brains = True

    def _think(self, seat, brain, view):
        name = self.engine.P(seat).name
        view["events"] = visible_events(self.engine, seat)
        view["notes"] = json.loads(json.dumps(self.notes.get(seat, {})))
        try:
            out = brain(view)
        except Exception as e:
            raise SgsError("%s 的大脑出错了：%s: %s" % (name, type(e).__name__, e))
        ans, notes, words = (out + (None, None))[:3] if isinstance(out, tuple) else (out, None, None)
        if notes is not None:
            try:
                text = json.dumps(notes, ensure_ascii=False)
            except (TypeError, ValueError):
                raise SgsError("%s 的笔记存不下来，只能放文字、数字、列表和字典" % name)
            if not isinstance(notes, dict) or len(text) > 4000:
                raise SgsError("%s 的笔记要是字典，而且不超过 4000 字" % name)
            notes = json.loads(text)
        ok, err = self.req.normalize(ans)
        if err:
            raise SgsError("%s 的大脑给了不合法的回答：%s" % (name, err))
        return ok, notes, self.stance(words, strict=False) if words else None

    def advance(self, to_end=False):
        """让程序托管的座位一直走到需要外面拿主意，或者牌局结束。真人阵亡后每次只走一个回合。"""
        turn, talk = self.engine.turn_no, self.cfg.get("table_talk", True)
        while self.req is not None and not self.aborted:
            if self.resting():
                # 自己的回合直接开始；别人的回合之前停一下，再叫一次才往下走
                if not to_end and self.rested != self.engine.step and self.control[self.req.seat] == "bot":
                    self.rested = self.engine.step
                    break
                self._feed("ok", 0)
                turn = self.engine.turn_no
                continue
            if self.control[self.req.seat] != "bot":
                break
            if not to_end and self.engine.turn_no != turn and self.watching():
                break
            seat = self.req.seat
            brain = self.brains.get(seat)
            # 大脑只拿得到这份拷贝：自己的视野和自己的提问单，碰不到牌局本身
            view = json.loads(json.dumps(self.view(seat), ensure_ascii=False))
            notes = words = None
            if brain:
                ok, notes, words = self._think(seat, brain, view)
            else:
                style = self.style_of(seat)
                ok, err = self.req.normalize(bot.decide(view, self.bot_rng, style))
                if err:
                    ok = bot.any_legal(self.req, self.bot_rng)
                if talk and self.req.kind == "play":
                    if self.pondered != self.engine.turn_no:        # 每个回合记一次盘算，复盘时能看到他当时怎么想
                        self.pondered = self.engine.turn_no
                        notes = {"想法": bot.thought(view, style)}
                    if ok["choice"] == "end":
                        view["events"] = visible_events(self.engine, seat)
                        words = self.stance(bot.speak(view, self.bot_rng, style) or {}, strict=False)
            # 只有自己出牌阶段说的话才算数：在响应环节开口，等于告诉大家他刚被问过
            if words and talk and self.req.kind == "play":
                self._say(seat, words)
            self._feed(ok, 0, notes)

    def set_control(self, seat, mode):
        if mode not in ("manual", "bot"):
            raise SgsError("mode 只能是 manual（由外面回答）或 bot（程序托管）")
        self.control[seat] = mode

    def undo(self):
        """退回到上一次手动回答之前。洗牌不变，只是改口。"""
        last = max((i for i, r in enumerate(self.inputs) if r.get("m")), default=None)
        if last is None:
            raise SgsError("还没有可以退回的手动操作")
        self.restart(self.inputs[:last])
        self.undos += 1
        n = len(self.engine.events)
        self.seen = {k: min(v, n) for k, v in self.seen.items()}

    def view(self, seat):
        return build_view(self.engine, seat, None if self.aborted else self.req)

    def finished(self):
        return self.aborted or self.engine.over is not None

    # ---------- 指纹 ----------
    def state_hash(self):
        g = self.engine
        core = [self.game_id, g.step, g.rng.n, sorted((k, list(v)) for k, v in g.loc.items()), [c.id for c in g.deck],
                [[p.name, p.role, p.general, p.hp, p.alive, [c.id for c in p.hand]] for p in g.players],
                len(g.events), g.phase, self.req.to_dict() if self.req else None]
        return hashlib.sha256(json.dumps(core, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()

    def stamp(self):
        return self.state_hash()[:6]

    def stamp_at(self, step):
        """重放到第 step 次手动回答之后、下一次之前，算出当时的校验码。"""
        other = Session()
        other.cfg, other.game_id = self.cfg, self.game_id
        rows, n = [], 0
        for r in self.inputs:
            if r.get("m"):
                if n == step:
                    break
                n += 1
            rows.append(r)
        if n != step or step < 0:
            raise SgsError("还没打到第 %s 步" % step)
        other.restart(rows)
        return other.stamp()

    # ---------- 存档 ----------
    def save(self, path=None):
        path = path or self.path
        if not path:
            raise SgsError("没有指定存档文件")
        body = {"cfg": self.cfg, "inputs": self.inputs, "control": self.control, "undos": self.undos, "aborted": self.aborted,
                "me": self.me, "seen": self.seen, "brains": self.need_brains, "created": self.created, "hash": self.state_hash(), "rules": rules_fingerprint()}
        nonce = secrets.token_bytes(16)
        raw = zlib.compress(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)
        g = self.engine
        doc = {"format": "sgs-save", "version": FORMAT, "game_id": self.game_id, "commit": self.commit, "step": self.step,
               "round": g.round, "players": [p.name for p in g.players], "over": self.finished(),
               "note": "内容已封存，请用 sgs.py 读取，不要手工拆开，里面有全部暗牌和身份",
               "nonce": nonce.hex(), "mac": hashlib.sha256(nonce + raw).hexdigest(),
               "sealed": base64.b64encode(_mask(raw, nonce)).decode("ascii")}
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        self.path = path

    @classmethod
    def load(cls, path):
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        except FileNotFoundError:
            raise SgsError("找不到存档：%s" % path)
        except ValueError:
            raise SgsError("存档损坏，不是完整的文件：%s" % path)
        if not isinstance(doc, dict) or doc.get("format") != "sgs-save":
            raise SgsError("这不是三国杀存档：%s" % path)
        if doc.get("version") != FORMAT:
            raise SgsError("存档版本是 %s，这个程序只认 %s" % (doc.get("version"), FORMAT))
        try:
            nonce = bytes.fromhex(doc["nonce"])
            raw = _mask(base64.b64decode(doc["sealed"]), nonce)
            if hashlib.sha256(nonce + raw).hexdigest() != doc["mac"]:
                raise ValueError
            body = json.loads(zlib.decompress(raw).decode("utf-8"))
        except (KeyError, ValueError, zlib.error):
            raise SgsError("存档内容被改动或损坏，读不出来：%s" % path)
        s = cls()
        s.cfg, s.game_id, s.commit, s.path = body["cfg"], doc["game_id"], doc["commit"], path
        s.control = {int(k): v for k, v in body["control"].items()}
        s.undos, s.aborted, s.me, s.created = body["undos"], body["aborted"], body["me"], body["created"]
        s.need_brains = body["brains"]
        s.seen = {int(k): v for k, v in body["seen"].items()}
        s.restart(body["inputs"])
        s.rested = s.engine.step if s.resting() else None
        if s.state_hash() != body["hash"]:
            raise SgsError("存档重放后的局面对不上。" + (
                "规则代码在开局后被改过，请换回原来的版本再读" if body["rules"] != rules_fingerprint() else "存档可能损坏"))
        return s

    # ---------- 复盘 ----------
    def replay(self):
        """完整复盘，含全部暗牌。只有结束或作废的牌局才给。"""
        if not self.finished():
            raise SgsError("牌局还没结束，不能看暗牌。确定不打了可以先 abort（作废）再复盘")
        g = self.engine
        return {"game_id": self.game_id, "created": self.created, "seed": self.cfg["seed"], "commit": self.commit,
                "commit_ok": hashlib.sha256(("%s|%s" % (self.game_id, self.cfg["seed"])).encode()).hexdigest() == self.commit,
                "aborted": self.aborted, "undos": self.undos, "result": g.over, "steps": self.step, "decisions_total": g.step, "rounds": g.round,
                "players": [{"seat": p.seat, "name": p.name, "role": p.role, "general": p.general, "alive": p.alive, "hp": p.hp,
                             "draft": g.draft.get(p.seat), "hand_left": [c.text for c in p.hand], "stats": g.stats[p.seat]}
                            for p in g.players],
                "events": [{"n": e["n"], "step": e["step"], "type": e["type"], "text": e["full"]} for e in g.events],
                "thoughts": self.thoughts,
                "decisions": [{"seat": r["s"], "answer": r["a"], "manual": bool(r.get("m"))} for r in self.inputs if "s" in r]}


def memories(session):
    """把一局打完的牌整理成每个人自己的经历：{名字: 一条记录}。

    只写这个人在桌上本来就会知道的事：散场时大家都翻了身份，加上当时公开的行为和表态。暗牌一概不写。
    """
    g = session.engine
    if g.over is None:
        raise SgsError("牌局没有正常打完，不能记进经历。作废的局不算")
    lord = next((p.seat for p in g.players if p.role in ("主公", "地主")), None)
    seen = {}
    for p in g.players:
        mine = [a for a in g.watch.acts if a["from"] == p.seat]
        first = next((a["round"] for a in mine if a["h"] and a["to"] == lord), None)
        claims = sorted({a["claim"] for a in mine if a.get("claim")})
        help_lord = round(sum(a["k"] for a in mine if a["to"] == lord), 1)
        seen[p.name] = {"role": p.role, "general": p.general, "alive": p.alive, "won": p.name in g.over["winners"]}
        if g.mode == "identity":
            seen[p.name].update(claims=claims, first_hit_lord=first, helped_lord=help_lord,
                                faked=p.role == "反贼" and (("忠臣" in claims) or first is None or first >= 3))
    return {p.name: {"game_id": session.game_id, "date": (session.created or "")[:10], "mode": g.mode, "result": g.over["reason"],
                     "me": seen[p.name], "others": {n: x for n, x in seen.items() if n != p.name}} for p in g.players}


def digest(games):
    """把一个人的多局经历压成他对每个老牌友的印象。"""
    out = {}
    for one in games:
        if one.get("mode") != "identity":
            continue
        for n, x in one["others"].items():
            row = out.setdefault(n, {"局数": 0, "忠臣": 0, "反贼": 0, "内奸": 0, "主公": 0, "装忠": 0})
            row["局数"] += 1
            row[x["role"]] = row.get(x["role"], 0) + 1
            row["装忠"] += bool(x.get("faked"))
    return out


def _mask(data, nonce):
    """封存：防止随手打开存档就看到暗牌。这不是防黑客的加密。"""
    out, i = bytearray(), 0
    while len(out) < len(data):
        out += hashlib.sha256(b"sgs-seal" + nonce + str(i).encode()).digest()
        i += 1
    return bytes(a ^ b for a, b in zip(data, out))


__all__ = ["Session", "SgsError", "digest", "memories", "rules_fingerprint"]
