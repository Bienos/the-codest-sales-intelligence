"""Campaigns built from buying signals.

A seller picks one or more signals (for example "new funding round" or "hiring engineers for one platform"). The platform finds every account in the
seller's scope with that signal live and verified, picks the right people there (an email address, verified ones first, not suppressed, not owned by another seller, no open
deal), and writes each lead's opening line from that account's own evidence. The sequence is checked against the brand rules for every lead.
Nothing is sent from here: pushing to Lemlist needs a manager's approval and the outbound switch, and launching stays a click in Lemlist.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any

import httpx

from .. import approvals as appr
from ..access import Principal, org_scope_sql
from ..audit import audit
from ..config import Settings
from ..db import Conn, jb, q1, qa
from . import email_rules
from .brand_check import PLACEHOLDERS, review_sequence
from .enrol import USABLE_EMAIL_SQL, ownership_check, plan_contacts
from .lemlist import LemlistClient, LemlistError

KIND, SYSTEM, OP = "signal_campaign_push", "lemlist", "create_campaign_with_leads"
# The per-lead lines a campaign's emails may use, all written from that lead's own signal (see `signal_variables`).
SIGNAL_VARIABLES = ("signalHook", "signalAngle", "signalTopic", "signalQuestion", "signalFollowUp", "signalScope")
CAMPAIGN_PLACEHOLDERS = frozenset(PLACEHOLDERS | {"{{" + v + "}}" for v in SIGNAL_VARIABLES})
MAX_MEMBERS = 200

# Signals that are never offered for outreach and are refused in a campaign: SRC-08 comes from a competitor's own case study, and naming a rival's
# client relationship (or the case study) to the client is off limits. Sellers still see it on the account, as context for the conversation.
NO_OUTREACH: frozenset[str] = frozenset({"SRC-08", "SRC-09",      # SRC-09: a rival's trouble is never named to its client
                                        # REL-02, REL-07: someone there already replied to us or wrote to us. Their owner follows up in person;
                                        # a cold sequence to their colleagues would be wrong, and the event itself is our own record, not news.
                                        "REL-02", "REL-07"})

# The basket each signal falls in: its rule family (the letters before the dash), in words a seller uses.
BASKETS: dict[str, str] = {"SRC": "Buying route", "CAP": "Hiring capacity", "PRG": "Programme", "MAN": "New leader", "COM": "Business change",
                           "REL": "Relationship", "REG": "Deadline"}
ALL_SIGNALS_NAME = "Every buying signal"


def basket_of(rule_id: str | None) -> str:
    return BASKETS.get((rule_id or "")[:3], "Other")


def outreach_rule_ids(conn: Conn) -> list[str]:
    """Every active signal rule that may be used for outreach, in the library's order: what an "every buying signal" campaign matches on."""
    rows = qa(conn, "SELECT l.id FROM legacy_signals l JOIN signal_rule_versions v ON v.rule_id=l.id WHERE v.status='active' AND l.id NOT LIKE 'NEG-%%' "
                    "ORDER BY l.ordinal")
    return [r["id"] for r in rows if r["id"] not in NO_OUTREACH]


def campaign_rules(conn: Conn, c: dict[str, Any]) -> tuple[list[str], str, list[str]]:
    """The recipe of a saved campaign: every outreach rule for an "every buying signal" campaign (read now, so a rule added to the library
    since counts too), else its stored recipe."""
    if (c.get("filters") or {}).get("all_signals"):
        return outreach_rule_ids(conn), "any", []
    return recipe(c.get("filters"), list(c["rule_ids"]))


# One plain sentence per signal: why this kind of news tends to mean engineering work. No numbers, no claims beyond the evidence.
ANGLES: dict[str, str] = {
    "SRC-07": "If you are planning how to buy this work, I would like to understand the scope before the tender is written.",
    "SRC-01": "If you are choosing suppliers for this work, I would like to understand the scope before anything else.",
    "SRC-02": "If the panel is open to engineering suppliers, I would like to understand how you want suppliers to apply.",
    "SRC-04": "Programmes like this usually still need a team for the integration and custom work around the main platform.",
    "SRC-05": "When a platform is selected, the integration and custom work around it still needs a team.",
    "SRC-06": "When contract engineers are needed on a named system, delivery usually waits on finding them.",
    "CAP-01": "When several engineering roles are open for one platform, delivery often waits on hiring.",
    "CAP-02": "Contract roles on a named system usually mean the work has a date and the team is short.",
    "CAP-03": "When an engineering role stays open for months, the work it was meant for usually waits too.",
    "CAP-04": "When the roles are in a stack our engineers already work in, they can usually start before a hire would.",
    "CAP-05": "Moving AI work from a pilot into production usually needs engineers who have done it before.",
    "CAP-06": "When test automation or reliability roles are open, release dates usually depend on them.",
    "PRG-01": "Core platform migrations usually need extra engineering for integrations, data migration and testing.",
    "PRG-02": "Cloud and data platform moves usually need extra engineering for the parts that do not move by themselves.",
    "PRG-06": "Payment rail and scheme changes come with certification and test dates that do not move.",
    "MAN-01": "The first months in a technology leadership role are usually when the roadmap and the team model get decided.",
    "REL-03": "A new role is often when the roadmap and the team model get decided.",
    "COM-01": "New funding usually comes with a product roadmap that needs engineering capacity quickly.",
    "COM-02": "Integration and migration work after an acquisition usually has a hard date attached.",
    "COM-03": "A launch in a new market tends to bring local payment, compliance and integration work with a fixed date.",
    "COM-04": "A new licence tied to a launch usually means a fixed date for the platform behind it.",
    "COM-05": "A customer go-live puts the integration work on a fixed date.",
    "COM-06": "A new product line usually means new integrations while the existing platform keeps running.",
    "COM-07": "A partnership with integration scope usually means connector and API work on a timeline.",
    "COM-08": "Cost programmes with a technology scope often mean retiring old systems while the business keeps running.",
}
DEFAULT_ANGLE = "News like this usually comes with engineering work on a date."

# Who to write to first, by the kind of signal. Matched against job titles; earlier patterns win.
_TECH = [r"\bcto\b|chief technology", r"vp.{0,4}engineering|head of engineering|director of engineering", r"\bcio\b|chief information", r"head of platform|platform",
         r"engineering manager|head of development|head of software"]
TITLE_PRIORITY: dict[str, list[str]] = {
    "PRG-06": [r"payments?", *_TECH], "COM-03": [r"payments?|product", *_TECH], "COM-06": [r"product|payments?", *_TECH],
    "CAP-05": [r"\bai\b|data|machine learning|chief data", *_TECH], "MAN-01": _TECH, "SRC-01": [r"procurement|purchasing", *_TECH],
    "CAP-03": [r"engineering manager|head of engineering|head of development|team lead", *_TECH],
    "CAP-06": [r"\bqa\b|quality|test|reliability|\bsre\b|head of platform|platform", *_TECH],
    "COM-01": [*_TECH, r"\bceo\b|founder|chief executive"],
}

# The rest of each lead's sequence, by the kind of signal: the subject's topic, one question to open the conversation, the second email's
# point (one or two sentences) and what the evidence review in the third email would look at. Written to the brand rules: no numbers,
# no dashes, no avoid-list words, one or two sentences each. A rule without its own entry takes its family's, then the default.
COPY_DEFAULT: dict[str, str] = {
    "topic": "the recent news",
    "question": "Is this work already planned with your team, or is it still open?",
    "follow_up": "News like this usually comes with engineering work on a date. That work tends to land on a team whose plan is already full.",
    "scope": "one part of the work and what it needs",
}
COPY_FAMILY: dict[str, dict[str, str]] = {
    "CAP": {"topic": "the open engineering roles",
            "question": "Is the plan to wait for these hires, or would it help to have engineers start on the work while you keep looking?",
            "follow_up": "When roles stay open, the work they were meant for usually slips first. One way teams handle it is to hand a defined part of that work to a team that owns it until the hires arrive.",
            "scope": "the roles you are hiring for and the work waiting on them"},
    "PRG": {"topic": "the programme",
            "question": "Which part of the programme is the hardest to staff right now?",
            "follow_up": "Programmes like this usually get stuck in the integrations and the data work around the main platform, not in the platform itself. Those parts need a team that owns them from start to finish.",
            "scope": "one part of the programme, such as an integration or the data migration"},
    "SRC": {"topic": "the upcoming procurement",
            "question": "Is the scope of the work already fixed, or is it still being shaped?",
            "follow_up": "Suppliers who understand the problem before the tender is written can say more clearly what the work will take. We would rather understand the scope first than send a generic offer.",
            "scope": "the scope of the work before the tender is written"},
}
COPY: dict[str, dict[str, str]] = {
    "CAP-02": {"topic": "the contract roles"},
    "CAP-03": {"topic": "the role that is still open"},
    "CAP-05": {"topic": "moving AI into production",
               "question": "Is the AI work still a pilot, or is it already on a date for production?",
               "follow_up": "The step from a working pilot to a system people rely on is usually where data, monitoring and integration work pile up. That part needs engineers who have shipped it before.",
               "scope": "one AI use case and what it needs to reach production"},
    "CAP-06": {"topic": "test automation and reliability",
               "question": "Are releases waiting on test automation today, or is that still ahead of you?",
               "follow_up": "When test automation lags, releases get slower and riskier at the same time. A small team that owns the test setup can carry that while you hire.",
               "scope": "your release process and where testing slows it down"},
    "SRC-05": {"topic": "the new platform",
               "question": "Who will build the integrations and the custom work around the new platform?",
               "follow_up": "When a platform is selected, the vendor usually covers the core and leaves the integrations and custom work to the client. That part decides how quickly the platform pays off.",
               "scope": "the integrations and custom work around the new platform"},
    "SRC-06": {"topic": "the contract engineering roles"},
    "SRC-10": {"topic": "working with outside engineering partners",
               "question": "How do you usually split the work between your own team and outside partners?",
               "follow_up": "Teams that already work with partners usually know which parts they want to keep and which to hand over. What is harder to find is a partner who owns the outcome, not only the hours.",
               "scope": "the part of the work you already plan to give to a partner"},
    "PRG-06": {"topic": "the payment scheme changes",
               "question": "Are the scheme dates already fixed for your team, and is the build on track for them?",
               "follow_up": "Scheme deadlines do not move, so certification and testing usually decide whether a date holds. Extra engineers help most when they join before testing starts.",
               "scope": "the scheme changes and the dates you are working to"},
    "COM-01": {"topic": "the new funding",
               "question": "Is the roadmap the funding is meant for already planned, or is the team still being built?",
               "follow_up": "After a round, the roadmap usually moves faster than hiring can. A team that owns a defined part of the product can take some of it while you grow your own.",
               "scope": "one part of the roadmap the funding is meant for"},
    "COM-02": {"topic": "the acquisition",
               "question": "Is the integration of the two businesses already planned, and who is doing the technical part?",
               "follow_up": "After an acquisition, the systems usually have to work together by a date the business sets, not engineering. That integration work rarely fits into the existing team's plans.",
               "scope": "the integration work between the two businesses"},
    "COM-03": {"topic": "the new market",
               "question": "Which part of the launch is the hardest to build in time: payments, compliance or integrations?",
               "follow_up": "New markets usually bring local payment methods, reporting and partner integrations, all on a fixed date. Those parts are easier to hand over as a defined piece of work.",
               "scope": "the local payment, compliance and integration work for the launch"},
    "COM-04": {"topic": "the new licence",
               "question": "Is the platform behind the licence already being built, or still being planned?",
               "follow_up": "A licence usually comes with a date by which the service has to run. The platform behind it has to be ready well before that.",
               "scope": "the platform work the licence depends on"},
    "COM-05": {"topic": "the customer go-live",
               "question": "Is the integration for the go-live on track, or is it competing with the rest of the roadmap?",
               "follow_up": "A customer go-live sets a date the whole team has to meet. Integration work is usually where it gets tight.",
               "scope": "the integration work for the go-live"},
    "COM-06": {"topic": "the new product",
               "question": "Is the new product built by the same team that runs the existing platform?",
               "follow_up": "A new product usually needs new integrations while the existing platform keeps running. Teams often split the two so that neither slows the other down.",
               "scope": "the integration work around the new product"},
    "COM-07": {"topic": "the new partnership",
               "question": "Who on your side is building the integration with the new partner?",
               "follow_up": "Partnerships usually start with an announcement and become real in the connectors and APIs behind them. That work tends to land on a team that is already busy.",
               "scope": "the integration work with the new partner"},
    "COM-08": {"topic": "the cost programme",
               "question": "Which older systems are you planning to retire first?",
               "follow_up": "Cost programmes often depend on retiring older systems while the business keeps running on them. That work needs care and a team that can own it.",
               "scope": "one older system and what it would take to retire it"},
    "MAN-01": {"topic": "the new technology leadership",
               "question": "Are the roadmap and the team model being set now, or is that already decided?",
               "follow_up": "The first months in a new technology role are usually when the plan for the next year gets made. It helps to know early which work you want to keep and which to hand over.",
               "scope": "the roadmap and the team model for the next year"},
}


def copy_for(rule_id: str) -> dict[str, str]:
    """The topic, question, second-email point and review scope for one kind of signal."""
    return {**COPY_DEFAULT, **COPY_FAMILY.get(rule_id.split("-")[0], {}), **COPY.get(rule_id, {})}


# Three emails. Every one of them carries the lead's own signal: the first opens with that company's news and what it usually means,
# the second makes one point about that kind of work, the third offers a review of that specific part. One approved next step each.
DEFAULT_STEPS: list[dict[str, Any]] = [
    {"day": 0, "subject": "{{companyName}} and {{signalTopic}}",
     "body": "Hello {{firstName}},\n\n{{signalHook}} {{signalAngle}}\n\n{{signalQuestion}}\n\n"
             "We offer Product Development, Staff Augmentation and AI. Let's talk through the problem: would a short call next week work?",
     "claims_used": ["CLM-003"], "fact_refs": ["signal"]},
    {"day": 3, "subject": "Re: {{companyName}} and {{signalTopic}}",
     "body": "Hello {{firstName}},\n\n{{signalFollowUp}}\n\n"
             "Let's plan the responsibility and the team model. I can show how we would split the work between your team and ours.",
     "fact_refs": ["signal"]},
    {"day": 8, "subject": "Re: {{companyName}} and {{signalTopic}}",
     "body": "Hello {{firstName}},\n\nI will leave it here for now. If the timing is wrong, a one-line reply is enough and I will not follow up again.\n\n"
             "Start an evidence review. We would look at {{signalScope}}, then tell you plainly whether we are a fit.",
     "fact_refs": ["signal"]},
]


class CampaignError(Exception):
    pass


# ------------------------------------------------------------------ signals and audience
def _clean(text: str) -> str:
    t = re.sub(r"https?://\S+", "", text or "")
    t = re.sub(r"\s*[—–]\s*", ", ", t).replace("!", ".")
    return re.sub(r"\s+", " ", t).strip().rstrip(".")


_JOB_EVENTS = {"engineering_job_opened", "contractor_job_opened", "job_hard_to_fill", "job_mentions_external_vendor"}
# A sentence for news whose own summary is too long to quote, by the kind of event.
_NEWS_FALLBACK = {
    "funding_announced": "I saw the news about the new funding round at {c}.", "acquisition_announced": "I saw the news about the acquisition at {c}.",
    "product_launch": "I saw the news about the new product at {c}.", "market_launch": "I saw the news about {c} launching in a new market.",
    "licence_granted": "I saw the news about the new licence at {c}.", "relationship_changed": "I saw the news about the new partnership at {c}.",
    "vendor_selected": "I saw the news about the platform {c} has selected.", "technology_leader_appointed": "I saw the news about the new technology leadership at {c}.",
    "cost_programme": "I saw the news about the cost programme at {c}.",
}
_HOOK_MAX = 180          # characters of a news sentence quoted in the first line; longer ones use the sentence above
_GENDER_TAG = re.compile(r"\s*\((?:[mfwdnx]\s*/\s*)+[mfwdnx]\)", re.I)          # "(m/f/d)" on job titles
# Words that mark a reader's or extractor's note, not the news itself ("according to the article", "the text gives no date"): never quoted.
_NOTE = re.compile(r"\b(article|the text|the release|is reported|reportedly|according to|sentence|not stated|not given|no date)\b", re.I)
# Legal forms at the end of a company name: an email says "InPost", not "InPost sp. z o.o." (and their dots would read as sentence ends).
_LEGAL_FORM = re.compile(r"(?:\s*,?\s+(?:sp\.\s*z\s*o\.\s*o\.|s\.\s*a\.|ltd\.?|limited|inc\.?|llc|plc|gmbh|ag|ab|asa|as|a/s|oy|oyj|n\.v\.|b\.v\.|s\.p\.a\.|s\.r\.l\.|se|\(publ\)))+\s*$", re.I)


def short_company(name: str | None) -> str:
    """The company's name as an email writes it: legal forms at the end left out ("Avida Finans AB (publ)" -> "Avida Finans")."""
    n = (name or "").strip()
    short = _LEGAL_FORM.sub("", n).strip(" ,")
    return short or n


def _quotable(text: str) -> bool:
    """A sentence may be quoted to a prospect only if the brand rules would let it through on its own."""
    from .brand_check import _words, rules
    r = rules()
    if _NOTE.search(text) or _words(r["avoid_words"]).search(text) or "!" in text:
        return False
    if re.search(r"\b(USA|U\.S\.|United States)\b|\bUS\b", text) or any(re.search(rf"\b{re.escape(n)}\b", text, re.I) for n in r["blocked_names"]):
        return False
    return not re.search(r"(?<!The )\bCodest\b", text)


def _a(word: str) -> str:
    return "an" if word[:1].lower() in "aeiou" else "a"


def _first_sentence(text: str) -> str:
    t = _clean(text)
    m = re.match(r"(.+?[.?])(\s|$)", t)
    return (m.group(1) if m else t).rstrip(".")


def hook_for(signal: dict[str, Any], company: str = "") -> str:
    """The opening sentence for one lead, from that account's own verified event: what the job ad or the news says, in one plain sentence.
    `signal` carries summary and date, and event_type and attrs when known. `company` is written in; without it, ``{{companyName}}``."""
    c = (company or "").strip() or "{{companyName}}"
    etype, attrs = signal.get("event_type") or "", signal.get("attrs") or {}
    title = _clean(_GENDER_TAG.sub("", str(attrs.get("title") or ""))).strip(" ,")
    if etype in _JOB_EVENTS and title and not _quotable(title):
        return f"I noticed {c} is hiring engineers."
    if etype in _JOB_EVENTS and title:
        if etype == "job_hard_to_fill":
            days = attrs.get("days_open")
            if attrs.get("reposted"):
                return f"I noticed the {title} role at {c} has been posted again."
            return f"I noticed the {title} role at {c} is still open after {int(days)} days." if isinstance(days, (int, float)) and days > 0 \
                else f"I noticed the {title} role at {c} is still open."
        if etype == "job_mentions_external_vendor":
            return f"I noticed the {title} ad at {c} says the team works with outside engineering partners."
        kind = "contract " if etype == "contractor_job_opened" else ""
        return f"I noticed {c} is hiring {_a(kind or title)} {kind}{title}."
    if etype == "technology_leader_appointed":
        return f"I saw the news about the new technology leadership at {c}."     # the new leader may be the reader: never their own name back to them
    if etype == "relationship_changed" and attrs.get("person_id"):
        return f"I saw the news about changes in the team at {c}."          # a person's move: their name is not ours to use in a cold email
    when = signal.get("date")
    if isinstance(when, str):
        try:
            when = datetime.fromisoformat(when)
        except ValueError:
            when = None
    month = when.strftime("%B %Y") if hasattr(when, "strftime") else ""
    summary = _first_sentence(signal.get("summary") or "")
    if not summary or len(summary) > _HOOK_MAX or not _quotable(summary):
        return _NEWS_FALLBACK.get(etype, "I saw recent news about {c}.").format(c=c)
    return f"I saw the news from {month}: {summary}." if month else f"I saw the recent news: {summary}."


def signal_variables(rule_id: str, hook: str) -> dict[str, str]:
    """Every per-lead line of the sequence for one signal (the names in SIGNAL_VARIABLES)."""
    c = copy_for(rule_id)
    return {"signalHook": hook, "signalAngle": ANGLES.get(rule_id, DEFAULT_ANGLE), "signalTopic": c["topic"], "signalQuestion": c["question"],
            "signalFollowUp": c["follow_up"], "signalScope": c["scope"]}


def signal_options(conn: Conn, p: Principal, days: int = 90, *, target: bool = False) -> list[dict[str, Any]]:
    """Every active signal rule with how many accounts in your scope show it now, what it means and who to contact.
    `target` limits the count to the qualified target market (private financial companies), as Today does."""
    from ..target_market import target_sql
    where, params = org_scope_sql(p, "o.id")
    if target:
        where = f"({where}) AND {target_sql()}"
    counts = {r["rule_id"]: r for r in qa(conn, f"""
        SELECT s.rule_id, count(DISTINCT s.organization_id) AS accounts, max((CASE WHEN e.event_at > now() THEN s.effective_from ELSE coalesce(e.event_at, e.pub_at, s.effective_from) END)) AS latest,
               count(DISTINCT s.organization_id) FILTER (WHERE EXISTS (
                   SELECT 1 FROM employment em JOIN people pe ON pe.id=em.person_id WHERE em.organization_id=s.organization_id
                   AND {USABLE_EMAIL_SQL.format(p='pe')} AND {email_rules.consent_sql('pe', 'o')})) AS reachable
        FROM signals s JOIN events e ON e.id=s.event_id AND e.subject_org_id=s.organization_id JOIN organizations o ON o.id=s.organization_id
        WHERE s.status='active' AND s.verification_status='verified' AND (s.expires_at IS NULL OR s.expires_at>now())
          AND e.verification_status='verified' AND e.lifecycle_status='active' AND NOT e.is_historical_replay
          AND (CASE WHEN e.event_at > now() THEN s.effective_from ELSE coalesce(e.event_at, e.pub_at, s.effective_from) END) > now() - make_interval(days => %s) AND ({where})
        GROUP BY s.rule_id""", [days, *params])}        # noqa: S608
    rules = qa(conn, "SELECT l.id, l.grp, l.signal, l.strength, l.how_to_spot, l.who_to_contact, l.check_it_is_real, v.status FROM legacy_signals l "
                     "JOIN signal_rule_versions v ON v.rule_id=l.id WHERE v.status='active' AND l.id NOT LIKE 'NEG-%%' ORDER BY l.ordinal")
    from .. import signal_verdicts
    out = []
    for r in rules:
        if r["id"] in NO_OUTREACH:
            continue
        c = counts.get(r["id"]) or {}
        v = signal_verdicts.of(r["id"])
        out.append({"rule_id": r["id"], "group": r["grp"], "name": r["signal"], "strength": r["strength"], "what_it_means": ANGLES.get(r["id"], DEFAULT_ANGLE),
                    "how_to_spot": r["how_to_spot"], "who_to_contact": r["who_to_contact"], "check_it_is_real": r["check_it_is_real"],
                    "accounts": int(c.get("accounts") or 0), "reachable_accounts": int(c.get("reachable") or 0), "latest": c.get("latest"),
                    "verdict": v["verdict"], "evidence_grade": v["evidence"], "play": play_for(r["id"])})
    return out


def play_for(rule_id: str) -> dict[str, Any] | None:
    """The sales play a kind of signal leads to (``related_play`` in rules/signal_rules.yaml, else the play it triggers), in a few words."""
    from ..feed import _load
    d = _load()
    rule = d["rules"].get(rule_id) or {}
    pid = rule.get("related_play") or next((p["id"] for p in d["plays"].values() if rule_id in ((p.get("triggers") or {}).get("rules") or [])), None)
    play = d["plays"].get(pid) if pid else None
    return {"id": play["id"], "name": play["name"], "primary_buyer": play.get("primary_buyer")} if play else None


def recipe(filters: dict[str, Any] | None, rule_ids: list[str]) -> tuple[list[str], str, list[str]]:
    """The signals a campaign matches on, from its stored filters: (rules, match, either-of rules). ``match`` is "all" when every one of
    `rules` must be live at the same account (and, when `either-of` is not empty, at least one of those too); "any" when one is enough.
    Campaigns saved before recipes existed match "any" of their rule_ids."""
    f = filters or {}
    if f.get("match") == "all" and f.get("all_rule_ids"):
        return list(f["all_rule_ids"]), "all", list(f.get("any_rule_ids") or [])
    return list(rule_ids), "any", []


def _best_first(r: dict[str, Any]) -> tuple[Any, ...]:
    """The order the account's leading signal is picked in: the strongest demand tier, then the newest, then the strongest rule."""
    d = r.get("date")
    return (r["demand_tier"], -(d.timestamp() if hasattr(d, "timestamp") else 0), -int(r.get("strength") or 0))


def signal_accounts(conn: Conn, p: Principal, rule_ids: list[str], *, days: int, region: str = "", match: str = "any",
                    any_ids: list[str] | None = None) -> list[dict[str, Any]]:
    """One row per account: its freshest verified signal among the recipe's signals, with the quote and the source page, and `rules`: every
    signal of the recipe live there. With ``match="any"`` an account needs one of `rule_ids`; with ``match="all"`` it needs every one of
    `rule_ids` and, when `any_ids` is given, at least one of those as well. Rows come in account id order."""
    from ..market import region_for
    any_ids = [r for r in (any_ids or []) if r not in rule_ids] if match == "all" else []
    wanted = list(dict.fromkeys([*rule_ids, *any_ids]))
    where, params = org_scope_sql(p, "o.id")
    rows = qa(conn, f"""
        SELECT DISTINCT ON (s.organization_id, s.rule_id) s.organization_id::text AS organization_id, o.display_name, o.country_code, o.segment, o.canonical_domain,
               s.rule_id, s.strength, l.signal AS rule_name, s.demand_tier, e.id::text AS event_id, e.summary, e.event_type, e.attrs, (CASE WHEN e.event_at > now() THEN s.effective_from ELSE coalesce(e.event_at, e.pub_at, s.effective_from) END) AS date,
               c.evidence_anchor AS quote, coalesce(sd.canonical_url, c.object_json->>'official_url', c.object_json->>'url') AS source_url,
               coalesce(sc.stopped, false) AS stopped
        FROM signals s
        JOIN events e ON e.id=s.event_id AND e.subject_org_id=s.organization_id
        JOIN organizations o ON o.id=s.organization_id
        JOIN legacy_signals l ON l.id=s.rule_id
        JOIN event_claims ec ON ec.event_id=e.id AND ec.claim_id=ANY(s.evidence_claim_ids)
        JOIN claims c ON c.id=ec.claim_id
        LEFT JOIN source_documents sd ON sd.id=c.source_document_id
        LEFT JOIN account_scores sc ON sc.organization_id=o.id
        WHERE s.rule_id = ANY(%s) AND s.status='active' AND s.verification_status='verified' AND (s.expires_at IS NULL OR s.expires_at>now())
          AND e.verification_status='verified' AND e.lifecycle_status='active' AND NOT e.is_historical_replay AND e.lane IS DISTINCT FROM 'public'
          AND o.entity_type IS DISTINCT FROM 'public_body'
          AND c.status='supported' AND (c.claim_kind='structured' OR (c.claim_kind='quote' AND c.anchor_verified))
          AND (CASE WHEN e.event_at > now() THEN s.effective_from ELSE coalesce(e.event_at, e.pub_at, s.effective_from) END) > now() - make_interval(days => %s) AND ({where})
        ORDER BY s.organization_id, s.rule_id, s.demand_tier, (CASE WHEN e.event_at > now() THEN s.effective_from ELSE coalesce(e.event_at, e.pub_at, s.effective_from) END) DESC NULLS LAST, s.strength DESC""", [wanted, days, *params])   # noqa: S608
    by_org: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if not region or region_for(r["country_code"]) == region:
            by_org.setdefault(r["organization_id"], []).append(r)
    out = []
    for org in sorted(by_org):
        found = by_org[org]
        have = {r["rule_id"] for r in found}
        if match == "all" and (not set(rule_ids) <= have or (any_ids and not have & set(any_ids))):
            continue
        best = min(found, key=_best_first)
        out.append({**best, "rules": [r for r in wanted if r in have]})
    return out


def no_people_reason(plan: dict[str, Any]) -> str:
    """Why nobody at an account can be added: the country's email rule first (it holds back people who do have an address), then the rest."""
    held = plan.get("consent_needed") or []
    if held:
        return email_rules.blocked_reason(plan["email_rule"], len(held), sum(c.get("reason") == "personal_mailbox" for c in held))
    bits = [f"{plan['manual_review']} need a manual check" if plan["manual_review"] else "",
            f"{plan['suppressed']} opted out" if plan["suppressed"] else "", f"{plan['already_enrolled']} already in a sequence" if plan["already_enrolled"] else "",
            f"{plan['invalid_email']} with an invalid address" if plan.get("invalid_email") else "",
            f"{len(plan['crm_held'])} held for their owner in Pipedrive" if plan.get("crm_held") else ""]      # campaign pages drop " in Pipedrive"
    return "No contact with an email address" + (f" ({', '.join(b for b in bits if b)})" if any(bits) else "") + ". Find decision makers on the account first."


def _rank(title: str | None, rule_id: str) -> int:
    t = (title or "").lower()
    for i, pat in enumerate(TITLE_PRIORITY.get(rule_id, _TECH)):
        if re.search(pat, t):
            return i
    return 99


def build_audience(conn: Conn, campaign_id: str, p: Principal) -> dict[str, int]:
    """(Re)build the members of a draft campaign. Excluded accounts and people stay listed with the reason, so nothing disappears silently."""
    c = q1(conn, "SELECT * FROM signal_campaigns WHERE id=%s", (campaign_id,))
    if not c or c["status"] != "draft":
        raise CampaignError("only a draft campaign can be rebuilt")
    f = c["filters"] or {}
    per_account = max(1, min(int(f.get("per_account") or 2), 5))
    kept = {(str(r["organization_id"]), str(r["person_id"])): r["included"] for r in qa(conn, "SELECT organization_id, person_id, included FROM signal_campaign_members WHERE campaign_id=%s AND person_id IS NOT NULL", (campaign_id,))}
    conn.execute("DELETE FROM signal_campaign_members WHERE campaign_id=%s", (campaign_id,))
    rules, match, either = campaign_rules(conn, c)
    accounts = signal_accounts(conn, p, rules, days=int(f.get("days") or 90), region=f.get("region") or "", match=match, any_ids=either)
    stats: dict[str, Any] = {"accounts": len(accounts), "included": 0, "excluded_accounts": 0, "baskets": {}}
    # Past MAX_MEMBERS, the strongest and freshest signals are kept (not the first account ids).
    for a in sorted(accounts, key=_best_first)[:MAX_MEMBERS]:
        org = a["organization_id"]
        signal = _signal_json(a)
        reason = None
        if a["stopped"]:
            reason = "This account has a stop signal (for example a hiring freeze or an exclusive supplier)."
        else:
            blocker = ownership_check(conn, org, p.pipedrive_user_id)
            reason = blocker["detail"] if blocker else None
        plan = plan_contacts(conn, org, requester_crm_user=p.pipedrive_user_id)
        people = sorted(plan["eligible"], key=lambda x: (_rank(x["title"], a["rule_id"]), not x.get("verified"), x["name"]))[:per_account] if not reason else []
        if not people:
            if not reason:
                reason = no_people_reason(plan)
            conn.execute("INSERT INTO signal_campaign_members(campaign_id, organization_id, included, exclusion, signal) VALUES (%s,%s,false,%s,%s)",
                         (campaign_id, org, reason, jb(signal)))
            stats["excluded_accounts"] += 1
            continue
        company = short_company(a["display_name"])
        hook = hook_for({**signal, "date": a["date"], "event_type": a["event_type"], "attrs": a["attrs"]}, company)
        for person in people:
            first, _, last = (person["name"] or "").partition(" ")
            variables = {"firstName": first, "lastName": last, "companyName": company, "jobTitle": person["title"] or "",
                         **signal_variables(a["rule_id"], hook)}
            included = kept.get((org, person["id"]), True)
            conn.execute("INSERT INTO signal_campaign_members(campaign_id, organization_id, person_id, email, included, signal, variables) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                         (campaign_id, org, person["id"], person["email"].lower(), included, jb(signal), jb(variables)))
            stats["included"] += 1 if included else 0
        stats["baskets"][signal["basket"]] = stats["baskets"].get(signal["basket"], 0) + 1
    conn.execute("UPDATE signal_campaigns SET updated_at=now() WHERE id=%s", (campaign_id,))
    return stats


def _signal_json(a: dict[str, Any]) -> dict[str, Any]:
    """What a member keeps of its account's leading signal."""
    return {"rule_id": a["rule_id"], "name": a["rule_name"], "basket": basket_of(a["rule_id"]), "summary": a["summary"],
            "date": a["date"].isoformat() if a["date"] else None, "quote": (a["quote"] or "")[:300], "source_url": a["source_url"],
            "event_id": a["event_id"]}


def refresh_members(conn: Conn, campaign_id: str, p: Principal) -> dict[str, int]:
    """Before approval: each included lead's signal read again. A company whose signal is no longer live is left out with the reason; one
    whose leading signal changed (a stronger or newer one arrived) gets its signal and opening lines written again. Adds nobody: the
    audience stays the one that was reviewed. A hook a person edited by hand is kept while the signal it was written for is still the lead."""
    c = q1(conn, "SELECT * FROM signal_campaigns WHERE id=%s", (campaign_id,))
    if not c:
        raise CampaignError("campaign not found")
    f = c["filters"] or {}
    rules, match, either = campaign_rules(conn, c)
    live = {a["organization_id"]: a for a in signal_accounts(conn, p, rules, days=int(f.get("days") or 90), region=f.get("region") or "",
                                                              match=match, any_ids=either)}
    out = {"kept": 0, "rewritten": 0, "dropped": 0}
    for m in qa(conn, "SELECT id, organization_id::text AS org, signal, variables FROM signal_campaign_members WHERE campaign_id=%s AND included "
                      "AND person_id IS NOT NULL", (campaign_id,)):
        a = live.get(m["org"])
        if a is None:
            conn.execute("UPDATE signal_campaign_members SET included=false, exclusion=%s WHERE id=%s",
                         ("Its buying signal is no longer live (expired, replaced or no longer verified).", m["id"]))
            out["dropped"] += 1
            continue
        if (m["signal"] or {}).get("event_id") == a["event_id"]:
            out["kept"] += 1
            continue
        signal = _signal_json(a)
        hook = hook_for({**signal, "date": a["date"], "event_type": a["event_type"], "attrs": a["attrs"]}, short_company(a["display_name"]))
        variables = {**(m["variables"] or {}), **signal_variables(a["rule_id"], hook)}
        conn.execute("UPDATE signal_campaign_members SET signal=%s, variables=%s WHERE id=%s", (jb(signal), jb(variables), m["id"]))
        out["rewritten"] += 1
    if out["dropped"] or out["rewritten"]:
        audit(conn, actor=p.email, operation="signal_campaign_refreshed", record_type="signal_campaign", record_id=campaign_id, detail=out)
    return out


# ------------------------------------------------------------------ copy
def render(text: str, variables: dict[str, Any]) -> str:
    return re.sub(r"\{\{(\w+)\}\}", lambda m: str(variables.get(m.group(1), m.group(0))), text or "")


def review_campaign(conn: Conn, campaign_id: str) -> dict[str, Any]:
    """Brand review of the template, then of every included lead's rendered copy (each lead's numbers must come from its own evidence)."""
    c = q1(conn, "SELECT steps FROM signal_campaigns WHERE id=%s", (campaign_id,))
    steps = list(c["steps"] or []) if c else []
    template = review_sequence(steps, {"signal": ""}, placeholders=CAMPAIGN_PLACEHOLDERS)
    template["breaks"] = [b for b in template["breaks"] if b["code"] != "number_not_in_source"]       # numbers are judged per lead, against that lead's evidence
    template["passed"] = not template["breaks"]
    leads = []
    for m in qa(conn, "SELECT id, variables, organization_id FROM signal_campaign_members WHERE campaign_id=%s AND included AND person_id IS NOT NULL", (campaign_id,)):
        v = m["variables"] or {}
        rendered = [{**s, "subject": render(s.get("subject", ""), v), "body": render(s.get("body", ""), v)} for s in steps]
        r = review_sequence(rendered, {"signal": f"{v.get('signalHook', '')} {v.get('companyName', '')}"})
        if not r["passed"]:
            leads.append({"member_id": str(m["id"]), "company": v.get("companyName"), "breaks": r["breaks"][:5]})
    out = {"passed": template["passed"] and not leads, "template": template, "leads_with_issues": leads, "checked_at": datetime.now(timezone.utc).isoformat()}
    conn.execute("UPDATE signal_campaigns SET review=%s WHERE id=%s", (jb(out), campaign_id))
    return out


def preview(steps: list[dict[str, Any]], variables: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"day": s.get("day", 0), "subject": render(s.get("subject", ""), variables), "body": render(s.get("body", ""), variables)} for s in steps]


# ------------------------------------------------------------------ approval and push
def _payload(conn: Conn, c: dict[str, Any]) -> dict[str, Any]:
    members = qa(conn, "SELECT id, organization_id, person_id, email, variables FROM signal_campaign_members WHERE campaign_id=%s AND included AND person_id IS NOT NULL ORDER BY organization_id, email", (str(c["id"]),))
    steps, prev = [], 0
    for s in c["steps"]:
        day = int(s.get("day") or 0)
        steps.append({"subject": s["subject"], "body": s["body"], "delay_days": max(day - prev, 0)})
        prev = day
    return {"campaign_id": str(c["id"]), "campaign_name": f"RI signals: {c['name']}", "steps": steps,
            "members": [{"member_id": str(m["id"]), "organization_id": str(m["organization_id"]), "person_id": str(m["person_id"]), "email": m["email"], "variables": m["variables"]} for m in members]}


def request_push(conn: Conn, campaign_id: str, p: Principal, settings: Settings) -> dict[str, Any]:
    c = q1(conn, "SELECT * FROM signal_campaigns WHERE id=%s FOR UPDATE", (campaign_id,))
    if not c:
        raise CampaignError("campaign not found")
    if c["status"] != "draft":
        raise CampaignError(f"the campaign is {c['status'].replace('_', ' ')}")
    refresh_members(conn, campaign_id, p)          # each lead's signal as it is now: openers rewritten, expired ones left out
    review = review_campaign(conn, campaign_id)
    if not review["passed"]:
        raise CampaignError("The copy does not pass the brand review yet. Fix the template or leave out the leads with issues.")
    payload = _payload(conn, c)
    if not payload["members"]:
        raise CampaignError("Nobody is included. Add contacts with email addresses to the accounts first.")
    orgs = len({m["organization_id"] for m in payload["members"]})
    if (c["filters"] or {}).get("all_signals"):
        baskets = sorted({(r["signal"] or {}).get("basket") or basket_of((r["signal"] or {}).get("rule_id")) for r in qa(
            conn, "SELECT signal FROM signal_campaign_members WHERE campaign_id=%s AND included AND person_id IS NOT NULL", (campaign_id,))})
        names = [f"each company's strongest live signal; baskets: {', '.join(baskets)}"]
    else:
        names = [r["signal"] for r in qa(conn, "SELECT signal FROM legacy_signals WHERE id = ANY(%s) ORDER BY ordinal", (list(c["rule_ids"]),))] or list(c["rule_ids"])
    a = appr.request(conn, kind=KIND, target_system=SYSTEM, target_id=campaign_id, operation=OP, payload=payload, requested_by=p.email,
                     justification=f"Create the Lemlist campaign '{c['name']}' for {len(payload['members'])} contact(s) at {orgs} account(s), each with a buying signal "
                                   f"({', '.join(names)}). It is created in Lemlist but not launched.",
                     idempotency_key=f"signal-campaign:{campaign_id}:{appr.payload_hash(payload)[:16]}", ttl_hours=settings.approval_ttl_hours)
    conn.execute("UPDATE signal_campaigns SET status='pending_approval', approval_id=%s, updated_at=now() WHERE id=%s", (a["id"], campaign_id))
    audit(conn, actor=p.email, operation="signal_campaign_push_requested", record_type="signal_campaign", record_id=campaign_id, approval_id=str(a["id"]),
          detail={"members": len(payload["members"]), "accounts": orgs})
    return {"approval_id": str(a["id"]), "status": a["status"], "members": len(payload["members"]), "accounts": orgs}


def withdraw(conn: Conn, campaign_id: str, actor: str) -> None:
    """Back to draft (to edit after a rejection or to change the audience). A pending approval is cancelled."""
    c = q1(conn, "SELECT status, approval_id FROM signal_campaigns WHERE id=%s FOR UPDATE", (campaign_id,))
    if not c or c["status"] not in ("pending_approval", "approved"):
        raise CampaignError("only a campaign waiting for approval can go back to draft")
    if c["approval_id"]:
        conn.execute("UPDATE approvals SET status='rejected', approver=coalesce(approver, %s) WHERE id=%s AND status IN ('pending','approved')", (f"withdrawn by {actor}", c["approval_id"]))
    conn.execute("UPDATE signal_campaigns SET status='draft', approval_id=NULL, updated_at=now() WHERE id=%s", (campaign_id,))
    audit(conn, actor=actor, operation="signal_campaign_withdrawn", record_type="signal_campaign", record_id=campaign_id, detail={})


def execute_push(conn: Conn, approval_id: str, client: LemlistClient | None, settings: Settings) -> dict[str, Any]:
    """The only path from a signal campaign to Lemlist. Kill switch, exact approval, single use, every lead re-checked, resumable after an ambiguous failure."""
    if not settings.outbound_enabled:
        raise appr.ApprovalError("outbound is switched off in this environment (RI_OUTBOUND_ENABLED=false)")
    a = q1(conn, "SELECT * FROM approvals WHERE id=%s", (approval_id,))
    if not a:
        raise appr.ApprovalError("approval not found")
    appr.validate_for_execution(conn, approval_id, kind=KIND, target_system=SYSTEM, target_id=a["target_id"], operation=OP, payload=a["payload"])
    if client is None:
        from ..sheets.client import ConnectorBlocked
        raise ConnectorBlocked("Lemlist is not connected")
    p = a["payload"]
    requester = q1(conn, "SELECT pipedrive_user_id FROM users WHERE email=%s AND active", (a["requested_by"],))
    crm_user = requester["pipedrive_user_id"] if requester else None
    ok_members, dropped = [], 0
    eligible_by_org: dict[str, set[tuple[str, str]]] = {}
    for m in p["members"]:
        org = m["organization_id"]
        if org not in eligible_by_org:
            blocked = ownership_check(conn, org, crm_user)
            eligible_by_org[org] = set() if blocked else {(c["id"], c["email"].casefold())
                                                          for c in plan_contacts(conn, org, requester_crm_user=crm_user)["eligible"]}
        if (m["person_id"], m["email"].casefold()) in eligible_by_org[org] or q1(conn, "SELECT 1 FROM outbound_enrolments WHERE signal_campaign_id=%s AND lower(email)=%s", (p["campaign_id"], m["email"].lower())):
            ok_members.append(m)
        else:
            dropped += 1          # opted out, enrolled elsewhere or now owned by someone else since the approval: left out, never sent
    if not ok_members:
        raise appr.ApprovalError("no approved contact is still eligible")
    appr.mark_executing(conn, approval_id, hashlib.sha256(approval_id.encode()).hexdigest()[:12])
    conn.commit()
    prior = a["result"] or {}
    try:
        cid = prior.get("lemlist_campaign_id")
        if not cid:
            cid = client.create_campaign(p["campaign_name"]).get("_id")
            if not cid:
                raise LemlistError("Lemlist did not return a campaign id")
            conn.execute("UPDATE approvals SET result = coalesce(result,'{}'::jsonb) || %s::jsonb WHERE id=%s", (jb({"lemlist_campaign_id": cid}), approval_id))
            conn.commit()
        if not prior.get("steps_added"):
            seqs = client.sequences(cid)
            seq_id = (seqs[0] if isinstance(seqs, list) and seqs else (list(seqs.values())[0] if isinstance(seqs, dict) and seqs else {})).get("_id") if seqs else None
            if not seq_id:
                raise LemlistError("Lemlist returned no sequence for the new campaign")
            for i, s in enumerate(p["steps"]):
                client.add_step(cid, seq_id, subject=s["subject"] if i == 0 else None, message=s["body"].replace("\n", "<br>"), delay_days=s["delay_days"])
            conn.execute("UPDATE approvals SET result = coalesce(result,'{}'::jsonb) || %s::jsonb WHERE id=%s", (jb({"steps_added": True}), approval_id))
            conn.commit()
        pushed = skipped = 0
        for m in ok_members:
            email = m["email"].lower()
            if q1(conn, "SELECT 1 FROM outbound_enrolments WHERE signal_campaign_id=%s AND lower(email)=%s", (p["campaign_id"], email)):
                pushed += 1
                continue
            history = client.leads_by_email(email)
            if any((lead.get("campaign") or {}).get("id") != cid or lead.get("status") == "unsubscribed" for lead in history):
                skipped += 1
                conn.execute("UPDATE signal_campaign_members SET status='skipped_in_lemlist' WHERE id=%s", (m["member_id"],))
                continue
            v = m["variables"] or {}
            try:
                r = client.add_lead(cid, email, {k: v.get(k, "") for k in ("firstName", "lastName", "companyName", "jobTitle", *SIGNAL_VARIABLES)})
            except LemlistError as exc:
                if exc.status == 409 and "LEAD_ALREADY_IN_OTHER_CAMPAIGN" in str(exc):
                    skipped += 1
                    continue
                raise
            conn.execute("INSERT INTO outbound_enrolments(signal_campaign_id, organization_id, person_id, email, lemlist_campaign_id, lemlist_lead_id, approval_id) "
                         "VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING", (p["campaign_id"], m["organization_id"], m["person_id"], email, cid, (r or {}).get("_id"), approval_id))
            conn.execute("UPDATE signal_campaign_members SET status='pushed', lemlist_lead_id=%s WHERE id=%s", ((r or {}).get("_id"), m["member_id"]))
            from ..people import record_source
            record_source(conn, m["person_id"], "lemlist", cid, {"campaign": p["campaign_name"]})
            pushed += 1
            conn.commit()
        conn.execute("UPDATE signal_campaigns SET status='pushed', lemlist_campaign_id=%s, pushed_at=now(), updated_at=now() WHERE id=%s", (cid, p["campaign_id"]))
        appr.mark_done(conn, approval_id, True, {"lemlist_campaign_id": cid, "leads": pushed, "skipped_existing": skipped, "dropped_since_approval": dropped})
        audit(conn, actor="system:executor", operation="signal_campaign_pushed", record_type="signal_campaign", record_id=p["campaign_id"], approval_id=approval_id,
              detail={"campaign": cid, "leads": pushed})
        return {"status": "executed", "lemlist_campaign_id": cid, "leads": pushed, "skipped_existing": skipped, "dropped_since_approval": dropped,
                "note": "The campaign is in Lemlist and has not been launched. Review it there and press Launch."}
    except (LemlistError, OSError, httpx.HTTPError) as exc:
        if isinstance(exc, LemlistError) and exc.status and exc.status < 500 and exc.status != 429:
            appr.mark_done(conn, approval_id, False, {"error": str(exc)[:200]})
            conn.commit()
            raise
        conn.execute("UPDATE approvals SET status='approved' WHERE id=%s AND status='executing'", (approval_id,))      # ambiguous: a retry resumes from the stored campaign id
        conn.commit()
        raise
