"""统一接口：一条命令一个字典，返回一个字典。命令行和逐行 JSON 都走这里。"""
import importlib.util
import os

from . import render
from .cards import CARD_TEXT, build_deck
from .generals import GENERALS, SKILL_TEXT, general_info
from .session import Session, SgsError, rules_fingerprint
from .views import visible_events

VERSION = "1.0.0"
CONFIG_KEYS = ("players", "mode", "teams", "roles", "fixed_roles", "fixed_generals", "pool", "choices", "free_pick", "random_seats",
               "seed", "manual", "auto", "junzheng", "balance_2v2", "styles")


def packet(s, seat, notice=None, last=None):
    """某个座位这一刻能看到的全部内容。"""
    n = len(s.engine.events)
    since = max(0, n - last) if last else s.seen.get(seat, 0)
    v = s.view(seat)
    s.seen[seat] = n
    out = {"ok": True, "game_id": s.game_id, "step": s.step, "stamp": s.stamp(), "events": visible_events(s.engine, seat, since),
           "view": v, "your_turn": bool(v["pending"]), "finished": s.finished()}
    if not notice and s.watching():
        notice = "手动操作的人都已阵亡，进入旁观。用 run 看下一个回合，加 to_end 直接看到结局"
    if notice:
        out["notice"] = notice
    return out


def _need_file(cmd):
    path = cmd.get("save")
    if not path:
        raise SgsError("要写 save：存档文件的位置")
    return path


def _brains(s, cmd):
    """载入自定义大脑文件。开局用了就要一直带着，免得中途悄悄换回默认托管。"""
    path = cmd.get("brains")
    if not path:
        if s.need_brains:
            raise SgsError("这局用了自定义大脑，要带上 brains：大脑文件的位置")
        return
    if not os.path.isfile(path):
        raise SgsError("找不到大脑文件：%s" % path)
    spec = importlib.util.spec_from_file_location("sgs_brains", path)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception as e:
        raise SgsError("大脑文件载入失败：%s: %s" % (type(e).__name__, e))
    table = getattr(mod, "BRAINS", None)
    if not isinstance(table, dict) or not all(callable(f) for f in table.values()):
        raise SgsError("大脑文件里要有 BRAINS = {名字: 函数}")
    s.use_brains(table)


def _seat(s, cmd):
    who = cmd.get("seat")
    if who in (None, ""):
        if s.me is None:
            raise SgsError("要写 seat：是谁在看或在操作")
        return s.me
    if str(who) == "0":
        return 0
    return s.seat_of(who)


def c_new(cmd):
    path = _need_file(cmd)
    if os.path.exists(path) and not cmd.get("overwrite"):
        raise SgsError("已经有这个存档了：%s。换个文件名，或加 overwrite 覆盖" % path)
    cfg = {k: cmd[k] for k in CONFIG_KEYS if k in cmd}
    me = cmd.get("me")
    if me and me not in cfg.get("manual", []):
        cfg["manual"] = [me] + list(cfg.get("manual", []))
    s = Session.create(cfg)
    _brains(s, cmd)
    s.advance()
    out = packet(s, s.me or 0, "新牌局。洗牌指纹 %s，赛后复盘会公布种子供核对" % s.commit[:16])
    out["commit"] = s.commit
    s.save(path)
    return out


def c_view(cmd):
    s = Session.load(_need_file(cmd))
    seat = _seat(s, cmd)
    out = packet(s, seat, last=cmd.get("last", 15))
    s.save()
    return out


def c_act(cmd):
    s = Session.load(_need_file(cmd))
    seat = _seat(s, cmd)
    if not seat:
        raise SgsError("旁观者不能操作")
    answers = cmd.get("answers") or [cmd.get("answer")]
    if answers == [None]:
        raise SgsError("要写 answer")
    _brains(s, cmd)
    done, notice = 0, None
    for a in answers:
        if done and (s.req is None or s.req.seat != seat or s.req.kind != "play"):
            notice = "连续操作做了 %d 步就停下：局面有变化，需要重新决定" % done
            break
        try:
            s.answer(seat, a)
        except SgsError as e:
            if not done:
                raise
            notice = "连续操作做了 %d 步就停下：%s" % (done, e)
            break
        done += 1
        s.advance()
    out = packet(s, seat, notice)
    out["done"] = done
    s.save()
    return out


def c_run(cmd):
    """不回答，只让托管的座位往下走（改了控制方式之后用）。"""
    s = Session.load(_need_file(cmd))
    _brains(s, cmd)
    s.advance(bool(cmd.get("to_end")))
    out = packet(s, _seat(s, cmd))
    s.save()
    return out


def c_pending(cmd):
    s = Session.load(_need_file(cmd))
    if s.req is None or s.aborted:
        return {"ok": True, "finished": s.finished(), "seat": None, "text": "牌局已经结束"}
    p = s.engine.P(s.req.seat)
    return {"ok": True, "finished": False, "seat": p.seat, "name": p.name, "control": s.control[p.seat], "step": s.step,
            "text": "轮到 %d号 %s 做决定（后台信息：在响应环节公开这一句，等于告诉别人他有牌）" % (p.seat, p.name)}


def c_control(cmd):
    s = Session.load(_need_file(cmd))
    seat = _seat(s, cmd)
    if not seat:
        raise SgsError("要写清楚是哪个座位")
    if "mode" in cmd:
        s.set_control(seat, cmd["mode"])
    if "auto" in cmd:
        s._auto(seat, cmd["auto"])
    s.save()
    return {"ok": True, "text": "%s：%s，纯好处技能%s" % (
        s.engine.P(seat).name, "由外面回答" if s.control[seat] == "manual" else "程序托管",
        "自动发动" if s.engine.P(seat).auto else "每次都问")}


def c_undo(cmd):
    s = Session.load(_need_file(cmd))
    s.undo()
    out = packet(s, _seat(s, cmd), "已退回上一次手动操作之前（累计 %d 次，复盘会写明）" % s.undos, last=5)
    s.save()
    return out


def c_abort(cmd):
    s = Session.load(_need_file(cmd))
    if s.finished():
        raise SgsError("牌局已经结束了")
    s.aborted = True
    s.save()
    return {"ok": True, "text": "这局已作废，现在可以看完整复盘"}


def c_replay(cmd):
    return {"ok": True, "replay": Session.load(_need_file(cmd)).replay()}


def c_check(cmd):
    s = Session.load(_need_file(cmd))
    step = int(cmd.get("step", s.step))
    good = s.stamp_at(step)
    if "stamp" not in cmd:
        return {"ok": True, "stamp": good, "text": "第 %d 步的校验码是 %s" % (step, good)}
    same = str(cmd["stamp"]).lower() == good
    return {"ok": True, "match": same, "text": "第 %d 步校验码%s" % (step, "对得上，是程序给出的" if same else "对不上，那一步不是这局程序给出的")}


def c_rules(cmd):
    name = cmd.get("name")
    if name in GENERALS:
        g = general_info(name)
        text = "%s（%s，%s，%d 血）\n%s" % (name, g["kingdom"], g["gender"], g["hp"],
                                       "\n".join("〔%s〕%s" % (x["name"], x["text"]) for x in g["skills"]))
        return {"ok": True, "general": g, "text": text}
    if name in CARD_TEXT or name in SKILL_TEXT:
        return {"ok": True, "text": "%s：%s" % (name, CARD_TEXT.get(name) or SKILL_TEXT[name])}
    if name:
        raise SgsError("没有叫“%s”的武将、技能或牌" % name)
    return {"ok": True, "version": VERSION, "rules": rules_fingerprint(), "deck": len(build_deck()),
            "generals": [general_info(g) for g in GENERALS],
            "text": "程序版本 %s，牌堆 %d 张，武将 %d 名：%s" % (VERSION, len(build_deck()), len(GENERALS), "、".join(GENERALS))}


COMMANDS = {"new": c_new, "view": c_view, "act": c_act, "run": c_run, "pending": c_pending, "control": c_control, "undo": c_undo,
            "abort": c_abort, "replay": c_replay, "check": c_check, "rules": c_rules}


def handle(cmd):
    try:
        if not isinstance(cmd, dict) or cmd.get("cmd") not in COMMANDS:
            raise SgsError("cmd 只能是：%s" % "、".join(COMMANDS))
        return COMMANDS[cmd["cmd"]](cmd)
    except SgsError as e:
        return {"ok": False, "error": str(e)}


__all__ = ["COMMANDS", "VERSION", "handle", "render"]
