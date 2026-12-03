import { useCallback, useEffect, useState } from "react";
import { api2, type Listing, type RadarResult } from "../api";
import { BountyItem } from "../components/BountyItem";
import { ProfileEditor } from "../components/ProfileEditor";
import { SourceLine } from "../components/SourceLine";

export function BountiesView({ onLog }: { onLog: (item: Listing) => void }) {
  const [data, setData] = useState<RadarResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [shown, setShown] = useState(12);

  const load = useCallback(async (refresh = false) => {
    setBusy(true);
    setError(null);
    try {
      setData(await api2.bounties(refresh));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <section aria-labelledby="bounties-title">
      <div className="title-row">
        <h1 id="bounties-title">Bounties and gigs</h1>
        <button className="secondary" onClick={() => void load(true)} disabled={busy}>
          {busy ? "Refreshing…" : "Refresh"}
        </button>
      </div>
      <p className="lede">
        Open paid work, ranked by what you can realistically win: reward divided by how many people have already
        entered, your skills, and time left. You review and submit your own work.
      </p>

      {editing ? (
        <ProfileEditor
          compact
          onSaved={() => {
            setEditing(false);
            void load();
          }}
        />
      ) : (
        <button className="link-button" onClick={() => setEditing(true)}>
          Change your skills
        </button>
      )}

      {error && (
        <div className="banner" role="alert">
          {error}
        </div>
      )}
      {data && <SourceLine sources={data.sources} />}

      {data && data.listings.length === 0 && (
        <p className="empty">No open listings right now from the sources that answered. Try again later or check the venues below.</p>
      )}
      {data && data.listings.length > 0 && (
        <ul className="bounties">
          {data.listings.slice(0, shown).map((item) => (
            <BountyItem key={item.id} item={item} onLog={onLog} />
          ))}
        </ul>
      )}
      {data && data.listings.length > shown && (
        <button className="secondary more" onClick={() => setShown(shown + 12)}>
          Show {Math.min(12, data.listings.length - shown)} more of {data.listings.length - shown}
        </button>
      )}

      {data && data.venues.length > 0 && (
        <>
          <h2 className="section-title">Other places that pay</h2>
          <p className="hint">These don't offer a feed Kestrel can read, so check them directly.</p>
          <ul className="venues">
            {data.venues.map((v) => (
              <li key={v.name}>
                <a href={v.url} target="_blank" rel="noreferrer noopener">
                  {v.name}
                </a>
                <span> {v.what}.</span>
                <span className="sub">{v.pays}</span>
                {v.note && <span className="sub">{v.note}</span>}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
