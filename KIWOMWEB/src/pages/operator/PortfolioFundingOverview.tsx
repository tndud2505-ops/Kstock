import type { AutoTradeState, PositionRow } from "../../types/autotrade";
import "./portfolio-funding.css";

const finite = (value: number | null | undefined): value is number =>
  typeof value === "number" && Number.isFinite(value) && value >= 0;
const money = (value: number | null | undefined) =>
  finite(value) ? `${Math.round(value).toLocaleString("ko-KR")}원` : "확인 대기";

export function PortfolioFundingOverview({ state, positions }: { state: AutoTradeState; positions: PositionRow[] }) {
  const policy = state.premarket_parameter_policy;
  const goal = policy?.evaluation?.holdings_goal;
  const capital = state.strategy_capital_policy;
  const preview = state.regime_deployment_policy_preview;
  const allocation = preview?.parameters;
  const base = goal?.planning_capital_krw;
  const goalMin = finite(base) && finite(goal?.target_min_ratio) ? base * goal.target_min_ratio : null;
  const goalMax = finite(base) && finite(goal?.target_max_ratio) ? base * goal.target_max_ratio : null;
  const held = positions.filter((position) => position.qty > 0);
  const valuationReady = capital?.ready === true
    && held.length === capital.holding_count
    && held.every((position) => finite(position.current_price) && position.current_price > 0);
  const valuation = valuationReady
    ? held.reduce((sum, position) => sum + position.qty * (position.current_price ?? 0), 0)
    : null;
  const shortCount = allocation?.shortterm_target_position_count;
  const longCount = allocation?.longterm_target_position_count;
  const capacityReady = finite(shortCount) && finite(longCount);
  const applied = preview?.live_applied === true && policy?.orders_ready === true && capital?.ready === true && capacityReady && finite(goalMin) && finite(goalMax);
  return (
    <section className="portfolio-funding" aria-label="보유금액과 종목 수 목표">
      <div className="portfolio-funding-heading">
        <strong>자금 배분</strong>
        <span>{applied ? "운영 적용" : "적용 확인 중"} · 계획자금 {money(base)}</span>
        <span>실제 주문가능 {money(capital?.executable_cash_krw)}</span>
      </div>
      <dl className="portfolio-funding-values">
        <div>
          <dt>좋은 장세의 보유 목표</dt>
          <dd>{finite(goalMin) && finite(goalMax) ? `${money(goalMin)} ~ ${money(goalMax)}` : "목표 설정 수신 대기"}</dd>
          <small>{goal?.horizon_sessions ? `${goal.horizon_sessions}거래일 배분 기준 · 달성 보장 아님` : "배분 기준 확인 대기"}</small>
        </div>
        <div>
          <dt>현재 주식 보유</dt>
          <dd>{money(valuation)}</dd>
          <small>매입 {money(capital?.strategy_holdings_cost_krw)} · 매수 예약 {money(capital?.working_buy_reservations_krw)}</small>
        </div>
        <div>
          <dt>현재 장세의 목표</dt>
          <dd>{money(allocation?.target_exposure_krw)}</dd>
          <small>매입·예약 기준 부족 {money(allocation?.target_gap_krw)}</small>
        </div>
        <div>
          <dt>보유 종목 수 / 허용 종목 수</dt>
          <dd>{capital?.ready && capacityReady ? `${capital.holding_count} / ${shortCount + longCount}종목` : "확인 대기"}</dd>
          <small>{capacityReady ? `단기 최대 ${shortCount} · 장기 최대 ${longCount}` : "전략별 한도 확인 대기"}</small>
        </div>
      </dl>
      <p>계획잔여 {money(capital?.strategy_remaining_capital_krw)} · {money(capital?.stop_new_buys_at_or_below_krw)} 이하 신규매수 중단. 약세·손실 시 목표가 낮아지며, 하루 예산과 종목별 매수 조건은 별도입니다.</p>
    </section>
  );
}
