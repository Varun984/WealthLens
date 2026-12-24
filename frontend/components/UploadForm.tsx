"use client";

import { useState, type FormEvent } from "react";
import { ApiError, DEMO_ONLY, loadDemo, uploadStatements } from "@/lib/api";

const FIELD = "block w-full rounded border border-line bg-surface px-3 py-2 text-sm";
const BUTTON = "rounded bg-accent px-4 py-2 text-sm font-medium text-on-accent disabled:opacity-50";

export function UploadForm({ onLoaded }: { onLoaded: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  async function load(send: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await send();
      onLoaded();
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(String(e), 0));
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    // An empty file input still submits a zero-byte file.
    for (const name of ["cas_pdf", "broker_csv"]) {
      const file = form.get(name);
      if (file instanceof File && file.size === 0) form.delete(name);
    }
    void load(() => uploadStatements(form));
  }

  return (
    <div className="space-y-4">
      <button className={BUTTON} disabled={busy} onClick={() => void load(loadDemo)}>
        {busy ? "Reading…" : "Load the demo family"}
      </button>
      {!DEMO_ONLY && <Upload busy={busy} onSubmit={submit} />}
      {error && (
        <div role="alert" className="text-sm">
          <p className="font-medium">{error.message}</p>
          <ul className="list-disc pl-5">
            {error.details.map((d) => (
              <li key={d}>{d}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

type UploadProps = { busy: boolean; onSubmit: (event: FormEvent<HTMLFormElement>) => void };

function Upload({ busy, onSubmit }: UploadProps) {
  return (
    <form onSubmit={onSubmit} className="grid items-end gap-4 sm:grid-cols-2 lg:grid-cols-4">
      <label className="space-y-1 text-sm">
        CAS statement (PDF)
        <input className={FIELD} type="file" name="cas_pdf" accept="application/pdf" />
      </label>
      <label className="space-y-1 text-sm">
        CAS password
        <input className={FIELD} type="password" name="cas_password" autoComplete="off" />
      </label>
      <label className="space-y-1 text-sm">
        Broker holdings (CSV)
        <input className={FIELD} type="file" name="broker_csv" accept=".csv,text/csv" />
      </label>
      <button className={BUTTON} disabled={busy}>
        {busy ? "Reading…" : "Load these files"}
      </button>
    </form>
  );
}
