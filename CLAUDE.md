# Project rules

This is a cryptocurrency-only research, backtesting and paper-trading platform. Architecture: `docs/ARCHITECTURE.md`.
Exception approved by the owner: `polymarket/` studies Polymarket prediction markets, research and paper trading only. Keep it separate from the crypto strategies.

Authoritative strategy specs live in `strategies/` and must be read before changing either strategy. Their crypto mapping is `strategies/CRYPTO_ADAPTATION.md`.
Never edit, simplify or merge the two `*_STRATEGY.md` originals except via a documented, justified research revision.
Keep the strategies separate: `statarb/` implements `strategies/STATISTICAL_ARBITRAGE_STRATEGY.md`; `xarb/` implements `strategies/CROSS_EXCHANGE_ARBITRAGE_STRATEGY.md`.
Companion notes: `strategies/*_RESEARCH_NOTES.md`.
Platform spec (strategies A–F, detection, validation, learning, versions): `strategies/PLATFORM_REQUIREMENTS_SPEC.md`, verbatim owner text, same edit rule as the originals.
Rule IDs come from `knowledge/rules.py`; regenerate `knowledge/rules.json` only when a source document changes. Cite implemented rule IDs in a module's `rules:` docstring line.
Baselines in `knowledge/baselines/` are hash-locked (`LOCK.json`); never edit them or the lock, except via `python -m knowledge.baseline --revise --reason ...` on the owner's instruction.
`research/*.json|md` is append-only learning memory written only by the research-cycle workflow; never delete experiments, failures or lessons. Learning docs: `docs/AI_LEARNING_SYSTEM.md`.
Active forward tests, each with its own ledger starting at 1000 (see `docs/FORWARD_TEST.md`): `strategies/CONSENSUS_MOMENTUM_V6_STRATEGY.md`, `strategies/S76_KELTNER_VOLUME_REGIME_STRATEGY.md`, `strategies/S77_DONCHIAN_VR_REGIME_STRATEGY.md`. Re-read each before every daily check; their Pine code is authoritative.

Research and paper trading only. Never add:
- real orders, private endpoints, credentials, withdrawals or transfers, or a live-trading switch (guarded by `tests/test_platform.py::test_no_live_trading_code_paths`);
- scheduled or 24/7 workflows;
- secrets in workflows other than the optional `ANTHROPIC_API_KEY` in `research-cycle.yml`;
- paid dependencies (no CCXT Pro);
- fabricated data or results.

Net profit is always computed after all costs. Backtests must stay causal.
The normal test suite must not need network access: `python -m pytest -q tests`.
