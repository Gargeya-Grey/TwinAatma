"""Random days of a person with TwinAatma. After each step all promises are checked.

    python tests/life/life.py                       20 lives of 25 steps
    python tests/life/life.py --lives 200 --steps 40
    python tests/life/life.py --seed 7              one life again, and the shortest way to its fault
    python tests/life/life.py --stops               stop each action before every file operation
    python tests/life/life.py --toolkit ../old      judge another checkout

A life is a list of steps that follows from its seed. When a promise breaks, the step is
taken back and the life goes on, so one fault does not hide the next. `world.py` holds the
promises, `steps.py` and `odd_steps.py` what happens, `data.json` what the person says and what
lies in the folder.

A fault that was found in another way first becomes a line of data or a step here, and is
repaired then. `tests/seeded_faults.py --life` puts the known faults back one by one and shows
that lives find them.

What a life does not reach, and which check does (both in `tests/test_setup_again.py`):
- a disk without links that gives a file another number with its first bytes (exFAT, FAT32),
  because a life uses the disk of this computer: `ADiskWithoutLinks`;
- two programs that make the first signing key in the same instant, because the key is there
  before the first step: `OneSigningKey`.
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures as futures
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import odd_steps  # noqa: E402,F401 - it adds its steps to STEPS
from steps import ACTIONS, STEPS, Skip, save, settle, stopped  # noqa: E402
from world import Broken, World, remove, shift_days  # noqa: E402

# -------------------------------------------------------------------- a life

def keep(w: World) -> tuple:
    return tuple(type(v)(v) if isinstance(v, (dict, set, list)) else v for v in (
        w.facts, w.closed, w.gone, w.gone_files, w.gone_notes, w.secrets, w.odd, w.used, w.foreign)) + (w.signed, w.days, w.backup, w.mine, w.lone_copy, w.replaced)


def take_back(w: World, kept: tuple) -> None:
    facts, closed, gone, w.gone_files, w.gone_notes, secrets, odd, used, foreign, w.signed, w.days, w.backup, w.mine, w.lone_copy, w.replaced = kept
    w.facts, w.closed, w.gone, w.secrets, w.odd, w.used = dict(facts), dict(closed), list(gone), list(secrets), set(odd), set(used)
    w.foreign = dict(foreign)
    w.vault = w.root / "vault"
    shift_days(w.days)


def plan(seed: int, count: int, only: list[str] | None = None) -> list[list]:
    rnd = random.Random(seed)
    names = only or list(STEPS)
    return [[kind, f"{seed}:{i}"] for i, kind in enumerate(rnd.choices(names, [STEPS[n][0] for n in names], k=count))]


def live(steps: list[list], data: dict, root: Path, stop_at_first: bool = False) -> dict:
    """Live these steps. The faults: which step, which promise, what was seen."""
    w, faults, done = World(root), [], []
    settle(w)
    copy = root / "before"
    for i, (kind, seed) in enumerate(steps):
        w.copy_to(copy)
        kept, rnd = keep(w), random.Random(seed)
        try:
            STEPS[kind][1](w, rnd, data)
            w.keep_promises(rnd, data)
            done.append(kind)
        except Skip:
            take_back(w, kept)
            w.put_back(copy)
        except Broken as broken:
            faults.append({"step": i, "kind": kind, "promise": broken.promise, "what": broken.what, "before": list(done)})
            if stop_at_first:
                break
            take_back(w, kept)
            w.put_back(copy)
    return {"faults": faults, "done": len(done), "slowest": w.slowest}


def child(job: dict) -> dict:
    """Live one life in its own process, so that nothing of it stays."""
    root = Path(tempfile.mkdtemp(prefix="ta-life-")).resolve()
    try:
        done = subprocess.run([sys.executable, "-B", str(HERE / "life.py"), "--one", json.dumps({**job, "root": str(root)})],
                              capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=job.get("limit", 1800),
                              env={**os.environ, "PYTHONUTF8": "1"})
        try:
            return json.loads(done.stdout.splitlines()[-1])
        except (IndexError, ValueError):
            return {"crash": (done.stderr or done.stdout)[-1500:], "faults": []}
    except subprocess.TimeoutExpired:
        return {"crash": "this life did not end", "faults": []}
    finally:
        remove(root)


def read_data(path) -> dict:
    """The lists. The invented secrets are stored in pieces, or a secret scanner takes them for real ones."""
    return json.loads(Path(path).read_text(encoding="utf-8").replace("¦", ""))


def one(job: dict) -> dict:
    toolkit = Path(job["toolkit"])
    sys.path.insert(0, str(toolkit))
    data = read_data(job["data"])
    root = Path(job["root"])
    if "stop" in job:
        w = World(root)
        settle(w)
        rnd = random.Random(1)
        save(w, rnd, data)
        try:
            return {"reached": stopped(w, rnd, data, *job["stop"]), "faults": []}
        except Broken as broken:
            return {"reached": True, "faults": [{"kind": f"stop {job['stop'][0]}", "step": job["stop"][1], "promise": broken.promise, "what": broken.what, "before": []}]}
    return live(job["steps"], data, root, job.get("first", False))


def alike(fault: dict) -> tuple:
    return fault["promise"], fault["kind"], re.sub(r"\d+|'[^']*'|\"[^\"]*\"|: .*", "", fault["what"])[:60]


def shorten(job: dict, fault: dict) -> list[list]:
    """The fewest steps that still show the same fault."""
    steps = job["steps"][:fault["step"] + 1]

    def shows(some: list[list]) -> bool:
        return any(alike(f)[:2] == alike(fault)[:2] for f in child({**job, "steps": some, "first": False})["faults"][-1:])
    size = max(1, len(steps) // 2)
    while size:
        i = 0
        while i < len(steps) - 1:
            fewer = steps[:i] + steps[min(i + size, len(steps) - 1):]
            if shows(fewer):
                steps = fewer
            else:
                i += size
        size //= 2
    return steps


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--one", help=argparse.SUPPRESS)
    parser.add_argument("--lives", type=int, default=20)
    parser.add_argument("--steps", type=int, default=25)
    parser.add_argument("--first", type=int, default=1, help="number of the first life")
    parser.add_argument("--seed", type=int, help="only this life, and shorten its first fault")
    parser.add_argument("--only", nargs="*", help="only these kinds of step")
    parser.add_argument("--stops", action="store_true", help="stop each action before every file operation")
    parser.add_argument("--toolkit", type=Path, default=HERE.parents[1])
    parser.add_argument("--data", type=Path, default=HERE / "data.json")
    parser.add_argument("--jobs", type=int, default=max(2, (os.cpu_count() or 2) // 2))
    parser.add_argument("--json", type=Path, help="write all faults to this file")
    args = parser.parse_args(argv)
    if args.one:
        print(json.dumps(one(json.loads(args.one)), ensure_ascii=False))
        return 0
    base = {"toolkit": str(args.toolkit.resolve()), "data": str(args.data.resolve())}
    began, found, crashes = time.monotonic(), collections.OrderedDict(), []
    with futures.ThreadPoolExecutor(args.jobs) as pool:
        if args.stops:
            jobs = [(f"{kind} {at}", {**base, "stop": [kind, at]}) for kind in ACTIONS for at in range(1, 161)]
        else:
            seeds = [args.seed] if args.seed is not None else range(args.first, args.first + args.lives)
            jobs = [(seed, {**base, "steps": plan(seed, args.steps, args.only)}) for seed in seeds]
        reached = 0
        for (name, job), result in zip(jobs, pool.map(lambda pair: child(pair[1]), jobs)):
            reached += result.get("done", 0) + bool(result.get("reached"))
            if result.get("crash"):
                crashes.append((name, result["crash"]))
            for fault in result["faults"]:
                found.setdefault(alike(fault), []).append((name, job, fault))
    for (promise, kind, _), seen in sorted(found.items(), key=lambda row: (row[0][0], -len(row[1]))):
        name, job, fault = seen[0]
        print(f"promise {promise}  {len(seen):3} times  life {name} step {fault['step']} {kind}\n      {fault['what']}")
    for name, crash in crashes:
        print(f"the check itself failed in life {name}:\n{crash}")
    if args.seed is not None and found:
        name, job, fault = next(iter(found.values()))[0]
        print("\nthe shortest way to the first fault:", " -> ".join(kind for kind, _ in shorten(job, fault)))
    if args.json:
        args.json.write_text(json.dumps([{"life": n, **f} for rows in found.values() for n, _, f in rows], ensure_ascii=False, indent=1))
    print(f"\n{reached} steps kept every promise, {len(found)} kinds of fault, {len(crashes)} failed checks, {time.monotonic() - began:.0f} s")
    return 1 if found or crashes else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
