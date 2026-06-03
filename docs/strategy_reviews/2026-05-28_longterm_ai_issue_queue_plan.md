# Long-Term AI Issue Queue Plan

## Conclusion

The weekly issue intake is now split into:

- `queue intake`
- `AI draft classification`
- `operator approval`
- `board refresh promotion`

This keeps new themes flexible without letting raw search/news results flow straight into score input.

## Runtime Shape

- Queue store: `cache/longterm_issue_queue.json`
- Read queue: `GET /api/longterm/issues`
- Upsert raw weekly items: `POST /api/longterm/issues/upsert`
- Collect rule-based weekly items: `POST /api/longterm/issues/collect`
- Run AI classification: `POST /api/longterm/issues/classify`
- Promote approved items into board refresh: `POST /api/longterm/issues/promote`

Every classified row stays `review_status=ai_draft` until an operator approves it.

## Input Contract

Each issue row can carry:

- `issue_id`
- `title`
- `claim`
- `summary`
- `source_name`
- `source_url`
- `source_tier`
- `published_at`
- `affected_sector`
- `affected_industries`
- `affected_sub_industries`
- `affected_themes`
- `affected_codes`
- `reference_codes`

The queue normalizer accepts either a string or a list for the `affected_*` and `reference_codes` fields.

## AI Classification Contract

The classifier returns:

- `source_class`
- `mapping_tier`
- `theme_id`
- `theme_name`
- `theme_type`
- `affected_sector`
- `affected_industries`
- `affected_sub_industries`
- `affected_themes`
- `affected_codes`
- `reference_codes`
- `confidence`
- `watch_reason`
- `research_note`
- `rationale`

Allowed `source_class` values come from `config/longterm_issue_classification_policy.json`:

- `official_policy`
- `official_contract`
- `issuer_event`
- `sector_news`
- `rumor_watch`

Allowed `mapping_tier` values:

- `direct_beneficiary`
- `value_chain_beneficiary`
- `reference_only`

## Model Modes

Recommended default is `LLM off`.

- collector: rule-based
- classifier: local `heuristic`
- promotion: operator-approved only

Default classification mode is local `heuristic`.

Optional LLM mode is `openai_compatible`. It is controlled by environment variables:

- `KIWOM_LONGTERM_ISSUE_LLM_MODE=openai_compatible`
- `KIWOM_LONGTERM_ISSUE_LLM_MODEL`
- `KIWOM_LONGTERM_ISSUE_LLM_BASE_URL`
- `KIWOM_LONGTERM_ISSUE_LLM_API_KEY`
- `KIWOM_LONGTERM_ISSUE_LLM_TIMEOUT_SEC`

Implementation note:

- the code uses an OpenAI-compatible `POST /chat/completions` call
- the model is constrained to JSON-only output
- heuristic output is always used as fallback
- LLM output can override fields, but still stays `ai_draft`

This means the model can speed up weekly classification, but it cannot bypass the research-only gate.

## Recommended Operator Flow

1. Paste weekly search/news/disclosure results into `POST /api/longterm/issues/upsert`
2. Run `POST /api/longterm/issues/classify`
3. Review `source_class`, `mapping_tier`, `theme_id`, `affected_codes`, `reference_codes`
4. Approve selected rows and call `POST /api/longterm/issues/promote`
5. Re-check long-term board and theme map

## Weekly Automation

The default automation path is:

- Python run-once: `scripts/run_longterm_issue_weekly_sync.py`
- Windows task registration: `scripts/register_longterm_issue_weekly_task.ps1`

Default schedule:

- every Wednesday
- `18:10` KST

Example manual run:

```powershell
$env:PYTHONIOENCODING='utf-8'
.\.venv\Scripts\python.exe .\scripts\run_longterm_issue_weekly_sync.py --force
```

Example registration:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\register_longterm_issue_weekly_task.ps1
```

## Promotion Rules

- `sector_news` and `rumor_watch` should usually stay watch-only
- `value_chain_beneficiary` and `reference_only` can be promoted into the board for traceability, but they should not become score-input ready automatically
- only `direct_beneficiary` rows with taxonomy readiness and `12m` daily-cache readiness can move toward score-input review

## Why This Is Safer

- raw search results do not directly touch live trading
- AI can classify faster than manual tagging
- operator approval is still required before board promotion
- the board keeps a single merged evidence set instead of ad-hoc weekly notes
