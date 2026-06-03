# Autonomous Review Agent Design

**Date:** 2026-05-19

## Goal

Strengthen the KIWOM post-market review agent so it behaves more like a safe,
domain-specific autonomous agent: it should maintain persistent state across
runs, accumulate strategy learning, generate structured review documents,
organize document cleanup candidates, and make tightly bounded strategy preset
updates without touching core trading execution code.

## Scope

This design covers:

- persistent agent memory for cross-day continuity
- structured daily review output
- durable strategy memory updates
- cleanup candidate tracking
- safe preset-tuning autonomy
- automation prompt updates

This design does not cover:

- autonomous edits to execution, broker, risk, or order-routing code
- automatic deletion of existing repo documents
- autonomous strategy rewrites outside `shared/config/presets.py`

## Current Context

The repo already contains:

- post-market review automation
- review protocol documentation
- strategy memory and cleanup candidate documents

The missing pieces are:

- an explicit persistent agent state model
- a repeatable run loop with state transitions
- stronger workspace/document discovery rules
- a clearer contract for when the agent should learn, propose, or modify

## Recommended Approach

Use a narrow, file-based autonomous loop rather than a general-purpose agent
platform.

The agent should:

1. load prior state from a small JSON file
2. inspect trading evidence and relevant docs
3. create or update a daily review using a stable template
4. promote repeated patterns into durable memory
5. track stale or duplicate documents as cleanup candidates
6. apply safe preset-only changes if evidence crosses the threshold
7. persist the updated state for the next run

This preserves the useful parts of AutoGPT-style continuity while keeping
authority local, inspectable, and reversible.

## Confirmed AutoGPT Reference Points

After direct repository inspection, the relevant AutoGPT patterns are:

- block-based workflows with defined inputs and outputs
- persistent key-value memory scoped within an agent or across agents
- execution context identifiers for graph and node runs
- human-in-the-loop review blocks for approval boundaries
- tool and block permission filtering using allow and deny semantics
- workspace file separation between durable workspace storage and temporary
  execution files

The KIWOM review agent adapts these ideas into a smaller file-based system
instead of adopting the full AutoGPT platform.

## Confirmed Voyager Reference Points

After direct repository inspection, the relevant Voyager patterns are:

- `Voyager.learn()` repeatedly proposes a task, rolls out attempts, evaluates
  success, records events, and updates completed or failed task lists.
- `CurriculumAgent` maintains completed tasks, failed tasks, warm-up behavior,
  task decomposition, and a QA cache.
- `SkillManager` stores reusable executable skills, generates short
  descriptions, and retrieves relevant skills from a vector database.
- `ActionAgent` carries prior code, execution errors, chat logs, task context,
  and critique into the next attempt.
- `CriticAgent` evaluates whether the task succeeded and returns critique when
  it failed.
- `EventRecorder` persists event history so learning can resume from a
  checkpoint.

The KIWOM review agent adapts these into:

- review curriculum tasks
- reusable strategy review skills
- critic verification sections
- compact state checkpoints
- completed and failed review task tracking

## Agent State Model

Add `docs/strategy_memory/agent_state.json` as the persistent state contract.

The state should track:

- `agent_name`
- `last_completed_review_date`
- `last_run_status`
- `review_run_count`
- `recent_focus_topics`
- `active_review_task`
- `completed_review_tasks`
- `failed_review_tasks`
- `open_hypotheses`
- `reusable_review_skills_used`
- `qa_cache_topics`
- `watch_items_for_next_session`
- `pending_cleanup_paths`
- `recent_preset_adjustments`
- `recent_run_ledger`
- `critic_verification`
- `last_review_path`
- `last_memory_update_date`

The state file is intentionally small. It is not a full event store. It exists
to help the agent remember what it learned recently and what it should inspect
again next time.

## Review Loop

Each run should follow these phases:

1. Workspace discovery
2. Evidence ingestion
3. State comparison
4. Daily review generation
5. Durable memory promotion
6. Cleanup candidate refresh
7. Safe preset change decision
8. State persistence
9. Next-session watchlist creation

## Document Layout

Keep the current docs layout and add only minimal structure:

- `docs/strategy_reviews/README.md`
- `docs/strategy_reviews/TEMPLATE.md`
- `docs/strategy_memory/strategy_memory.md`
- `docs/strategy_memory/preset_change_log.md`
- `docs/strategy_memory/agent_state.json`
- `docs/cleanup_candidates/cleanup_candidates.md`

## Safety Model

Allowed autonomous edits:

- `docs/strategy_reviews/*`
- `docs/strategy_memory/*`
- `docs/cleanup_candidates/*`
- `shared/config/presets.py`

Forbidden autonomous edits:

- `domains/execution/**`
- `domains/risk/**`
- `domains/position/**`
- broker/account sync code
- API orchestration code

If the agent finds a problem outside the allowed scope, it should document:

- what the issue is
- where it appears
- what evidence supports it
- what human-reviewed code change is recommended

## Automation Prompt Changes

The automation prompt should be updated to:

- read `agent_state.json` before making decisions
- follow the explicit run loop
- use the review template structure
- write back next-session watch items
- distinguish between:
  - document updates
  - preset edits
  - code-level recommendations

## Success Criteria

The strengthened agent is successful if it:

- produces consistent daily review docs
- accumulates non-trivial cross-day learning
- leaves an inspectable record of cleanup recommendations
- maintains persistent focus across trading days
- changes only safe preset settings autonomously
- avoids touching live trading engine code
