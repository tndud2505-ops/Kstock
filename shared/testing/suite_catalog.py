from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from pathlib import Path


SUITE_NAMES = ("safety", "strategy", "contract", "ui", "ops", "tooling", "slow")

# Task bundles reuse existing evidence; they are not new markers or live gates.
FOCUSED_TEST_BUNDLES = {
    "entry-evidence": (
        "tests/test_entry_evidence_contract.py",
        "tests/test_entry_performance.py",
        "tests/test_longterm_entry_risk.py",
        "tests/test_longterm_entry_evidence_basis.py",
        "tests/test_holding_entry_evidence.py",
        "tests/test_longterm_engine_contract.py",
        "tests/test_intraday_execution_strategy.py",
        "tests/test_adaptive_risk_and_execution.py",
        "tests/test_rest_execution_service_pilot_contract.py",
        "tests/test_kiwoom_rest_execution_factory.py",
        "tests/test_kiwoom_rest_execution_adapter.py",
        "tests/test_gateway_order_idempotency.py",
        "tests/test_gateway_execution_reconciliation.py",
        "tests/test_kiwoom_session_port.py",
        "tests/test_kiwoom_gateway_client.py",
        "tests/test_strategy_instance_ledger.py",
        "tests/test_longterm_api_contract.py",
        "tests/test_gateway_strategy_contract.py",
        "tests/test_live_holdings_sync.py",
        "tests/test_kiwoom_rest_client.py",
        "tests/test_entry_evidence_scheduler.py",
        "tests/test_public_static_release_receipt.py",
        "tests/test_chart_live_strategy.py",
        "tests/test_preclose_outcome_service.py",
        "tests/test_aws_deploy_harness_contract.py",
    ),
    "chart-history": (
        "tests/test_public_five_year_history.py",
        "tests/test_kiwoom_rest_client.py",
        "tests/test_public_static_release_receipt.py",
        "tests/test_linux_autotrade_scheduler.py",
        "tests/test_linux_morning_pipeline.py",
        "tests/test_chart_analysis_precompute.py",
        "tests/test_public_search_history.py",
        "tests/test_rs_lead_lag.py",
    ),
    "leadlag": (
        "tests/test_daily_lead_lag_score.py",
        "tests/test_daily_lead_lag_cache.py",
        "tests/test_shortterm_simulation_service.py",
        "tests/test_public_api_contract.py",
        "tests/test_public_static_export_contract.py",
        "tests/test_build_partitioned_shortterm_feature_tape.py",
        "tests/test_partitioned_shortterm_evaluator.py",
        "tests/test_account_ledger_replay.py",
        "tests/test_daily_buy_budget_policy.py",
        "tests/test_runtime_parameter_profile.py",
    ),
}

_PRIMARY_SUITE_STEMS = {
    "safety": {
        "test_entry_evidence_contract",
        "test_entry_evidence_scheduler",
        "test_longterm_entry_risk",
        "test_longterm_entry_evidence_basis",
        "test_holding_entry_evidence",
        "test_account_sellable_safety_contract",
        "test_account_service_strict_query_errors",
        "test_active_universe",
        "test_adaptive_risk_and_execution",
        "test_autotrade_start_scan_refresh",
        "test_autotrade_state_snapshot_refresh",
        "test_daily_buy_budget_policy",
        "test_gateway_execution_reconciliation",
        "test_gateway_order_idempotency",
        "test_gateway_order_result_mapping",
        "test_gateway_order_safety",
        "test_gateway_strategy_contract",
        "test_intraday_execution_strategy",
        "test_kiwoom_gateway_client",
        "test_kiwoom_rest_execution_adapter",
        "test_kiwoom_rest_execution_factory",
        "test_kiwoom_session_gateway_process",
        "test_live_holdings_sync",
        "test_morning_pending_order_reconcile_contract",
        "test_pending_group_exposure",
        "test_pre_live_full_verification",
        "test_real_order_cancel_workflow",
        "test_real_sell_safety",
        "test_regime_deployment_policy",
        "test_rest_execution_service_pilot_contract",
        "test_rest_live_pilot_arm_store",
        "test_rest_live_pilot_policy",
        "test_runtime_parameter_profile",
        "test_runtime_risk_execution_application",
        "test_run_chart_validation",
        "test_strategy_instance_ledger",
        "test_strategy_paper_engine",
        "test_chart_live_strategy",
        "test_symbol_exclusion_policy",
        "test_today_real_trade_check",
        "test_tomorrow_automation_go_no_go",
    },
    "strategy": {
        "test_entry_performance",
        "test_paper_50m_evaluation",
        "test_anomaly_scoring_policy",
        "test_autotrade_context_contract",
        "test_autotrade_operator_metrics",
        "test_autotrade_recommendation_weights",
        "test_candidate_score_deployment_profile",
        "test_chart_condition_classification",
        "test_context_live_watch_set",
        "test_contextual_weakening_filter",
        "test_event_classification_rules",
        "test_execution_cost_learning",
        "test_operator_parameter_canary",
        "test_run_internal_parameter_canary",
        "test_live_group_runtime_overlay",
        "test_longterm_engine_contract",
        "test_longterm_issue_classifier",
        "test_longterm_issue_collector",
        "test_longterm_issue_weekly_sync",
        "test_longterm_manual_group_lock",
        "test_longterm_parameter_policy",
        "test_longterm_research_strategy",
        "test_longterm_review_snapshot_pit_contract",
        "test_longterm_shared_grouping_domain",
        "test_longterm_state_cycle_contract",
        "test_market_context_review",
        "test_preclose_current_price_rerank_contract",
        "test_preclose_intraday_scan",
        "test_preclose_outcome_service",
        "test_price_features_standard_atr",
        "test_premarket_parameter_policy",
        "test_rs_recommendation_alignment",
        "test_rs_lead_lag",
        "test_daily_lead_lag_score",
        "test_daily_lead_lag_cache",
        "test_scan_service_foreign_avg_bridge",
        "test_scoring_parameter_effectiveness",
        "test_shortterm_simulation_service",
        "test_simulate_chart_regime",
        "test_strategy_replay_harness",
        "test_trade_plan_logic",
    },
    "contract": {
        "test_chart_analysis_precompute",
        "test_public_search_history",
        "test_anomaly_point_in_time_archive",
        "test_anomaly_snapshot_builder",
        "test_api_server_proxy_contract",
        "test_api_server_runtime_signature",
        "test_context_field_contracts",
        "test_daily_cache_incremental_refresh",
        "test_event_store_concurrency",
        "test_json_store_resilience",
        "test_kiwoom_client_batch_quotes",
        "test_kiwoom_client_foreign_buy_avg",
        "test_kiwoom_client_login_detection",
        "test_kiwoom_client_message_pump",
        "test_kiwoom_rest_client",
        "test_kiwoom_session_port",
        "test_longterm_api_contract",
        "test_longterm_collection_contract",
        "test_common_universe_reference_contract",
        "test_operator_api_boundary_contract",
        "test_public_anomaly_contract",
        "test_public_api_contract",
        "test_public_parameter_defaults_contract",
        "test_public_parameter_settings_single_owner",
        "test_public_rs_leader_metadata_enrichment",
        "test_shortterm_internal_parameter_shadow",
        "test_shortterm_internal_walkforward_shadow",
        "test_shortterm_feature_tape",
        "test_shortterm_feature_tape_pipeline",
        "test_build_partitioned_shortterm_feature_tape",
        "test_collect_shadow_universe_sources",
        "test_partitioned_shortterm_evaluator",
        "test_partitioned_internal_parameter_shadow",
        "test_partitioned_research_pipeline",
        "test_shadow_universe",
        "test_public_static_release_receipt",
        "test_public_five_year_history",
        "test_public_static_export_contract",
        "test_public_stock_disclosures",
        "test_public_company_fundamentals",
        "test_public_company_financials",
        "test_public_stock_disclosures_pipeline",
        "test_recommendation_query_cache",
        "test_research_shared_contract",
        "test_rest_read_path_contract",
        "test_rest_web_shell_account_contract",
        "test_shortterm_universe_template",
        "test_snapshot_store_merge",
        "test_strategy_parameter_evidence_adapters",
        "test_tradable_core_universe",
    },
    "ui": {
        "test_anomaly_budget_ui_contract",
        "test_chart_annotations_contract",
        "test_industry_return_spacing_contract",
        "test_longterm_anomaly_mobile_css_contract",
        "test_operator_ui_copy_contract",
        "test_mobile_touch_css_contract",
        "test_public_mobile_scanner_state_contract",
        "test_public_manual_guide_contract",
        "test_public_adfit_score_cleanup_contract",
        "test_public_mobile_list_release_contract",
        "test_public_route_shell_contract",
        "test_public_web_scaffold_contract",
        "test_stock_price_chart_interaction_contract",
        "test_simulation_rs_mobile_ui_contract",
        "test_shared_public_ui_contract",
        "test_web_surface_split_contract",
    },
    "ops": {
        "test_configure_aws_docker_dns",
        "test_partitioned_live_scan",
        "test_partitioned_live_daily_refresh",
        "test_api_external_gateway_startup",
        "test_api_rest_execution_startup",
        "test_aws_deploy_harness_contract",
        "test_enrich_private_handoff_history",
        "test_aws_release_handoff",
        "test_aws_source_handoff_contract",
        "test_retire_public_research_service",
        "test_gateway_launch_scripts",
        "test_kstock_service_installer_contract",
        "test_linux_autotrade_day_cycle",
        "test_linux_autotrade_scheduler",
        "test_linux_kstock_runtime_audit",
        "test_linux_morning_pipeline",
        "test_scheduled_public_source",
        "test_linux_pipeline_health",
        "test_linux_trading_scheduler",
        "test_weekly_search_catchup",
        "test_live_deploy_control",
        "test_longterm_close_refresh_script",
        "test_longterm_issue_weekly_sync_script",
        "test_manage_kiwoom_credentials",
        "test_market_data_lifecycle",
        "test_morning_opening_chain_contract",
        "test_public_gateway_refresh_contract",
        "test_public_deploy_fast_gate_contract",
        "test_public_publication_receipt",
        "test_public_partial_release_policy",
        "test_public_rest_refresh_contract",
        "test_public_feature_tape_handoff",
        "test_public_runtime_launch_contract",
        "test_public_ui_release",
        "test_production_source_guard_stat_contract",
        "test_prune_kstock_docker_artifacts",
        "test_prune_kstock_deploy_backups",
        "test_public_browser_sidecar",
        "test_order_store_infra",
        "test_real_scan_script",
        "test_repo_bootstrap_contract",
        "test_trading_api_auth_health",
        "test_rest_live_pilot_arm_cli_contract",
        "test_rest_live_pilot_launch_contract",
        "test_rest_morning_pipeline",
        "test_strategy_runtime_restart_contract",
        "test_summarize_linux_kstock_audit",
    },
    "tooling": {
        "test_account_ledger_replay",
        "test_build_trading_parameter_harness_input",
        "test_code_graph_index",
        "test_encoding_guard",
        "test_review_longterm_strategy_status",
        "test_strategy_fixture_builder",
        "test_strategy_parameter_effectiveness_audit",
        "test_strategy_parameter_evaluation_harness",
        "test_strategy_parameter_profile_search",
        "test_strategy_parameter_promotion_policy",
        "test_strategy_parameter_research_journal",
        "test_strategy_replay_report",
        "test_strategy_report_compare",
        "test_suite_catalog",
        "test_wiki_code_rag_scenario_runner",
        "test_wiki_seeded_code_graph_rag",
        "test_workbench_scripts",
    },
}

_PRIMARY_SUITE_BY_STEM = {
    stem: suite
    for suite, stems in _PRIMARY_SUITE_STEMS.items()
    for stem in stems
}

# Keep this list evidence-based. A broad file is not slow merely because it has
# many tests; add a file only after a local timing shows material process or
# graph-index cost.
_SLOW_TEST_STEMS = {
    "test_code_graph_index",
    "test_gateway_launch_scripts",
    "test_live_holdings_sync",
    "test_public_static_export_contract",
    "test_strategy_replay_harness",
    "test_strategy_runtime_restart_contract",
    "test_wiki_code_rag_scenario_runner",
    "test_wiki_seeded_code_graph_rag",
    "test_workbench_scripts",
}

# The everyday suite is intentionally explicit. Adding every new fast test to
# this list is a conscious choice rather than an accidental expansion.
QUICK_TEST_FILES = (
    "tests/test_account_sellable_safety_contract.py",
    "tests/test_account_service_strict_query_errors.py",
    "tests/test_api_server_proxy_contract.py",
    "tests/test_autotrade_state_snapshot_refresh.py",
    "tests/test_context_field_contracts.py",
    "tests/test_contextual_weakening_filter.py",
    "tests/test_daily_buy_budget_policy.py",
    "tests/test_event_store_concurrency.py",
    "tests/test_gateway_order_idempotency.py",
    "tests/test_gateway_order_result_mapping.py",
    "tests/test_gateway_order_safety.py",
    "tests/test_json_store_resilience.py",
    "tests/test_kiwoom_session_port.py",
    "tests/test_pending_group_exposure.py",
    "tests/test_real_sell_safety.py",
    "tests/test_rest_live_pilot_policy.py",
    "tests/test_snapshot_store_merge.py",
    "tests/test_symbol_exclusion_policy.py",
    "tests/test_tradable_core_universe.py",
    "tests/test_trade_plan_logic.py",
)


def classify_test_stem(stem: str) -> frozenset[str]:
    primary_suite = _PRIMARY_SUITE_BY_STEM.get(stem)
    markers = {primary_suite} if primary_suite else set()
    if stem in _SLOW_TEST_STEMS:
        markers.add("slow")
    return frozenset(markers)


def classify_test_item(stem: str, test_name: str) -> frozenset[str]:
    markers = set(classify_test_stem(stem))
    if stem == "test_public_web_scaffold_contract" and test_name.startswith("test_static_"):
        markers.discard("ui")
        markers.add("ops")
    return frozenset(markers)


def primary_suite_catalog_errors(test_stems: Iterable[str]) -> tuple[str, ...]:
    listed_stems = [
        stem
        for stems in _PRIMARY_SUITE_STEMS.values()
        for stem in stems
    ]
    duplicate_stems = sorted(
        stem for stem, count in Counter(listed_stems).items() if count > 1
    )
    actual = set(test_stems)
    listed = set(listed_stems)
    errors: list[str] = []
    if duplicate_stems:
        errors.append(f"duplicate assignments: {', '.join(duplicate_stems)}")
    if actual - listed:
        errors.append(f"unclassified files: {', '.join(sorted(actual - listed))}")
    if listed - actual:
        errors.append(f"stale catalog entries: {', '.join(sorted(listed - actual))}")
    return tuple(errors)


def resolve_quick_test_files(project_root: Path) -> tuple[Path, ...]:
    return tuple(project_root / relative for relative in QUICK_TEST_FILES)
