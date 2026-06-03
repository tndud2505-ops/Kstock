# Long-Term Official Evidence Collection Phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a read-only official-evidence collection path for the long-term research board without touching trading, broker, gateway, or autotrade behavior.

**Architecture:** Keep the current manual-first long-term board as the canonical score input. Add a separate collector module that normalizes optional external official-source results into the same evidence schema and writes review candidates to `output/`, not `config/`. Use optional imports and API-key gating so missing dependencies never break the existing board or tests.

**Tech Stack:** Python standard library, existing `domains/longterm` services and models, `unittest`, optional `OpenDartReader` compatibility.

---

### Task 1: Collector contract and normalization tests

**Files:**
- Create: `tests/test_longterm_collection_contract.py`
- Create: `domains/longterm/research_collection_application.py`

- [ ] Write failing tests for normalized collector payloads, missing-api-key skip behavior, and research-only safety flags.
- [ ] Run the new test file and confirm the failure is from missing collection helpers.
- [ ] Implement minimal collector dataclasses/helpers to make the tests pass.
- [ ] Re-run the new test file and keep the contract green.

### Task 2: OpenDART phase-1 collector

**Files:**
- Modify: `domains/longterm/research_collection_application.py`
- Test: `tests/test_longterm_collection_contract.py`

- [ ] Add an optional-import OpenDART collector with injected fetcher support for tests.
- [ ] Normalize disclosure rows into long-term evidence candidates only when stock-code mapping exists, defaulting ambiguous items to watch/manual-review-friendly fields.
- [ ] Re-run the new collector tests and keep existing long-term evidence behavior unchanged.

### Task 3: Read-only collection script and docs

**Files:**
- Create: `scripts/collect_longterm_official_evidence.py`
- Modify: `docs/strategy_memory/STRATEGY_CATALOG.md`
- Modify: `docs/daily_history/2026-05-28.md`

- [ ] Add a script that reads the current board cache, runs the phase-1 collector, and writes a schema-versioned payload to `output/longterm_official_evidence_candidates.json`.
- [ ] Document that the script is research-only, paper-only, and does not overwrite `config/longterm_research_evidence.json`.
- [ ] Run targeted tests plus the new script help command.
