import { Err, Skeleton } from "../components/ui";
import { tr } from "../locale";
import "../styles/competitors.css";
import { Method, Patterns, Review, useCompetitors, type Ctx } from "./Competitors";

/** Parts of the competitor tracker shown outside the Competitors page: the review queue and the method (in Administration) and the
 *  patterns across the market (on Market trends). Each loads the tracker cut to what it reads (?view=review|method|patterns, 50 to 80 KB). */
export default function CompetitorExtra({ part }: { part: "review" | "method" | "patterns" }) {
  const { d, err, reload } = useCompetitors(true, part);
  if (err) return <Err e={err} onRetry={reload} />;
  if (!d) return <Skeleton rows={4} />;
  if (d.empty) return <p className="muted">{tr("No competitors loaded yet")}</p>;
  const all = [d.us, ...d.competitors];
  const ctx: Ctx = { d, all, byKey: Object.fromEntries(all.map((c: any) => [c.key, c])), reload, asOf: d.asOf };
  return <div className="ct">
    {part === "review" && (d.can?.manage ? <Review {...ctx} /> : <p className="muted">{tr("Only people who manage the competitor tracker can review moves.")}</p>)}
    {part === "method" && <Method {...ctx} />}
    {part === "patterns" && <Patterns {...ctx} />}
  </div>;
}
