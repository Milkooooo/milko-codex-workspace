"""视野：把牌局裁剪成某一个座位有权看到的样子。这里是防偷看的唯一出口，只往外放白名单里的东西。"""
from .cards import CARD_TEXT, SLOT_TEXT
from .engine import ROLE_NAMES
from .generals import RELATED, SKILL_TEXT

PUBLIC_WAIT = ("play", "general")      # 这些环节大家本来就知道在等谁


def build_view(g, seat, req=None):
    """seat 为 0 表示旁观者，只有公开信息。"""
    me = g.P(seat) if seat else None
    ended = g.over is not None
    view = {"mode": g.mode, "round": g.round, "phase": g.phase,
            "turn_seat": g.turn_player.seat if g.turn_player else None,
            "deck_count": len(g.deck), "discard_count": len(g.discard),
            "discard_pile": [c.text for c in g.discard], "over": g.over, "players": []}
    for p in g.players:
        mate = me is not None and g.share and g.mode != "identity" and p.role == me.role
        row = {"seat": p.seat, "name": p.name, "alive": p.alive, "general": p.general, "kingdom": p.kingdom,
               "gender": p.gender, "hp": p.hp, "max_hp": p.max_hp, "hand_count": len(p.hand),
               "equips": {SLOT_TEXT[s]: c.to_dict() for s, c in sorted(p.equip.items())},
               "judge_zone": [dict(c.to_dict(), acts_as=n) for c, n in p.judge],
               "chained": p.chained, "flipped": p.flipped, "skills": list(p.skills),
               "limit_used": sorted(p.used_limit), "tokens": g.tokens(p),
               "role": p.role if p.revealed or p is me or ended else None, "role_public": p.revealed or ended}
        if me is not None and p is not me:
            row["known_hand"] = [c.to_dict() for c in p.hand if mate or seat in g.known.get(c.id, ())]
            if me.alive and p.alive and p.general and me.general:
                row["distance"] = g.distance(me, p)
                row["in_my_range"] = g.in_range(me, p)
                row["i_am_in_range"] = g.in_range(p, me)
        view["players"].append(row)
    if g.mode == "identity":
        total = {r: sum(p.role == r for p in g.players) for r in ROLE_NAMES}
        view["role_total"] = total
        view["role_left"] = {r: n - sum(p.role == r and not p.alive for p in g.players) for r, n in total.items()}
    view["ledger"] = [{"from": a, "to": b, "hostile": round(h, 2), "friendly": round(k, 2)}
                      for (a, b), (h, k) in sorted(g.ledger.items())]
    # 公开流水账：每一笔带着当时旁观者对目标身份的印象；public_read 是旁观者此刻的印象。都只由公开信息算出来
    view["acts"] = [dict(a) for a in g.watch.acts]
    view["turns"] = [dict(t) for t in g.watch.turns]
    view["public_read"] = {str(s): {r: round(x, 2) for r, x in d.items()} for s, d in g.watch.reads(g).items()}
    if me is not None:
        view["me"] = {"seat": me.seat, "name": me.name, "role": me.role, "alive": me.alive, "auto": me.auto,
                      "hand": [c.to_dict() for c in me.hand], "hand_limit": g.hand_limit(me) if me.general else None,
                      "draft": g.draft.get(seat) if me.general is None else None,
                      "picked": g.picked.get(seat) if me.general is None else None,
                      "hand_counted": len(g.counted(me)) if me.general else 0,
                      "locked": [c.id for c in me.hand if c.id in g.locked],
                      "pile": {k: [c.to_dict() for c in v] for k, v in sorted(me.pile.items())},
                      "experience": (g.cfg.get("experience") or {}).get(me.name, {}),
                      "bonds": dict((g.cfg.get("bonds") or {}).get(me.name, {})),
                      "hunches": [dict(h) for h in g.hunches.get(seat, ())],
                      "skill_text": {s: SKILL_TEXT[s] for s in me.skills},
                      "skill_later": {r: SKILL_TEXT[r] for s in me.skills for r in RELATED.get(s, ())},
                      "attack_range": g.attack_range(me),
                      "turn": {k: v for k, v in me.t.items()}}
    if req and req.kind == "pause":
        view.update(pending=None, waiting="下一个回合：%s" % g.P(req.seat).name)
        return view
    view["pending"] = req.to_dict() if req and seat and req.seat == seat else None
    if req and not view["pending"]:
        view["waiting"] = "等 %s 行动" % g.P(req.seat).name if req.kind in PUBLIC_WAIT else "等其他人响应"
    return view


def visible_events(g, seat, since=0):
    """某个座位看得到的战报。private 只有本人能看。"""
    out = []
    for e in g.events[since:]:
        row = {"n": e["n"], "type": e["type"], "text": e["text"]}
        if seat and str(seat) in e["private"]:
            row["private"] = e["private"][str(seat)]
        elif g.share and g.mode != "identity" and seat:      # 队友的手牌本来就能看
            for s, t in e["private"].items():
                if g.P(int(s)).role == g.P(seat).role and e["type"] in ("摸牌", "获得"):
                    row["private"] = "队友%s：%s" % (g.P(int(s)).name, t)
                    break
        out.append(row)
    return out


def card_help(name):
    return CARD_TEXT.get(name) or SKILL_TEXT.get(name)
