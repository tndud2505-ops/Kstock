from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class ResearchNormalizedItem:
    item_id: str
    item_kind: str
    title: str
    claim: str | None
    code: str | None
    corp_name: str | None
    source_tier: str
    published_at: str | None
    theme_id: str | None
    classification: str
    watch_only: bool
    source_name: str | None = None
    source_url: str | None = None
    collector_mode: str | None = None
    collected_at: str | None = None
    theme_name: str | None = None
    news_topic_id: str | None = None
    news_topic_name: str | None = None
    entity_match_method: str | None = None
    review_status: str | None = None
    mapping_method: str | None = None
    mapping_confidence: float | None = None
    review_required: bool = False
    promoted_at: str | None = None
    classified_at: str | None = None
    classifier_mode: str | None = None
    classification_rationale: str | None = None
    seen: bool = False
    hidden: bool = False
    matched_aliases: list[str] = field(default_factory=list)
    bridge_path: list[str] = field(default_factory=list)
    matched_company_aliases: list[str] = field(default_factory=list)
    bridge_upgrade_template: str | None = None
    bridge_upgrade_next_action: str | None = None
    bridge_seed_target: str | None = None
    bridge_seed_followup: str | None = None
    bridge_audit_scope: str | None = None
    bridge_scope_priority: str | None = None
    bridge_taxonomy_target: str | None = None
    bridge_code_rule: str | None = None
    mapping_audit_status: str | None = None
    mapping_audited_at: str | None = None
    affected_sector: str | None = None
    affected_industries: list[str] = field(default_factory=list)
    affected_sub_industries: list[str] = field(default_factory=list)
    affected_codes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
