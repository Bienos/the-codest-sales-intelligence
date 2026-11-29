/** The Revenue Intelligence mark: a viewfinder (four corners) around one pink square, "we know where to aim".
    `tone` sets the corner colour for light or navy backgrounds. */
export function RiMark({ size = 24, tone = "navy", ticks = true, className }: { size?: number; tone?: "navy" | "white"; ticks?: boolean; className?: string }) {
  const c = tone === "white" ? "#FFFFFF" : "#0D124C";
  return <svg className={className} width={size} height={size} viewBox="0 0 72 72" aria-hidden="true" focusable="false">
    <path d="M8 23V8h15M49 8h15v15M64 49v15H49M23 64H8V49" fill="none" stroke={c} strokeWidth="6" strokeLinecap="round" strokeLinejoin="round" />
    {ticks && size >= 28 && <g fill="#B87DFF"><rect x="34" y="15" width="4" height="7" rx="2" /><rect x="34" y="50" width="4" height="7" rx="2" /><rect x="15" y="34" width="7" height="4" rx="2" /><rect x="50" y="34" width="7" height="4" rx="2" /></g>}
    <rect x="26" y="26" width="20" height="20" rx="5" fill="#F2096E" />
  </svg>;
}
