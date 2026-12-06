import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { Link, NavLink, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, fmtDate, fmtDateTime, patch, post } from "../../api";
import { number, tr } from "../../locale";
import { Badge, Empty, Err, PageHeader, Skeleton, humanize } from "../../components/ui";
import "../../styles/geo.css";

/* AI Search & Brand Intelligence (backend ri/aisearch, api/geo_api.py; docs/product/geo-ai-search.md).
   Everything here is measured from stored answers: rates are ratios over valid answers with a 95% prompt-cluster bootstrap interval, and
   a figure carried by fewer than 15 prompts (or with low answer coverage) is shown greyed with the reason, never as a finding.
   Fixture batches (development only) are labelled synthetic on every view that shows them. */

type Rate = { value: number | null; ci_low?: number | null; ci_high?: number | null; clusters?: number; numerator?: number; denominator?: number; suppressed?: string | null };
const pct = (v?: number | null, d = 0) => (v == null ? "–" : `${(v * 100).toFixed(d)}%`);
const VIEWS: [string, string][] = [["overview", "Overview"], ["answers", "Answers"], ["competitors", "Competitors"], ["sources", "Sources"],
  ["actions", "Action Center"], ["review", "Review queue"], ["prompts", "Prompts & panels"], ["runs", "Runs"]];
const REL: Record<string, string> = { explicit: "Recommended", conditional: "Recommended if…", comparison: "Compared", negative: "Advised against", incidental: "Mentioned" };
const relKind = (r: string) => (r === "explicit" ? "ok" : r === "conditional" ? "info" : r === "negative" ? "bad" : "");

function Synthetic({ on }: { on?: boolean }) {
  return on ? <div className="geo-note warn" role="note"><b>{tr("Synthetic test data.")}</b> {tr("These answers come from the development fixture, not from any AI system. Nothing on this view is a measurement.")}</div> : null;
}

function CiBar({ r, max = 1 }: { r: Rate; max?: number }) {
  const w = (v?: number | null) => `${Math.max(0, Math.min(100, ((v ?? 0) / max) * 100))}%`;
  const tip = r.value == null ? tr("No data") : `${pct(r.value, 1)}${r.ci_low != null ? ` (95% ${pct(r.ci_low, 1)}–${pct(r.ci_high, 1)})` : ""}${r.suppressed ? ` · ${tr(r.suppressed)}` : ""}`;
  return <span className={`geo-ci${r.suppressed ? " supp" : ""}`} title={tip} aria-label={tip} role="img">
    <span className="track" /><span className="bar" style={{ width: w(r.value) }} />
    {r.ci_low != null && r.ci_high != null && <span className="whisker" style={{ left: w(r.ci_low), width: `calc(${w(r.ci_high)} - ${w(r.ci_low)})` }} />}
  </span>;
}

function Tile({ label, r, unit = "rate", help }: { label: string; r?: Rate; unit?: string; help?: string }) {
  const v = r?.value;
  const show = v == null ? "–" : unit === "rate" ? pct(v) : unit === "score" ? v.toFixed(1) : unit === "rank" ? v.toFixed(1) : v.toFixed(2);
  const ci = r?.ci_low != null && r?.ci_high != null ? (unit === "rate" ? `${pct(r.ci_low)}–${pct(r.ci_high)}` : `${r.ci_low.toFixed(1)}–${r.ci_high.toFixed(1)}`) : null;
  return <div className={`geo-tile${r?.suppressed ? " supp" : ""}`} title={help ? tr(help) : undefined}>
    <span className="lbl">{tr(label)}</span><b>{show}</b>
    {ci && <span className="ci">{tr("95% interval {}", ci)}</span>}
    {r?.denominator != null && unit === "rate" && <span className="sub">{tr("{} of {}", number(r.numerator ?? 0), number(r.denominator))}</span>}
    {r?.suppressed && <span className="sub">{tr("Not reportable: {}", tr(r.suppressed))}</span>}
  </div>;
}

function useLoad<T = any>(path: string | null, deps: unknown[] = []) {
  const [d, setD] = useState<T | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [n, setN] = useState(0);
  useEffect(() => {
    if (!path) return;
    let live = true;
    setErr(null);
    api<T>(path).then((x) => { if (live) setD(x); }).catch((e) => { if (live) setErr(e); });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, n, ...deps]);
  return { d, err, reload: useCallback(() => setN((x) => x + 1), []) };
}

function Trend({ rows, metric }: { rows: any[]; metric: string }) {
  const pts = rows.filter((r) => r.metric === metric && r.value != null);
  if (pts.length < 2) return <p className="geo-muted">{tr("A trend appears after two completed batches of the same panel.")}</p>;
  const W = 600, H = 140, P = 28;
  const vals = pts.flatMap((p) => [Number(p.value), Number(p.ci_low ?? p.value), Number(p.ci_high ?? p.value)]);
  const hi = Math.max(...vals, 0.0001) * 1.1;
  const x = (i: number) => P + (i * (W - 2 * P)) / (pts.length - 1);
  const y = (v: number) => H - P / 2 - (v / hi) * (H - P);
  const band = pts.map((p, i) => `${x(i)},${y(Number(p.ci_high ?? p.value))}`).join(" ") + " " +
    pts.map((p, i) => `${x(i)},${y(Number(p.ci_low ?? p.value))}`).reverse().join(" ");
  const fmt = (v: number) => (metric === "cav" ? v.toFixed(0) : pct(v));
  return <figure>
    <svg className="geo-trend" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={tr("Trend of {} across batches", tr(metric))}>
      <line className="ax" x1={P} x2={W - P} y1={H - P / 2} y2={H - P / 2} />
      <polygon className="band" points={band} />
      <polyline className="ln" points={pts.map((p, i) => `${x(i)},${y(Number(p.value))}`).join(" ")} />
      {pts.map((p, i) => <g key={i}><circle className="pt" cx={x(i)} cy={y(Number(p.value))} r={4.5}>
        <title>{`${fmtDate(p.finished_at)}: ${fmt(Number(p.value))}${p.suppressed ? ` (${p.suppressed})` : ""}`}</title></circle>
        <rect x={x(i) - 12} y={0} width={24} height={H} fill="transparent"><title>{`${fmtDate(p.finished_at)}: ${fmt(Number(p.value))}`}</title></rect></g>)}
      <text x={P} y={H - 2}>{fmtDate(pts[0].finished_at)}</text>
      <text x={W - P} y={H - 2} textAnchor="end">{fmtDate(pts[pts.length - 1].finished_at)}</text>
    </svg>
    <figcaption className="geo-muted">{tr("Line: value per batch. Shaded band: 95% interval.")}</figcaption>
  </figure>;
}

/* ---------------------------------------------------------------------------------------------------------------------- overview */
function Overview({ status }: { status: any }) {
  const [q, setQ] = useSearchParams();
  const qs = new URLSearchParams();
  for (const k of ["batch_id", "provider", "market", "language", "cluster"]) { const v = q.get(k); if (v) qs.set(k, v); }
  const { d, err, reload } = useLoad<any>(`/api/geo/overview?${qs}`);
  if (err) return <Err e={err} onRetry={reload} />;
  if (!d) return <Skeleton rows={5} />;
  if (!d.batch) return <Empty title="No completed batch yet">{tr("Approve a panel and run a batch in Runs. Until then there is nothing measured to show.")}</Empty>;
  const set = (k: string, v: string) => { const n = new URLSearchParams(q); if (v) n.set(k, v); else n.delete(k); setQ(n); };
  const m = d.metrics, t = d.target, b = m.brands?.[t?.id] ?? {};
  const dict = status.metrics ?? {};
  return <div className="geo">
    <Synthetic on={d.batch.synthetic} />
    <div className="geo-filters" role="group" aria-label={tr("Filters")}>
      <label>{tr("Batch")}<select value={q.get("batch_id") ?? ""} onChange={(e) => set("batch_id", e.target.value)}>
        <option value="">{tr("Latest")}</option>
        {d.batches.map((x: any) => <option key={x.id} value={x.id}>{`${fmtDate(x.finished_at)} · ${x.panel_key} v${x.panel_version} · ${tr(humanize(x.purpose))}${x.synthetic ? ` · ${tr("synthetic")}` : ""}`}</option>)}
      </select></label>
      <label>{tr("Provider")}<select value={q.get("provider") ?? ""} onChange={(e) => set("provider", e.target.value)}>
        <option value="">{tr("All (equal weight)")}</option>{d.providers.map((p: string) => <option key={p} value={p}>{p}</option>)}</select></label>
      {(["market", "language", "cluster"] as const).map((k) => <label key={k}>{tr(humanize(k))}<select value={q.get(k) ?? ""} onChange={(e) => set(k, e.target.value)}>
        <option value="">{tr("All")}</option>{(d.filters[k] ?? []).map((v: string) => <option key={v} value={v}>{humanize(v)}</option>)}</select></label>)}
    </div>
    <p className="geo-muted">{tr("{} valid answers of {} attempted ({} coverage) · panel {} v{} · cohort {} · {} reviewed by a person · extractor {}",
      number(m.valid), number(m.attempted), pct(m.coverage), d.batch.panel_key, d.batch.panel_version, d.batch.report_cohort, number(m.reviewed), m.extractor_version)}</p>
    <div className="geo-tiles">
      {b.cav && <Tile label="Commercial AI Visibility" r={b.cav} unit="score" help={dict.cav?.definition} />}
      <Tile label="Recommendation rate" r={b.recommendation_rate} help={dict.recommendation_rate?.definition} />
      <Tile label="Visibility" r={b.visibility} help={dict.visibility?.definition} />
      <Tile label="Share of voice" r={b.share_of_voice} help={dict.share_of_voice?.definition} />
      <Tile label="Top-3 rate" r={b.top3_rate} help={dict.top3_rate?.definition} />
      <Tile label="Mean rank when ranked" r={b.mean_rank} unit="rank" help={dict.mean_rank?.definition} />
      <Tile label="Owned citation exposure" r={b.owned_citation_rate} help={dict.owned_citation_rate?.definition} />
      <Tile label="Independent evidence exposure" r={b.independent_evidence_rate} help={dict.independent_evidence_rate?.definition} />
    </div>
    <div className="geo-two">
      <div className="geo-card"><h3>{tr("Recommendation rate over time")}</h3><Trend rows={d.trend} metric="recommendation_rate" /></div>
      <div className="geo-card"><h3>{tr("Answer quality")}</h3>
        <table className="geo-table"><tbody>
          {[["valid_answer_rate", m.global.valid_answer_rate], ["search_activation", m.global.search_activation], ["citation_concentration", m.global.citation_concentration],
            ["stability", m.stability]].map(([k, r]: any) => <tr key={k}><th scope="row" title={dict[k]?.definition}>{tr(dict[k]?.label ?? k)}</th>
            <td className="num">{r?.value == null ? "–" : dict[k]?.unit === "rate" ? pct(r.value) : r.value.toFixed(2)}</td>
            <td className="geo-muted">{r?.suppressed ? tr(r.suppressed) : r?.ci_low != null ? `95% ${pct(r.ci_low)}–${pct(r.ci_high)}` : ""}</td></tr>)}
        </tbody></table></div>
    </div>
    <details className="geo-card"><summary>{tr("How these numbers are made")}</summary>
      <table className="geo-table"><tbody>{Object.entries(dict).map(([k, v]: any) => <tr key={k}><th scope="row">{tr(v.label)}</th><td>{tr(v.definition)}</td></tr>)}</tbody></table>
      <p className="geo-muted">{tr("Rates are counted per valid answer. Intervals resample prompts (all providers and repetitions of a prompt move together), because repeated answers to one prompt are not independent. A figure carried by fewer than 15 prompts, or with answer coverage below 90%, is greyed and not reportable. API answers can differ from what a person sees in a consumer app.")}</p>
    </details>
  </div>;
}

/* ---------------------------------------------------------------------------------------------------------------------- answers */
function highlight(text: string, mentions: any[]) {
  const spans = mentions.flatMap((m: any) => (m.spans ?? []).map((s: any) => ({ s: s[0] ?? s.start, e: s[1] ?? s.end, us: m.is_target, name: m.name })))
    .filter((x) => Number.isInteger(x.s) && Number.isInteger(x.e)).sort((a, b) => a.s - b.s);
  const out: (string | JSX.Element)[] = [];
  let at = 0;
  spans.forEach((x, i) => { if (x.s < at) return; out.push(text.slice(at, x.s)); out.push(<mark key={i} className={x.us ? "us" : ""} title={x.name}>{text.slice(x.s, x.e)}</mark>); at = x.e; });
  out.push(text.slice(at));
  return out;
}

function AnswerDetail({ id, canManage }: { id: string; canManage: boolean }) {
  const { d, err, reload } = useLoad<any>(`/api/geo/answers/${id}`);
  const [form, setForm] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<unknown>(null);
  if (err) return <Err e={err} onRetry={reload} />;
  if (!d) return <Skeleton rows={6} />;
  const cur = d.recommendations.filter((r: any) => r.extractor_version === d.extraction?.extractor_version);
  const save = async () => {
    setBusy(true); setMsg(null);
    try { await post(`/api/geo/answers/${id}/review`, { ...form, rank: form.rank ? Number(form.rank) : null, relation: form.mentioned ? form.relation : null }); setForm(null); reload(); }
    catch (e) { setMsg(e); } finally { setBusy(false); }
  };
  return <div className="geo">
    <p><Link to={`/geo/answers?batch_id=${d.batch_id}`}>{tr("← All answers")}</Link></p>
    <Synthetic on={d.synthetic} />
    <div className="geo-card"><h3>{tr("Prompt {} (version {})", d.prompt, d.prompt_version)}</h3>
      <p>{d.prompt_text}</p>
      <p className="geo-muted">{[d.provider, humanize(d.mode), d.actual_model ?? d.model_id, `${tr("repetition")} ${d.repetition}`, d.market, d.language,
        fmtDateTime(d.observed_at), d.cost_usd != null ? `$${Number(d.cost_usd).toFixed(4)} (${humanize(d.cost_basis)})` : null,
        d.search_used == null ? tr("search unknown") : d.search_used ? tr("searched the web") : tr("no web search")].filter(Boolean).join(" · ")}</p>
      {!d.valid && <p><Badge kind="warn">{tr("Not counted")}</Badge> {tr(d.invalid_reason ?? "")}</p>}
      {d.exposed_queries?.length > 0 && <p className="geo-muted">{tr("Search queries the system showed:")} {d.exposed_queries.join(" · ")}</p>}
    </div>
    <div className="geo-answer" tabIndex={0} aria-label={tr("Answer text")}>{d.text ? highlight(d.text, d.mentions) : tr("No answer text.")}</div>
    <div className="geo-two">
      <div className="geo-card"><h3>{tr("What the extractor read ({})", d.extraction?.extractor_version ?? "–")}</h3>
        {cur.length ? <table className="geo-table"><thead><tr><th>{tr("Brand")}</th><th>{tr("Relation")}</th><th className="num">{tr("Rank")}</th><th>{tr("Confidence")}</th>{canManage && <th />}</tr></thead>
          <tbody>{cur.map((r: any) => <tr key={r.brand_id} className={r.is_target ? "us" : ""}><th scope="row">{r.name}</th>
            <td><Badge kind={relKind(r.relation)}>{REL[r.relation] ?? r.relation}</Badge></td><td className="num">{r.rank ?? "–"}</td><td>{tr(humanize(r.confidence))}</td>
            {canManage && <td><button type="button" className="link" onClick={() => setForm({ brand_id: r.brand_id, name: r.name, mentioned: true, relation: r.relation, rank: r.rank ?? "" })}>{tr("Correct")}</button></td>}</tr>)}</tbody></table>
          : <p className="geo-muted">{tr("No tracked brand found in this answer.")}</p>}
        {d.extraction?.detail?.candidates?.length > 0 && <p className="geo-muted">{tr("Untracked names presented as options:")} {d.extraction.detail.candidates.join(", ")}</p>}
        {form && <div className="geo-form" role="group" aria-label={tr("Review")}>
          <b>{tr("Your reading for {}", form.name)}</b>
          <div className="row">
            <label><span><input type="checkbox" checked={form.mentioned} onChange={(e) => setForm({ ...form, mentioned: e.target.checked })} /> {tr("Named in the answer")}</span></label>
            {form.mentioned && <label>{tr("Relation")}<select value={form.relation ?? ""} onChange={(e) => setForm({ ...form, relation: e.target.value })}>
              {Object.entries(REL).map(([k, v]) => <option key={k} value={k}>{tr(v)}</option>)}</select></label>}
            {form.mentioned && <label>{tr("Rank in an ordered list")}<input type="number" min={1} max={50} value={form.rank} onChange={(e) => setForm({ ...form, rank: e.target.value })} /></label>}
          </div>
          <label>{tr("Note")}<input maxLength={1000} value={form.note ?? ""} onChange={(e) => setForm({ ...form, note: e.target.value })} /></label>
          {msg != null && <Err e={msg} />}
          <div className="geo-btns"><button type="button" disabled={busy} onClick={save}>{tr("Save review")}</button><button type="button" className="secondary" onClick={() => setForm(null)}>{tr("Cancel")}</button></div>
        </div>}
      </div>
      <div className="geo-card"><h3>{tr("Sources")}</h3>
        {d.sources.length ? <table className="geo-table"><thead><tr><th>{tr("Site")}</th><th>{tr("Type")}</th><th>{tr("How")}</th></tr></thead>
          <tbody>{d.sources.map((s: any, i: number) => <tr key={i}><td><a href={s.precision === "url" ? s.canonical_url : s.original_url} target="_blank" rel="noreferrer noopener">{s.title || s.registrable_domain}</a>
            <div className="geo-muted">{s.registrable_domain}{s.precision === "domain" ? ` · ${tr("domain only")}` : ""}</div></td>
            <td>{tr(humanize(s.source_type))}{s.owner ? ` (${s.owner})` : ""}</td><td>{tr(humanize(s.relation))}</td></tr>)}</tbody></table>
          : <p className="geo-muted">{tr("The answer cites no source.")}</p>}
      </div>
    </div>
    {d.reviews.length > 0 && <div className="geo-card"><h3>{tr("Reviews")}</h3><ul>{d.reviews.map((r: any) => <li key={r.id}>
      {fmtDateTime(r.created_at)} · {r.reviewer}: {r.name} — {r.mentioned ? `${tr(REL[r.relation] ?? r.relation)}${r.rank ? ` #${r.rank}` : ""}` : tr("not named")}{r.note ? ` · ${r.note}` : ""}</li>)}</ul></div>}
    <p className="geo-muted">{d.has_raw ? tr("The provider's raw response is stored unchanged (sha256 {}…, {}).", String(d.payload_sha256).slice(0, 12), d.adapter_version) : tr("No raw response stored.")}</p>
  </div>;
}

function Answers() {
  const [q, setQ] = useSearchParams();
  const page = Number(q.get("page") ?? 0);
  const qs = new URLSearchParams(q); qs.delete("page"); qs.set("limit", "50"); qs.set("offset", String(page * 50));
  const { d, err, reload } = useLoad<any>(`/api/geo/answers?${qs}`);
  if (err) return <Err e={err} onRetry={reload} />;
  if (!d) return <Skeleton rows={6} />;
  if (!d.total) return <Empty title="No answers">{tr("No answers match, or no batch has completed yet.")}</Empty>;
  const go = (p: number) => { const n = new URLSearchParams(q); n.set("page", String(p)); setQ(n); };
  return <div className="geo">
    <p className="geo-muted">{tr("{} answers. Open one to read it in full with its sources and the extractor's reading.", number(d.total))}</p>
    <div className="table-wrap" tabIndex={0} role="region" aria-label={tr("Answers")}>
      <table className="geo-table"><thead><tr><th>{tr("Prompt")}</th><th>{tr("Provider")}</th><th>{tr("Brands")}</th><th className="num">{tr("Citations")}</th></tr></thead>
        <tbody>{d.answers.map((a: any) => <tr key={a.id}>
          <td><Link to={`/geo/answers/${a.id}`}>{a.prompt}</Link> <span className="geo-muted">#{a.repetition}</span><div className="geo-muted">{a.prompt_text}</div>
            {!a.valid && <Badge kind="warn">{tr("Not counted")}</Badge>}</td>
          <td>{a.provider}<div className="geo-muted">{humanize(a.mode)}</div></td>
          <td><div className="geo-chips">{a.brands.map((b: any) => <Badge key={b.brand_id} kind={b.is_target ? "info" : relKind(b.relation)}>{`${b.name}${b.rank ? ` #${b.rank}` : ""} · ${tr(REL[b.relation] ?? b.relation)}`}</Badge>)}</div></td>
          <td className="num">{a.citations}</td></tr>)}</tbody></table>
    </div>
    <div className="geo-btns">{page > 0 && <button type="button" className="secondary" onClick={() => go(page - 1)}>{tr("Previous")}</button>}
      {(page + 1) * 50 < d.total && <button type="button" className="secondary" onClick={() => go(page + 1)}>{tr("Next")}</button>}</div>
  </div>;
}

/* ---------------------------------------------------------------------------------------------------------------------- competitors & sources */
function Competitors() {
  const [q] = useSearchParams();
  const { d, err, reload } = useLoad<any>(`/api/geo/competitors?${new URLSearchParams(q)}`);
  if (err) return <Err e={err} onRetry={reload} />;
  if (!d) return <Skeleton rows={6} />;
  if (!d.batch_id) return <Empty title="No completed batch yet" />;
  return <div className="geo">
    <Synthetic on={d.synthetic} />
    <div className="geo-card"><h3>{tr("Recommendation rate in the peer cohort ({})", d.cohort)}</h3>
      <div className="table-wrap" tabIndex={0} role="region" aria-label={tr("Leaderboard")}>
        <table className="geo-table"><thead><tr><th>{tr("Firm")}</th><th className="num">{tr("Recommended")}</th><th>{tr("95% interval")}</th><th className="num">{tr("Named")}</th><th className="num">{tr("Share of voice")}</th></tr></thead>
          <tbody>{d.leaderboard.map((r: any) => <tr key={r.brand_id} className={r.is_target ? "us" : ""}><th scope="row">{r.name}</th>
            <td className="num">{pct(r.recommendation_rate.value)}</td><td><CiBar r={{ ...r.recommendation_rate, suppressed: r.suppressed }} /></td>
            <td className="num">{pct(r.visibility.value)}</td><td className="num">{pct(r.share_of_voice.value)}</td></tr>)}</tbody></table>
      </div>
      <p className="geo-muted">{tr("Bars show the rate; whiskers its 95% interval. Overlapping intervals mean the order between two firms is not established.")}</p>
    </div>
    <div className="geo-two">
      <div className="geo-card"><h3>{tr("Named in the same answers as us")}</h3>
        {d.co_occurrence.length ? <table className="geo-table"><tbody>{d.co_occurrence.slice(0, 12).map((r: any) => <tr key={r.brand_id}><th scope="row">{r.name}</th>
          <td className="num">{pct(r.share)}</td><td className="geo-muted">{tr("{} answers", number(r.answers))}</td></tr>)}</tbody></table> : <p className="geo-muted">{tr("We were not named in any answer.")}</p>}</div>
      <div className="geo-card"><h3>{tr("Untracked firms presented as options")}</h3>
        {d.candidates.length ? <table className="geo-table"><tbody>{d.candidates.slice(0, 15).map((c: any) => <tr key={c.name}><th scope="row">{c.name}</th>
          <td className="geo-muted">{tr("{} answers · {} prompts", number(c.answers), number(c.prompts))}</td></tr>)}</tbody></table>
          : <p className="geo-muted">{tr("None. Every firm presented as an option is tracked.")}</p>}
        <p className="geo-muted">{tr("Adding one to the competitor tracker needs a new cohort version before it counts in share of voice.")}</p></div>
    </div>
  </div>;
}

function Sources() {
  const [q] = useSearchParams();
  const { d, err, reload } = useLoad<any>(`/api/geo/sources?${new URLSearchParams(q)}`);
  if (err) return <Err e={err} onRetry={reload} />;
  if (!d) return <Skeleton rows={6} />;
  if (!d.batch_id || !d.domains.length) return <Empty title="No citations yet">{tr("Answers that searched the web will list the sites they cite here.")}</Empty>;
  const total = Object.values(d.by_type).reduce((a: number, b: any) => a + Number(b), 0) as number;
  return <div className="geo">
    <Synthetic on={d.synthetic} />
    <div className="geo-card"><h3>{tr("Citations by type of site")}</h3>
      <table className="geo-table"><tbody>{Object.entries(d.by_type).sort((a: any, b: any) => b[1] - a[1]).map(([k, v]: any) => <tr key={k}><th scope="row">{tr(humanize(k))}</th>
        <td className="num">{number(v)}</td><td><CiBar r={{ value: v / total }} /></td></tr>)}</tbody></table></div>
    <div className="geo-card"><h3>{tr("Cited sites")}</h3>
      <div className="table-wrap" tabIndex={0} role="region" aria-label={tr("Cited sites")}>
        <table className="geo-table"><thead><tr><th>{tr("Site")}</th><th>{tr("Type")}</th><th className="num">{tr("Answers")}</th><th className="num">{tr("Prompts")}</th>
          <th className="num">{tr("Providers")}</th><th className="num">{tr("Also name us")}</th></tr></thead>
          <tbody>{d.domains.map((r: any) => <tr key={r.domain}><th scope="row">{r.domain}{r.precision === "domain" && <div className="geo-muted">{tr("domain only")}</div>}</th>
            <td>{tr(humanize(r.source_type))}{r.owner_name ? ` (${r.owner_name})` : ""}</td><td className="num">{number(r.answers)}</td><td className="num">{number(r.prompts)}</td>
            <td className="num">{number(r.providers)}</td><td className="num">{pct(r.answers ? r.with_target / r.answers : null)}</td></tr>)}</tbody></table>
      </div>
      <p className="geo-muted">{tr("A cited page is not the full set of pages a system read. Unlisted sites stay 'unknown' rather than guessed.")}</p>
    </div>
  </div>;
}

/* ---------------------------------------------------------------------------------------------------------------------- action center */
function Actions({ status }: { status: any }) {
  const { d, err, reload } = useLoad<any>("/api/geo/actions");
  const [batches, setBatches] = useState<any[]>([]);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<unknown>(null);
  const [filter, setFilter] = useState("open");
  useEffect(() => { if (status.can_manage) api("/api/geo/batches").then((x) => setBatches(x.batches.filter((b: any) => b.status === "complete"))).catch(() => undefined); }, [status.can_manage]);
  if (err) return <Err e={err} onRetry={reload} />;
  if (!d) return <Skeleton rows={5} />;
  const run = async (f: () => Promise<unknown>) => { setBusy(true); setMsg(null); try { await f(); reload(); } catch (e) { setMsg(e); } finally { setBusy(false); } };
  const list = d.actions.filter((a: any) => filter === "all" || (filter === "open" ? !["closed", "rejected"].includes(a.status) : a.status === filter));
  return <div className="geo">
    <p className="geo-muted">{tr("Each action comes from a measured gap in a completed batch and links to the answers behind it. Changes to public content still go through the verified claims register. Approving needs the approver role.")}</p>
    <div className="geo-filters">
      <label>{tr("Show")}<select value={filter} onChange={(e) => setFilter(e.target.value)}>
        <option value="open">{tr("Open")}</option><option value="all">{tr("All")}</option>
        {Object.keys(d.transitions).map((s) => <option key={s} value={s}>{tr(humanize(s))}</option>)}</select></label>
      {d.can_manage && batches.length > 0 && <label>{tr("Find gaps in batch")}<select disabled={busy} defaultValue="" onChange={(e) => e.target.value && run(() => post("/api/geo/actions/generate", { batch_id: e.target.value }))}>
        <option value="">{tr("Choose a completed batch")}</option>
        {batches.map((b: any) => <option key={b.id} value={b.id}>{`${fmtDate(b.finished_at)} · ${b.panel_key}${b.synthetic ? ` · ${tr("synthetic")}` : ""}`}</option>)}</select></label>}
    </div>
    {msg != null && <Err e={msg} />}
    {!list.length ? <Empty title="No actions">{tr("Run the gap finder on a completed batch. It only proposes actions where the data shows a gap.")}</Empty> :
      <div className="geo-actions-list">{list.map((a: any) => <article key={a.id} className="geo-action">
        <div className="geo-chips"><Badge kind={a.priority_band === "high" ? "warn" : a.priority_band === "medium" ? "info" : ""}>{`${tr(humanize(a.priority_band))} · ${Number(a.priority).toFixed(0)}`}</Badge>
          <Badge>{humanize(a.category)}</Badge><Badge kind={a.status === "approved" ? "ok" : a.status === "rejected" ? "bad" : ""}>{humanize(a.status)}</Badge>
          {a.evidence?.synthetic && <Badge kind="warn">{tr("Synthetic")}</Badge>}</div>
        <h3>{a.title}</h3>
        <p>{a.problem}</p>
        <details><summary>{tr("Evidence, hypotheses and test design")}</summary>
          <dl>
            <dt>{tr("Recommended change")}</dt><dd>{a.recommended_change}</dd>
            <dt>{tr("Hypotheses")}</dt><dd><ul>{(a.hypotheses ?? []).map((h: string) => <li key={h}>{h}</li>)}</ul></dd>
            <dt>{tr("Alternatives")}</dt><dd><ul>{(a.alternatives ?? []).map((h: string) => <li key={h}>{h}</li>)}</ul></dd>
            <dt>{tr("Success metrics")}</dt><dd>{(a.success_metrics ?? []).join("; ")}</dd>
            <dt>{tr("Guardrails")}</dt><dd>{(a.guardrail_metrics ?? []).join("; ") || "–"}</dd>
            <dt>{tr("Test design")}</dt><dd>{a.test_design ?? "–"}</dd>
            <dt>{tr("Effort · owner")}</dt><dd>{`${a.effort_range ?? "–"} · ${a.owner_role ?? "–"}`}{a.dependencies?.length ? ` · ${tr("needs")}: ${a.dependencies.join(", ")}` : ""}</dd>
            <dt>{tr("Priority inputs")}</dt><dd className="geo-muted">{Object.entries(a.priority_inputs ?? {}).map(([k, v]) => `${k}: ${v}`).join(" · ")}</dd>
            <dt>{tr("Review by")}</dt><dd>{fmtDate(a.review_date)}{a.assignee ? ` · ${a.assignee}` : ""}</dd>
            <dt>{tr("Answers")}</dt><dd>{(a.evidence?.answer_ids ?? []).map((id: string, i: number) => <Fragment key={id}>{i > 0 && " · "}<Link to={`/geo/answers/${id}`}>{i + 1}</Link></Fragment>)}
              {a.evidence?.prompts ? <div className="geo-muted">{tr("Prompts")}: {(Array.isArray(a.evidence.prompts) ? a.evidence.prompts : []).join(", ")}</div> : null}</dd>
          </dl>
        </details>
        {d.can_manage && (d.transitions[a.status] ?? []).length > 0 && <div className="geo-btns">
          {d.transitions[a.status].filter((s: string) => s !== "approved" || d.can_approve).map((s: string) =>
            <button key={s} type="button" className={s === "rejected" ? "secondary" : ""} disabled={busy} onClick={() => run(() => patch(`/api/geo/actions/${a.id}`, { status: s }))}>{tr(`Mark ${humanize(s).toLowerCase()}`)}</button>)}
        </div>}
      </article>)}</div>}
  </div>;
}

/* ---------------------------------------------------------------------------------------------------------------------- review queue */
function Review() {
  const { d, err, reload } = useLoad<any>("/api/geo/review-queue");
  if (err) return <Err e={err} onRetry={reload} />;
  if (!d) return <Skeleton rows={5} />;
  return <div className="geo">
    <p className="geo-muted">{tr("Readings the extractor is unsure of, and every negative one, for a person to confirm or correct. A review overrides the extractor in all metrics; the extractor's own reading is kept. {} answers reviewed in this batch.", number(d.reviewed))}</p>
    {!d.items.length ? <Empty title="Nothing to review" /> :
<div className="table-wrap" tabIndex={0} role="region" aria-label={tr("Table")}>      <table className="geo-table"><thead><tr><th>{tr("Answer")}</th><th>{tr("Brand")}</th><th>{tr("Reading")}</th><th>{tr("Why")}</th><th /></tr></thead>
        <tbody>{d.items.map((r: any) => <tr key={`${r.answer_id}-${r.brand_id}`} className={r.is_target ? "us" : ""}>
          <td><Link to={`/geo/answers/${r.answer_id}`}>{r.prompt}</Link> <span className="geo-muted">{r.provider}</span></td><td>{r.brand}</td>
          <td><Badge kind={relKind(r.relation)}>{REL[r.relation] ?? r.relation}</Badge>{r.rank ? ` #${r.rank}` : ""}<div className="geo-muted">{r.rationale}</div></td>
          <td>{tr(r.reason)}</td><td>{r.reviewed ? <Badge kind="ok">{tr("Reviewed")}</Badge> : null}</td></tr>)}</tbody></table></div>}
  </div>;
}

/* ---------------------------------------------------------------------------------------------------------------------- prompts & panels */
function Prompts({ status }: { status: any }) {
  const [kind, setKind] = useState("");
  const { d, err, reload } = useLoad<any>(`/api/geo/prompts${kind ? `?kind=${kind}` : ""}`);
  const panels = useLoad<any>("/api/geo/panels");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<unknown>(null);
  const [draft, setDraft] = useState<any>(null);
  if (err || panels.err) return <Err e={err ?? panels.err} onRetry={() => { reload(); panels.reload(); }} />;
  if (!d || !panels.d) return <Skeleton rows={6} />;
  const act = async (f: () => Promise<unknown>) => { setBusy(true); setMsg(null); try { await f(); reload(); panels.reload(); } catch (e) { setMsg(e); } finally { setBusy(false); } };
  return <div className="geo">
    {msg != null && <Err e={msg} />}
    <div className="geo-card"><h3>{tr("Panels")}</h3>
      <p className="geo-muted">{tr("A panel is a frozen set of prompt versions. Benchmarks run only on an approved panel; approving it also approves its prompts. A change is a new panel version.")}</p>
      <div className="table-wrap" tabIndex={0} role="region" aria-label={tr("Panels")}><table className="geo-table"><thead><tr><th>{tr("Panel")}</th><th>{tr("Kind")}</th><th className="num">{tr("Prompts")}</th><th>{tr("Status")}</th><th /></tr></thead>
        <tbody>{panels.d.panels.map((p: any) => <tr key={p.id}><th scope="row">{p.key} v{p.version}<div className="geo-muted">{p.description}</div></th>
          <td>{tr(humanize(p.kind))}</td><td className="num">{p.prompts}</td>
          <td><Badge kind={p.status === "approved" ? "ok" : p.status === "draft" ? "info" : ""}>{humanize(p.status)}</Badge>{p.approved_by ? <div className="geo-muted">{p.approved_by}</div> : null}</td>
          <td>{status.can_approve && p.status === "draft" && <button type="button" disabled={busy} onClick={() => act(() => post(`/api/geo/panels/${p.id}/approve`))}>{tr("Approve")}</button>}</td></tr>)}</tbody></table></div>
    </div>
    <div className="geo-card"><h3>{tr("Prompts")}</h3>
      <div className="geo-filters"><label>{tr("Kind")}<select value={kind} onChange={(e) => setKind(e.target.value)}><option value="">{tr("All")}</option>
        {["commercial", "branded", "comparison", "employer", "discovery"].map((k) => <option key={k} value={k}>{tr(humanize(k))}</option>)}</select></label>
        {status.can_manage && <button type="button" className="secondary" onClick={() => setDraft({ kind: "commercial", text: "", market: "europe", language: "en", cluster: "" })}>{tr("Propose a prompt")}</button>}</div>
      {draft && <div className="geo-form" role="group" aria-label={tr("New prompt")}>
        <label>{tr("Text")}<textarea rows={2} maxLength={1000} value={draft.text} onChange={(e) => setDraft({ ...draft, text: e.target.value })} /></label>
        <div className="row">{(["kind", "market", "language", "cluster", "sector", "service", "stage"] as const).map((k) => <label key={k}>{tr(humanize(k))}
          {k === "kind" ? <select value={draft.kind} onChange={(e) => setDraft({ ...draft, kind: e.target.value })}>{["commercial", "branded", "comparison", "employer", "discovery"].map((x) => <option key={x} value={x}>{x}</option>)}</select>
            : <input value={draft[k] ?? ""} onChange={(e) => setDraft({ ...draft, [k]: e.target.value || undefined })} />}</label>)}</div>
        <div className="geo-btns"><button type="button" disabled={busy || draft.text.length < 8} onClick={() => act(async () => { await post("/api/geo/prompts", { ...draft, cluster: draft.cluster || "unclustered" }); setDraft(null); })}>{tr("Save as proposed")}</button>
          <button type="button" className="secondary" onClick={() => setDraft(null)}>{tr("Cancel")}</button></div>
      </div>}
      <div className="table-wrap" tabIndex={0} role="region" aria-label={tr("Prompts")}>
        <table className="geo-table"><thead><tr><th>{tr("Code")}</th><th>{tr("Prompt")}</th><th>{tr("Segment")}</th><th className="num">{tr("Priority")}</th><th>{tr("Status")}</th><th /></tr></thead>
          <tbody>{d.prompts.map((p: any) => <tr key={p.id}><th scope="row">{p.code}<div className="geo-muted">v{p.version}</div></th><td>{p.text}</td>
            <td className="geo-muted">{[p.market, p.language, p.cluster, p.sector, p.service, p.stage].filter(Boolean).map((x: string) => humanize(x)).join(" · ")}</td>
            <td className="num" title={tr("Heuristic, pending analyst review")}>{p.priority == null ? "–" : Number(p.priority).toFixed(2)}</td>
            <td><Badge kind={p.status === "approved" ? "ok" : p.status === "rejected" ? "bad" : ""}>{humanize(p.status)}</Badge></td>
            <td>{status.can_approve && p.status === "proposed" && <span className="geo-btns">
              <button type="button" className="link" disabled={busy} onClick={() => act(() => post(`/api/geo/prompts/${p.id}/status`, { status: "approved" }))}>{tr("Approve")}</button>
              <button type="button" className="link" disabled={busy} onClick={() => act(() => post(`/api/geo/prompts/${p.id}/status`, { status: "rejected" }))}>{tr("Reject")}</button></span>}</td></tr>)}</tbody></table>
      </div>
    </div>
  </div>;
}

/* ---------------------------------------------------------------------------------------------------------------------- runs */
function Runs({ status }: { status: any }) {
  const { d, err, reload } = useLoad<any>("/api/geo/batches");
  const panels = useLoad<any>("/api/geo/panels");
  const [form, setForm] = useState<any>({ panel_id: "", surfaces: [] as string[], repetitions: 3, purpose: "benchmark" });
  const [est, setEst] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<unknown>(null);
  const usable = useMemo(() => (status.providers ?? []).filter((p: any) => !p.blocked), [status.providers]);
  useEffect(() => { if (d?.batches?.some((b: any) => ["queued", "running"].includes(b.status))) { const t = window.setTimeout(reload, 8000); return () => window.clearTimeout(t); } }, [d, reload]);
  if (err || panels.err) return <Err e={err ?? panels.err} onRetry={reload} />;
  if (!d || !panels.d) return <Skeleton rows={5} />;
  const surfaces = form.surfaces.map((s: string) => { const [provider, mode] = s.split("/"); return { provider, mode }; });
  const body = { ...form, surfaces, repetitions: Number(form.repetitions) };
  const estimate = async () => { setBusy(true); setMsg(null); try { setEst(await post("/api/geo/batches/estimate", body)); } catch (e) { setMsg(e); } finally { setBusy(false); } };
  const submit = async () => { setBusy(true); setMsg(null); try { await post("/api/geo/batches", { ...body, confirm_usd: est?.estimate_usd ?? null }); setEst(null); reload(); } catch (e) { setMsg(e); } finally { setBusy(false); } };
  const toggle = (s: string) => { setEst(null); setForm({ ...form, surfaces: form.surfaces.includes(s) ? form.surfaces.filter((x: string) => x !== s) : [...form.surfaces, s] }); };
  return <div className="geo">
    <div className="geo-card"><h3>{tr("Providers")}</h3>
      <div className="table-wrap" tabIndex={0} role="region" aria-label={tr("Providers")}><table className="geo-table"><tbody>{(status.providers ?? []).map((p: any) => <tr key={p.provider}><th scope="row">{p.provider}</th><td>{p.model ?? "–"}</td>
        <td>{p.blocked ? <><Badge kind="warn">{tr("Blocked")}</Badge> {tr(p.blocked)}</> : <Badge kind="ok">{p.synthetic ? tr("Synthetic, dev only") : tr("Ready")}</Badge>}</td>
        <td className="geo-muted">{p.modes.map((m: string) => humanize(m)).join(", ")}</td></tr>)}</tbody></table></div>
      <p className="geo-muted">{tr("Monthly cap ${} · spent ${} · reserved ${} ({}).", Number(status.spend?.cap_usd ?? status.monthly_cap_usd ?? 0).toFixed(2),
        Number(status.spend?.spent_usd ?? 0).toFixed(2), Number(status.spend?.reserved_usd ?? 0).toFixed(2), status.spend?.period ?? "")}
        {" "}{status.schedule_blocked ? tr("Weekly benchmark: {}.", tr(status.schedule_blocked)) : tr("Weekly benchmark is on.")}</p>
    </div>
    {status.can_manage && <div className="geo-card"><h3>{tr("New batch")}</h3>
      {!usable.length ? <p className="geo-muted">{tr("No provider can collect yet. Paid collection needs an API key, model and price per provider, RI_GEO_PAID_RUNS_ENABLED and a monthly cap, approved by the owner.")}</p> :
        <div className="geo-form">
          <div className="row">
            <label>{tr("Panel")}<select value={form.panel_id} onChange={(e) => { setEst(null); setForm({ ...form, panel_id: e.target.value }); }}>
              <option value="">{tr("Choose")}</option>{panels.d.panels.filter((p: any) => p.status !== "retired").map((p: any) =>
                <option key={p.id} value={p.id}>{`${p.key} v${p.version} (${tr(humanize(p.status))}, ${p.prompts})`}</option>)}</select></label>
            <label>{tr("Repetitions")}<input type="number" min={1} max={10} value={form.repetitions} onChange={(e) => { setEst(null); setForm({ ...form, repetitions: e.target.value }); }} /></label>
            <label>{tr("Purpose")}<select value={form.purpose} onChange={(e) => { setEst(null); setForm({ ...form, purpose: e.target.value }); }}>
              <option value="benchmark">{tr("Benchmark (approved panel)")}</option><option value="manual_test">{tr("Manual test")}</option><option value="smoke">{tr("Smoke test")}</option></select></label>
          </div>
          <fieldset><legend className="geo-muted">{tr("Providers and modes")}</legend><div className="geo-chips">
            {usable.flatMap((p: any) => p.modes.map((m: string) => `${p.provider}/${m}`)).map((s: string) =>
              <label key={s}><input type="checkbox" checked={form.surfaces.includes(s)} onChange={() => toggle(s)} /> {s.replace("/", " · ").replace("_", " ")}</label>)}</div></fieldset>
          <div className="geo-btns"><button type="button" className="secondary" disabled={busy || !form.panel_id || !form.surfaces.length} onClick={estimate}>{tr("Estimate cost")}</button>
            {est && !est.blocked && <button type="button" disabled={busy} onClick={submit}>{est.synthetic ? tr("Start {} synthetic runs", number(est.runs)) : tr("Confirm ${} and start {} runs", Number(est.estimate_usd).toFixed(2), number(est.runs))}</button>}</div>
          {est && <p className={est.blocked ? "geo-note warn" : "geo-muted"}>{est.blocked ? est.blocked.join("; ") :
            tr("{} prompts × {} provider modes × {} repetitions = {} runs. Estimated ${} of ${} left this month. Calls are reserved against the cap one by one; a call the cap cannot cover is not sent.",
              number(est.prompts), number(est.surfaces.length), number(est.repetitions), number(est.runs), Number(est.estimate_usd ?? 0).toFixed(2), Number(est.budget.remaining_usd).toFixed(2))}</p>}
          {msg != null && <Err e={msg} />}
        </div>}
    </div>}
    <div className="geo-card"><h3>{tr("Batches")}</h3>
      {!d.batches.length ? <p className="geo-muted">{tr("No batch yet.")}</p> :
<div className="table-wrap" tabIndex={0} role="region" aria-label={tr("Table")}>        <table className="geo-table"><thead><tr><th>{tr("Started")}</th><th>{tr("Panel")}</th><th>{tr("Status")}</th><th className="num">{tr("Runs")}</th><th className="num">{tr("Cost")}</th><th /></tr></thead>
          <tbody>{d.batches.map((b: any) => <tr key={b.id}><td>{fmtDateTime(b.created_at)}<div className="geo-muted">{b.requested_by} · {humanize(b.purpose)}{b.synthetic ? ` · ${tr("synthetic")}` : ""}</div></td>
            <td>{b.panel_key} v{b.panel_version}</td>
            <td><Badge kind={b.status === "complete" ? "ok" : ["failed", "blocked_budget"].includes(b.status) ? "bad" : "info"}>{humanize(b.status)}</Badge>{b.stop_reason ? <div className="geo-muted">{b.stop_reason}</div> : null}</td>
            <td className="num">{`${number(b.progress.done)}/${number(b.progress.total)}`}</td><td className="num">{`$${Number(b.progress.cost_usd).toFixed(2)}`}</td>
            <td>{b.status === "complete" ? <Link to={`/geo/overview?batch_id=${b.id}`}>{tr("Results")}</Link>
              : status.can_manage && ["queued", "running"].includes(b.status) ? <button type="button" className="link" onClick={() => post(`/api/geo/batches/${b.id}/cancel`).then(reload).catch(setMsg)}>{tr("Cancel")}</button> : null}</td></tr>)}</tbody></table></div>}
    </div>
  </div>;
}

/* ---------------------------------------------------------------------------------------------------------------------- shell */
export default function Geo() {
  const { view = "overview", id } = useParams();
  const nav = useNavigate();
  const { d: status, err, reload } = useLoad<any>("/api/geo/status");
  useEffect(() => { if (!VIEWS.some(([k]) => k === view)) nav("/geo/overview", { replace: true }); }, [view, nav]);
  if (err) return <Err e={err} onRetry={reload} />;
  if (!status) return <Skeleton rows={4} />;
  const header = <PageHeader eyebrow={tr("Competitors")} title={tr("AI search & brand intelligence")}
    sub={tr("How AI assistants answer the questions our buyers ask: who they name, recommend and cite, measured with intervals and turned into actions.")} />;
  if (!status.enabled) return <div className="geo">{header}<Empty title="Switched off">{tr("This module starts once the owner approves the pilot and RI_GEO_ENABLED is set. Paid answers additionally need RI_GEO_PAID_RUNS_ENABLED, provider keys, prices and a monthly cap.")}</Empty></div>;
  return <div className="geo">
    {header}
    <nav className="geo-tabs" aria-label={tr("AI search views")}>{VIEWS.map(([k, label]) => <NavLink key={k} to={`/geo/${k}`} className={({ isActive }) => (isActive || (k === view) ? "active" : "")}>{tr(label)}</NavLink>)}</nav>
    {view === "overview" && <Overview status={status} />}
    {view === "answers" && (id ? <AnswerDetail key={id} id={id} canManage={status.can_manage} /> : <Answers />)}
    {view === "competitors" && <Competitors />}
    {view === "sources" && <Sources />}
    {view === "actions" && <Actions status={status} />}
    {view === "review" && <Review />}
    {view === "prompts" && <Prompts status={status} />}
    {view === "runs" && <Runs status={status} />}
  </div>;
}
