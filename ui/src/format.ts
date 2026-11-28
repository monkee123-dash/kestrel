export function usd(n: number): string {
  if (n >= 1e9) return `$${(n / 1e9).toFixed(1)}B`;
  if (n >= 1e6) return `$${(n / 1e6).toFixed(1)}M`;
  if (n >= 1e4) return `$${Math.round(n / 1e3)}K`;
  return `$${Math.round(n).toLocaleString()}`;
}

export function closes(days: number | null): string {
  if (days === null) return "No deadline";
  if (days < 1) return "Closes today";
  if (days < 2) return "Closes tomorrow";
  return `Closes in ${Math.round(days)} days`;
}

export function pct(n: number | null): string {
  if (n === null) return "–";
  const sign = n > 0 ? "+" : "";
  return `${sign}${n.toFixed(0)}%`;
}
