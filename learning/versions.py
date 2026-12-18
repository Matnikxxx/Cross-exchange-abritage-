"""Strategy versions: one immutable baseline per strategy plus experimental / candidate / validated / retired versions.
rules: PLAT-9-001..012, PLAT-9-023, PLAT-8-048

Stored in research/strategy_versions.json as {strategy_id: {"versions": [...]}}. The baseline record is a copy of
knowledge/baselines/<sid>.json (hash-locked by knowledge/baseline.py); `sync_baselines` refuses to continue when the
stored copy and the locked file disagree. A version is never deleted or edited in place: status changes append to its
`history`. Every non-baseline version records previous_version, exact rule (parameter) changes, reason, experiment ID,
backtest and out-of-sample results, and approval status.

Status transitions (anything else raises):
  experimental -> candidate | retired
  candidate    -> validated | retired
  validated    -> retired
  baseline     -> (never changes)
`validated` means all eight gates passed; it is still `approval_status: awaiting_owner_review` until the owner signs
off in git (paper trading of a validated version is allowed, live trading does not exist in this platform)."""
from __future__ import annotations

from core.util import iso, now_ms
from knowledge.baseline import all_baselines, assert_intact

from . import records

STATUSES = ("baseline", "experimental", "candidate", "validated", "retired")
NEXT = {"experimental": {"candidate", "retired"}, "candidate": {"validated", "retired"}, "validated": {"retired"}}


class VersionError(ValueError):
    pass


def sync_baselines() -> dict:
    """Make sure every locked baseline has its immutable copy in the versions file; verify existing copies."""
    assert_intact()
    d = records.load("versions")
    for sid, b in all_baselines().items():
        s = d["strategies"].setdefault(sid, {"versions": []})
        base = next((v for v in s["versions"] if v["status"] == "baseline"), None)
        if base is None:
            s["versions"].insert(0, {"version": b["version"], "status": "baseline", "immutable": True, "created": iso(now_ms()),
                                     "previous_version": None, "params": b["params"], "rule_ids": b["rule_ids"],
                                     "reason": "Immutable baseline from the owner's strategy documentation",
                                     "approval_status": "owner_specified", "history": []})
        elif base["params"] != b["params"] or base["rule_ids"] != b["rule_ids"]:
            raise VersionError(f"{sid}: stored baseline differs from the locked baseline file; the baseline must never be modified")
    records.save("versions", d)
    return d


def versions(sid: str) -> list[dict]:
    return records.load("versions")["strategies"].get(sid, {}).get("versions", [])


def get(sid: str, version: str) -> dict:
    for v in versions(sid):
        if v["version"] == version:
            return v
    raise KeyError(version)


def baseline(sid: str) -> dict:
    return next(v for v in versions(sid) if v["status"] == "baseline")


def rule_changes(old: dict, new: dict) -> list[dict]:
    return [{"param": k, "old": old.get(k), "new": new.get(k)} for k in sorted(set(old) | set(new)) if old.get(k) != new.get(k)]


def create(sid: str, parent: str, params: dict, reason: str, experiment_id: str, rule_ids=()) -> dict:
    d = sync_baselines()
    s = d["strategies"][sid]
    par = next((v for v in s["versions"] if v["version"] == parent), None)
    if par is None:
        raise KeyError(parent)
    ch = rule_changes(par["params"], params)
    if not ch:
        raise VersionError("a new version must change at least one rule parameter")
    n = sum(1 for v in s["versions"] if v["status"] != "baseline") + 1
    rec = {"version": f"{sid}@v{n}", "status": "experimental", "immutable": False, "created": iso(now_ms()),
           "previous_version": parent, "params": params, "rule_changes": ch, "rule_ids": list(rule_ids) or par["rule_ids"],
           "reason": reason, "experiment_id": experiment_id, "backtest_results": None, "out_of_sample_results": None,
           "gates_passed": [], "approval_status": "pending_validation", "history": []}
    s["versions"].append(rec)
    records.save("versions", d)
    return rec


def set_status(sid: str, version: str, status: str, evidence: str, **results) -> dict:
    d = records.load("versions")
    for v in d["strategies"][sid]["versions"]:
        if v["version"] != version:
            continue
        if v["status"] == "baseline":
            raise VersionError("the baseline is immutable")
        if status not in NEXT.get(v["status"], set()):
            raise VersionError(f"{version}: {v['status']} -> {status} is not an allowed transition")
        v["history"].append({"date": iso(now_ms()), "from": v["status"], "to": status, "evidence": evidence})
        v["status"] = status
        v["approval_status"] = {"candidate": "pending_full_validation", "validated": "awaiting_owner_review",
                                "retired": "rejected"}[status]
        v.update(results)
        records.save("versions", d)
        return v
    raise KeyError(version)


def record_results(sid: str, version: str, **results) -> dict:
    """Attach backtest / OOS / gate results without changing status (allowed for every non-baseline version)."""
    allowed = {"backtest_results", "out_of_sample_results", "gates_passed", "validation_summary"}
    if set(results) - allowed:
        raise VersionError(f"cannot set {sorted(set(results) - allowed)}")
    d = records.load("versions")
    for v in d["strategies"][sid]["versions"]:
        if v["version"] == version:
            if v["status"] == "baseline":
                v.setdefault("baseline_evaluations", []).append({"date": iso(now_ms()), **results})
            else:
                v.update(results)
            records.save("versions", d)
            return v
    raise KeyError(version)


def active(sid: str) -> dict:
    """The version research builds on: the latest validated one, else the baseline."""
    vs = versions(sid)
    val = [v for v in vs if v["status"] == "validated"]
    return val[-1] if val else next(v for v in vs if v["status"] == "baseline")
