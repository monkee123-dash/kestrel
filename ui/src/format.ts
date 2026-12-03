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

export function money(n: number | undefined | null, quote = "AUD", digits = 2): string {
  if (n === undefined || n === null || Number.isNaN(n)) return "–";
  const sign = n < 0 ? "−" : "";
  const abs = Math.abs(n).toLocaleString("en-AU", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return `${sign}${quote === "AUD" ? "A$" : ""}${abs}${quote === "AUD" ? "" : ` ${quote}`}`;
}

export function signed(n: number | null | undefined, digits = 2, unit = "%"): string {
  if (n === null || n === undefined) return "–";
  const sign = n > 0 ? "+" : n < 0 ? "−" : "";
  return `${sign}${Math.abs(n).toFixed(digits)}${unit}`;
}

export function price(n: number): string {
  const digits = n >= 1000 ? 2 : n >= 1 ? 4 : 6;
  return n.toLocaleString("en-AU", { minimumFractionDigits: 2, maximumFractionDigits: digits });
}

export function amount(n: number): string {
  return n.toLocaleString("en-AU", { maximumFractionDigits: 8 });
}

export function when(ms: number): string {
  return new Date(ms).toLocaleString("en-AU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function day(iso: string): string {
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-AU", { day: "numeric", month: "short", year: "numeric" });
}
