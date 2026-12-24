"use client";

import { useState, type FormEvent } from "react";
import { ApiError, uploadStatements } from "@/lib/api";

const FIELD = "block w-full rounded border border-line bg-surface px-3 py-2 text-sm";

export function UploadForm({ onLoaded }: { onLoaded: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    // An empty file input still submits a zero-byte file.
    for (const name of ["cas_pdf", "broker_csv"]) {
      const file = form.get(name);
      if (file instanceof File && file.size === 0) form.delete(name);
    }
    setBusy(true);
    setError(null);
    try {
      await uploadStatements(form);
      onLoaded();
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(String(e), 0));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="grid items-end gap-4 sm:grid-cols-2 lg:grid-cols-4">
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
      <button
        className="rounded bg-ink px-4 py-2 text-sm font-medium text-surface disabled:opacity-50"
        disabled={busy}
      >
        {busy ? "Reading…" : "Load portfolio"}
      </button>
      {error && (
        <div role="alert" className="text-sm sm:col-span-2 lg:col-span-4">
          <p className="font-medium">{error.message}</p>
          <ul className="list-disc pl-5">
            {error.details.map((d) => (
              <li key={d}>{d}</li>
            ))}
          </ul>
        </div>
      )}
    </form>
  );
}
