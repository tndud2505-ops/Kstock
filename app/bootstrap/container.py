from __future__ import annotations

from dataclasses import dataclass

from domains.analysis_gateway.analysis_gateway_service_application import AnalysisGatewayService
from domains.autotrade.autotrade_page_ui import AutoTradePage
from domains.chart.chart_service_application import ChartService
from domains.chart.chart_page_ui import ChartPage
from domains.events.watchlist_event_service_application import GoogleNewsRssProvider
from domains.events.event_store_infra import EventStore
from domains.execution.account_service_application import AccountService
from domains.execution.execution_service_application import ExecutionService
from domains.execution.broker_client_infra import BrokerClient
from domains.recommendation.recommendation_service_application import RecommendationService
from domains.recommendation.recommend_page_ui import RecommendPage
from domains.position.position_service_application import PositionService
from domains.risk.risk_service_application import RiskService
from domains.rs.rs_service_application import RSService
from domains.rs.rs_page_ui import RSPage
from domains.scan.scan_service_application import ScanService
from domains.scan.stock_service_application import StockService
from domains.scan.market_data_collector_infra import MarketDataCollector
from domains.scan.main_page_ui import MainPage
from domains.universe.universe_service_application import UniverseService
from kiwoom_client import KiwoomClient


@dataclass
class AppContainer:
    client: KiwoomClient
    collector: MarketDataCollector
    stock_service: StockService
    scan_service: ScanService
    rs_service: RSService
    chart_service: ChartService
    recommendation_service: RecommendationService
    universe_service: UniverseService
    position_service: PositionService
    risk_service: RiskService
    account_service: AccountService
    execution_service: ExecutionService
    analysis_gateway_service: AnalysisGatewayService
    main_page: MainPage
    rs_page: RSPage
    chart_page: ChartPage
    recommend_page: RecommendPage
    autotrade_page: AutoTradePage



def build_container() -> AppContainer:
    client = KiwoomClient()
    collector = MarketDataCollector(client)
    default_universe = collector.build_default_universe()
    default_meta_map = {m.code: m for m in default_universe}

    recommendation_service = RecommendationService()
    position_service = PositionService()
    risk_service = RiskService()
    account_service = AccountService(client)
    execution_service = ExecutionService(
        position_service=position_service,
        risk_service=risk_service,
        broker_client=BrokerClient(mode="paper"),
    )
    gateway_service = AnalysisGatewayService(
        stock_service=StockService(client, collector=collector),
        chart_service=ChartService(),
        recommendation_service=recommendation_service,
        event_provider=GoogleNewsRssProvider(),
        event_store=EventStore(),
    )

    return AppContainer(
        client=client,
        collector=collector,
        stock_service=gateway_service.stock_service,
        scan_service=ScanService(client, collector=collector),
        rs_service=RSService(),
        chart_service=gateway_service.chart_service,
        recommendation_service=recommendation_service,
        universe_service=UniverseService(default_universe, default_meta_map),
        position_service=position_service,
        risk_service=risk_service,
        account_service=account_service,
        execution_service=execution_service,
        analysis_gateway_service=gateway_service,
        main_page=MainPage(),
        rs_page=RSPage(),
        chart_page=ChartPage(),
        recommend_page=RecommendPage(),
        autotrade_page=AutoTradePage(),
    )
