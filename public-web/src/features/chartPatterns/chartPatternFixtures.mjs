/** Deliberately synthetic daily bars for algorithm tests, never public snapshots. */
function bars(anchors, length = 120) {
  return Array.from({ length }, (_, i) => {
    let a = anchors[0], b = anchors[anchors.length - 1];
    for (let j = 1; j < anchors.length; j++) if (i <= anchors[j][0]) { a = anchors[j - 1]; b = anchors[j]; break; }
    const close = a[1] + (b[1] - a[1]) * (i - a[0]) / Math.max(1, b[0] - a[0]);
    return { date: new Date(Date.UTC(2025, 0, 1 + i)).toISOString().slice(0, 10), open: close, high: close + .1, low: close - .1, close, volume: 100 };
  });
}
const flip = (source) => source.map((bar) => ({ ...bar, open: 300 - bar.open, high: 300 - bar.low, low: 300 - bar.high, close: 300 - bar.close }));
const w = bars([[0,130],[20,135],[45,140],[60,128],[75,100],[89,114],[104,101],[110,108],[116,118],[119,120]]);
const inverse = bars([[0,150],[50,155],[60,155],[75,116],[82,130],[91,100],[99,130],[107,117],[113,127],[118,136],[119,137]]);
const ascending = bars([[0,90],[45,93],[65,100],[75,80],[87,100],[99,88],[110,100],[115,94],[119,106]]);
const symmetrical = bars([[0,90],[45,95],[65,110],[75,80],[87,105],[99,88],[110,100],[115,94],[119,110]]);
const box = bars([[0,90],[45,93],[65,100],[75,80],[87,100],[99,80],[110,100],[115,80],[119,88]]);
const trend = bars([[0,80],[45,85],[60,88],[65,100],[72,90],[80,110],[87,100],[95,120],[102,110],[112,130],[116,120],[119,125]]);
const flag = bars([[0,100],[70,99],[75,100],[90,130],[94,122],[98,127],[102,119],[106,124],[110,116],[116,131],[119,134]]);
const pennant = bars([[0,100],[70,99],[75,100],[90,130],[94,120],[98,128],[102,122],[106,126],[110,124],[116,133],[119,135]]);

const fixtures = {
  double_bottom: w, double_top: flip(w), inverse_head_shoulders: inverse, head_shoulders: flip(inverse),
  ascending_triangle: ascending, descending_triangle: flip(ascending), symmetrical_triangle: symmetrical,
  range: box, uptrend: trend, downtrend: flip(trend), bull_flag: flag, bear_flag: flip(flag),
  bull_pennant: pennant, bear_pennant: flip(pennant),
  support: bars([[0,90],[45,93],[65,100],[75,80],[87,100],[99,80],[110,100],[115,80],[119,81]]),
  resistance: bars([[0,90],[45,93],[65,100],[75,80],[87,100],[99,80],[110,100],[115,80],[119,99]]),
};

export { bars, flip, w, inverse, ascending, symmetrical, box, trend, flag, pennant, fixtures };
