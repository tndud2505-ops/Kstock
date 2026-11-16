"""Daily lead/lag replaces the recommendation RS slot, never order rules.

Legacy gap/correlation columns remain null: they must not be reinterpreted as
temporal inputs by an old slider, replay, or internal-weight search.
"""
from __future__ import annotations

from typing import Mapping

import pandas as pd

from domains.rs.grouping import resolve_rs_group_key
from domains.rs.rs_lead_lag_domain import compute_industry_lead_lag
from shared.models import RSGroupResult, RSItem, SymbolMeta
from shared.models.rs import LEAD_LAG_EVIDENCE_FIELDS, public_lead_lag_evidence
from shared.models.rs_lead_lag import RS_LEAD_LAG_SCHEMA_VERSION, RsLeadLagConfig


DAILY_LEAD_LAG_SCORE_VERSION = "industry-lead-lag-daily-role-max-v1"


def compute_daily_lead_lag_groups(
    price_map: Mapping[str, pd.DataFrame],
    meta_map: Mapping[str, SymbolMeta],
    *,
    as_of_date: object | None = None,
    config: RsLeadLagConfig | None = None,
    cache=None,
) -> list[RSGroupResult]:
    if cache is not None:
        return cache.compute(
            price_map, meta_map, as_of_date=as_of_date, config=config,
            version=DAILY_LEAD_LAG_SCORE_VERSION,
            calculate=lambda prices, metadata: compute_daily_lead_lag_groups(
                prices, metadata, as_of_date=as_of_date, config=config,
            ),
        )
    # Official industry is shared with the existing recommendation/replay lane.
    assignments = {
        code: (resolve_rs_group_key(meta_map.get(code) or SymbolMeta(code=code, name=code)),
               (meta_map.get(code) or SymbolMeta(code=code, name=code)).industry or code)
        for code in price_map
    }
    normalized = {}
    for code, frame in price_map.items():
        copied = frame.copy()
        copied["date"] = pd.to_datetime(copied["date"].astype(str), errors="coerce")
        normalized[code] = copied
    analysis = compute_industry_lead_lag(
        normalized, meta_map, assignments=assignments,
        as_of_date=as_of_date, config=config,
    )
    evidence_config = config or RsLeadLagConfig()
    evidence_cutoff = pd.to_datetime(as_of_date, errors="coerce") if as_of_date is not None else None
    results: list[RSGroupResult] = []
    for industry in analysis.industry_details:
        # Evidence is dated by this industry's actual calendar, so an unrelated
        # industry's extra session cannot change an otherwise reusable result.
        session_ends = []
        for member in industry.members:
            dates = normalized[member]["date"]
            if evidence_cutoff is not None and not pd.isna(evidence_cutoff):
                dates = dates[dates <= evidence_cutoff]
            last_session = dates.max()
            if not pd.isna(last_session):
                session_ends.append(last_session)
        evidence_as_of = max(session_ends).date().isoformat() if session_ends else None
        leaders = {leader.code: leader for leader in industry.leaders}
        followers = {row.code: row for row in industry.followers}
        pairs = {(pair.leader_code, pair.follower_code): pair for pair in industry.pairs}
        incoming = {code: [] for code in industry.members}
        for relation in industry.pairs:
            if relation.leader_code in leaders:
                incoming[relation.follower_code].append(relation)
        primary = industry.leaders[0] if industry.leaders else None
        items: list[RSItem] = []
        for code in industry.members:
            meta = meta_map.get(code) or SymbolMeta(code=code, name=code)
            leader = leaders.get(code)
            follower = followers.get(code)
            pair = pairs.get((follower.primary_leader_code, code)) if follower else None
            eligible_pairs = [
                relation for relation in incoming[code]
                if relation.relation_confirmed and relation.status in {"waiting", "reaction_start"}
            ]
            if eligible_pairs:
                pair = max(eligible_pairs, key=lambda relation: (
                    float(relation.follower_score or 0.0), relation.leader_code,
                ))
            leader_score = float(leader.leader_score or 0.0) if leader else 0.0
            follower_score = (
                float(pair.follower_score or 0.0)
                if pair and pair.relation_confirmed and pair.status in {"waiting", "reaction_start"}
                else 0.0
            )
            # One 0..100 score, not legacy RS + role bonuses; no double counting.
            score = max(leader_score, follower_score)
            is_leader = bool(leader and leader_score >= follower_score)
            reference_code = code if is_leader else (pair.leader_code if pair else None)
            reference_name = meta.name if is_leader else (pair.leader_name if pair else None)
            status = "leader" if is_leader else (
                pair.status if pair else (follower.status if follower else "relationship_unconfirmed")
            )
            items.append(RSItem(
                code=code, name=meta.name, group_key=industry.industry_key,
                leader_code=reference_code, leader_name=reference_name,
                rs_value=None, rs_gap=None, similarity=None, trend_score=None,
                total_score=round(score, 2), is_leader=is_leader,
                is_laggard_candidate=follower_score > 0,
                rs_scoring_version=DAILY_LEAD_LAG_SCORE_VERSION,
                lead_lag_status=status,
                lead_lag_days=pair.optimal_lag if pair else None,
                lead_lag_evidence=(
                    public_lead_lag_evidence({
                        **{key: getattr(pair, key, None) for key in LEAD_LAG_EVIDENCE_FIELDS},
                        "schema_version": RS_LEAD_LAG_SCHEMA_VERSION,
                        "as_of_date": evidence_as_of,
                        "correlation_lookback": evidence_config.correlation_lookback,
                        "stability_lookback": evidence_config.stability_lookback,
                        "event_car_sessions": evidence_config.event_car_sessions,
                        "positive_event_count": (
                            sum(car > 0 for car in pair.event_cars_3d)
                            if getattr(pair, "event_cars_3d", None) is not None else None
                        ),
                        "leader_role_score": leader_score,
                        "follower_role_score": follower_score,
                    })
                    if pair is not None and not is_leader else None
                ),
                notes=[DAILY_LEAD_LAG_SCORE_VERSION, status],
            ))
        results.append(RSGroupResult(
            group_key=industry.industry_key,
            leader_code=primary.code if primary else None,
            leader_name=primary.name if primary else None,
            items=items, notes=[DAILY_LEAD_LAG_SCORE_VERSION, analysis.status],
        ))
    return results


def point_in_time_daily_scores(price_map, meta_map, *, target_sessions=None, cache_dir=None, cache_stats=None):
    """Refit from each close's prefix; never reuse today's relation in the past."""
    from domains.rs.daily_lead_lag_cache import DailyLeadLagCache

    cache = DailyLeadLagCache(cache_dir) if cache_dir is not None else None
    normalized = {}
    sessions = set()
    for code, frame in price_map.items():
        copied = frame.copy()
        copied["date"] = pd.to_datetime(copied["date"].astype(str), errors="coerce")
        copied = copied.dropna(subset=["date"]).sort_values("date")
        normalized[code] = copied
        sessions.update(copied["date"].dt.strftime("%Y%m%d"))
    result = {code: {} for code in price_map}
    requested = sessions if target_sessions is None else sessions.intersection(target_sessions)
    for session in sorted(requested):
        cutoff = pd.Timestamp(session)
        available = {
            code: frame.loc[frame["date"] <= cutoff]
            for code, frame in normalized.items()
            if (frame["date"] == cutoff).any()
        }
        for group in compute_daily_lead_lag_groups(available, meta_map, as_of_date=cutoff, cache=cache):
            for item in group.items:
                result[item.code][session] = {
                    "score": item.total_score,
                    "status": item.lead_lag_status,
                    "rs_gap": None,
                    "similarity": None,
                }
    if cache_stats is not None and cache is not None:
        cache_stats.update(cache.stats)
    return result
