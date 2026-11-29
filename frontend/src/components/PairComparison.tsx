import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import { ClassName, displayOrder, percent, points, ViewSelector, type PairRow, type View } from "./AreaCoverage";

type Coverage = { available: false; reason: string } | {
  available: true; rows: PairRow[]; view: View; method: string; class_changed_pct: number;
  building_changed_pct: number; comparable_pct: number; before_mask: string; after_mask: string; change_overlay: string;
};
type Result = {
  coverage: Coverage; reference_building_change_pct?: number; changed_pct: number; similar_pct: number;
  green_before: number; green_after: number; before: string; after: string; overlay: string;
};
type Layer = "Photos" | "Class masks" | "Class change" | "Colour change";
const patterns: Record<string, RegExp> = {
  Vegetation: /vegetation|woodland|tree|plant|वनस्पति|पेड़|हरियाली/i,
  Buildings: /building|house|roof|भवन|इमारत|मकान|घर/i,
  People: /people|person|human|pedestrian|लोग|इंसान|व्यक्ति/i,
  Water: /water|पानी|जल/i, Roads: /roads?|सड़क/i,
};
function measurement(question: string, result: Result) {
  if (!/percent|%|how much|coverage|area|share|fraction|breakdown|kitna|कितन|क्षेत्र|प्रतिशत|बदलाव|change|difference|similar/i.test(question)) return "";
  if (/colou?r|pixels?|similar|green pixels|रंग|पिक्सेल/i.test(question) && !Object.values(patterns).some(p => p.test(question))) {
    if (/green/i.test(question)) return `Green pixels cover ${percent(result.green_before)} before and ${percent(result.green_after)} after.`;
    return `${percent(result.changed_pct)} of pixels changed colour at this sensitivity. ${percent(result.similar_pct)} stayed similar.`;
  }
  const c = result.coverage;
  if (!c.available) return c.reason;
  if (!c.comparable_pct) return "No matching pixels had a reliable class in both images.";
  const requested = c.rows.filter(row => patterns[row.label]?.test(question));
  if (requested.length) {
    const text = requested.map(row => `${row.label} covered ${percent(row.before)} of the image before and ${percent(row.after)} after (${points(row.delta)}).`).join(" ");
    return requested.some(row => row.label === "Buildings") ? text + ` The building footprint changed across ${percent(c.building_changed_pct)} of the frame.` : text;
  }
  if (/chang|difference|बदलाव/i.test(question)) return `${percent(c.class_changed_pct)} of the frame switched class. The model could compare ${percent(c.comparable_pct)} of the frame.`;
  return "Measured classes (before → after): " + c.rows.map(row => `${row.label} ${percent(row.before)} → ${percent(row.after)}`).join(", ") + ".";
}

export function PairComparison() {
  const examples = useQuery({ queryKey: ["comparison-examples"], queryFn: () => apiFetch<{id: number; name: string}[]>("/api/change/examples") });
  const [source, setSource] = useState("upload");
  const [files, setFiles] = useState<[File | null, File | null]>([null, null]);
  const [view, setView] = useState<View>("aerial");
  const [threshold, setThreshold] = useState(24);
  const [question, setQuestion] = useState("");
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState<"compare" | "ask" | null>(null);
  const [error, setError] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [layer, setLayer] = useState<Layer>("Photos");
  function reset() { setResult(null); setReply(""); setError(""); setLayer("Photos"); }
  function inputs() {
    const data = new FormData();
    if (source === "upload" && files[0] && files[1]) { data.append("before", files[0]); data.append("after", files[1]); }
    return data;
  }
  async function compare(target = source) {
    reset(); setBusy("compare");
    const form = target === "upload" ? inputs() : new FormData();
    form.set("threshold", String(threshold)); form.set("view", target === "upload" ? view : "aerial");
    try {
      setResult(await apiFetch<Result>(target === "upload" ? "/api/change/pair" : `/api/change/examples/${target}`, { method: "POST", body: form }));
    } catch (e) { setError((e as Error).message); } finally { setBusy(null); }
  }
  async function ask() {
    if (!result || !question.trim()) return;
    setReply(""); setError("");
    const measured = measurement(question, result);
    if (measured) { setReply(measured); return; }
    const form = inputs(); form.set("question", question.trim()); form.set("view", view); setBusy("ask");
    try {
      const url = source === "upload" ? "/api/change/pair/describe" : `/api/change/examples/${source}/describe`;
      const text = await apiFetch<{before: string; after: string}>(url, { method: "POST", body: form });
      setReply(`Before · ${text.before}\nAfter · ${text.after}`);
    } catch (e) { setError((e as Error).message); } finally { setBusy(null); }
  }
  const coverage = result?.coverage;
  const images = !result ? [] : layer === "Class masks" && coverage?.available ?
    [[coverage.before_mask, "Before · classes"], [coverage.after_mask, "After · classes"]] :
    layer === "Class change" && coverage?.available ? [[coverage.change_overlay, "Changed classes in pink"]] :
    layer === "Colour change" ? [[result.overlay, "Changed colours in pink"]] : [[result.before, "Before"], [result.after, "After"]];
  return <section className="panel pair-panel">
    <h2>Compare two images</h2><p>Choose the same place and framing in both images. A shifted camera can look like a change on the ground.</p>
    <form onSubmit={event => { event.preventDefault(); void compare(); }}>
      <label className="field">Image source<select value={source} disabled={!!busy} onChange={e => { setSource(e.target.value); setFiles([null, null]); reset(); }}>
        <option value="upload">Upload my own images</option>
        {!!examples.data?.length && <optgroup label="LEVIR-CD+ · paired imagery">{examples.data.map(ex => <option key={ex.id} value={ex.id}>{ex.name} · before and after</option>)}</optgroup>}
      </select></label>
      {source === "upload" && <div className="pair-inputs">{["Before image", "After image"].map((name, i) =>
        <label key={name} className="field">{name}<input type="file" accept="image/jpeg,image/png,image/webp,image/tiff" required disabled={!!busy}
          onChange={event => { const next: typeof files = [...files]; next[i] = event.target.files?.[0] || null; setFiles(next); reset(); }}/></label>
      )}</div>}
      <div className="tool-actions cover-controls">
        {source === "upload" && <ViewSelector view={view} onChange={v => { setView(v); reset(); }} disabled={!!busy}/>}
        <label className="field">Colour sensitivity<select value={threshold} disabled={!!busy} onChange={e => { setThreshold(+e.target.value); reset(); }}>
          <option value={12}>Fine differences</option><option value={24}>Balanced</option><option value={48}>Strong differences</option>
        </select></label>
        <button className="button primary" disabled={!!busy || (source === "upload" && files.some(f => !f))}>
          {busy === "compare" ? "Measuring areas…" : "Compare images"}</button>
        {source === "upload" && !!examples.data?.length && <button type="button" className="text-link" disabled={!!busy}
          onClick={() => { const id = String(examples.data[0].id); setSource(id); setFiles([null, null]); void compare(id); }}>Try a library pair</button>}
      </div>
    </form>
    {error && <p role="alert" className="notice error">{error}</p>}
    {result && <section aria-label="Comparison results" className="cover-results">
      <div className="cover-metrics" role="status">
        <div><strong>{coverage?.available && coverage.comparable_pct > 0 ? percent(coverage.class_changed_pct) : "Unavailable"}</strong><span>Area that changed class</span></div>
        <div><strong>{percent(result.changed_pct)}</strong><span>Pixels that changed colour</span></div>
      </div>
      <div className="cover-layers" aria-label="Image layers">
        {(["Photos", "Class masks", "Class change", "Colour change"] as const).filter(item => coverage?.available || !item.startsWith("Class")).map(item =>
          <button type="button" key={item} aria-pressed={layer === item} onClick={() => setLayer(item)}>{item}</button>)}
      </div>
      <div className={`comparison-photos cover-photos ${images.length === 1 ? "single" : ""}`}>{images.map(([src, label]) =>
        <figure key={label}><img src={src} alt={label}/><figcaption>{label}</figcaption></figure>)}</div>
      {coverage?.available ? <>
        <h3>Area by class</h3><p>Percent of the full image. Net change is in percentage points (pp).</p>
        <table className="cover-table"><thead><tr><th>Class</th><th>Before</th><th>After</th><th>Net change</th></tr></thead>
          <tbody>{coverage.rows.slice().sort((a,b) => displayOrder.indexOf(a.label) - displayOrder.indexOf(b.label)).map(row =>
            <tr key={row.label}><th scope="row"><ClassName row={row}/></th><td>{percent(row.before)}</td><td>{percent(row.after)}</td><td>{points(row.delta)}</td></tr>)}</tbody>
        </table><p className="helper">{coverage.method} The model assigned a class in both images across {percent(coverage.comparable_pct)} of the frame.</p>
      </> : <p role="status">{coverage?.reason} Green pixels cover {percent(result.green_before)} before and {percent(result.green_after)} after.</p>}
      {result.reference_building_change_pct !== undefined && <div className="cover-reference"><h4>Building-change reference</h4>
        <p>LEVIR-CD+ marks <strong>{percent(result.reference_building_change_pct)}</strong> of this frame as changed building area.
          {coverage?.available && coverage.comparable_pct > 0 && <> The model estimates <strong>{percent(coverage.building_changed_pct)}</strong> across comparable pixels, expressed as a share of the full frame.</>}</p></div>}
      <form className="pair-question" onSubmit={event => { event.preventDefault(); void ask(); }}>
        <label className="field">Ask about these images<input value={question} onChange={e => setQuestion(e.target.value)} maxLength={600}
          placeholder="How much did building coverage change?"/></label>
        <button className="button" disabled={!!busy || !question.trim()}>{busy === "ask" ? "Checking…" : "Ask about both"}</button>
      </form>{reply && <p className="cover-answer" role="status">{reply}</p>}
    </section>}
  </section>;
}

