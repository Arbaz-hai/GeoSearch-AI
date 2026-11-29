import { useState } from "react";
import "./area-coverage.css";
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";

export type View = "aerial" | "street";
type ClassRow = { label: string; color: string };
export type PairRow = ClassRow & { before: number; after: number; delta: number };
type ImageRow = ClassRow & { pct: number };
type ImageCoverage = { available: false; reason: string } | { available: true; method: string; rows: ImageRow[] };
export const displayOrder = ["Vegetation", "Buildings", "People", "Roads", "Water", "Other", "Uncertain"];
export const percent = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 2 }) + "%";
export const points = (value: number) => (value > 0 ? "+" : "") + value.toLocaleString(undefined, { maximumFractionDigits: 2 }) + " pp";

export function ViewSelector({ view, onChange, disabled }: { view: View; onChange: (v: View) => void; disabled?: boolean }) {
  return <label className="field">Image perspective
    <select value={view} disabled={disabled} onChange={event => onChange(event.target.value as View)}>
      <option value="aerial">Overhead imagery</option><option value="street">Street or ground photo</option>
    </select>
  </label>;
}

export function ClassName({ row }: { row: ClassRow }) {
  return <span className="cover-label"><i aria-hidden="true" style={{ background: row.color }} />{row.label}</span>;
}

export function SceneCoverage({ id, view, onView }: { id: string; view: View; onView: (v: View) => void }) {
  const [open, setOpen] = useState(false);
  const query = useQuery({ queryKey: ["area-cover", id, view], enabled: open, staleTime: 300000,
    queryFn: ({ signal }) => apiFetch<ImageCoverage>(`/api/scene/${id}/coverage?view=${view}`, { signal }) });
  return <section className="scene-coverage">
    <button type="button" className="button full" aria-expanded={open} onClick={() => setOpen(!open)}>
      {open ? "Hide area breakdown" : "Measure area coverage"}
    </button>
    {open && <><ViewSelector view={view} onChange={onView}/>
      {query.isLoading && <p role="status">Measuring visible area…</p>}
      {query.error && <p role="alert">{query.error.message}</p>}
      {query.data && (query.data.available ? <>
        <table className="cover-table"><thead><tr><th>Visible class</th><th>Image area</th></tr></thead><tbody>
          {query.data.rows.slice().sort((a,b) => displayOrder.indexOf(a.label) - displayOrder.indexOf(b.label)).map(row =>
            <tr key={row.label}><th scope="row"><ClassName row={row}/></th><td>{percent(row.pct)}</td></tr>)}
        </tbody></table><p className="helper">{query.data.method}</p>
      </> : <p role="status">{query.data.reason}</p>)}</>}
  </section>;
}

