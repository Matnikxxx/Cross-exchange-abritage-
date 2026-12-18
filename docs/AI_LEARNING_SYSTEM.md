# AI learning system

The platform "learns" only in one narrow, checkable sense:
- Every experiment, failure and lesson is recorded permanently.
- A recorded lesson changes which experiments later cycles run.

Every number comes from deterministic code (the backtest engines and `validation.evaluate`). The language model never computes a result. Specification: `strategies/PLATFORM_REQUIREMENTS_SPEC.md` sections 8, 9 and 11 (rule IDs PLAT-8-*, PLAT-9-*, PLAT-11-*).

## Components

| Module | Role |
|---|---|
| `knowledge/rules.py` | Extracts every normative statement of the strategy Markdown into a rule with a stable ID (`XARB-3.3-002`, `PLAT-8-038`, ...). Registry: `knowledge/rules.json`, `knowledge/RULES.md`. |
| `knowledge/baseline.py` | SHA-256 lock (`knowledge/baselines/LOCK.json`) on the original strategy documents and the baseline definitions. Any change fails the tests and blocks the research cycle. |
| `knowledge/trace.py` | Traceability: Markdown → rule ID → implementation (file:line) → strategy → experiment → backtest → lesson. Output: `knowledge/TRACEABILITY.md`, `knowledge/traceability.json`. |
| `knowledge/search.py` | Search over rules, lessons, failures, experiments and docs: `python -m knowledge.search "stale book" --kind rule`. |
| `learning/catalog.py` | One interface to run any strategy on the data the store actually holds. |
| `learning/conformance.py` | Rule and accounting checks on each result. A violation becomes a failure record. |
| `learning/analyze.py` | Deterministic failure analysis of backtests, validation reports and paper sessions. Each finding has a category, root cause, numeric evidence, severity, corrective action and rule IDs. |
| `learning/records.py` | The permanent, append-only memory in `research/`. |
| `learning/versions.py` | Strategy versions and their lifecycle. |
| `learning/ingest.py` | Brings saved backtests and completed paper sessions into the memory, exactly once each. |
| `learning/cycle.py` | The 10-step research cycle. |
| `agent/research_agent.py` | Optional Claude research agent: knowledge gaps, notes and hypotheses only. |
| `validation/` | Train/validation/test split, walk-forward, stress, sensitivity, regimes and the eight gates. |

## Permanent files (`research/`, committed to git)

| File | Content |
|---|---|
| `experiment_registry.json` | Every experiment, whatever its outcome (run, failed, skipped, inconclusive). Never deleted. |
| `failure_database.json` | Every diagnosed failure, with status `open`, `corrected` or `unresolved`. |
| `lessons.json` | Lessons with a machine-readable `constraint`, read by every cycle. |
| `lessons_learned.md` | The same lessons for people. Generated, never edited by hand. |
| `strategy_versions.json` | Baselines and all versions, each with its status history. |
| `backtest_history.json` | One row per backtest used in research, with data provenance. |
| `research_journal.md` | Dated narrative. Every line is labelled FACT, HYPOTHESIS, ASSUMPTION or UNVERIFIED. |

Only the "10. Research cycle" workflow writes these files (concurrency group `research-memory`). Locally, `RESEARCH_DIR` redirects them, and the tests use a temporary directory.

## Failure taxonomy (13 categories)

1. strategy_error
2. data_error
3. execution_error
4. fee_calculation_error
5. slippage_error
6. liquidity_error
7. api_failure
8. latency_issue
9. inventory_issue
10. risk_management_failure
11. backtesting_bug
12. overfitting
13. market_regime_change

Each failure record holds:
- strategy, version and experiment
- category, severity, description and root cause
- evidence (numbers copied from the result)
- corrective action and rule IDs
- validation status

## The cycle (`python -m learning.cycle`)

1. **Read.** Load previous lessons, experiments and open failures.
2. **Identify a problem.**
   - Take open failures of the active version, most severe first.
   - A strategy never evaluated on the current data window first gets a baseline evaluation.
3. **Hypothesis.** Map each root cause to a one-parameter change (`HYPOTHESES` in `learning/cycle.py`). Validated agent proposals are added as hypotheses too.
4. **Design a controlled experiment.**
   - Change exactly one parameter of the active version, which creates a new experimental version.
   - Skip a proposal when a lesson forbids it or when it repeats an earlier experiment on the same data. The skip is recorded with its reason.
5. **Run.** Call `validation.evaluate` on the same windows as the baseline.
6. **Compare** the version with the baseline.
7. **Judge the outcome:**
   - `improved`: better test AND validation net PnL.
   - `worse`: worse test net PnL.
   - `no_improvement`: neither.
   - `inconclusive`: fewer than `validation.min_trades` trades, or no data.
8. **Validate on unseen data.** The untouched test window and the walk-forward folds feed the gates.
9. **Record** the experiment, the failures, the lesson with its constraint, the backtest history and the journal.
10. **Keep or reject.**
    - The version becomes `candidate` or `validated` by the gates, or `retired`.
    - An inconclusive version stays experimental and is labelled inconclusive.

**Evaluation model.** `EVAL_MODEL` in `learning/cycle.py` versions how results are measured.
- Model 1: risk on total equity.
- Model 2: risk on strategy equity, with inventory tracked separately.

Every experiment and lesson constraint records its model. Results from another model are not treated as comparable:
- baselines are measured again;
- an identical experiment is run again;
- a lesson from the old model no longer blocks a proposal, and the reason is recorded.

Earlier records are kept unchanged.

**How a lesson influences later cycles.**
- A direction that made a parameter worse, or did not help, from a given version is not proposed again from that version. The exception is when the data window has grown by more than 10 %; the justification is then recorded.
- A direction that helped is tried first.
- `tests/test_research_learning.py` checks both behaviours.

An honest no-data run is still recorded. Experiments come out inconclusive, and the journal says why.

## Versions and the eight gates

- **Baseline.** A copy of `knowledge/baselines/<strategy>.json`. It is immutable and hash-locked, and `sync_baselines` refuses to run when the copy differs from the locked file.
- **Lifecycle:**
  - experimental → candidate or retired
  - candidate → validated or retired
  - validated → retired
- **Gates:**
  1. correctness: rule conformance plus a passing test suite
  2. fee_slippage
  3. data_quality
  4. out_of_sample
  5. walk_forward
  6. risk
  7. sensitivity
  8. baseline_comparison

  Gates 1–4 give `candidate`. All 8 give `validated`. A higher return alone never promotes a version.
- **Approval.** A validated version is `awaiting_owner_review`. Nothing changes the original strategy documents. Revising a baseline needs `python -m knowledge.baseline --revise --reason "..."`, run by a person.

## The research agent

- **Turning it on.** The agent runs only when `ANTHROPIC_API_KEY` is set (as a repository secret in Actions) and `--agent auto` is passed. Calls are billed to that key's Anthropic account.
- **The call.** One call per cycle, to the model in `configs/platform.json` → `agent.model`. It uses structured JSON output and server-side refusal fallback.
- **Input.** The rule registry, baselines, active versions, recent experiments, open failures and lessons.
- **Output.**
  - Knowledge gaps, recorded as HYPOTHESIS.
  - Notes. A note labelled FACT that cites no existing record ID is downgraded to UNVERIFIED.
  - At most `agent.max_proposals` one-parameter proposals.
- **Checks on each proposal.** `validate()` rejects an unknown strategy, an undeclared parameter, a non-numeric or out-of-range value, a non-integer for an integer parameter, and a value equal to the active one.
- **What happens next.** Accepted proposals go through the same lesson filter and the same deterministic evaluation as catalogue hypotheses.
- **Failure handling.** With no key, a refusal or any error, the agent returns nothing and the journal records why. The cycle continues without it.

## Running it

```
python -m learning.cycle --strategies perp_basis,xstat --max-experiments 3 --agent off
python -m knowledge.trace          # rebuild traceability
python -m knowledge.search "funding flip"
python -m knowledge.baseline       # verify the hash lock
```

In Actions, use "10. Research cycle (AI learning)". The workflow commits `research/` and the traceability files back to the branch it ran on.
