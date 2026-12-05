import { tr } from "../locale";
import "../styles/icp-status.css";

/* The ICP status of a segment (build 16; backend ri/icp_status.py), as a small badge. Nothing is shown while the segment is not decided. */
export const STATUS_LABEL: Record<string, string> = { focus_now: "Focus now", build_next: "Build next", research_only: "Research only", strategic: "Strategic track" };

export function StatusBadge({ status }: { status?: string | null }) {
  if (!status) return null;
  return <span className={`icp-badge is-${status}`}>{tr(STATUS_LABEL[status] ?? status)}</span>;
}
