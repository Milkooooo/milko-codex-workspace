"""开发用：批量自动打牌，逐步检查牌张守恒。用法 quick.py random|bot 局数 [人数] [起始种子]"""
import collections
import os
import random
import sys
import time
import traceback

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from sgs_engine import bot  # noqa: E402
from sgs_engine.session import Session  # noqa: E402


def play(seed, n=8, mode="identity", kind="bot", audit=False, **kw):
    cfg = dict(players=["P%d" % i for i in range(1, n + 1)], seed=str(seed), mode=mode, **kw)
    s = Session.create(cfg)
    rng = random.Random(seed)
    bad = steps = 0
    while s.req is not None:
        steps += 1
        if steps > 20000:
            raise RuntimeError("打了两万步还没完")
        if kind == "random":
            a = bot.any_legal(s.req, rng)
        else:
            a = bot.decide(s.view(s.req.seat), rng)
            _, err = s.req.normalize(a)
            if err:
                bad += 1
                print("BAD", s.req.kind, s.req.prompt, a, err)
                a = bot.any_legal(s.req, rng)
        s._feed(a, 0)
        if audit:
            e = s.engine.audit()
            if e:
                raise RuntimeError("seed %s step %d: %s" % (seed, steps, e))
    return s, bad, steps


def main():
    kind, cnt = sys.argv[1], int(sys.argv[2])
    only = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    base = int(sys.argv[4]) if len(sys.argv) > 4 else 0
    res, t0, st, rounds, bads, done = collections.Counter(), time.time(), 0, 0, 0, 0
    for i in range(base, base + cnt):
        n = only or [8, 5, 4, 10, 2, 3, 6, 7, 9][i % 9]
        mode = "2v2" if n == 4 and i % 2 else "identity"
        try:
            s, b, k = play(i, n, mode, kind, audit=True)
        except Exception:
            print("seed", i, n, mode)
            traceback.print_exc()
            break
        done += 1
        res[s.engine.over["reason"]] += 1
        st, rounds, bads = st + k, rounds + s.engine.round, bads + b
        if time.time() - t0 > 50:
            break
    print(kind, done, "局", dict(res), "平均步数 %.0f 轮数 %.1f 不合法 %d 用时 %.1f 秒" % (
        st / max(1, done), rounds / max(1, done), bads, time.time() - t0))


if __name__ == "__main__":
    main()
