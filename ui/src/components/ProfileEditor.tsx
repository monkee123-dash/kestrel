import { useEffect, useState } from "react";
import { api2, type Profile } from "../api";

interface Props {
  compact?: boolean;
  onSaved?: (p: Profile) => void;
}

export function ProfileEditor({ compact = false, onSaved }: Props) {
  const [skills, setSkills] = useState<Record<string, string>>({});
  const [profile, setProfile] = useState<Profile | null>(null);
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void api2.skills().then(setSkills);
    void api2.profile().then(setProfile);
  }, []);

  if (!profile) return null;

  const toggle = (k: string) => {
    setStatus("");
    setProfile({
      ...profile,
      skills: profile.skills.includes(k) ? profile.skills.filter((s) => s !== k) : [...profile.skills, k],
    });
  };

  async function save() {
    if (!profile) return;
    setError(null);
    try {
      const saved = await api2.saveProfile(profile);
      setProfile(saved);
      setStatus("Saved");
      onSaved?.(saved);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <form
      className="profile"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <fieldset>
        <legend>What are you good at?</legend>
        <div className="chips">
          {Object.entries(skills).map(([k, label]) => (
            <label key={k} className="chip">
              <input type="checkbox" checked={profile.skills.includes(k)} onChange={() => toggle(k)} />
              <span>{label}</span>
            </label>
          ))}
        </div>
      </fieldset>
      {!compact && (
        <label className="field">
          <span>Your public wallet address (optional)</span>
          <input
            className="mono"
            value={profile.wallet}
            placeholder="0x…"
            spellCheck={false}
            autoComplete="off"
            onChange={(e) => {
              setStatus("");
              setProfile({ ...profile, wallet: e.target.value });
            }}
          />
          <span className="hint">Used to check your approvals. Never paste a seed phrase or private key anywhere.</span>
        </label>
      )}
      <div className="form-actions">
        <button className="primary" type="submit">
          Save
        </button>
        <span className="hint" aria-live="polite">
          {status}
        </span>
      </div>
      {error && (
        <div className="banner" role="alert">
          {error}
        </div>
      )}
    </form>
  );
}
