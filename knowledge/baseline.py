"""Immutability of the owner's originals and the strategy baselines.
rules: PLAT-9-002, PLAT-9-023

knowledge/baselines/LOCK.json pins SHA-256 hashes of
  - every strategy Markdown document in knowledge.rules.SOURCES (the primary specification), and
  - every baseline definition knowledge/baselines/<strategy>.json (the frozen comparison point).
`verify()` lists every file whose content no longer matches; the test suite and every research cycle call it, and a
research cycle refuses to run while a violation exists. Nothing in the platform writes these files. The only way to
change them is a human-documented revision: `python -m knowledge.baseline --revise --reason "..."`, which records the
old and new hashes in LOCK.json's `revisions` list (it never silently re-locks).
  python -m knowledge.baseline            # verify (exit 1 on violation)
  python -m knowledge.baseline --init     # create LOCK.json if it does not exist"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

from core.util import iso, now_ms

from .rules import SOURCES, sha256

LOCK = "knowledge/baselines/LOCK.json"


class BaselineImmutableError(RuntimeError):
    pass


def tracked(root=".") -> dict:
    files = [p for p, *_ in SOURCES] + sorted(os.path.relpath(p, root) for p in glob.glob(os.path.join(root, "knowledge/baselines/*.json"))
                                              if not p.endswith("LOCK.json"))
    return {f: sha256(os.path.join(root, f)) for f in files if os.path.exists(os.path.join(root, f))}


def load_lock(root=".") -> dict:
    p = os.path.join(root, LOCK)
    return json.load(open(p)) if os.path.exists(p) else {}


def verify(root=".") -> list[str]:
    lock = load_lock(root)
    if not lock:
        return ["LOCK.json missing: originals and baselines are not protected"]
    cur = tracked(root)
    out = []
    for f, h in lock["files"].items():
        if f not in cur:
            out.append(f"{f}: locked file is missing")
        elif cur[f] != h:
            out.append(f"{f}: content changed (locked {h[:12]}, now {cur[f][:12]}); originals/baselines are immutable")
    for f in cur:
        if f not in lock["files"] and f.startswith("knowledge/baselines/"):
            out.append(f"{f}: new baseline file is not locked (use --revise with a reason)")
    return out


def assert_intact(root="."):
    v = verify(root)
    if v:
        raise BaselineImmutableError("; ".join(v))


def baseline(strategy_id: str, root=".") -> dict:
    assert_intact(root)
    return json.load(open(os.path.join(root, f"knowledge/baselines/{strategy_id}.json")))


def all_baselines(root=".") -> dict:
    assert_intact(root)
    out = {}
    for p in sorted(glob.glob(os.path.join(root, "knowledge/baselines/*.json"))):
        if not p.endswith("LOCK.json"):
            d = json.load(open(p))
            out[d["strategy_id"]] = d
    return out


def _write(lock, root="."):
    p = os.path.join(root, LOCK)
    open(p, "w").write(json.dumps(lock, indent=1, sort_keys=True) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--init", action="store_true"); ap.add_argument("--revise", action="store_true"); ap.add_argument("--reason")
    a = ap.parse_args(argv)
    if a.init:
        if load_lock():
            print("LOCK.json exists; refusing to overwrite (use --revise --reason)")
            return 1
        _write({"_doc": "Hashes of the owner's strategy Markdown and the immutable strategy baselines. See knowledge/baseline.py.",
                "locked": iso(now_ms()), "files": tracked(), "revisions": []})
        print(f"locked {len(tracked())} files")
        return 0
    if a.revise:
        if not a.reason or len(a.reason) < 20:
            print("a documented reason (>= 20 characters) is required for a revision")
            return 2
        lock = load_lock()
        cur = tracked()
        changed = {f: {"old": lock["files"].get(f), "new": h} for f, h in cur.items() if lock["files"].get(f) != h}
        lock["revisions"].append({"date": iso(now_ms()), "reason": a.reason, "changed": changed})
        lock["files"] = cur
        _write(lock)
        print(f"revision recorded for {len(changed)} files")
        return 0
    v = verify()
    print("\n".join(v) if v else f"intact: {len(load_lock()['files'])} locked files")
    return 1 if v else 0


if __name__ == "__main__":
    sys.exit(main())
