"""Rule SRC-10: a job ad that says the team works with an outside engineering partner (4 Dec 2026).
The word check (signals.vendor_mention), the stored sentence on job_postings, the event and signal, the justjoin.it reader for our accounts,
the same event read from a job page by extraction, and the weekly search on job boards. Company names are invented; nothing here reads the web."""
import asyncio
import json
from datetime import UTC, datetime, timedelta, timezone

import httpx
import pytest

from ri.db import q1, qa
from ri.events.extract import process_document
from ri.ingest.pipeline import RunResult, upsert_document, upsert_job
from ri.ingest.process import process_run
from ri.signals import vendor_mention as vm
from ri.signals.baseline import import_baseline
from ri.signals.persist import sync_rule_versions
from ri.sources import justjoin, registry
from ri.sources.base import PolicyBlocked, SourceDocumentDraft

NOW = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)
PL_AD = ("Super Sklep to sieć drogerii. Szukamy osoby na stanowisko Senior Product Owner. Będziesz zarządzać hybrydowym zespołem wytwórczym, "
         "składającym się z developerów i testerów wewnętrznych oraz zewnętrznego partnera. Wymagania: doświadczenie w zarządzaniu zespołem developerskim, "
         "także z zewnętrznym dostawcą. Oferujemy pakiet medyczny i ubezpieczenie.")


# ------------------------------------------------------------------------------------------------------------------ the word check
@pytest.mark.parametrize("text,phrase", [
    (PL_AD, "zewnętrznym dostawcą"),            # a sentence naming the supplier outright wins over an earlier general one
    ("You will work closely with our external development partner in Poland.", "external development partner"),
    ("Coordinate the delivery of features with our nearshore team.", "nearshore team"),
    ("Du steuerst unsere externen Dienstleister bei der Softwareentwicklung.", "externen Dienstleister"),
    ("You will collaborate with internal consultants and external implementation partners.", "external implementation partners"),
    ("Koordynacja podwykonawców przy wdrożeniu nowej platformy e-commerce.", "podwykonawców"),
])
def test_sentences_that_name_an_outside_engineering_partner(text, phrase):
    hit = vm.find(text)
    assert hit and hit["phrase"] == phrase and phrase in hit["quote"] and len(hit["quote"]) <= vm.QUOTE_CHARS


@pytest.mark.parametrize("text", [
    "Communicate with external partners and clients about the roadmap.",                       # general words, nothing about building software
    "We are a software house delivering projects for our clients. You will work with external partners on software.",   # the supplier itself
    "BlueSoft to innowacyjny Software House. Koordynowanie współpracy z zewnętrznymi dostawcami.",
    "Doświadczenie w pracy w mniejszych strukturach (startupy, zwinne software house'y).",      # the candidate's past, not the employer's supplier
    "We work closely with clients as hands-on delivery partners.",
    "Work with technology partners such as Adobe and Mirakl.",                                  # product vendors, not engineering suppliers
    "Make it happen and work with it vendors.",
    "współpraca z podwykonawcami",                                                               # subcontractors, but not about software
    "Great benefits: pension, insurance.",
    "Manage relationships with third-party vendors for our e-commerce platform.",               # "platform" alone is not about building software
    "",
])
def test_sentences_that_do_not_count(text):
    assert vm.find(text) is None


# The first justjoin.it read in production (5 Dec 2026): seven ads matched, three of them wrongly and one the other way round.
@pytest.mark.parametrize("text,strength", [
    ("Koordynacja prac dwóch zespołów realizowanych przez zewnętrznych dostawców IT, w tym planowanie, priorytetyzacja i monitorowanie realizacji zadań.",
     "explicit"),                                                                                 # Medicover, Tech Lead: exactly what we look for
    ("Współpraca z zespołami architektów, analityków, Data Engineerów i dostawców zewnętrznych przy wdrażaniu docelowych rozwiązań.", "context"),
    ("Przejęcie repozytoriów kodu od dostawców zewnętrznych oraz ich standaryzacja in-house przy zachowaniu dobrych praktyk (Git, Docker, CI/CD)",
     "insourcing"),                                                                               # Comarch: taking the code back from its suppliers
    ("doświadczenia w zarządzaniu SLA, budżetem IT, ryzykiem operacyjnym oraz dostawcami zewnętrznymi", None),   # infrastructure suppliers
    ("Developing and troubleshooting integrations between the gateway and internal applications or external vendors.", None),   # systems, not suppliers
    ("W tej roli poprowadzisz złożone projekty, współpracując m.in.: z zespołami marketingu, sprzedaży, IT, techniki, obsługi klienta oraz partnerami zewnętrznymi.",
     None),                                                                                       # business partners
    ("Represent engineering in high-stakes technical decisions with external vendors, regulators, or enterprise architecture boards where relevant.", None),
    ("We are bringing the development of our mobile app in-house from an external development partner.", "insourcing"),
    ("Du übernimmst die Übernahme der Entwicklung von externen Dienstleistern ins eigene Team.", "insourcing"),
])
def test_first_production_read(text, strength):
    hit = vm.find(text)
    assert (hit or {}).get("strength") == strength
    assert vm.buying(hit) == (strength in ("explicit", "context"))


def test_an_ad_that_takes_the_work_in_house_wins_over_a_partner_mention():
    ad = ("You will work with our external development partner on the checkout. "
          "Over the next year you will lead taking the platform code in-house from the external development partner.")
    assert vm.find(ad)["strength"] == "insourcing"


def test_titles_and_employers():
    assert vm.relevant_title("Senior Product Owner (k/m)") and vm.relevant_title("Kierownik projektu IT") and vm.relevant_title("Backend Engineer")
    assert not vm.relevant_title("Marketing Manager") and not vm.relevant_title("Store Assistant")
    assert vm.supplier_employer("Netguru S.A.") and vm.supplier_employer("Antal Sp. z o.o.") and vm.supplier_employer("Example Consulting GmbH")
    assert not vm.supplier_employer("Super Sklep Polska") and not vm.supplier_employer(None)


# ------------------------------------------------------------------------------------------------------------------ stored ads -> event -> signal
@pytest.fixture()
def org(conn):
    import_baseline(conn); sync_rule_versions(conn)
    oid = str(conn.execute("insert into organizations(display_name, country_code, segment, in_master_list, canonical_domain) "
                           "values ('Super Sklep','PL','Retail',true,'supersklep.invalid') returning id").fetchone()["id"])
    conn.commit()
    return oid


def rec(job_id, title, text=PL_AD, employer="Super Sklep", **kw):
    return {"provider": "greenhouse", "board": "supersklep", "job_id": job_id, "employer_name": employer, "title": title, "employment_type": "permanent",
            "posted_at": NOW - timedelta(days=3), "url": f"https://boards.example.invalid/supersklep/{job_id}", "tech_keywords": [],
            "vendor_mention": vm.find(text), **kw}


def ingest(conn, *records, org=None):
    res = RunResult("r", "running")
    for r in records:
        jid, ch = upsert_job(conn, r, org, NOW)
        if ch != "unchanged":
            res.structured_changes.append(("job", jid, ch))
    out = process_run(conn, res, now=NOW)
    conn.commit()
    return out


def src10(conn):
    return qa(conn, "select s.*, e.attrs, e.summary from signals s join events e on e.id=s.event_id where s.rule_id='SRC-10' order by e.attrs->>'job_id'")


def test_an_ad_naming_an_outside_partner_becomes_one_src10_signal(conn, org):
    ingest(conn, rec("1", "Senior Product Owner (k/m)"),                                         # a delivery role naming the partner: counts
           rec("2", "Senior Product Owner, Loyalty", text="Own the roadmap and the backlog."),     # no partner named
           rec("3", "Store Manager"),                                                               # neither engineering nor delivery
           rec("4", "Product Owner", employer="Example Consulting Sp. z o.o."),                     # a consultancy's ad is about its client
           org=org)
    s = src10(conn)
    assert [x["attrs"]["job_id"] for x in s] == ["1"]
    a = s[0]["attrs"]
    assert a["vendor_phrase"] == "zewnętrznym dostawcą" and "zewnętrznym dostawcą" in a["vendor_quote"] and a["vendor_lang"] == "pl"
    assert a["delivery_role"] and a["fit"]["service"] == "team_extension" and a["summary_pl_checked"]
    assert s[0]["demand_tier"] == "D3" and s[0]["strength"] == 2 and s[0]["status"] == "active"
    stored = q1(conn, "select vendor_mention from job_postings where job_id='1'")["vendor_mention"]
    assert stored["phrase"] == "zewnętrznym dostawcą" and len(stored["quote"]) <= vm.QUOTE_CHARS          # one sentence, never the ad
    # no ordinary "new role" event for a product owner: only the vendor event
    assert not q1(conn, "select 1 from events where event_type='engineering_job_opened' and attrs->>'job_id'='1'")

    ingest(conn, rec("1", "Senior Product Owner (k/m)"), org=org)                                   # read again: nothing new
    assert len(src10(conn)) == 1


def test_an_ad_taking_the_work_in_house_is_kept_but_never_a_signal(conn, org):
    ingest(conn, rec("9", "Senior Data Engineer", text="Przejęcie repozytoriów kodu od dostawców zewnętrznych oraz ich standaryzacja in-house."), org=org)
    assert src10(conn) == []
    assert q1(conn, "select vendor_mention from job_postings where job_id='9'")["vendor_mention"]["strength"] == "insourcing"
    assert not q1(conn, "select 1 from events where event_type=%s", (vm.EVENT_TYPE,))


def test_a_read_without_the_text_keeps_the_sentence_and_a_new_sentence_is_a_change(conn, org):
    ingest(conn, rec("5", "Backend Engineer", text="Build our payments APIs."), org=org)
    assert src10(conn) == []
    # the ad was edited to name a nearshore team: the change is reported once and the signal follows
    jid, ch = upsert_job(conn, rec("5", "Backend Engineer", text="You will work with our nearshore team in Kraków."), org, NOW)
    assert ch == "vendor"
    res = RunResult("r", "running"); res.structured_changes.append(("job", jid, ch))
    process_run(conn, res, now=NOW); conn.commit()
    assert [x["attrs"]["vendor_phrase"] for x in src10(conn)] == ["nearshore team"]
    _, ch = upsert_job(conn, {**rec("5", "Backend Engineer"), "vendor_mention": None}, org, NOW)      # a read that could not see the text
    assert ch == "unchanged" and q1(conn, "select vendor_mention->>'phrase' p from job_postings where job_id='5'")["p"] == "nearshore team"


def test_closing_the_ad_ends_the_signal(conn, org):
    from ri.events.structured import emit_job_event
    from ri.ingest.process import finish_event
    ingest(conn, rec("6", "Delivery Manager"), org=org)
    rid = q1(conn, "select id from job_postings where job_id='6'")["id"]
    conn.execute("update job_postings set open_status='closed', closed_at=%s where id=%s", (NOW, rid))
    finish_event(conn, emit_job_event(conn, str(rid), "closed", now=NOW), now=NOW)
    conn.commit()
    assert [x["status"] for x in src10(conn)] == ["expired"]


# ------------------------------------------------------------------------------------------------------------------ justjoin.it
SITEMAP_INDEX = """<?xml version="1.0" encoding="utf-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<sitemap><loc>https://justjoin.it/sitemaps/active-jobs/part0.xml</loc></sitemap></sitemapindex>"""


def urlset(*offers):
    rows = "".join(f"<url><loc>https://justjoin.it/job-offer/{slug}</loc><lastmod>{mod}</lastmod></url>" for slug, mod in offers)
    return f'<?xml version="1.0" encoding="utf-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{rows}</urlset>'


def offer_page(title, employer="Super Sklep", site="https://www.supersklep.invalid/", text=PL_AD):
    ld = {"@context": "https://schema.org", "@type": "JobPosting", "title": title, "datePosted": "2026-12-01T09:00:00Z", "employmentType": ["FULL_TIME"],
          "description": f"<p>{text}</p>", "hiringOrganization": {"@type": "Organization", "name": employer, "sameAs": site},
          "jobLocation": {"@type": "Place", "address": {"@type": "PostalAddress", "addressCountry": "PL", "addressLocality": "Warszawa"}}}
    return f'<html><head><script type="application/ld+json">{json.dumps(ld)}</script></head><body>x</body></html>'


def jj_client(pages: dict[str, str], log: list[str], robots="User-agent: *\nDisallow: /api/\n"):
    def handler(req: httpx.Request):
        u = str(req.url)
        log.append(u)
        if u == "https://justjoin.it/robots.txt":
            return httpx.Response(200, text=robots)
        if u == "https://public.justjoin.com/robots.txt":
            return httpx.Response(403, text="<Error><Code>AccessDenied</Code></Error>")     # a file store: no robots.txt of its own
        if u == justjoin.SITEMAP:
            return httpx.Response(307, headers={"location": "https://public.justjoin.com/justjoinit/sitemaps/active-jobs.xml"})
        if u == "https://public.justjoin.com/justjoinit/sitemaps/active-jobs.xml":
            return httpx.Response(200, text=SITEMAP_INDEX)
        if u == "https://justjoin.it/sitemaps/active-jobs/part0.xml":
            return httpx.Response(307, headers={"location": "https://public.justjoin.com/justjoinit/sitemaps/active-jobs/part0.xml"})
        if u == "https://public.justjoin.com/justjoinit/sitemaps/active-jobs/part0.xml":
            return httpx.Response(200, text=pages["sitemap"])
        if u in pages:
            return httpx.Response(200, text=pages[u])
        return httpx.Response(404)
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def _no_sleep(_):
    return None


def run_jj(conn, pages, log, **kw):
    con = justjoin.build(conn, jj_client(pages, log, **kw))
    con.sleep = _no_sleep
    batch = asyncio.run(con.fetch(None, 100))
    return con, batch


def test_slugs_and_matching():
    assert justjoin.slugify("Super Sklep Polska Sp. z o.o.") == "super-sklep"
    accs = [{"slug": "super-sklep"}, {"slug": "super"}, {"slug": "ing"}]
    assert justjoin.match_account("super-sklep-senior-product-owner-warszawa-pm", accs)["slug"] == "super-sklep"     # the longest prefix wins
    assert justjoin.match_account("ingenious-labs-java-developer-krakow-java", accs) is None                          # too short to trust
    assert justjoin.employment(["B2B", "CONTRACTOR"], "Java Developer") == "permanent"                                # B2B is the Polish norm
    assert justjoin.employment(["INTERN"], "Java Developer") == "internship"


def test_justjoin_reads_only_our_accounts_and_wanted_roles_then_reuses_and_closes(conn, org):
    po, be, mk, other = (f"https://justjoin.it/job-offer/{s}" for s in ("super-sklep-senior-product-owner-warszawa-pm", "super-sklep-backend-engineer-warszawa-java",
                                                                       "super-sklep-marketing-specialist-warszawa-marketing", "another-firm-java-developer-krakow-java"))
    impostor = "https://justjoin.it/job-offer/super-sklep-ventures-data-engineer-warszawa-data"
    pages = {"sitemap": urlset((po[30:], "2026-12-03T15:05:03+00:00"), (be[30:], "2026-12-03T15:05:03+00:00"), (mk[30:], "2026-12-03T15:05:03+00:00"),
                               (other[30:], "2026-12-03T15:05:03+00:00"), (impostor[30:], "2026-12-03T15:05:03+00:00")),
             po: offer_page("Senior Product Owner (k/m)"), be: offer_page("Backend Engineer", text="Build our APIs."),
             impostor: offer_page("Data Engineer", employer="Super Sklep Ventures", site="https://ventures.example.invalid/")}
    log: list[str] = []
    con, batch = run_jj(conn, pages, log)
    assert batch.complete_listing and {i.external_id for i in batch.items} == {po[30:], be[30:]}
    assert other not in log and mk not in log                       # another company, and a role we do not want: never read
    q = batch.quota_usage
    assert q["offers_listed"] == 5 and q["offers_of_our_accounts"] == 4 and q["pages_read"] == 3 and q["not_our_employer"] == 1
    recs = {i.external_id: con.canonicalize(i).structured for i in batch.items}
    assert recs[po[30:]]["employer_name"] == "Super Sklep" and recs[po[30:]]["vendor_mention"]["phrase"] == "zewnętrznym dostawcą"
    assert recs[be[30:]]["vendor_mention"] is None and recs[be[30:]]["location"] == "Warszawa"

    for r in recs.values():
        upsert_job(conn, r, org, NOW)
    conn.commit()
    # next day: the product owner ad is unchanged (reused, not read again), the backend ad is gone from the sitemap
    pages["sitemap"] = urlset((po[30:], "2026-12-03T15:05:03+00:00"))
    log.clear()
    con, batch = run_jj(conn, pages, log)
    assert po not in log and batch.quota_usage["reused"] == 1 and batch.quota_usage["pages_read"] == 0
    reused = con.canonicalize(batch.items[0]).structured
    assert reused["title"] == "Senior Product Owner (k/m)" and reused["vendor_mention"] is None      # upsert_job keeps the stored sentence

    from ri.ingest.pipeline import close_unseen_jobs
    closed = close_unseen_jobs(conn, "justjoin", "pl", {i.external_id for i in batch.items}, NOW)
    assert len(closed) == 1 and q1(conn, "select open_status from job_postings where job_id=%s", (be[30:],))["open_status"] == "closed"


def test_justjoin_honours_robots_on_offer_pages(conn, org):
    po = "https://justjoin.it/job-offer/super-sklep-senior-product-owner-warszawa-pm"
    pages = {"sitemap": urlset((po[30:], "2026-12-03T15:05:03+00:00")), po: offer_page("Senior Product Owner (k/m)")}
    with pytest.raises(PolicyBlocked):
        run_jj(conn, pages, [], robots="User-agent: *\nDisallow: /job-offer/\n")


# ------------------------------------------------------------------------------------------------------------------ a job page read by extraction
class Extractor:
    version = "fake/1"

    def __init__(self, quote, subject="Super Sklep", title="Senior Product Owner"):
        self.quote, self.subject, self.title = quote, subject, title

    async def extract(self, *, title, text, published_at):
        return {"events": [{"event_type": "job_mentions_external_vendor", "subject_name": self.subject, "event_date": None,
                            "summary": "Super Sklep advertises a product owner role managing an external development partner",
                            "attrs": {"title": self.title, "vendor_quote": self.quote}, "other_entities": [],
                            "claims": [{"predicate": "advertises_role", "object": {}, "anchor": "Szukamy osoby na stanowisko Senior Product Owner"}]}]}


@pytest.mark.parametrize("quote,subject,title,made", [
    ("Wymagania: doświadczenie w zarządzaniu zespołem developerskim, także z zewnętrznym dostawcą.", "Super Sklep", "Senior Product Owner", True),
    ("Wymagania: doświadczenie w pracy z zewnętrznym dostawcą przy budowie aplikacji.", "Super Sklep", "Senior Product Owner", False),   # not on the page
    ("Oferujemy pakiet medyczny i ubezpieczenie.", "Super Sklep", "Senior Product Owner", False),                                       # names no partner
    ("Wymagania: doświadczenie w zarządzaniu zespołem developerskim, także z zewnętrznym dostawcą.", "Example Consulting", "Senior Product Owner", False),
    ("Wymagania: doświadczenie w zarządzaniu zespołem developerskim, także z zewnętrznym dostawcą.", "Super Sklep", "Store Assistant", False),
])
def test_a_job_page_read_by_extraction_must_quote_the_partner_word_for_word(conn, org, quote, subject, title, made):
    registry.seed_registry(conn)
    d = SourceDocumentDraft("pracuj-1", "pracuj-1", "https://www.pracuj.pl/praca/senior-product-owner,oferta,1", "Senior Product Owner", NOW - timedelta(days=2),
                            PL_AD, PL_AD[:300])
    doc_id, _ = upsert_document(conn, "verify-company-page", d, "excerpt")
    process_document(conn, doc_id, Extractor(quote, subject, title), resolve_org=lambda n: org if n == "Super Sklep" else None)
    conn.commit()
    ev = q1(conn, "select attrs from events where event_type='job_mentions_external_vendor'")
    assert bool(ev) is made
    if made:
        assert ev["attrs"]["vendor_phrase"] == "zewnętrznym dostawcą" and ev["attrs"]["source_tier"] == "S2"


def test_weekly_search_on_job_boards_and_their_pages_count_as_the_employers_words(conn):
    from ri.discovery.plans import build_plans
    from ri.verify.run import classify_source
    plans = [p for p in build_plans() if p.sector == vm.SEARCH_THEME]
    assert {(p.geography, p.language) for p in plans} == {("UK", "en"), ("DACH", "en"), ("Poland", "en"), ("DACH", "de"), ("Poland", "pl")}
    assert all(p.signal_rule_id == "SRC-10" for p in plans)
    assert "pracuj.pl" in vm.JOB_BOARDS["Poland"] and "linkedin.com" not in sum(vm.JOB_BOARDS.values(), ())
    registry.seed_registry(conn)
    assert classify_source(conn, "https://www.pracuj.pl/praca/x,oferta,1", None) == "verify-company-page"
    assert classify_source(conn, "https://www.stepstone.de/stellenangebote--x.html", None) == "verify-company-page"
    assert classify_source(conn, "https://some-blog.invalid/post", None) == "verify-original-page"
