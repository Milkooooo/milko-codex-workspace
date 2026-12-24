"""开发用：批量自动打牌，逐步检查牌张守恒。

用法 quick.py random|bot 局数 [人数] [起始种子] [版本] [玩法]
人数写 0 就轮着来；版本写 - 就轮着来；玩法可以是 identity、2v2、doudizhu。
"""
import collections
import json
import os
import random
import sys
import time
import traceback

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from sgs_engine import bot  # noqa: E402
from sgs_engine.generals import EDITIONS  # noqa: E402
from sgs_engine.session import Session  # noqa: E402


def play(seed, n=8, mode="identity", kind="bot", audit=False, **kw):
    cfg = dict(players=["P%d" % i for i in range(1, n + 1)], seed=str(seed), mode=mode, **kw)
    s = Session.create(cfg)
    rng = random.Random(seed)
    bad = steps = 0
    while s.req is not None:
        steps += 1
        if steps > 30000:
            raise RuntimeError("打了三万步还没完")
        if kind == "random":
            a = bot.any_legal(s.req, rng)
            if steps % 40 == 0:
                json.dumps(s.view(s.req.seat), ensure_ascii=False)      # 视野里只能有存得下来的东西
        else:
            a = bot.decide(s.view(s.req.seat), rng)
            _, err = s.req.normalize(a)
            if err:
                bad += 1
                print("BAD", seed, s.req.kind, s.req.prompt, a, err)
                a = bot.any_legal(s.req, rng)
        s._feed(a, 0)
        if audit:
            e = s.engine.audit()
            if e:
                raise RuntimeError("seed %s step %d: %s ｜ %s" % (seed, steps, e, s.engine.events[-1]["full"]))
    return s, bad, steps


def main():
    kind, cnt = sys.argv[1], int(sys.argv[2])
    only = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    base = int(sys.argv[4]) if len(sys.argv) > 4 else 0
    edition = sys.argv[5] if len(sys.argv) > 5 else "-"
    mode = sys.argv[6] if len(sys.argv) > 6 else None
    res, t0, st, rounds, bads, done = collections.Counter(), time.time(), 0, 0, 0, 0
    for i in range(base, base + cnt):
        n = only or [8, 5, 4, 10, 2, 3, 6, 7, 9][i % 9]
        way = mode or ("2v2" if n == 4 and i % 2 else "doudizhu" if n == 3 and i % 2 else "identity")
        n = {"2v2": 4, "doudizhu": 3}.get(way, n)
        ed = list(EDITIONS)[i % 5] if edition == "-" else edition
        try:
            s, b, k = play(i, n, way, kind, audit=True, edition=ed)
        except Exception:
            print("seed", i, n, way, ed)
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
