import { money } from "../format";

/** A quiet line of account value over time, with the starting value as a dashed reference. */
export function EquityChart({
  points,
  baseline,
  quote,
  label,
}: {
  points: [number, number][];
  baseline: number;
  quote: string;
  label: string;
}) {
  if (points.length < 2) {
    return <p className="hint chart-empty">The chart fills in as the account is checked over time.</p>;
  }
  const W = 640;
  const H = 140;
  const pad = 6;
  const xs = points.map((p) => p[0]);
  const ys = [...points.map((p) => p[1]), baseline];
  const x0 = Math.min(...xs);
  const x1 = Math.max(...xs);
  const lo = Math.min(...ys);
  const hi = Math.max(...ys);
  const span = hi - lo || hi * 0.01 || 1;
  const sx = (t: number) => pad + ((t - x0) / (x1 - x0 || 1)) * (W - pad * 2);
  const sy = (v: number) => H - pad - ((v - lo) / span) * (H - pad * 2);
  const d = points.map((p, i) => `${i ? "L" : "M"}${sx(p[0]).toFixed(1)},${sy(p[1]).toFixed(1)}`).join("");
  const last = points[points.length - 1][1];
  const tone = last >= baseline ? "up" : "down";

  return (
    <figure className="equity">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="none"
        role="img"
        aria-label={`${label}: from ${money(points[0][1], quote)} to ${money(last, quote)}`}
      >
        <line x1={pad} x2={W - pad} y1={sy(baseline)} y2={sy(baseline)} className="equity-base" />
        <path d={d} className={`equity-line ${tone}`} vectorEffect="non-scaling-stroke" />
      </svg>
      <figcaption className="equity-axis">
        <span>{new Date(x0).toLocaleDateString("en-AU", { day: "numeric", month: "short" })}</span>
        <span>
          {money(lo, quote, 0)} to {money(hi, quote, 0)}
        </span>
        <span>{new Date(x1).toLocaleDateString("en-AU", { day: "numeric", month: "short" })}</span>
      </figcaption>
    </figure>
  );
}
