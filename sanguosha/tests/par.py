"""把全部单测拆成几份同时跑。用法 python3 tests/par.py [几份]"""
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def ids(suite):
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            yield from ids(t)
        else:
            yield t.id()


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else os.cpu_count() or 2
    sys.path.insert(0, HERE)
    every = sorted(ids(unittest.defaultTestLoader.discover(HERE, "test_*.py")))
    slow = [t for t in every if t.startswith("test_session.")]
    fast = [t for t in every if t not in slow]
    parts = [slow[i::n] for i in range(n)]
    parts[0] = fast + parts[0]
    jobs = [subprocess.Popen([sys.executable, "-m", "unittest"] + p, cwd=HERE, stderr=subprocess.PIPE, text=True) for p in parts if p]
    bad = 0
    for j in jobs:
        err = j.communicate()[1]
        if j.returncode:
            bad = 1
            print(err)
    print("一共 %d 项，%s" % (len(every), "有没过的" if bad else "全过"))
    return bad


if __name__ == "__main__":
    sys.exit(main())
