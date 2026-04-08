from __future__ import annotations

from dataclasses import dataclass

from domains.chart.application.chart_service import ChartService
from domains.chart.ui.chart_page import ChartPage
from domains.recommendation.application.recommendation_service import RecommendationService
from domains.recommendation.ui.recommend_page import RecommendPage
from domains.rs.application.rs_service import RSService
from domains.rs.ui.rs_page import RSPage
from domains.scan.application.scan_service import ScanService
from domains.scan.application.stock_service import StockService
from domains.scan.infra.market_data_collector import MarketDataCollector
from domains.scan.ui.main_page import MainPage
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
    main_page: MainPage
    rs_page: RSPage
    chart_page: ChartPage
    recommend_page: RecommendPage



def build_container() -> AppContainer:
    client = KiwoomClient()
    collector = MarketDataCollector(client)
    return AppContainer(
        client=client,
        collector=collector,
        stock_service=StockService(client, collector=collector),
        scan_service=ScanService(client, collector=collector),
        rs_service=RSService(),
        chart_service=ChartService(),
        recommendation_service=RecommendationService(),
        main_page=MainPage(),
        rs_page=RSPage(),
        chart_page=ChartPage(),
        recommend_page=RecommendPage(),
    )
