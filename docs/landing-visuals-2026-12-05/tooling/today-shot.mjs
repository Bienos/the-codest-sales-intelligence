// The landing page's "real screen" card: renders the app's Today page with example data (every request answered here, nothing
// reaches a server) and saves it for frontend/public/landing/. Every company and person in it is an example.
// Run with the frontend dev server on :5173 (npm run dev), once per language, then convert:
//   node today-shot.mjs /tmp/today.png en && python3 webp.py /tmp/today.png ../../../frontend/public/landing/today
//   node today-shot.mjs /tmp/today-pl.png pl && python3 webp.py /tmp/today-pl.png ../../../frontend/public/landing/today-pl
import { createRequire } from "module"; const { chromium } = createRequire(new URL("../../../frontend/package.json", import.meta.url))("playwright");
const out = process.argv[2] || "today.png", lang = process.argv[3] === "pl" ? "pl" : "en";
const L = (en, pl) => (lang === "pl" ? pl : en);   // the example text in the screenshot's language
const day = (d) => new Date(Date.now() + d * 864e5).toISOString().slice(0, 10);
const iso = (d) => new Date(Date.now() + d * 864e5).toISOString();
const org = (id, name, country, region, extra = {}) => ({ id, name, country, region, priority: "A", relationship: null, people: 6, people_with_email: 4, logo_url: null, ...extra });
const A = org("00000000-0000-4000-8000-000000000001", "Example Bank AG", "DE", "DACH");
const B = org("00000000-0000-4000-8000-000000000002", "Example Pay AS", "NO", "Nordics");
const C = org("00000000-0000-4000-8000-000000000003", "Example Insurance SE", "SE", "Nordics", { relationship: "past_client" });
const D = org("00000000-0000-4000-8000-000000000004", "Example Fintech Ltd", "GB", "UK");
const E = org("00000000-0000-4000-8000-000000000005", "Example Leasing Sp. z o.o.", "PL", "Poland", { relationship: "in_talks" });
const person = (id, name, title) => ({ id, name, title });
const contact = (id, name, title, committee) => ({ ...person(id, name, title), photo_url: null, has_email: true, matches: true, committee });
const action = (o) => ({ more: 0, person: null, engagement: null, contacts: [], fit: null, regulation: false, rule_id: null, buyer: null, deadline: null, days_left: null, who: null, ...o });
const brief = {
  generated_at: iso(0), name: "Alex", since: iso(-1), last_visit: iso(-1),
  actions: [
    action({ key: "a1", kind: "signal", organization: A, title: L("Selected a new core banking platform", "Wybrał nową platformę bankowości centralnej"), text: L("“…has selected a new core banking platform and will migrate its retail book by 2027.”", "„…wybrał nową platformę bankowości centralnej i przeniesie na nią klientów detalicznych do 2027 r.”"),
      happened: day(-2), strength: 92, source: { name: "Example Bank AG newsroom", url: "https://example.invalid/newsroom" }, who: "CTO",
      opener: L("Congratulations on the core platform decision: migrations like this usually need extra integration hands in year one.", "Gratuluję decyzji o platformie: przy takich migracjach w pierwszym roku zwykle brakuje rąk do integracji."), opener_kind: "line",
      person: person("p1", "Example Person", "Chief Technology Officer"), contacts: [contact("p1", "Example Person", "Chief Technology Officer", "decides"), contact("p2", "Example Engineer", "Head of Integration", "uses")],
      fit: { service: "migration", name: L("Migration team", "Zespół migracyjny"), level: "strong", why: L("A platform change with a fixed date.", "Zmiana platformy z ustaloną datą.") } }),
    action({ key: "a2", kind: "tender", organization: E, title: L("Tender: data platform build and support", "Przetarg: budowa i utrzymanie platformy danych"), text: L("Invitation to tender for a data platform, 24 months.", "Zaproszenie do przetargu na platformę danych, 24 miesiące."), happened: day(-5), deadline: day(4), days_left: 4,
      strength: 84, source: { name: "Public tenders", url: "https://example.invalid/tender" }, fit: { service: "data", name: L("Data engineering", "Inżynieria danych"), level: "strong", why: L("Our league, our stack.", "Nasza liga, nasz stos.") } }),
    action({ key: "a3", kind: "signal", organization: B, title: L("Hiring 12 Java engineers for instant payments", "Rekrutuje 12 inżynierów Java do płatności natychmiastowych"), text: L("“…we are hiring 12 Java engineers…”", "„…zatrudniamy 12 inżynierów Java…”"), happened: day(-6), strength: 71,
      source: { name: "Job ads", url: "https://example.invalid/jobs" }, who: "VP Engineering", fit: { service: "staff_augmentation", name: L("Team extension", "Rozszerzenie zespołu"), level: "good", why: L("Sustained hiring means a capacity gap.", "Ciągła rekrutacja to luka w zasobach.") } }),
    action({ key: "a4", kind: "follow_up", organization: C, title: L("Follow up: proposal sent 9 days ago", "Przypomnij się: oferta wysłana 9 dni temu"), text: L("No reply yet to the proposal for the claims platform.", "Brak odpowiedzi na ofertę platformy szkód."), happened: day(-9), strength: 58 }),
    action({ key: "a5", kind: "signal", organization: D, title: L("Appointed a new Chief Technology Officer", "Powołał nowego dyrektora ds. technologii"), text: L("“…appoints a new Chief Technology Officer…”", "„…powołuje nowego dyrektora ds. technologii…”"), happened: day(-3), strength: 64,
      source: { name: "Trade news", url: "https://example.invalid/news" } }),
  ],
  done_today: [], queue: [], more_actions: 7, hidden: 0,
  new: [{ key: "n1", kind: "signal", at: iso(-.2), organization: D, text: L("Appointed a new CTO", "Nowy CTO"), url: null, in_list: "today" },
    { key: "n2", kind: "tender", at: iso(-.4), organization: E, text: L("Tender: data platform", "Przetarg: platforma danych"), deadline: day(4), in_list: "today" }],
  new_total: 2,
  week: { start: day(0), days: 14, deadlines: [
    { key: "d1", name: "Example Leasing Sp. z o.o.", organization_id: E.id, date: day(4), days_left: 4, title: L("Data platform tender", "Przetarg na platformę danych"), url: null, in_list: "today" },
    { key: "d2", name: "Example Agency", organization_id: null, date: day(12), days_left: 12, title: L("Contract renewal", "Odnowienie umowy"), url: null, in_list: null }],
    new: { signal: 3, tender: 1, reply: 0, campaign: 0 } },
  next_up: [{ organization: B, next_step: L("Intro call with VP Engineering", "Rozmowa wstępna z VP Engineering"), signal: L("Hiring 12 Java engineers", "Rekrutuje 12 inżynierów Java") }],
  sync: null, conversations: null,
};
const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
await ctx.addInitScript((l) => { localStorage.setItem("ri_token", "example"); localStorage.setItem("ri_language", l); }, lang);
const page = await ctx.newPage();
await page.route("**/api/**", (r) => {
  const p = new URL(r.request().url()).pathname;
  if (p === "/api/me") return r.fulfill({ json: { email: "alex@example.invalid", name: "Alex", role: "seller", permissions: [] } });
  if (p === "/api/today/brief") return r.fulfill({ json: brief });
  if (p === "/api/config") return r.fulfill({ json: { google_client_id: null, env: "development" } });
  if (p === "/api/nav/counts") return r.fulfill({ json: {} });
  if (p === "/api/approvals") return r.fulfill({ json: { items: [] } });
  return r.fulfill({ json: {} });
});
await page.goto("http://localhost:5173/today", { waitUntil: "networkidle" });
await page.waitForTimeout(1500);
await page.screenshot({ path: out });
await browser.close();
console.log("saved", out);
