import { Fragment, ReactNode } from "react";
import { Link } from "react-router-dom";

/* The Markdown the assistant writes: headings, paragraphs, bullet and numbered lists (one level of nesting), tables, > quotes, --- rules,
   ``` code blocks, **bold**, *italic*, `code` and links. Built as React elements (never innerHTML), so nothing in an answer can run as code.
   Links inside the app stay in the app; other links must be https. */

function inline(text: string, key: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(\*\*([^*]+)\*\*|`([^`]+)`|\[([^\]]+)\]\(([^)\s]+)\)|\*([^*\s][^*\n]*?)\*|\b_([^_\n]+)_\b)/g;
  let last = 0, m: RegExpExecArray | null, n = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const k = `${key}-${n++}`;
    if (m[2]) out.push(<b key={k}>{inline(m[2], k)}</b>);
    else if (m[3]) out.push(<code key={k}>{m[3]}</code>);
    else if (m[4]) {
      const href = m[5];
      if (/^\/(?!\/)/.test(href)) out.push(<Link key={k} to={href} className="md-in">{inline(m[4], k)}</Link>);
      else if (/^https:\/\//i.test(href)) out.push(<a key={k} href={href} target="_blank" rel="noopener noreferrer" className="md-out">{inline(m[4], k)}</a>);
      else out.push(m[4]);
    } else if (m[6] || m[7]) out.push(<i key={k}>{m[6] || m[7]}</i>);
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const cells = (row: string) => row.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
const BULLET = /^(\s*)([-*•]|\d+[.)])\s+/;
const isNumeric = (s: string) => /^[-+]?[€$£]?\s?[\d\s.,]+%?\s?(k|m|mln|tys\.?|EUR|PLN|GBP|USD|zł)?$/i.test(s.trim()) && /\d/.test(s);

type Item = { text: string; kids: string[]; kidsOrdered: boolean };

function list(lines: string[], i: number, key: string): [ReactNode, number] {
  const ordered = /^\s*\d+[.)]\s+/.test(lines[i]);
  const base = (BULLET.exec(lines[i])?.[1] ?? "").length;
  const items: Item[] = [];
  while (i < lines.length) {
    const line = lines[i];
    const m = BULLET.exec(line);
    if (m && m[1].length <= base + 1) {                                  // an item of this list
      items.push({ text: line.replace(BULLET, ""), kids: [], kidsOrdered: false });
      i++;
    } else if (m && items.length) {                                      // indented deeper: a child of the last item
      const last = items[items.length - 1];
      if (!last.kids.length) last.kidsOrdered = /^\s*\d+[.)]\s+/.test(line);
      last.kids.push(line.replace(BULLET, ""));
      i++;
    } else if (!m && items.length && /^\s{2,}\S/.test(line)) {           // a continuation line
      const last = items[items.length - 1];
      if (last.kids.length) last.kids[last.kids.length - 1] += " " + line.trim(); else last.text += " " + line.trim();
      i++;
    } else break;
  }
  const L = ordered ? "ol" : "ul";
  return [<L key={key}>{items.map((it, j) => {
    const K = it.kidsOrdered ? "ol" : "ul";
    return <li key={j}>{inline(it.text, `${key}i${j}`)}{it.kids.length > 0 && <K>{it.kids.map((k, x) => <li key={x}>{inline(k, `${key}i${j}k${x}`)}</li>)}</K>}</li>;
  })}</L>, i];
}

export function Markdown({ text }: { text: string }) {
  const lines = text.replace(/\r/g, "").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0, b = 0;
  const startsBlock = (l: string) => /^(#{1,4})\s+/.test(l) || BULLET.test(l) || /^\s*\|.*\|\s*$/.test(l) || /^\s*>/.test(l) || /^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(l) || /^\s*```/.test(l);
  while (i < lines.length) {
    const line = lines[i];
    const key = `b${b++}`;
    if (!line.trim()) { i++; continue; }
    const h = /^(#{1,4})\s+(.*)$/.exec(line);
    if (h) {
      const level = h[1].length;
      blocks.push(level <= 2 ? <h3 key={key} className="md-h2">{inline(h[2], key)}</h3> : level === 3 ? <h4 key={key} className="md-h3">{inline(h[2], key)}</h4>
        : <h5 key={key} className="md-h4">{inline(h[2], key)}</h5>);
      i++; continue;
    }
    if (/^\s*```/.test(line)) {
      const code: string[] = [];
      i++;
      while (i < lines.length && !/^\s*```/.test(lines[i])) code.push(lines[i++]);
      i++;
      blocks.push(<pre key={key} className="md-pre"><code>{code.join("\n")}</code></pre>);
      continue;
    }
    if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(line)) { blocks.push(<hr key={key} className="md-hr" />); i++; continue; }
    if (/^\s*>/.test(line)) {
      const quote: string[] = [];
      while (i < lines.length && /^\s*>/.test(lines[i])) quote.push(lines[i++].replace(/^\s*>\s?/, ""));
      blocks.push(<blockquote key={key} className="md-quote">{quote.map((t, j) => <Fragment key={j}>{j > 0 && <br />}{inline(t, `${key}q${j}`)}</Fragment>)}</blockquote>);
      continue;
    }
    if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
      const head = cells(line);
      const rows: string[][] = [];
      i += 2;
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) rows.push(cells(lines[i++]));
      const num = head.map((_, j) => rows.length > 0 && rows.every((r) => !r[j] || isNumeric(r[j])));
      blocks.push(<div key={key} className="md-table"><table>
        <thead><tr>{head.map((c, j) => <th key={j} scope="col" className={num[j] ? "num" : undefined}>{inline(c, `${key}h${j}`)}</th>)}</tr></thead>
        <tbody>{rows.map((r, ri) => <tr key={ri}>{r.map((c, j) => <td key={j} className={num[j] ? "num" : undefined}>{inline(c, `${key}r${ri}c${j}`)}</td>)}</tr>)}</tbody>
      </table></div>);
      continue;
    }
    if (BULLET.test(line)) {
      const [node, next] = list(lines, i, key);
      blocks.push(node); i = next; continue;
    }
    const para: string[] = [];
    while (i < lines.length && lines[i].trim() && !startsBlock(lines[i])) para.push(lines[i++]);
    if (!para.length) { para.push(lines[i++]); }
    blocks.push(<p key={key}>{para.map((t, j) => <Fragment key={j}>{j > 0 && <br />}{inline(t, `${key}p${j}`)}</Fragment>)}</p>);
  }
  return <div className="md">{blocks}</div>;
}
