/* Scanner, strategy knowledge, AI learning centre and reports pages. Same rules as app.js: static saved data only,
   all text inserted with textContent. Loaded after app.js and adds to its PAGES table. */
"use strict";

const ST_KIND = { valid: "good", potentially_valid: "warning", execution_risk_constrained: "warning", unprofitable: "neutral",
  stale: "serious", insufficiently_liquid: "serious", rejected: "critical", info: "neutral", improved: "good", worse: "critical",
  no_improvement: "neutral", inconclusive: "warning", candidate: "warning", validated: "good", retired: "neutral", baseline: "neutral",
  experimental: "warning", open: "serious", corrected: "good", unresolved: "warning", skipped: "neutral" };
const badge = (v) => v == null ? "–" : status(ST_KIND[v] || stKind(v), String(v));
const short = (v, n = 140) => v == null ? "–" : (String(v).length > n ? String(v).slice(0, n) + "…" : String(v));

Object.assign(PAGES, {
  async scanner() {
    const s = await getJSON("scan/latest.json");
    const out = [el("h1", {}, "Live opportunity scanner"),
      el("p", { class: "sub" }, "Bounded scans of public order books started from GitHub Actions. Every evaluation gets one status; a gross price difference is never called profit. Durations are measured at the scan interval.")];
    if (!s) return out.concat(empty("No scan saved yet. Start the 'Scanner: start' workflow."));
    const m = s.summary || {};
    out.push(freshness(s.updated, s.final ? "Scan (finished)" : "Scan (still running at save time)"));
    out.push(el("div", { class: "grid" },
      tile("Evaluations", fmtNum(m.evaluations, 0), `${m.ticks} scans every ${s.every_s} s`),
      tile("Valid (net > threshold)", fmtNum(m.statuses?.valid, 0), "after fees, slippage buffer, latency risk"),
      tile("Valid episodes", fmtNum(m.episodes, 0), "median " + fmtNum((m.episode_duration_ms_median ?? NaN) / 1000, 1) + " s"),
      tile("Stop reason", s.stop_reason || "–", "runtime " + s.minutes + " min")));
    out.push(el("h2", {}, "Status counts"));
    out.push(table([{ key: "k", label: "Status", fmt: badge }, { key: "v", label: "Evaluations", num: true }],
      Object.entries(m.statuses || {}).map(([k, v]) => ({ k, v }))));
    out.push(el("h2", {}, "Top rejection reasons"));
    out.push(table([{ key: "k", label: "Reason" }, { key: "v", label: "Count", num: true }], Object.entries(m.top_reasons || {}).map(([k, v]) => ({ k, v }))));
    out.push(el("h2", {}, "Valid episodes"));
    out.push(table([{ key: "instrument", label: "Instrument" }, { key: "buy", label: "Buy" }, { key: "sell", label: "Sell" }, { key: "start", label: "Start" },
      { key: "duration_ms", label: "Duration s", num: true, fmt: (v) => fmtNum(v / 1000, 1) }, { key: "evaluations", label: "Scans", num: true },
      { key: "max_net_bps", label: "Max net", num: true, fmt: fmtBps }, { key: "max_net_profit", label: "Max net profit", num: true, fmt: (v) => fmtNum(v, 4) },
      { key: "required_capital", label: "Capital", num: true }, { key: "censored_at_end", label: "Cut by end", fmt: (v) => v ? "yes" : "no" }],
      (s.episodes || []).slice().reverse()));
    out.push(el("h2", {}, "Recorded opportunities (valid / potentially valid / execution-risk constrained)"));
    out.push(table([{ key: "ts", label: "Time" }, { key: "symbol", label: "Instrument" }, { key: "buy_exchange", label: "Buy" }, { key: "sell_exchange", label: "Sell" },
      { key: "status", label: "Status", fmt: badge }, { key: "gross_spread_bps", label: "Gross", num: true, fmt: fmtBps }, { key: "net_bps", label: "Net", num: true, fmt: fmtBps },
      { key: "net_profit", label: "Net profit", num: true, fmt: (v) => fmtNum(v, 4) }, { key: "fees", label: "Fees", num: true, fmt: (v) => fmtNum(v, 4) },
      { key: "slippage_cost", label: "Slippage", num: true, fmt: (v) => fmtNum(v, 4) }, { key: "latency_risk", label: "Latency risk", num: true, fmt: (v) => fmtNum(v, 4) },
      { key: "required_capital", label: "Capital", num: true }, { key: "liquidity_quote", label: "Liquidity", num: true, fmt: (v) => fmtNum(v, 0) },
      { key: "expected_latency_ms", label: "Latency ms", num: true }, { key: "reason", label: "Reason" }], (s.opportunities || []).slice(-200).reverse()));
    out.push(el("h2", {}, "Perpetual funding / basis snapshot (INDICATIVE)"));
    out.push(table([{ key: "ts", label: "Time" }, { key: "exchange", label: "Exchange" }, { key: "asset", label: "Asset" }, { key: "status", label: "Status", fmt: badge },
      { key: "funding_rate", label: "Funding rate", num: true, fmt: (v) => fmtNum(v, 6) }, { key: "basis_bps", label: "Basis", num: true, fmt: fmtBps },
      { key: "carry_bps_over_horizon", label: "Carry (horizon)", num: true, fmt: fmtBps }, { key: "round_trip_cost_bps", label: "Costs", num: true, fmt: fmtBps },
      { key: "net_bps", label: "Net", num: true, fmt: fmtBps }, { key: "reason", label: "Note" }], (s.perp || []).slice(-60).reverse()));
    if (s.health) {
      out.push(el("h2", {}, "Feed health"));
      out.push(table([{ key: "ex", label: "Exchange" }, { key: "source", label: "Source" }, { key: "valid_books", label: "Fresh books", num: true },
        { key: "rest_ok", label: "REST ok", num: true }, { key: "rest_errors", label: "REST errors", num: true }, { get: (r) => r.ws?.status, label: "WS" },
        { key: "last_error", label: "Last error" }], Object.entries(s.health).map(([ex, h]) => ({ ex, ...h }))));
    }
    return out;
  },

  async strategies(arg) {
    const [vers, rules, trace] = await Promise.all([getJSON("memory/strategy_versions.json"), getJSON("knowledge/rules.json"), getJSON("knowledge/traceability.json")]);
    const bases = await Promise.all((MANIFEST.baselines || []).map((b) => getJSON(`knowledge/baselines/${b}.json`)));
    const out = [el("h1", {}, "Strategies, rules and versions"),
      el("p", { class: "sub" }, "Baselines are immutable copies of the owner's strategy documents (hash-locked). Experimental versions change one rule parameter at a time and are promoted only by the eight gates.")];
    out.push(table([{ key: "letter", label: "" }, { key: "strategy_id", label: "Strategy" }, { key: "title", label: "Title" }, { key: "data", label: "Data" },
      { get: (b) => b.rule_ids.length, label: "Rules", num: true },
      { get: (b) => (vers?.strategies?.[b.strategy_id]?.versions || []).length, label: "Versions", num: true }],
      bases.filter(Boolean).sort((a, b) => (a.letter || "Z").localeCompare(b.letter || "Z")), (b) => { location.hash = "strategies/" + b.strategy_id; }));
    const sel = bases.find((b) => b && b.strategy_id === arg);
    if (sel) {
      out.push(el("h2", {}, `${sel.letter || ""} ${sel.title}`), el("p", { class: "sub" }, sel.derivation || ""));
      out.push(kv(sel.params));
      out.push(el("h3", {}, "Versions"));
      out.push(table([{ key: "version", label: "Version" }, { key: "status", label: "Status", fmt: badge }, { key: "previous_version", label: "Previous" },
        { get: (v) => (v.rule_changes || []).map((c) => `${c.param} ${c.old}→${c.new}`).join("; ") || "baseline", label: "Rule changes" },
        { key: "experiment_id", label: "Experiment" }, { get: (v) => (v.gates_passed || []).length + "/8", label: "Gates" },
        { key: "approval_status", label: "Approval" }, { key: "reason", label: "Reason", fmt: (v) => short(v, 90) }],
        vers?.strategies?.[sel.strategy_id]?.versions || []));
    }
    out.push(el("h2", {}, "Rule registry"), el("p", { class: "sub" }, `${rules?.count ?? 0} rules extracted verbatim from the strategy Markdown. Type to filter (ID, text or category).`));
    const box = el("input", { type: "search", placeholder: "e.g. stale, funding, PLAT-8, never", size: 40, "aria-label": "Filter rules" });
    const holder = el("div", {});
    const tr = Object.fromEntries((trace?.rules || []).map((r) => [r.id, r]));
    const draw = () => {
      const q = box.value.trim().toLowerCase();
      const rows = (rules?.rules || []).filter((r) => !q || (r.id + " " + r.text + " " + (r.context || "") + " " + r.category).toLowerCase().includes(q)).slice(0, 200);
      holder.replaceChildren(table([{ key: "id", label: "ID" }, { key: "category", label: "Category" },
        { get: (r) => (r.context ? r.context + " → " : "") + r.text, label: "Rule (verbatim)", fmt: (v) => short(v, 160) },
        { get: (r) => (tr[r.id]?.implementation || []).length, label: "Code refs", num: true },
        { get: (r) => (tr[r.id]?.strategies || []).join(", "), label: "Strategies" },
        { get: (r) => (tr[r.id]?.experiments || []).length, label: "Experiments", num: true },
        { get: (r) => (tr[r.id]?.lessons || []).length, label: "Lessons", num: true }], rows,
        (r) => alert(`${r.id} (${r.source}:${r.line})\n\n${r.text}\n\nImplementation: ${(tr[r.id]?.implementation || []).join(", ") || "none cited"}\nLessons: ${(tr[r.id]?.lessons || []).join(", ") || "none"}`)));
    };
    box.addEventListener("input", draw); draw();
    if (trace) out.push(el("p", { class: "sub" }, "Traceability coverage: " + Object.entries(trace.coverage).map(([k, v]) => `${k.replaceAll("_", " ")} ${v}`).join(" · ")));
    out.push(box, holder);
    return out;
  },

  async learning() {
    const [ex, fa, le, bt] = await Promise.all([getJSON("memory/experiment_registry.json"), getJSON("memory/failure_database.json"),
      getJSON("memory/lessons.json"), getJSON("memory/backtest_history.json")]);
    const exps = ex?.experiments || [], fails = fa?.failures || [], les = le?.lessons || [];
    const out = [el("h1", {}, "AI learning centre"),
      el("p", { class: "sub" }, "Permanent research memory. Experiments are never deleted; every lesson cites the experiment that produced it and carries the constraint later cycles apply. The language model only proposes hypotheses; deterministic code runs and judges them.")];
    if (!exps.length && !fails.length) return out.concat(empty("No research cycle has run yet. Start the 'Research cycle' workflow (after collecting data)."));
    const by = (a, k) => a.reduce((o, x) => (o[x[k] ?? "–"] = (o[x[k] ?? "–"] || 0) + 1, o), {});
    out.push(el("div", { class: "grid" },
      tile("Experiments", String(exps.length), Object.entries(by(exps, "status")).map(([k, v]) => `${k} ${v}`).join(", ")),
      tile("Outcomes", Object.entries(by(exps.filter((e) => e.outcome), "outcome")).map(([k, v]) => `${k} ${v}`).join(", ") || "–", "improved / worse / no improvement / inconclusive"),
      tile("Failures", String(fails.length), Object.entries(by(fails, "validation_status")).map(([k, v]) => `${k} ${v}`).join(", ")),
      tile("Lessons", String(les.length), "influence later cycles"), tile("Backtests recorded", String((bt?.backtests || []).length), "with data provenance")));
    out.push(el("h2", {}, "Failures by category"));
    out.push(table([{ key: "k", label: "Category" }, { key: "v", label: "Count", num: true }], Object.entries(by(fails, "category")).sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ k, v }))));
    out.push(el("h2", {}, "Lessons"));
    out.push(table([{ key: "id", label: "ID" }, { key: "date", label: "Date" }, { key: "strategy", label: "Strategy" }, { key: "kind", label: "Kind", fmt: badge },
      { key: "statement", label: "Lesson" }, { key: "experiment_id", label: "Evidence" }, { get: (l) => l.constraint ? JSON.stringify(l.constraint) : "none", label: "Constraint", fmt: (v) => short(v, 80) }],
      les.slice().reverse()));
    out.push(el("h2", {}, "Experiments"));
    out.push(table([{ key: "id", label: "ID" }, { key: "created", label: "Created" }, { key: "strategy", label: "Strategy" }, { key: "type", label: "Type" },
      { get: (e) => (e.param_changes || []).map((c) => `${c.param} ${c.old}→${c.new}`).join("; ") || "–", label: "Change" },
      { key: "source", label: "Source" }, { key: "status", label: "Status", fmt: badge }, { key: "outcome", label: "Outcome", fmt: badge },
      { key: "decision", label: "Decision" }, { get: (e) => e.skip_reason || e.hypothesis, label: "Hypothesis / skip reason", fmt: (v) => short(v, 100) }],
      exps.slice().reverse()));
    out.push(el("h2", {}, "Failure database"));
    out.push(table([{ key: "id", label: "ID" }, { key: "date", label: "Date" }, { key: "strategy", label: "Strategy" }, { key: "category", label: "Category" },
      { key: "severity", label: "Severity" }, { key: "description", label: "Description" }, { key: "root_cause", label: "Root cause" },
      { key: "evidence", label: "Evidence", fmt: (v) => short(v, 90) }, { key: "corrective_action", label: "Corrective action", fmt: (v) => short(v, 80) },
      { key: "validation_status", label: "Status", fmt: badge }, { key: "recurrence_of", label: "Recurs" }], fails.slice().reverse().slice(0, 300)));
    const j = await fetch("data/memory/research_journal.md", { cache: "no-store" }).then((r) => r.ok ? r.text() : "").catch(() => "");
    out.push(el("h2", {}, "Research journal (latest)"), j ? el("pre", { class: "journal" }, j.slice(-12000)) : empty("No journal yet."));
    return out;
  },

  async reports() {
    const out = [el("h1", {}, "Reports"), el("p", { class: "sub" }, "Downloadable Markdown and CSV generated from saved records when this site was built.")];
    const files = MANIFEST.reports || [];
    if (!files.length) return out.concat(empty("No reports in this build. Run the 'Reports and dashboard' workflow."));
    out.push(el("ul", {}, files.map((f) => el("li", {}, el("a", { href: "data/reports/" + f, download: f }, f)))));
    const md = await fetch("data/reports/platform_report.md", { cache: "no-store" }).then((r) => r.ok ? r.text() : "").catch(() => "");
    if (md) out.push(el("h2", {}, "platform_report.md"), el("pre", { class: "journal" }, md));
    return out;
  },
});
