"""Market trends: where technology money in financial services is going, who wins it, how buyers choose, and what our own accounts show.

Two halves.

* Curated (SHORT ... REPORTS): figures copied from published reports, each with its source, date and link. Nothing here is computed or
  estimated by us; a figure the source gives as a range or an approximation stays one. The set is re-checked by hand each quarter, and
  CHECKED says when it last was. Wording is English; the page translates it like any other text.
* Live (`signals`, `reviews`): companies in the reader's own accounts with each kind of buying signal in the last 90 days, counted the way
  Insights counts them (found and stood: active or since expired; NEG rules are not signals), and our Clutch review count against the
  closest rivals'.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from .access import Principal, org_scope_sql
from .db import Conn, qa

CHECKED = "2026-12-06"
SOURCES_READ = 72          # reports and pages read for the first set; the research file adds its own distinct pages (see sources_read)
RESEARCH_PATH = Path(__file__).resolve().parents[2] / "rules" / "market_research.json"
RESEARCH_REGIONS = ("PL", "PL_ABROAD", "EU", "US", "GLOBAL")
RESEARCH_TOPICS = ("market", "jobs", "rates", "firms", "ma", "focus", "pricing", "buyers", "regulation", "finserv")
SIGNAL_DAYS = 90
SIGNAL_RULES = 9           # bars in the live chart
FOUND = ("active", "expired")

# Report links used more than once.
GARTNER_BANKING = "https://gcom.pdo.aws.gartner.com/en/documents/7431362"
GARTNER_INSURANCE = "https://gcom.pdo.aws.gartner.com/en/documents/7418262"
GARTNER_WORLD = "https://www.gartner.com/en/newsroom/press-releases/2026-10-21-gartner-forecasts-worldwide-it-spending-to-grow-15-percent-in-2027-totaling-7-point-35-trillion"
GARTNER_EUROPE = "https://www.gartner.com/en/newsroom/press-releases/2026-11-24-gartner-forecasts-information-technology-spending-in-europe-to-grow-9-9-percent-in-2027"
ISG_EMEA = "https://via.tt.se/pressmeddelande/4590434/demand-for-tech-services-in-europe-continues-to-surge-led-by-ai-driven-infrastructure-spending-in-q3-isg-indextm?lang=en"
ISG_DUMBBELL = "https://isg-one.com/articles/index-insider---why-2026-is-becoming-a-dumbbell-market-for-providers"
CELENT = "https://www.globaldata.com/media/banking/financial-institutions-face-rising-it-budgets-as-they-balance-innovation-legacy-and-regulation-says-celent-a-globaldata-company/"
EY = "https://www.ey.com/en_nz/insights/banking-capital-markets/five-questions-banks-must-ask-to-turn-technology-spend-into-value"
EBA = "https://www.eba.europa.eu/sites/default/files/2026-12/32cc4974-3358-4712-b2ff-2b6b46565e48/EBA%20innovation%20trends%20factsheet.pdf"
SIXSENSE = ("https://www.saastr.com/5-interesting-learnings-from-6senses-2026-b2b-buyer-experience-report-92-of-winners-were-on-the-day-1-shortlist-"
            "82-of-buyers-picked-their-pre-contact-favorite-and-llm-use-fell-to-81/")
G2 = "https://company.g2.com/news/buyer-behavior-2026"
KPMG_FINTECH = "https://kpmg.com/xx/en/media/press-releases/2026/08/momentum-building-in-fintech-market-as-investment-concentrates-on-scaling-business-models.html"
CRUNCHBASE = "https://news.crunchbase.com/venture/q3-2026-fintech-startup-funding-deal-count-fell-ai/"
ABSL = "https://absl.pl/en/news/p/business-services-sector-sets-development-path-polish-economy"
FORRESTER_AI = "https://www.forrester.com/blogs/for-service-providers-ai-giveth-and-ai-taketh-away/"
ECB_IPR = "https://www.ecb.europa.eu/paym/retail/instant_payments/html/instant_payments_regulation.en.html"

# The four sentences to read if nothing else.
SHORT = [
    {"big": "+9.5% vs +5.4%", "head": "Bank budgets grow; services get less of it",
     "body": "Most new money goes to AI infrastructure and software. Tie our work to that spend.", "url": GARTNER_EUROPE},
    {"big": "13.8%", "head": "Insurers have the most room",
     "body": "Life insurers expect the biggest budget rise; corporate banks 5.8%.", "url": CELENT},
    {"big": "UK +25%", "head": "The UK grows; the Nordics shrink",
     "body": "Capgemini UK +25%, Netcompany UK +42%; Tieto −11%, Ework −8%. DACH signs big deals but its services grow about 3%.", "url": "https://www.staffingindustry.com/editorial/it-staffing-report/capgemini-s-q3-revenue-jumps-11.7-on-acquisitions"},
    {"big": "92%", "head": "Buyers decide before they call",
     "body": "The winner was on the first shortlist 92% of the time. Be on it: AI answers, reviews, proof.", "url": SIXSENSE},
]

# The money: one figure each, with its change. tone: up (growing), flat, down (a warning for us).
TILES = [
    {"what": "Banking IT spend, 2026", "value": "$857.5bn", "change": "↑ 9.5%", "tone": "up", "src": "Gartner, 12 Feb 2026", "url": GARTNER_BANKING},
    {"what": "Insurance IT spend, 2026", "value": "$256.4bn", "change": "↑ 9.2%", "tone": "up", "src": "Gartner, 9 Feb 2026", "url": GARTNER_INSURANCE},
    {"what": "IT services, Europe, 2026", "value": "$460bn", "change": "↑ 5.4%, then 4.6% in 2027", "tone": "flat", "src": "Gartner, 24 Nov 2026",
     "url": GARTNER_EUROPE},
    {"what": "EMEA managed services, Q3", "value": "$4.3bn", "change": "↑ 12%; DACH ↑ 80%", "tone": "up", "src": "ISG Index, 12 Oct 2026", "url": ISG_EMEA},
    {"what": "Polish services exports, 2025", "value": "$48.4bn", "change": "IT exports ↑ only 0.9–2.9% in H1 2026", "tone": "down",
     "src": "ABSL, Jun 2026; NBP via XYZ.pl", "url": ABSL},
]

# Growth forecast for 2026, %: budgets (what clients spend on IT) against services (what firms like us sell).
GROWTH = {
    "title": "Budgets grow faster than services", "unit": "Growth forecast for 2026, %",
    "src": "Gartner (Feb, Oct and Nov 2026); Bitkom (Jul 2026) for Germany",
    "bars": [
        {"label": "Software, worldwide", "v": 15.2, "kind": "budget", "tip": "Gartner, 21 Oct 2026", "url": GARTNER_WORLD},
        {"label": "Banking IT, worldwide", "v": 9.5, "kind": "budget", "tip": "Gartner, 12 Feb 2026: $857.5bn", "url": GARTNER_BANKING},
        {"label": "Insurance IT, worldwide", "v": 9.2, "kind": "budget", "tip": "Gartner, 9 Feb 2026: $256.4bn", "url": GARTNER_INSURANCE},
        {"label": "IT services, Europe", "v": 5.4, "kind": "services", "tip": "Gartner, 24 Nov 2026: 4.6% in 2027", "url": GARTNER_EUROPE},
        {"label": "IT services, worldwide", "v": 4.4, "kind": "services", "tip": "Gartner, 21 Oct 2026", "url": GARTNER_WORLD},
        {"label": "IT services, Germany", "v": 3.1, "kind": "services", "tip": "Bitkom, 7 Jul 2026",
         "url": "https://www.bitkom.org/Presse/Presseinformation/Digitalbranche-weiterhin-stabil"},
    ],
}

# How a large bank's technology budget splits (EY, 25 large institutions). The middle part is approximate in the source.
SPLIT = {
    "title": "Only 12% of a big bank's tech budget is free for new work",
    "parts": [{"label": "Run the bank", "v": 58, "shown": "58%"}, {"label": "Mandatory", "v": 30, "shown": "~30%"},
              {"label": "Strategic change", "v": 12, "shown": "12%"}],
    "note": "Strategic change gets 12%. Sell modernisation that cuts run costs, or attach to mandatory projects.",
    "src": "EY, 25 large institutions (30 Mar 2026)", "url": EY,
}

# Expected IT budget change in 2026 by segment, %.
SEGMENTS = {
    "title": "Insurers are raising budgets most", "unit": "Expected IT budget change in 2026, %",
    "src": "Celent IT Dimensions, 1,000+ executives (24 Mar 2026)", "url": CELENT,
    "bars": [{"label": "Life insurance", "v": 13.8}, {"label": "P&C insurance", "v": 12.9}, {"label": "All, average", "v": 7.0},
             {"label": "Corporate banking", "v": 5.8}, {"label": "Buy-side", "v": 3.7}],
}

# Where the money goes: four shifts, each with what it means for us.
SHIFTS = [
    {"tag": "AI", "head": "Every bank uses AI; few control it",
     "body": "99% of EU banks use AI and 92% use general-purpose AI. Only 8% of large banks have full controls over AI agents.",
     "us": "Sell AI delivery with governance and evidence built in.", "src": "EBA, Dec 2026; BCG, 13 Nov 2026", "url": EBA},
    {"tag": "Cloud and core", "head": "Cloud is done; cores are next",
     "body": "96% of EU banks use cloud. 71% of US bank leaders say platforms need modernising, up from 46%.",
     "us": "Lead with core and platform modernisation, not cloud moves.", "src": "EBA, Dec 2026; KPMG US, 17 Jun 2026",
     "url": "https://kpmg.com/us/en/media/news/2026-banking-technology-survey.html"},
    {"tag": "Pricing", "head": "Hours are giving way to outcomes",
     "body": "TCS passes 10–15% of AI savings to clients; in one HCLTech example a $100m deal shrinks to $80m.",
     "us": "Have a fixed-price first step ready.", "src": "Forrester, 16 Oct 2026; AIM, 4 May 2026", "url": FORRESTER_AI},
    {"tag": "Suppliers", "head": "Fewer suppliers per client",
     "body": "61% of firms cutting supplier lists do it mainly to lower costs, with bigger, longer deals for those who stay.",
     "us": "Get in as the specialist, before the list is cut.", "src": "ISG, 30 Jan 2026", "url": ISG_DUMBBELL},
]

# Regulation deadlines that create projects. kind: payments, ai, later (not yet law), ongoing.
DEADLINES = {
    "src": "ECB; White & Case (Jul 2026); law-firm briefings on PSD3",
    "items": [
        {"date": "2027-01-09", "when": "9 Jan 2027", "what": "Banks in Poland and Sweden must receive instant euro payments",
         "who": "Instant Payments Regulation", "kind": "payments", "url": ECB_IPR},
        {"date": "2027-04-09", "when": "9 Apr 2027", "what": "Payment and e-money firms must receive them too",
         "who": "Instant Payments Regulation", "kind": "payments", "url": ECB_IPR},
        {"date": "2027-07-09", "when": "9 Jul 2027", "what": "Send instant payments, with Verification of Payee",
         "who": "Instant Payments Regulation", "kind": "payments", "url": ECB_IPR},
        {"date": "2027-12-02", "when": "2 Dec 2027", "what": "AI Act rules for high-risk AI apply (credit scoring among them)",
         "who": "EU AI Act, as amended", "kind": "ai", "url": "https://www.whitecase.com/insight-alert/eu-ai-omnibus-enters-force-amending-ai-act"},
        {"date": None, "when": "About 2028", "what": "PSD3 and the Payment Services Regulation apply",
         "who": "Not yet in the Official Journal", "kind": "later",
         "url": "https://www.cliffordchance.com/content/dam/cliffordchance/briefings/2026/04/impact-of-psd3-are-you-ready.pdf"},
        {"date": None, "when": "Ongoing", "what": "DORA checks on every outside supplier", "who": "Buyers ask for our security pack",
         "kind": "ongoing", "url": None},
    ],
}

# Who is winning it: financial-services revenue growth, latest quarter, year on year (%). Globant and Endava publish no finance split.
FIRMS = {
    "src": "Company filings, releases and earnings summaries, Oct–Nov 2026. EPAM and Infosys via secondary summaries; Cognizant from the release extract.",
    "bars": [
        {"name": "EPAM", "what": "financial services", "v": 13.7, "tip": "Q3 2026 · secondary",
         "url": "https://www.sec.gov/Archives/edgar/data/0001352010/000135201026000048/exhibit99_q3x2026.htm"},
        {"name": "Cognizant", "what": "financial services", "v": 12.3, "tip": "Q3 2026 · release extract",
         "url": "https://www.morningstar.com/news/pr-newswire/20261029ny84050/cognizant-reports-third-quarter-2026-results"},
        {"name": "Asseco Group", "what": "finance segment", "v": 10.0, "tip": "9 months 2026 · ITwiz",
         "url": "https://itwiz.pl/asseco-po-trzech-kwartalach-2026-142-mld-zl-przychodow-zyski-rosna-szybciej-niz-sprzedaz/"},
        {"name": "Accenture", "what": "financial services", "v": 6.0, "tip": "Jun–Aug 2026, local currency; FY2026 +7%",
         "url": "https://www.sec.gov/Archives/edgar/data/0001467373/000146737326000037/q4fy26earnings8-kexhibit.htm"},
        {"name": "HCLTech", "what": "financial services", "v": 7.1, "tip": "Jul–Sep 2026, constant currency; company +2.6%",
         "url": "https://www.kosmo.com.my/2026/10/12/hcltech-delivers-strong-q2-led-by-record-deal-bookings-of-3-3-billion/"},
        {"name": "GFT", "what": "banking", "v": 6.0, "tip": "9 months 2026; +3% at half year",
         "url": "https://www.placera.se/pressmeddelanden/gft-technologies-gft-technologies-accelerates-growth-and-significantly-improves-profitability-in-the-first-nine-months-of-2026-guidance-raised-20261112"},
        {"name": "TCS", "what": "financial services", "v": 3.9, "tip": "Jul–Sep 2026, constant currency",
         "url": "https://www.sovrenn.com/knowledge/tcs-concall-q2-fy27-results-3-1b-ai-revenue-milestone-porsche-partnership-strong-order-book"},
        {"name": "Infosys", "what": "financial services", "v": 2.1, "tip": "Jul–Sep 2026 · secondary",
         "url": "https://ticker.finology.in/discover/market-update/infosys-q2-fy27-results-analysis"},
        {"name": "Grid Dynamics", "what": "finance", "v": 0.3, "tip": "Q3 2026, derived from the table",
         "url": "https://www.sec.gov/Archives/edgar/data/0001743725/000174372526000029/grid-20260930xex991.htm"},
        {"name": "Globant", "what": "all revenue", "v": -1.0, "tip": "Q3 2026, no finance split",
         "url": "https://www.sec.gov/Archives/edgar/data/0001557860/000110465926130143/tm2630201d1_ex99-1.htm"},
        {"name": "Endava", "what": "all revenue", "v": -8.4, "tip": "Jan–Mar 2026; banking weakest",
         "url": "https://finance.yahoo.com/markets/stocks/articles/endava-q3-earnings-call-highlights-140734215.html"},
    ],
    "head": "Scale wins the big deals; specialists win the rest",
    "body": ("Infosys signed a $2bn+ deal with a financial-services client, and EPAM has three large multi-year deals ramping in 2027. "
             "Mid-sized generalists shrink: Globant is down 1% and Endava down 8.4%, weakest in banking. ISG calls it a “dumbbell” market."),
    "us": "For a 150-person firm: sell as the financial-services data, AI and modernisation specialist, not as extra capacity.",
    "note_src": "ISG Index Insider (30 Jan 2026); EPAM 8-K (5 Nov 2026); Globant 6-K (19 Nov 2026); Endava call (21 May 2026)", "note_url": ISG_DUMBBELL,
}

# How buyers choose: the journey (6sense) and six findings.
JOURNEY = {"first_contact": 59.2, "src": "6sense, 3,596 purchases of $25k+ (Nov 2026)", "url": SIXSENSE,
           "before": "59% of the way in before anyone talks to a seller.", "before_more": "Buyers research alone, with AI answers, reviews and peers.",
           "after": "Then the buyer makes the first call,", "after_more": "in 82% of cases, and the favourite they had before that call wins about 82% of the time."}
BUYERS = [
    {"v": "92%", "what": "of winners were on the buyer's first shortlist", "src": "6sense, Nov 2026", "url": SIXSENSE},
    {"v": "82%", "what": "of software buyers took supplier ideas from an AI chatbot", "src": "G2, Jul 2026", "url": G2},
    {"v": "74%", "what": "read reviews before deciding; review sites now edge out chatbots", "src": "TrustRadius, Jul 2026; G2",
     "url": "https://hginsights.com/news/trustradius-2026-b2b-buying-disconnect-report-reveals-ai-has-changed-how-buyers-research-but-not-what-they-trust/"},
    {"v": "#1", "what": "AI capability is European buyers' top criterion for a services firm; it was sixth in 2023", "src": "IDC, 700 buyers, Aug 2026",
     "url": "https://www.idc.com/resource-center/blog/how-service-provider-selection-criteria-have-shifted-what-we-learned-and-what-comes-next/"},
    {"v": "39%", "what": "say the IT security review is the biggest delay (50% at large firms)", "src": "G2, Jul 2026", "url": G2},
    {"v": "53%", "what": "of purchases have procurement as the decision-maker; claims without proof lose", "src": "Forrester, Jan 2026",
     "url": "https://www.forrester.com/blogs/state-of-business-buying-2026/"},
]

# Fintech money: less, and to fewer firms. tone as in TILES.
FINTECH = [
    {"v": "$103.1bn", "what": "Global fintech investment, H1 2026, but in fewer deals", "src": "KPMG, Aug 2026", "url": KPMG_FINTECH, "tone": "up"},
    {"v": "−37%", "what": "EMEA, to $11.3bn; UK at a decade low (£1.8bn)", "src": "KPMG, Aug 2026", "url": KPMG_FINTECH, "tone": "down"},
    {"v": "$21.4bn", "what": "To AI fintechs in H1 2026, almost all of 2025's total", "src": "KPMG, Aug 2026", "url": KPMG_FINTECH, "tone": "up"},
    {"v": "687", "what": "Funding rounds in Q3 2026, the fewest since 2018", "src": "Crunchbase, Oct 2026", "url": CRUNCHBASE, "tone": "down"},
]

# What this means for us. `to` is the page where the action starts; the "reviews" one gets live numbers (`reviews`).
ACTIONS = [
    {"key": "insurers", "head": "Insurers first for new builds.",
     "body": "Their budgets rise twice as fast as corporate banks'; weight insurers higher in the ICP.", "to": "/icp-status"},
    {"key": "dach", "head": "UK and DACH before the Nordics.", "body": "Move campaign volume to the UK and to DACH core banking while Nordic firms shrink.",
     "to": "/campaigns"},
    {"key": "fixed", "head": "A fixed-price first step.", "body": "Buyers and rivals move away from hours; our smallest job is already $10k.",
     "to": "/competitors/rivals"},
    {"key": "security", "head": "A ready security and DORA pack.", "body": "It removes the single biggest delay in a purchase.", "to": None},
    {"key": "reviews", "head": "Be in the answer.", "body": "AI assistants and review sites build the shortlist.", "to": "/competitors/rival/codest?tab=facts"},
    {"key": "deadlines", "head": "Sell to the deadlines.", "body": "Instant payments and Verification of Payee in Poland and Sweden by July 2027.",
     "to": "/calendar"},
]

# Reports library: the most useful of the sources read. access: free, abstract (summary free, report paid), gated (form), paywalled.
REPORTS = [
    {"topic": "money", "title": "Forecast: Enterprise IT Spending, Banking and Investment Services, 4Q25", "finding": "Banking IT +9.5% to $857.5bn in 2026",
     "publisher": "Gartner", "date": "2026-02-12", "access": "abstract", "url": GARTNER_BANKING},
    {"topic": "money", "title": "IT Spending in Europe to Grow 9.9% in 2027", "finding": "IT services +5.4% in 2026, +4.6% in 2027",
     "publisher": "Gartner", "date": "2026-11-24", "access": "free", "url": GARTNER_EUROPE},
    {"topic": "money", "title": "ISG Index 3Q26, EMEA", "finding": "DACH +80%; financial services down double digits",
     "publisher": "ISG", "date": "2026-10-12", "access": "free", "url": ISG_EMEA},
    {"topic": "money", "title": "IT Dimensions 2026", "finding": "Life insurance budgets +13.8%", "publisher": "Celent", "date": "2026-03-24",
     "access": "paywalled", "url": CELENT},
    {"topic": "money", "title": "Business services sector report 2026", "finding": "Poland exports $48.4bn; ~500,000 jobs", "publisher": "ABSL",
     "date": "2026-06-18", "access": "free", "url": ABSL},
    {"topic": "spend", "title": "Five questions banks must ask to turn technology spend into value", "finding": "58% run, 12% strategic change",
     "publisher": "EY", "date": "2026-03-30", "access": "free", "url": EY},
    {"topic": "spend", "title": "Innovation Trends Factsheet 2026", "finding": "99% of EU banks use AI, 96% cloud", "publisher": "EBA",
     "date": "2026-12-01", "access": "free", "url": EBA, "month": True},
    {"topic": "spend", "title": "For Service Providers, AI Giveth And AI Taketh Away", "finding": "AI savings passed to clients: 10–15%",
     "publisher": "Forrester", "date": "2026-10-16", "access": "free", "url": FORRESTER_AI},
    {"topic": "rivals", "title": "EPAM results, Q3 2026", "finding": "Financial services +13.7%", "publisher": "EPAM (SEC)", "date": "2026-11-05",
     "access": "free", "url": "https://www.sec.gov/Archives/edgar/data/0001352010/000135201026000048/exhibit99_q3x2026.htm"},
    {"topic": "rivals", "title": "Asseco po trzech kwartałach 2026", "finding": "Finance segment above PLN 3bn, +10%", "publisher": "ITwiz",
     "date": "2026-11-27", "access": "free", "url": "https://itwiz.pl/asseco-po-trzech-kwartalach-2026-142-mld-zl-przychodow-zyski-rosna-szybciej-niz-sprzedaz/"},
    {"topic": "buyers", "title": "2026 B2B Buyer Experience Report", "finding": "First contact at 59% of the journey", "publisher": "6sense",
     "date": "2026-11-02", "access": "gated", "url": SIXSENSE},
    {"topic": "buyers", "title": "Buyer Behavior Report 2026", "finding": "82% took AI chatbot recommendations", "publisher": "G2", "date": "2026-07-22",
     "access": "gated", "url": G2},
    {"topic": "buyers", "title": "How service provider selection criteria have shifted", "finding": "AI capability now the #1 criterion",
     "publisher": "IDC", "date": "2026-08-27", "access": "free",
     "url": "https://www.idc.com/resource-center/blog/how-service-provider-selection-criteria-have-shifted-what-we-learned-and-what-comes-next/"},
    {"topic": "fintech", "title": "Pulse of Fintech H1 2026", "finding": "$103.1bn global; EMEA −37%", "publisher": "KPMG", "date": "2026-08-25",
     "access": "free", "url": KPMG_FINTECH},
    {"topic": "fintech", "title": "Q3 2026 fintech funding", "finding": "$10.6bn; fewest rounds since 2018", "publisher": "Crunchbase News",
     "date": "2026-10-20", "access": "free", "url": CRUNCHBASE},
]


# The brief: one sentence, what came in with the last check, and five trends. Each trend is one claim, one chart, its sources and one
# action. Figures repeat ones above (same source, same link); nothing new is estimated. A source's `level` says what kind of source it is:
# filing (a company's own filing or release), regulator, analyst (a research firm's report), industry (an industry association), survey
# (a survey of buyers or executives), secondary (a news site or note citing the original).
SOURCE_LEVELS = ("filing", "regulator", "analyst", "industry", "survey", "secondary")
HEADLINE = ("Banks and insurers are spending more on technology, but less of it reaches firms like us. "
            "The way in is as the specialist who is already on the shortlist.")
NEW = [
    {"what": "EBA: 99% of EU banks use AI; 96% use cloud", "src": "EBA, Dec 2026", "date": "2026-12", "url": EBA},
    {"what": "Gartner: IT services in Europe slow to +4.6% in 2027", "src": "Gartner, 24 Nov 2026", "date": "2026-11-24", "url": GARTNER_EUROPE},
    {"what": "Globant: revenue down 1.0%, no finance split", "src": "Globant 6-K, 19 Nov 2026", "date": "2026-11-19",
     "url": "https://www.sec.gov/Archives/edgar/data/0001557860/000110465926130143/tm2630201d1_ex99-1.htm"},
]
TRENDS = [
    {"key": "budgets", "topic": "Money", "chart": "bars", "big": "+9.5% vs +5.4%", "head": "Bank budgets grow; services get less of it",
     "body": "Banking and insurance IT budgets grow almost twice as fast as IT services in Europe. Most new money goes to AI infrastructure "
             "and software, not to outside engineering teams.",
     "unit": "Growth forecast for 2026, %", "legend": True,
     "bars": [{**{k: b[k] for k in ("label", "v", "kind", "url")}, "src": b["tip"].split(":")[0]} for b in GROWTH["bars"]],
     "us": "Tie our work to the AI and software spend: sell data, AI and modernisation, not extra capacity.",
     "to": "/signals?days=90", "cta": "Open buying signals",
     "sources": [
         {"level": "analyst", "title": "IT Spending in Europe to Grow 9.9% in 2027", "quote": "IT services +5.4% in 2026, +4.6% in 2027",
          "publisher": "Gartner", "date": "2026-11-24", "access": "free", "url": GARTNER_EUROPE},
         {"level": "analyst", "title": "Forecast: Enterprise IT Spending, Banking and Investment Services", "quote": "Banking IT +9.5% to $857.5bn in 2026",
          "publisher": "Gartner", "date": "2026-02-12", "access": "abstract", "url": GARTNER_BANKING},
         {"level": "industry", "title": "Digitalbranche weiterhin stabil", "quote": "IT services in Germany +3.1% in 2026",
          "publisher": "Bitkom", "date": "2026-07-07", "access": "free", "url": GROWTH["bars"][-1]["url"]},
     ]},
    {"key": "insurers", "topic": "Money", "chart": "bars", "big": "13.8%", "head": "Insurers have the most room",
     "body": "Life and P&C insurers expect IT budgets to rise about twice as fast as corporate banks this year.",
     "unit": SEGMENTS["unit"], "bars": [{**b, "kind": "budget", "src": "Celent", "url": CELENT} for b in SEGMENTS["bars"]],
     "us": "Weight insurers higher in the ICP for new builds.", "to": "/icp-status", "cta": "Open ICP status",
     "sources": [{"level": "survey", "title": "IT Dimensions 2026, 1,000+ executives", "quote": "Life insurance budgets +13.8%",
                  "publisher": "Celent", "date": "2026-03-24", "access": "paywalled", "url": CELENT}]},
    {"key": "rivals", "topic": "Rivals", "chart": "bars", "big": "+13.7% / −8.4%", "head": "Scale and specialists win; the middle shrinks",
     "body": "Large firms win the big multi-year deals and specialists win the rest. Mid-sized generalists shrink, weakest in banking. "
             "ISG calls it a “dumbbell” market.",
     "unit": "Financial-services revenue growth, latest quarter, year on year %",
     "bars": [{"label": f"{f['name']}{'' if f['what'] != 'all revenue' else ' (all revenue)'}", "v": f["v"], "kind": "budget", "src": f["tip"],
               "url": f["url"]} for f in FIRMS["bars"]],
     "us": FIRMS["us"], "to": "/competitors/rivals", "cta": "Open rival groups",
     "sources": [
         {"level": "filing", "title": "EPAM results, Q3 2026 (8-K)", "quote": "Financial services +13.7%", "publisher": "EPAM (SEC)",
          "date": "2026-11-05", "access": "free", "url": FIRMS["bars"][0]["url"]},
         {"level": "analyst", "title": "Index Insider: why 2026 is becoming a dumbbell market", "quote": "61% of firms cutting supplier lists do it mainly to lower costs",
          "publisher": "ISG", "date": "2026-01-30", "access": "free", "url": ISG_DUMBBELL},
     ]},
    {"key": "buyers", "topic": "Buyers", "chart": "journey", "big": "92%", "head": "Buyers decide before they call",
     "body": "The winner was on the buyer’s first shortlist 92% of the time. Buyers build that list from AI answers, review sites and peers.",
     "unit": "Share of the buying journey before first contact with a seller", "first_contact": JOURNEY["first_contact"],
     "us": "Be on the shortlist: Clutch reviews, AI-search answers and published proof.", "to": "/geo/overview", "cta": "Open AI search",
     "sources": [
         {"level": "survey", "title": "2026 B2B Buyer Experience Report", "quote": "92% of winners were on the day-1 shortlist",
          "publisher": "6sense (via SaaStr)", "date": "2026-11-02", "access": "gated", "url": SIXSENSE},
         {"level": "survey", "title": "Buyer Behavior Report 2026", "quote": "82% took supplier ideas from an AI chatbot",
          "publisher": "G2", "date": "2026-07-22", "access": "gated", "url": G2},
     ]},
    {"key": "deadlines", "topic": "Regulation", "chart": "timeline", "big": "9 Jan 2027", "head": "Deadlines create projects",
     "body": "Instant euro payments and Verification of Payee reach banks in Poland and Sweden through 2027; AI Act rules for high-risk AI "
             "follow in December 2027.",
     "unit": "Regulation dates", "us": "Sell to the deadlines: instant payments and Verification of Payee in Poland and Sweden by July 2027.",
     "to": "/calendar", "cta": "Open calendar",
     "sources": [
         {"level": "regulator", "title": "Instant Payments Regulation", "quote": "Receive by 9 Jan 2027; send, with Verification of Payee, by 9 Jul 2027",
          "publisher": "European Central Bank", "date": None, "access": "free", "url": ECB_IPR},
         {"level": "secondary", "title": "EU AI omnibus enters into force, amending the AI Act", "quote": "High-risk AI rules apply from 2 Dec 2027",
          "publisher": "White & Case", "date": "2026-07", "access": "free", "url": DEADLINES["items"][3]["url"]},
     ]},
]


@lru_cache(maxsize=1)
def research() -> dict[str, Any]:
    """The research file (rules/market_research.json): findings by market, each with its source, and the decisions they point to. Read once
    per process; a new version ships with a deploy."""
    d = json.loads(RESEARCH_PATH.read_text(encoding="utf-8"))
    newest = sorted(d["items"], key=lambda x: x["date"], reverse=True)
    d["items"] = sorted(newest, key=lambda x: RESEARCH_REGIONS.index(x["region"]))          # by market, newest first within each
    return d


def sources_read() -> int:
    return SOURCES_READ + len({i["url"] for i in research()["items"]})


def signals(conn: Conn, p: Principal, *, now: datetime | None = None) -> dict[str, Any]:
    """Companies in the reader's accounts with each kind of buying signal found in the last 90 days, most common first."""
    now = now or datetime.now(timezone.utc)
    where, args = org_scope_sql(p, "s.organization_id")
    rows = qa(conn, f"""
        SELECT s.rule_id, count(DISTINCT s.organization_id) AS n
        FROM signals s
        WHERE s.status = ANY(%s) AND s.organization_id IS NOT NULL AND s.rule_id NOT LIKE 'NEG-%%' AND s.created_at > %s AND ({where})
        GROUP BY s.rule_id ORDER BY n DESC, s.rule_id""", [list(FOUND), now - timedelta(days=SIGNAL_DAYS), *args])      # noqa: S608
    total = qa(conn, f"""
        SELECT count(DISTINCT s.organization_id) AS n FROM signals s
        WHERE s.status = ANY(%s) AND s.organization_id IS NOT NULL AND s.rule_id NOT LIKE 'NEG-%%' AND s.created_at > %s AND ({where})""",
               [list(FOUND), now - timedelta(days=SIGNAL_DAYS), *args])      # noqa: S608
    return {"days": SIGNAL_DAYS, "companies": int(total[0]["n"]) if total else 0,
            "rules": [{"rule": r["rule_id"], "n": int(r["n"])} for r in rows[:SIGNAL_RULES]]}


def reviews(conn: Conn) -> dict[str, Any] | None:
    """Our Clutch review count against the most-reviewed of the closest rivals (tier 1, as on Competitors). None without the seed."""
    from .competitor_watch import tracked
    us = qa(conn, "SELECT profile FROM competitors WHERE is_us AND retired_at IS NULL LIMIT 1")
    if not us:
        return None
    ours = ((us[0]["profile"] or {}).get("clutch") or {}).get("reviews")
    closest = [c for c in tracked(conn) if c.get("tier") == 1 and isinstance((c.get("clutch") or {}).get("reviews"), int)]
    top = max(closest, key=lambda c: c["clutch"]["reviews"], default=None)
    if not isinstance(ours, int) or top is None:
        return None
    return {"ours": ours, "rival": top["name"], "rival_key": top["key"], "theirs": top["clutch"]["reviews"]}


# Each decision's own page (/market?view=decision&d=key): where to act on it in the app, and the live signals that would confirm or weaken
# it. Signal keys name parts of the pulse: moves:<focus key> (competitor tracker), billing (our won deals), jobs (justjoin.it), demand:<region>
# (our buying signals), listed (SEC filings), ai_first / fs_heavy (rival groups). A signal the reader cannot see, or the app cannot know
# yet, shows as such on the page, never as zero.
DECISION_PAGES: dict[str, dict[str, Any]] = {
    "outcomes": {"to": "/offer-matrix", "cta": "Open the offer matrix", "watch": ["moves:pricing", "billing", "jobs"]},
    "finance": {"to": "/proof", "cta": "Open our proof", "watch": ["fs_heavy", "moves:market", "listed"]},
    "markets": {"to": "/signals?days=90", "cta": "Open buying signals", "watch": ["demand:UK", "demand:DACH", "demand:Nordics"]},
    "ai": {"to": "/proof", "cta": "Open our proof", "watch": ["ai_first", "moves:offer", "listed"]},
    "price": {"to": "/offer-matrix", "cta": "Open the offer matrix", "watch": ["jobs", "billing", "listed"]},
    "consolidation": {"to": "/competitors/changed", "cta": "See rival moves", "watch": ["moves:growth", "moves:people", "listed"]},
}


def market_trends(conn: Conn, p: Principal, *, now: datetime | None = None) -> dict[str, Any]:
    from .market_pulse import pulse
    return {
        "checked": max(CHECKED, research()["checked"]), "sources_read": sources_read(), "research": research(),
        "short": SHORT, "tiles": TILES, "growth": GROWTH, "split": SPLIT, "segments": SEGMENTS, "shifts": SHIFTS, "deadlines": DEADLINES,
        "firms": FIRMS, "journey": JOURNEY, "headline": HEADLINE, "new": NEW, "trends": TRENDS, "decision_pages": DECISION_PAGES, "buyers": BUYERS, "fintech": FINTECH, "actions": ACTIONS, "reports": REPORTS,
        "signals": signals(conn, p, now=now) if p.can("accounts.read") else None,
        "reviews": reviews(conn) if p.can("competitors.read") else None,
        "pulse": pulse(conn, p, now=now),
    }
