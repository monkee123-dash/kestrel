import { type FormEvent, type ReactNode, useState } from "react";

export type PastedKind = "address" | "solana" | "request" | "source" | "link";

export const KIND_NAME: Record<PastedKind, string> = {
  address: "address",
  solana: "Solana address",
  request: "signing request",
  source: "contract source",
  link: "link",
};

/** A quick guess for the label under the box. The engine makes the real decision. */
export function guessKind(text: string): PastedKind | null {
  const t = text.trim();
  if (!t) return null;
  if (/^0x[0-9a-fA-F]{40}$/.test(t)) return "address";
  if (/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(t)) return "solana";
  if (/^[[{]/.test(t) || (/^0x[0-9a-fA-F]{8,}$/.test(t) && t.length !== 66) || /wants you to sign in with your/.test(t)) {
    return "request";
  }
  if (/pragma\s+solidity|\bcontract\s+\w+/.test(t)) return "source";
  if (!/\s/.test(t) && t.includes(".")) return "link";
  return null;
}

interface Props {
  value: string;
  onChange: (v: string) => void;
  onCheck: () => void;
  busy?: boolean;
  children?: ReactNode;
}

export function CheckBox({ value, onChange, onCheck, busy = false, children }: Props) {
  const kind = guessKind(value);
  const long = value.includes("\n") || value.length > 160;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onCheck();
  };
  return (
    <form className="intake" onSubmit={submit}>
      <label htmlFor="target" className="visually-hidden">
        Link, address, signing request or contract source
      </label>
      <textarea
        id="target"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key !== "Enter" || e.shiftKey) return;
          if (e.metaKey || e.ctrlKey || !value.includes("\n")) submit(e);
        }}
        placeholder="Paste a link, an address or a signing request"
        rows={long ? 10 : 2}
        spellCheck={false}
        autoComplete="off"
      />
      <div className="intake-bar">
        <span className="intake-kind" aria-live="polite">
          {kind ? `Looks like a${kind === "address" ? "n" : ""} ${KIND_NAME[kind]}` : ""}
        </span>
        {children}
        <button className="primary" type="submit" disabled={busy || !value.trim()}>
          {busy ? "Checking…" : "Check"}
        </button>
      </div>
    </form>
  );
}

export function useCheckBox(initial = "") {
  const [value, setValue] = useState(initial);
  return { value, setValue, kind: guessKind(value) };
}
