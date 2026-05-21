# Autonomous Review Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Strengthen the post-market KIWOM review automation with persistent state, structured document generation, cleanup tracking, and safer autonomous preset tuning boundaries.

**Architecture:** Keep the implementation file-based and documentation-led. The automation prompt remains the execution entrypoint, while the protocol and state files define the agent's run loop, memory contract, and safety boundaries.

**Tech Stack:** Markdown docs, JSON state, Codex automations

---

### Task 1: Add the agent state contract

**Files:**
- Create: `C:\DeVelop\KIWOM\docs\strategy_memory\agent_state.json`
- Modify: `C:\DeVelop\KIWOM\docs\strategy_memory\README.md`

- [ ] Define the persistent JSON shape for cross-day memory.
- [ ] Document what each field means and how the review agent should update it.

### Task 2: Strengthen the protocol

**Files:**
- Modify: `C:\DeVelop\KIWOM\docs\process\AUTONOMOUS_REVIEW_AGENT_PROTOCOL.md`

- [ ] Add an explicit run loop.
- [ ] Add state loading and persistence rules.
- [ ] Add document discovery rules.
- [ ] Clarify what the agent may edit directly versus only recommend.

### Task 3: Add structured templates

**Files:**
- Create: `C:\DeVelop\KIWOM\docs\strategy_reviews\TEMPLATE.md`
- Modify: `C:\DeVelop\KIWOM\docs\strategy_reviews\README.md`
- Modify: `C:\DeVelop\KIWOM\docs\cleanup_candidates\README.md`

- [ ] Add a stable daily review template.
- [ ] Explain naming and update expectations.
- [ ] Clarify that cleanup candidates are a queue, not an auto-delete list.

### Task 4: Improve durable memory docs

**Files:**
- Modify: `C:\DeVelop\KIWOM\docs\strategy_memory\strategy_memory.md`
- Modify: `C:\DeVelop\KIWOM\docs\strategy_memory\preset_change_log.md`
- Modify: `C:\DeVelop\KIWOM\docs\cleanup_candidates\cleanup_candidates.md`

- [ ] Replace placeholder-only content with agent-friendly sections.
- [ ] Add lightweight templates for repeated usage.
- [ ] Make the docs ready for autonomous incremental updates.

### Task 5: Update the automation prompt

**Files:**
- Modify automation: `kiwom-trading-day-audit-summary`

- [ ] Require reading `agent_state.json`.
- [ ] Require following the protocol run loop.
- [ ] Require writing next-session watch items and cleanup candidates.
- [ ] Preserve the safe edit boundary around `shared/config/presets.py`.

### Task 6: Verify the contract

**Files:**
- Verify all files above

- [ ] Confirm the new docs exist and read coherently.
- [ ] Confirm the automation prompt reflects the new stateful behavior.
- [ ] Confirm no forbidden code paths were changed.

### Task 7: Add Voyager-inspired learning structure

**Files:**
- Create: `C:\DeVelop\KIWOM\docs\strategy_memory\review_curriculum.md`
- Create: `C:\DeVelop\KIWOM\docs\strategy_memory\strategy_skill_library.md`
- Modify: `C:\DeVelop\KIWOM\docs\process\AUTONOMOUS_REVIEW_AGENT_PROTOCOL.md`
- Modify: `C:\DeVelop\KIWOM\docs\strategy_memory\agent_state.json`
- Modify: `C:\DeVelop\KIWOM\docs\strategy_reviews\TEMPLATE.md`

- [ ] Add review curriculum tracking.
- [ ] Add reusable strategy review skills.
- [ ] Add critic verification fields.
- [ ] Update automation prompt so the daily agent uses these structures.
