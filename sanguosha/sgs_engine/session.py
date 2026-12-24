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
from .generals import GENERALS, STANDARD
from .views import build_view, visible_events

FORMAT = 1
HERE = os.path.dirname(os.path.abspath(__file__))


class SgsError(Exception):
    """给使用者看的错误。"""


def rules_fingerprint():
    """影响结算的源码指纹。局中改了规则代码，旧存档可能接不上。"""
    h = hashlib.sha256()
    for name in ("base.py", "cards.py", "engine.py", "generals.py"):
        with open(os.path.join(HERE, name), "rb") as f:
            h.update(f.read().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


def check_config(cfg):
    names = cfg.get("players")
    if not isinstance(names, list) or not all(isinstance(n, str) and n.strip() for n in names):
        raise SgsError("players 要是名字列表")
    if len(set(names)) != len(names):
        raise SgsError("玩家名字不能重复")
    if cfg.get("mode", "identity") not in ("identity", "2v2"):
        raise SgsError("mode 只能是 identity（身份局）或 2v2")
    if cfg.get("mode") == "2v2":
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
    pool = cfg.get("pool")
    if pool == "standard":
        cfg["pool"] = pool = list(STANDARD)
    elif pool in (None, "all"):
        cfg["pool"] = pool = list(GENERALS)
    gens = cfg.get("fixed_generals") or {}
    unknown = [g for g in list(pool) + list(gens.values()) if g not in GENERALS]
    if unknown:
        raise SgsError("还没有这些武将：%s" % "、".join(unknown))
    if any(n not in names for n in gens) or len(set(gens.values())) != len(gens):
        raise SgsError("fixed_generals 里有不在场的人，或武将重复")
    if len(set(pool)) != len(pool):
        raise SgsError("pool 里有重复武将")
    n = cfg.setdefault("choices", 3)
    if not isinstance(n, int) or n < 1:
        raise SgsError("choices 要是正整数")
    free = len([g for g in pool if g not in gens.values()])
    need = len(names) - len(gens)
    if cfg.get("free_pick"):
        want = need
    else:
        want = need * n + (max(n, 5) - n if cfg.get("mode") != "2v2" and need else 0)
    if free < want:
        raise SgsError("武将不够分：这样开局要 %d 名，池子里只有 %d 名。把 choices 调小，或用 pool=all" % (want, free))
    return cfg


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

    # ---------- 使用者操作 ----------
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

    def watching(self):
        """手动操作的人都阵亡了，只剩旁观。"""
        seats = [p for p in self.engine.players if self.control[p.seat] == "manual"]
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
        ans, notes = out if isinstance(out, tuple) and len(out) == 2 else (out, None)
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
        return ok, notes

    def advance(self, to_end=False):
        """让程序托管的座位一直走到需要外面拿主意，或者牌局结束。真人阵亡后每次只走一个回合。"""
        turn = self.engine.turn_no
        while self.req is not None and not self.aborted and self.control[self.req.seat] == "bot":
            if not to_end and self.engine.turn_no != turn and self.watching():
                break
            seat = self.req.seat
            brain = self.brains.get(seat)
            # 大脑只拿得到这份拷贝：自己的视野和自己的提问单，碰不到牌局本身
            view = json.loads(json.dumps(self.view(seat), ensure_ascii=False))
            notes = None
            if brain:
                ok, notes = self._think(seat, brain, view)
            else:
                ok, err = self.req.normalize(bot.decide(view, self.bot_rng, (self.cfg.get("styles") or {}).get(self.engine.P(seat).name)))
                if err:
                    ok = bot.any_legal(self.req, self.bot_rng)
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
                "decisions": [{"seat": r["s"], "answer": r["a"], "manual": bool(r.get("m"))} for r in self.inputs if "auto" not in r]}


def _mask(data, nonce):
    """封存：防止随手打开存档就看到暗牌。这不是防黑客的加密。"""
    out, i = bytearray(), 0
    while len(out) < len(data):
        out += hashlib.sha256(b"sgs-seal" + nonce + str(i).encode()).digest()
        i += 1
    return bytes(a ^ b for a, b in zip(data, out))


__all__ = ["Session", "SgsError", "rules_fingerprint"]
