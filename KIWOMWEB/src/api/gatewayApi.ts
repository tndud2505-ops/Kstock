import { apiRequest } from "./client";
import type { GatewayLiveOrdersConfigResult, GatewayStatus } from "../types/gateway";

type GatewayLiveOrdersConfigPayload = {
  enable_live_orders: boolean;
  max_order_qty: number;
  max_order_value: number;
  confirm_live_orders?: boolean;
};

export function fetchGatewayStatus() {
  return apiRequest<GatewayStatus>("/api/gateway/status");
}

export function configureGatewayLiveOrders(payload: GatewayLiveOrdersConfigPayload) {
  return apiRequest<GatewayLiveOrdersConfigResult>("/api/gateway/live-orders/configure", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
