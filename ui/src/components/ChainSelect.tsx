interface Props {
  id: string;
  value: string;
  onChange: (v: string) => void;
  chains?: Record<string, string>;
}

const FALLBACK = { "1": "Ethereum" };

export function ChainSelect({ id, value, onChange, chains }: Props) {
  const options = Object.entries(chains ?? FALLBACK);
  return (
    <label className="chain" htmlFor={id}>
      <span>Chain</span>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map(([cid, name]) => (
          <option key={cid} value={cid}>
            {name}
          </option>
        ))}
      </select>
    </label>
  );
}
