import { useEffect, useState } from "react";
import { latestCompletedSession } from "./marketSession";

/** A still-open static page must notice a newly completed market session. */
export function useMarketSession(calendar: unknown) {
  const [minute, setMinute] = useState(() => Math.floor(Date.now() / 60000));
  useEffect(() => {
    const timer = window.setInterval(() => setMinute(Math.floor(Date.now() / 60000)), 60000);
    return () => window.clearInterval(timer);
  }, []);
  return latestCompletedSession(calendar, new Date(minute * 60000));
}
