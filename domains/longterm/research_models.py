from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


SourceTier = Literal[
    "official",
    "semi_official",
    "government",
    "exchange",
    "disclosure",
    "major_news",
    "other",
]

SourceClass = Literal[
    "official_policy",
    "official_contract",
    "issuer_event",
    "sector_news",
    "rumor_watch",
]

ThemeType = Literal[
    "none",
    "structural_theme",
    "official_policy_theme",
    "contract_order_theme",
    "earnings_revision_theme",
    "supply_chain_theme",
    "news_watch_theme",
    "political_watch_theme",
    "rumor_theme",
    "data_insufficient",
]

MappingTier = Literal[
    "direct_beneficiary",
    "value_chain_beneficiary",
    "reference_only",
]


@dataclass(frozen=True)
class ResearchEvidence:
    claim: str
    source_url: str
    source_tier: SourceTier | str
    published_at: str | None
    evidence_id: str = ""
    source_name: str = ""
    source_domain: str = ""
    title: str = ""
    summary: str = ""
    corp_name: str = ""
    affected_sector: str | None = None
    affected_industries: list[str] = field(default_factory=list)
    affected_sub_industries: list[str] = field(default_factory=list)
    affected_themes: list[str] = field(default_factory=list)
    affected_codes: list[str] = field(default_factory=list)
    confidence: float = 0.0
    score_eligible: bool | None = None
    source_eligible: bool | None = None
    source_class: SourceClass | str = ""
    theme_id: str = ""
    theme_name: str = ""
    theme_type: ThemeType | str = "none"
    news_topic_id: str = ""
    news_topic_name: str = ""
    matched_aliases: list[str] = field(default_factory=list)
    bridge_path: list[str] = field(default_factory=list)
    entity_match_method: str = ""
    matched_company_aliases: list[str] = field(default_factory=list)
    bridge_upgrade_template: str = ""
    bridge_upgrade_next_action: str = ""
    bridge_seed_target: str = ""
    bridge_seed_followup: str = ""
    bridge_audit_scope: str = ""
    bridge_scope_priority: str = ""
    bridge_taxonomy_target: str = ""
    bridge_code_rule: str = ""
    mapping_audit_status: str = ""
    mapping_audited_at: str | None = None
    mapping_tier: MappingTier | str = ""
    reference_codes: list[str] = field(default_factory=list)
    watch_reason: str = ""
    research_note: str = ""
