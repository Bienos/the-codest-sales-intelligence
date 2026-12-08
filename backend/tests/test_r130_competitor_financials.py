"""Competitor financials (CI v3 Phase 4, migration 0128): Polish statements read exactly as filed, UK inline XBRL accounts from the Companies
House APIs, legal entities, review, supersession, year-on-year change only between matching full years, peer distributions with what was left
out, and our own restricted figures kept out of every distribution. All statements and figures here are synthetic."""
import base64
import io
import zipfile
from datetime import date, datetime, timezone
from decimal import Decimal

import httpx
import pytest

from ri import competitor_financials as fin
from ri import competitor_sources as cs
from ri import competitor_watch as cw
from ri import competitors as ct
from ri import financials_pl as fp
from ri import financials_uk as fu
from ri.db import jb

NOW = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)


# ------------------------------------------------------------------ synthetic statements (element names from the official MF schemas)
def L(name, a, b=None, b1=None, *kids):
    k = f"<dtsf:KwotaA>{a}</dtsf:KwotaA>" + (f"<dtsf:KwotaB>{b}</dtsf:KwotaB>" if b is not None else "") + (f"<dtsf:KwotaB1>{b1}</dtsf:KwotaB1>" if b1 is not None else "")
    return f"<jin:{name}>{k}{''.join(kids)}</jin:{name}>"


def balance(assets, equity, liabilities, cash, *, name="Bilans", prior=(None, None, None, None), cash_line="Aktywa_B_III_1_C_1", liab="Pasywa_B"):
    pa, pe, pl, pc = prior
    deep = L(cash_line, cash, pc)
    if cash_line == "Aktywa_B_III_1_C_1":
        deep = L("Aktywa_B_III", cash, pc, None, L("Aktywa_B_III_1", cash, pc, None, L("Aktywa_B_III_1_C", cash, pc, None, deep)))
    return (f"<{name}>" + L("Aktywa", assets, pa, None, L("Aktywa_A", assets - cash, None if pa is None else pa - pc), L("Aktywa_B", cash, pc, None, deep))
            + L("Pasywa", assets, pa, None, L("Pasywa_A", equity, pe), L(liab, liabilities, pl)) + f"</{name}>")


def por(cur, prev=None, restated=None, *, name="RZiS"):
    """Comparative variant of annex 1: cur/prev hold A_I, A_II, A_IV, B, D, E, G, H, J (the rest follows from the formulas)."""
    def lines(v):
        a = v["A_I"] + v.get("A_II", 0) + v.get("A_IV", 0)
        c = a - v["B"]
        f = c + v.get("D", 0) - v.get("E", 0)
        i = f + v.get("G", 0) - v.get("H", 0)
        return {"A": a, "C": c, "F": f, "I": i, "L": i - v["J"], **v}
    x, p = lines(cur), lines(prev) if prev else {}
    r = lines(restated) if restated else {}

    def ln(n, *kids):
        return L(n, x.get(n, 0), p.get(n) if prev else None, r.get(n) if restated else None, *kids)
    a = ln("A", ln("A_I"), *([ln("A_II")] if "A_II" in cur else []), *([ln("A_IV")] if "A_IV" in cur else []))
    body = a + "".join(ln(n) for n in ("B", "C", "D", "E", "F", "G", "H", "I", "J")) + L("K", 0, 0 if prev else None) + ln("L")
    return f"<{name}><jin:RZiSPor>{body}</jin:RZiSPor></{name}>"


def statement(sections, *, root="JednostkaInna", start="2025-01-01", end="2025-12-31", krs="0000990001", prepared="2026-03-20"):
    return (f'<?xml version="1.0" encoding="UTF-8"?><{root} xmlns="urn:sf" xmlns:dtsf="urn:dtsf" xmlns:jin="urn:jin"><Naglowek>'
            f'<KodSprawozdania kodSystemowy="SFJINZ (1)" wersjaSchemy="1-0E">SprFin{root}</KodSprawozdania><WariantSprawozdania>1</WariantSprawozdania>'
            f"<dtsf:OkresOd>{start}</dtsf:OkresOd><dtsf:OkresDo>{end}</dtsf:OkresDo><dtsf:DataSporzadzenia>{prepared}</dtsf:DataSporzadzenia></Naglowek>"
            f"<WprowadzenieDoSprawozdaniaFinansowego><P_1><P_1A><dtsf:NazwaFirmy>Example sp. z o.o.</dtsf:NazwaFirmy></P_1A>"
            f"<P_1D><dtsf:NIP>1234567890</dtsf:NIP><dtsf:KRS>{krs}</dtsf:KRS></P_1D></P_1></WprowadzenieDoSprawozdaniaFinansowego>"
            f"{sections}</{root}>").encode()


Y25 = {"A_I": 10_000_000, "A_II": 500_000, "A_IV": 1_500_000, "B": 10_000_000, "D": 100_000, "E": 50_000, "G": 30_000, "H": 80_000, "J": 380_000}
Y24 = {"A_I": 9_000_000, "A_IV": 1_000_000, "B": 8_500_000, "J": 280_000}


def fy25(**kw):
    return statement(balance(10_000_000, 6_000_000, 4_000_000, 1_500_000, prior=(9_000_000, 5_000_000, 4_000_000, 1_200_000)) + por(Y25, Y24), **kw)


def fig(st, metric, col="current"):
    return next((f for f in st.figures if f["metric"] == metric and f["col"] == col), None)


# ------------------------------------------------------------------ the Polish reader
def test_a_full_statement_is_read_line_by_line_with_its_sums_checked():
    st = fp.read(fy25())
    assert (st.layout, st.scope, st.unit_scale, st.full_year, st.krs, st.pl_variant) == ("inna", "standalone", 1, True, "0000990001", "RZiSPor")
    rev = fig(st, "revenue")
    assert rev["value"] == Decimal(11_500_000) and rev["derived"] and "A - A_II - A_III" in rev["ref"]       # net sales: line A less the change in products
    assert fig(st, "revenue_total")["value"] == Decimal(12_000_000) and not fig(st, "revenue_total")["derived"]
    assert fig(st, "operating_profit")["value"] == Decimal(2_050_000) and fig(st, "operating_profit")["ref"] == "RZiS/RZiSPor/F/KwotaA"
    assert fig(st, "net_profit")["value"] == Decimal(1_620_000)
    assert fig(st, "revenue", "prior")["value"] == Decimal(10_000_000) and fig(st, "revenue", "prior")["periodEnd"] == date(2024, 12, 31)
    assert fig(st, "revenue", "prior")["periodStart"] is None                       # the statement does not say when the year before began
    assert fig(st, "cash")["value"] == Decimal(1_500_000) and fig(st, "equity", "prior")["value"] == Decimal(5_000_000)
    assert st.ok and len(st.checks) >= 8 and any(c["check"].startswith("net sales = A_I + A_IV") for c in st.checks)


def test_thousands_keep_their_unit_and_a_short_first_year_is_not_a_full_year():
    st = fp.read(fy25(root="JednostkaInnaWTys", start="2024-07-01"))
    assert st.unit_scale == 1000 and fig(st, "revenue")["value"] == Decimal(11_500_000) and fig(st, "revenue")["amount"] == Decimal(11_500_000_000)
    assert not st.full_year and any("not twelve months" in w for w in st.warnings)


def test_a_sum_that_does_not_add_up_fails_its_check():
    bad = statement(balance(10_000_000, 6_000_000, 4_000_000, 1_500_000).replace("<jin:Pasywa><dtsf:KwotaA>10000000", "<jin:Pasywa><dtsf:KwotaA>10000001")
                    + por(Y25))
    st = fp.read(bad)
    assert not st.ok and any(not c["ok"] and c["check"].startswith("total assets") for c in st.checks)


def test_each_layout_reads_its_own_lines():
    # a small company filing the full balance sheet with the small profit and loss account (cost-of-sales variant)
    kalk = ("<RZiSJednostkaMala><jin:RZiSKalk>" + L("A", 5000, 4000) + L("B", 3000) + L("C", 500) + L("D", 400) + L("E", 1100) + L("F", 50) + L("G", 20)
            + L("H", 10) + L("I", 40) + L("J", 1100) + L("K", 200) + L("L", 900) + "</jin:RZiSKalk></RZiSJednostkaMala>")
    st = fp.read(statement(balance(9000, 5000, 4000, 700, name="BilansJednostkaInna") + kalk, root="JednostkaMala"))
    assert (st.bs_layout, st.pl_layout) == ("inna", "mala") and fig(st, "cash")["value"] == 700
    assert fig(st, "revenue")["value"] == 5000 and fig(st, "operating_profit")["value"] == 1130 and fig(st, "operating_profit")["derived"]
    assert fig(st, "net_profit")["value"] == 900 and st.ok
    # micro: no net sales line, so revenue stays unknown; line A is kept as printed
    mikro = ("<RZiSJednostkaMikro>" + L("A", 800, None, None, L("A_1", 0)) + L("B", 600) + L("C", 10) + L("D", 5) + L("E", 40) + L("F", 165) + "</RZiSJednostkaMikro>")
    st = fp.read(statement(balance(1000, 700, 300, 0, name="BilansJednostkaMikro", cash_line="Aktywa_B_1") + mikro, root="JednostkaMikro"))
    assert fig(st, "revenue") is None and fig(st, "revenue_total")["value"] == 800 and fig(st, "net_profit")["value"] == 165 and fig(st, "cash") is None
    assert st.ok
    # consolidated: liabilities are line D, net profit line W of the cost-of-sales variant
    sk = ("<RZiS><jin:RZiSKalk>" + L("A", 9000) + L("B", 6000) + L("C", 3000) + L("D", 500) + L("E", 700) + L("F", 1800) + L("G", 0) + L("H", 0) + L("I", 1800)
          + L("W", 1400) + "</jin:RZiSKalk></RZiS>")
    st = fp.read(statement(balance(20000, 8000, 12000, 900, cash_line="Aktywa_B_III_1_D_1", liab="Pasywa_D") + sk, root="SkonsolidowanaJednostkaInna"))
    assert st.scope == "consolidated" and fig(st, "liabilities")["value"] == 12000 and fig(st, "net_profit")["value"] == 1400 and st.ok


def test_signed_and_zipped_uploads_are_unwrapped_and_unsafe_or_foreign_files_refused():
    doc = fy25()
    xades = (b'<ds:Signature xmlns:ds="http://www.w3.org/2000/09/xmldsig#"><ds:SignedInfo/><ds:Object>' + base64.b64encode(doc) + b"</ds:Object></ds:Signature>")
    assert fp.read(xades).sha256 == fp.read(doc).sha256                         # the hash is the statement's own, whatever wraps it
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("readme.txt", "x")
        z.writestr("SF_2025.xml.xades", xades)
    assert fp.read(buf.getvalue()).period_end == date(2025, 12, 31)
    two = io.BytesIO()
    with zipfile.ZipFile(two, "w") as z:
        z.writestr("a.xml", doc)
        z.writestr("b.xml", fy25(prepared="2026-04-01"))
    with pytest.raises(fp.StatementError, match="2 different statements"):
        fp.read(two.getvalue())
    bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;">]><JednostkaInna>&b;</JednostkaInna>'
    with pytest.raises(fp.StatementError, match="not a readable XML"):
        fp.read(bomb)
    with pytest.raises(fp.StatementError, match="is a PDF"):
        fp.read(b"%PDF-1.7 ...")
    with pytest.raises(fp.StatementError, match="no structured financial statement"):
        fp.read(b"<html><body>not a statement</body></html>")
    for junk in (b"ten", b"NaN", b"Infinity", b"1E+40"):                         # never a figure, never a 500
        with pytest.raises(fp.StatementError, match="not a usable number"):
            fp.read(fy25().replace(b"<dtsf:KwotaA>10000000</dtsf:KwotaA>", b"<dtsf:KwotaA>" + junk + b"</dtsf:KwotaA>", 1))


def test_archives_inside_archives_share_one_allowance(monkeypatch):
    def zipped(members):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name, body in members:
                z.writestr(name, body)
        return buf.getvalue()
    leaf = zipped([(f"{i}.xml", b"<x/>") for i in range(8)])                     # 8 files: within the limit on its own
    with pytest.raises(fp.StatementError, match="more than 20 files"):
        fp.read(zipped([(f"{i}.zip", leaf) for i in range(3)]))                  # 3 + 24 files across the upload
    monkeypatch.setattr(fp, "MAX_ZIP_TOTAL", 40_000)
    big = zipped([("pad.xml", b"<x>" + b" " * 15_000 + b"</x>")])
    with pytest.raises(fp.StatementError, match="too much data|too large"):
        fp.read(zipped([(f"{i}.zip", big) for i in range(3)]))                   # each inner file fits; together they do not
    deep = (b"<ds:Object xmlns:ds='http://www.w3.org/2000/09/xmldsig#'><JednostkaInna>" + b"<a>" * 5000 + b"</a>" * 5000
            + b"</JednostkaInna></ds:Object>")
    with pytest.raises(fp.StatementError, match="nested too deeply"):           # a plain reason, not a server error
        fp.read(deep)


def test_full_year_means_twelve_months_to_the_day():
    assert fp.is_full_year(date(2025, 1, 1), date(2025, 12, 31)) and fp.is_full_year(date(2024, 4, 1), date(2025, 3, 31))
    assert not fp.is_full_year(date(2024, 7, 1), date(2025, 12, 31)) and not fp.is_full_year(None, date(2025, 12, 31))
    assert fp.is_full_year(date(2024, 2, 29), date(2025, 2, 28))


# ------------------------------------------------------------------ the UK reader
def ixbrl(*, prior_net=("70", "71"), extra=""):
    ctx = lambda i, a, b=None, seg="": (f'<xbrli:context id="{i}"><xbrli:entity><xbrli:identifier scheme="http://www.companieshouse.gov.uk/">01234567</xbrli:identifier>{seg}'    # noqa: E731
                                       f'</xbrli:entity><xbrli:period>' + (f"<xbrli:startDate>{a}</xbrli:startDate><xbrli:endDate>{b}</xbrli:endDate>" if b else f"<xbrli:instant>{a}</xbrli:instant>")
                                       + "</xbrli:period></xbrli:context>")
    nf = lambda n, c, v, **a: (f'<ix:nonFraction name="{n}" contextRef="{c}" unitRef="{a.get("u", "GBP")}" scale="{a.get("s", 3)}" decimals="-3" '      # noqa: E731
                               f'format="{a.get("f", "ixt2:numdotdecimal")}"' + (f' sign="{a["sign"]}"' if "sign" in a else "") + f">{v}</ix:nonFraction>")
    seg = '<xbrli:segment><xbrldi:explicitMember dimension="core:SegmentDimension">core:Seg1</xbrldi:explicitMember></xbrli:segment>'
    return ('<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Strict//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-strict.dtd">'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL" xmlns:xbrli="http://www.xbrl.org/2003/instance">'
            '<body><div style="display:none"><ix:header><ix:resources>'
            + ctx("cy", "2025-01-01", "2025-12-31") + ctx("py", "2024-01-01", "2024-12-31") + ctx("cyi", "2025-12-31") + ctx("pyi", "2024-12-31")
            + ctx("seg", "2025-01-01", "2025-12-31", seg)
            + '<xbrli:unit id="GBP"><xbrli:measure>iso4217:GBP</xbrli:measure></xbrli:unit><xbrli:unit id="pure"><xbrli:measure>xbrli:pure</xbrli:measure></xbrli:unit>'
            "</ix:resources></ix:header></div>"
            f"<p>Turnover&nbsp;{nf('core:TurnoverRevenue', 'cy', '2,450')} {nf('core:TurnoverRevenue', 'py', '2,100')} {nf('core:TurnoverRevenue', 'seg', '999')}</p>"
            f"<p>Operating loss ({nf('core:OperatingProfitLoss', 'cy', '120', sign='-')})</p>"
            f"<p>{nf('core:ProfitLoss', 'cy', '80')} {nf('core:ProfitLoss', 'cy', '80')} {nf('core:ProfitLoss', 'py', prior_net[0])} {nf('core:ProfitLoss', 'py', prior_net[1])}</p>"
            f"<p>{nf('core:Equity', 'cyi', '900')} {nf('core:NetAssetsLiabilities', 'cyi', '900')} {nf('core:CashBankOnHand', 'pyi', '&#8211;', f='ixt2:zerodash')}</p>"
            f"<p>{nf('core:AverageNumberEmployeesDuringPeriod', 'cy', '42', u='pure', s=0)}</p>{extra}</body></html>").encode()


def test_uk_accounts_read_only_plain_figures_with_scale_sign_and_conflicts():
    acc = fu.parse(ixbrl(), made_up_to=date(2025, 12, 31), description="accounts-with-accounts-type-full")
    got = {(f["metric"], f["col"]): f for f in acc.figures}
    assert (acc.period_start, acc.period_end, acc.scope, acc.currency) == (date(2025, 1, 1), date(2025, 12, 31), "standalone", "GBP")
    assert got[("revenue", "current")]["amount"] == Decimal(2_450_000) and got[("revenue", "prior")]["amount"] == Decimal(2_100_000)
    assert got[("revenue", "prior")]["periodStart"] == date(2024, 1, 1)                  # the accounts state the year before
    assert got[("operating_profit", "current")]["amount"] == Decimal(-120_000)
    assert got[("net_profit", "current")]["amount"] == Decimal(80_000) and ("net_profit", "prior") not in got     # two values tagged: left out
    assert any("net_profit (prior)" in w for w in acc.warnings)
    assert got[("cash", "prior")]["amount"] == 0 and got[("employees_avg", "current")]["unit"] == "people" and got[("employees_avg", "current")]["amount"] == 42
    assert acc.checks == [{"check": "equity = net assets (current)", "ok": True, "left": "900000.00", "right": "900000.00"}]
    grp = fu.parse(ixbrl(prior_net=("70", "70")), made_up_to=date(2025, 12, 31), description="accounts-with-accounts-type-group")
    assert grp.scope == "consolidated" and any("group accounts" in w for w in grp.warnings)
    with pytest.raises(fu.AccountsError, match="no tagged figures"):
        fu.parse(b"<html><body>scan</body></html>", made_up_to=None)
    odd = ('<p><ix:nonFraction name="core:Assets" contextRef="cyi" unitRef="GBP" scale="0" format="ixt2:numdotdecimal">NaN</ix:nonFraction>'
           '<ix:nonFraction name="core:Liabilities" contextRef="cyi" unitRef="GBP" scale="99" format="ixt2:numdotdecimal">1</ix:nonFraction></p>')
    acc = fu.parse(ixbrl(extra=odd), made_up_to=date(2025, 12, 31))
    assert not any(f["metric"] in ("total_assets", "liabilities") for f in acc.figures)       # not a number, or an absurd scale: left out


# ------------------------------------------------------------------ entities, uploads, review, history
def remap(conn, key, krs=None, uk=None):
    """Give a seed firm synthetic registry numbers (the tests never use a real company's number with made-up figures)."""
    t = conn.execute("select profile->'track' as t from competitors where key=%s", (key,)).fetchone()["t"] or {}
    t = {**t, "krs": krs or [], "ukCompany": uk}
    conn.execute("update competitors set profile=jsonb_set(profile, '{track}', %s) where key=%s", (jb(t), key))
    fin.sync_entities(conn)


def test_entities_follow_the_profiles_and_never_our_own_row(conn):
    ct.load_seed(conn)
    n = conn.execute("select count(*) as n from competitor_legal_entities where retired_at is null").fetchone()["n"]
    assert n > 40
    us = conn.execute("select key from competitors where is_us").fetchone()["key"]
    assert not conn.execute("select 1 from competitor_legal_entities where competitor_key=%s", (us,)).fetchone()
    remap(conn, "neontri", krs=["990001", "0000990002"], uk="1234567")
    ents = {e["registryId"]: e for e in fin.entities(conn, "neontri") if not e["retired"]}
    assert ents["0000990001"]["role"] == "main" and ents["0000990002"]["role"] == "group" and ents["01234567"]["role"] == "group"
    assert all(e["retired"] for e in fin.entities(conn, "neontri") if e["registryId"] not in ents)        # the old number is retired, not deleted
    upload(conn, "neontri", fy25())
    remap(conn, "neontri", krs=["0000990003"])                    # the company with a filing is retired: its history stays with neontri
    with pytest.raises(fin.FinancialsError, match="retired, with filings"):
        fin.add_entity(conn, "netguru", "PL", "0000990001", role="main", actor="ra@x")
    remap(conn, "neontri", krs=["0000990001", "0000990002"], uk="1234567")
    remap(conn, "netguru", krs=["0000990001"])                    # another firm claims the same company: it stays where it is
    assert fin.sync_entities(conn)["conflicts"] == 1
    with pytest.raises(fin.FinancialsError, match="already recorded for another firm"):
        fin.add_entity(conn, "netguru", "PL", "0000990001", role="main", actor="ra@x")


def upload(conn, key, data, name="sf.xml", when=NOW):
    return fin.upload(conn, key, data, filename=name, actor="ra@x", now=when)


def test_an_upload_is_stored_once_against_the_right_company(conn):
    ct.load_seed(conn)
    remap(conn, "neontri", krs=["0000990001"])
    out = upload(conn, "neontri", fy25())
    assert out["status"] == "valid" and not out["duplicate"] and out["unit"] == "PLN" and out["layout"] == "full (annex 1)"
    assert upload(conn, "neontri", fy25())["duplicate"]
    n = conn.execute("select count(*) as n from competitor_financials").fetchone()["n"]
    assert n == len(fp.read(fy25()).figures)
    with pytest.raises(fin.FinancialsError, match="not one of this firm's companies"):
        upload(conn, "neontri", fy25(krs="0000990009"))
    with pytest.raises(fin.FinancialsError, match="recorded for neontri"):
        upload(conn, "netguru", fy25())


def register(conn, key, periods):
    cw.remember(conn, key, "krs", {"board": [], "filings": [{"from": a, "to": b, "filed": f, "audit": au, "approved": True} for a, b, f, au in periods]}, NOW)


def test_year_on_year_uses_the_restated_comparative_and_shows_the_restatement(conn):
    ct.load_seed(conn)
    remap(conn, "neontri", krs=["0000990001"])
    register(conn, "neontri", [("2025-01-01", "2025-12-31", "2026-06-30", True), ("2024-01-01", "2024-12-31", "2025-06-30", False),
                               ("2023-01-01", "2023-12-31", "2024-06-28", False)])
    y24 = statement(balance(9_000_000, 5_000_000, 4_000_000, 1_200_000) + por(Y24, {"A_I": 8_000_000, "B": 7_000_000, "J": 150_000}),
                    start="2024-01-01", end="2024-12-31")
    upload(conn, "neontri", y24)
    restated = {**Y24, "A_I": 8_900_000}                                       # the 2025 statement restates 2024 net sales to 9.9m
    y25 = statement(balance(10_000_000, 6_000_000, 4_000_000, 1_500_000) + por(Y25, Y24, restated))
    r = upload(conn, "neontri", y25)
    h = fin.history(conn, "neontri")
    f25 = next(f for f in h["filings"] if f["id"] == r["id"])
    assert f25["filedOn"] == "2026-06-30" and f25["audit"] == "audit_report_filed" and f25["figures"]["revenue"]["prior_restated"]["amount"] == "9900000.00"
    pts = h["series"][0]["points"]
    p24, p25 = pts
    assert p24["yoy"]["revenue"] == {"pct": 25.0, "basis": "comparative in the same statement"}     # the register shows 2023 was a full year
    assert p25["yoy"]["revenue"] == {"pct": 16.2, "basis": "restated comparative in the same statement"}
    assert p25["restated"]["revenue"]["asFiled"] == "10000000.00" and p25["restated"]["revenue"]["asRestated"] == "9900000.00"
    assert p25["margins"]["operating_profit"] == round(2_050_000 / 11_500_000 * 100, 1)
    assert h["series"][0]["cagr"]["revenue"]["pct"] == 15.0 and h["series"][0]["cagr"]["revenue"]["years"] == 1
    assert [g["to"] for g in h["register"]["awaitingUpload"]] == ["2023-12-31"]
    moves = [m["headline"] for m in conn.execute("select headline from competitor_moves where competitor_key='neontri' and added_by='collector:financials' order by happened_on").fetchall()]
    assert moves[-1] == "Filed accounts for FY2025 (standalone): net sales PLN 11.5m, up 16.2% on the year before"
    q = fin.queue(conn)
    assert [(i["key"], i["periodEnd"]) for i in q["awaitingUpload"] if i["key"] == "neontri"] == [("neontri", "2023-12-31")]


def test_a_later_filing_for_the_same_period_supersedes_and_an_older_year_is_no_news(conn):
    ct.load_seed(conn)
    remap(conn, "neontri", krs=["0000990001"])
    first = upload(conn, "neontri", fy25())
    second = upload(conn, "neontri", fy25(prepared="2026-05-02"))                # a corrected statement for the same year
    rows = {r["id"]: r for r in conn.execute("select id, status, supersedes from competitor_filings").fetchall()}
    assert rows[first["id"]]["status"] == "superseded" and rows[second["id"]]["status"] == "valid" and rows[second["id"]]["supersedes"] == first["id"]
    assert [p["filingId"] for p in fin.history(conn, "neontri")["series"][0]["points"]] == [second["id"]]
    fin.review(conn, second["id"], action="reject", actor="ra@x", note="wrong company's file", now=NOW)      # pulled: the earlier one waits for a person
    assert conn.execute("select status from competitor_filings where id=%s", (first["id"],)).fetchone()["status"] == "review"
    fin.review(conn, first["id"], action="accept", actor="ra@x", note=None, now=NOW)
    assert [p["filingId"] for p in fin.history(conn, "neontri")["series"][0]["points"]] == [first["id"]]
    before = conn.execute("select count(*) as n from competitor_moves where added_by='collector:financials'").fetchone()["n"]
    upload(conn, "neontri", statement(balance(9_000_000, 5_000_000, 4_000_000, 1_200_000) + por(Y24), start="2024-01-01", end="2024-12-31"))
    assert conn.execute("select count(*) as n from competitor_moves where added_by='collector:financials'").fetchone()["n"] == before


def test_a_statement_that_does_not_add_up_waits_for_review_and_counts_once_accepted(conn):
    ct.load_seed(conn)
    for key, n in (("neontri", "0000990001"), ("netguru", "0000990002"), ("brainhub", "0000990003"), ("monterail", "0000990004")):
        remap(conn, key, krs=[n])
    upload(conn, "neontri", fy25(krs="0000990001"))
    upload(conn, "netguru", statement(balance(10_000_000, 6_000_000, 4_000_000, 1_500_000) + por({**Y25, "A_I": 20_000_000}), krs="0000990002"))
    bad = upload(conn, "brainhub", statement(balance(10_000_000, 6_000_000, 4_000_001, 1_500_000) + por({**Y25, "A_I": 43_000_000}), krs="0000990003"))
    upload(conn, "monterail", statement(balance(10_000_000, 6_000_000, 4_000_000, 1_500_000) + por(Y25), krs="0000990004", start="2024-07-01"))
    assert bad["status"] == "review"
    waiting = fin.queue(conn)["inReview"]
    assert [(w["key"], w["filingId"], w["periodEnd"]) for w in waiting] == [("brainhub", bad["id"], "2025-12-31")] and waiting[0]["failedChecks"] >= 1
    p = fin.peers(conn, metric="revenue", year=2025)
    assert [i["key"] for i in p["items"]] == ["netguru", "neontri"]
    assert p["excluded"] == {"waiting for review": 1, "not a twelve-month period": 1}
    fin.review(conn, bad["id"], action="accept", actor="ra@x", note="checked the PDF: rounding in the register copy", now=NOW)
    p = fin.peers(conn, metric="revenue", year=2025)
    assert p["distribution"] == {"n": 3, "min": "11500000.00", "q1": "16500000.00", "median": "21500000.00", "q3": "33000000.00", "max": "44500000.00"}
    assert p["coverage"]["withFigure"] == 3 and p["coverage"]["firmsWithCompanyInRegister"] >= 4
    assert fin.queue(conn)["inReview"] == []
    with pytest.raises(fin.FinancialsError, match="only a filing waiting for review"):
        fin.review(conn, bad["id"], action="accept", actor="ra@x", note=None, now=NOW)
    assert fin.peers(conn, metric="revenue", year=2025, scope="consolidated")["distribution"] is None
    with pytest.raises(fin.FinancialsError):
        fin.peers(conn, metric="revenue", year=2025, currency="EUR")


def test_the_register_extract_lists_filed_statements_with_audit_reports():
    d = {"odpis": {"dane": {"dzial3": {"wzmiankiOZlozonychDokumentach": {
        "wzmiankaOZlozeniuRocznegoSprawozdaniaFinansowego": [{"dataZlozenia": "17.02.2014", "zaOkresOdDo": "OD 12.07.2012 DO 31.12.2012"},
                                                              {"dataZlozenia": "02.07.2026", "zaOkresOdDo": "OD 01.01.2025 DO 31.12.2025"}],
        "wzmiankaOZlozeniuOpiniiBieglegoRewidentaSprawozdaniaZBadania": [{"zaOkresOdDo": "OD 01.01.2025 DO 31.12.2025"}],
        "wzmiankaOZlozeniuUchwalyPostanowieniaOZatwierdzeniuRocznegoSprawozdaniaFinansowego": [{"zaOkresOdDo": "ROK OBROTOWY 2012"}]}}}}}
    assert cs.krs_filings(d) == [{"from": "2025-01-01", "to": "2025-12-31", "filed": "2026-07-02", "audit": True, "approved": False},
                                 {"from": "2012-07-12", "to": "2012-12-31", "filed": "2014-02-17", "audit": False, "approved": False}]
    assert cs.krs_filings({}) == []


# ------------------------------------------------------------------ UK accounts through the Companies House check
def ch_api(calls, *, s3_host="s3.eu-west-2.amazonaws.com"):
    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.url.host, req.url.path, req.headers.get("authorization")))
        p = req.url.path
        if p.endswith("/officers"):
            return httpx.Response(200, json={"items": [{"name": "SMITH, Jane", "officer_role": "director"}]})
        if p.endswith("/filing-history"):
            item = lambda t, d, m: {"transaction_id": t, "date": d, "type": "AA", "description": "accounts-with-accounts-type-full",       # noqa: E731
                                    "description_values": {"made_up_date": m}, "links": {"document_metadata": f"https://document-api.company-information.service.gov.uk/document/{t}"}}
            return httpx.Response(200, json={"items": [item("T25", "2026-06-30", "2025-12-31"), item("T24", "2025-06-30", "2024-12-31")]})
        if p == "/document/T25":
            return httpx.Response(200, json={"resources": {"application/pdf": {}, "application/xhtml+xml": {}}})
        if p == "/document/T24":
            return httpx.Response(200, json={"resources": {"application/pdf": {}}})
        if p == "/document/T25/content":
            return httpx.Response(302, headers={"location": f"https://{s3_host}/docs/T25?sig=abc"})
        if req.url.host == s3_host:
            return httpx.Response(200, content=ixbrl(prior_net=("70", "70")))
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_uk_accounts_are_read_with_the_key_and_the_key_never_leaves_companies_house(conn, monkeypatch):
    ct.load_seed(conn)
    remap(conn, "scott-logic", uk="01234567")
    comps = [c for c in cw.tracked(conn, lean=True) if c["key"] == "scott-logic"]
    monkeypatch.delenv("COMPANIES_HOUSE_API_KEY", raising=False)
    assert fin.queue(conn)["uk"]["apiKey"] is False
    monkeypatch.setenv("COMPANIES_HOUSE_API_KEY", "test-key")
    calls: list = []
    assert cs.companies_house(conn, comps, lambda url: "", NOW, http=ch_api(calls)) == (1, 0, 0)
    assert all(auth is None for host, _, auth in calls if host.endswith("amazonaws.com")) and any(auth for host, _, auth in calls if "company-information" in host)
    f = conn.execute("select * from competitor_filings").fetchone()
    assert (f["source_kind"], f["source_ref"], f["status"], f["currency"], f["filed_on"]) == ("companies_house", "T25", "valid", "GBP", date(2026, 6, 30))
    h = fin.history(conn, "scott-logic")
    assert h["series"][0]["points"][0]["yoy"]["revenue"] == {"pct": 16.7, "basis": "comparative in the same statement"}
    watch = cw.last_run(conn, "scott-logic", "ch")["last_value"]
    assert watch["officers"] == ["Smith, Jane (director)"] and watch["accounts"]["read"] == 1 and watch["accounts"]["pdfOnly"] == ["T24"]
    assert conn.execute("select count(*) as n from competitor_moves where competitor_key='scott-logic' and added_by='collector:financials'").fetchone()["n"] == 1
    conn.execute("update competitor_watch set last_run_at = last_run_at - interval '60 days' where competitor_key='scott-logic' and check_name='ch'")
    calls.clear()
    cs.companies_house(conn, comps, lambda url: "", NOW, http=ch_api(calls))       # nothing new: no document is asked for again
    assert [p for _, p, _ in calls if p.startswith("/document")] == []


def test_a_redirect_off_the_expected_hosts_reads_nothing(conn, monkeypatch):
    ct.load_seed(conn)
    remap(conn, "scott-logic", uk="01234567")
    monkeypatch.setenv("COMPANIES_HOUSE_API_KEY", "test-key")
    calls: list = []
    out = fin.uk_sync(conn, "01234567", http=ch_api(calls, s3_host="evil.example.com"), api_key="test-key", now=NOW)
    assert out["read"] == 0 and "unexpected address" in out["errors"][0]
    assert not any(host == "evil.example.com" for host, _, _ in calls)
    assert not conn.execute("select 1 from competitor_filings").fetchone()


# ------------------------------------------------------------------ the API and the restricted benchmark
def test_api_uploads_reads_and_keeps_our_own_figures_restricted(conn, db_url):
    from fastapi.testclient import TestClient

    from ri.api.app import create_app
    from ri.api.auth import make_dev_token
    from ri.config import Settings
    from ri.db import Database
    ct.load_seed(conn)
    remap(conn, "neontri", krs=["0000990001"])
    remap(conn, "netguru", krs=["0000990002"])
    for email, role in (("bdm@x", "bdm"), ("ra@x", "research_analyst"), ("adm@x", "admin")):
        conn.execute("insert into users(email, display_name, role, team) values (%s,%s,%s,'t1')", (email, email.split("@")[0], role))
    conn.commit()
    db = Database(db_url, max_size=4)
    try:
        app = create_app(Settings(env="development", auth_mode="dev", dev_auth_secret="x" * 32), db=db)
        cl = TestClient(app)
        h = lambda who: {"Authorization": f"Bearer {make_dev_token('x' * 32, who + '@x')}"}   # noqa: E731
        files = lambda data: {"file": ("SF_2025.xml", data, "application/xml")}               # noqa: E731
        assert cl.post("/api/competitors/neontri/financials/upload", files=files(fy25()), headers=h("bdm")).status_code == 403
        r = cl.post("/api/competitors/neontri/financials/upload", files=files(fy25()), headers=h("ra"))
        assert r.status_code == 200 and r.json()["status"] == "valid"
        assert cl.post("/api/competitors/neontri/financials/upload", files=files(b"%PDF-1.7"), headers=h("ra")).status_code == 422
        r = cl.post("/api/competitors/netguru/financials/upload", files=files(statement(balance(10_000_000, 6_000_000, 4_000_000, 1_500_000)
                                                                                            + por({**Y25, "A_I": 21_500_000}), krs="0000990002")), headers=h("ra"))
        assert r.status_code == 200
        got = cl.get("/api/competitors/neontri/financials", headers=h("bdm")).json()
        assert got["filings"][0]["figures"]["revenue"]["current"]["ref"].startswith("RZiS/RZiSPor: A - A_II - A_III")
        us = conn.execute("select key from competitors where is_us").fetchone()["key"]
        assert cl.get(f"/api/competitors/{us}/financials", headers=h("bdm")).status_code == 404
        peers = cl.get("/api/competitors/financials/peers?year=2025", headers=h("bdm")).json()
        assert peers["distribution"]["n"] == 2 and "internal" not in peers
        bench = {"metric": "revenue", "value": 15_000_000, "currency": "PLN", "periodLabel": "last year (unconfirmed)", "scope": "unconfirmed",
                 "source": "owner, approximate", "confirmation": "provisional"}
        assert cl.put("/api/internal/benchmark", json=bench, headers=h("ra")).status_code == 403
        assert cl.get("/api/internal/benchmark", headers=h("ra")).status_code == 403
        assert cl.put("/api/internal/benchmark", json=bench, headers=h("adm")).status_code == 200
        peers = cl.get("/api/competitors/financials/peers?year=2025", headers=h("adm")).json()
        assert peers["distribution"]["n"] == 2 and peers["internal"]["comparable"] is False and peers["internal"]["below"] is None
        assert set(peers["internal"]["why"]) >= {"our figure is provisional", "our figure's scope differs or is unconfirmed"}
        ok = {**bench, "periodLabel": "FY2025", "periodEnd": "2025-12-31", "scope": "standalone", "confirmation": "confirmed"}
        cl.put("/api/internal/benchmark", json=ok, headers=h("adm"))
        peers = cl.get("/api/competitors/financials/peers?year=2025", headers=h("adm")).json()
        assert peers["internal"]["comparable"] is True and peers["internal"]["below"] == {"peers": 1, "of": 2}
        assert len(cl.get("/api/internal/benchmark", headers=h("adm")).json()["items"]) == 1          # the previous figure was retired
        q = cl.get("/api/competitors/financials/queue", headers=h("bdm")).json()
        assert "awaitingUpload" in q and "15000000" not in str(q)
        rv = cl.post("/api/competitors/financials/999999/review", json={"action": "accept"}, headers=h("ra"))
        assert rv.status_code == 404
        e = cl.post("/api/competitors/neontri/entities", json={"jurisdiction": "PL", "registryId": "0000990002", "role": "group"}, headers=h("ra"))
        assert e.status_code == 409
        assert cl.put("/api/internal/benchmark", json={**ok, "periodEnd": "2025-13-45"}, headers=h("adm")).status_code == 422
        assert cl.put("/api/internal/benchmark", json={**ok, "value": 1e20}, headers=h("adm")).status_code == 422
        padded = fy25(prepared="2026-03-21") + b"<!--" + b" " * 2_500_000 + b"-->"   # larger than a JSON call may be; a statement may be
        assert cl.post("/api/competitors/neontri/financials/upload", files=files(padded), headers=h("ra")).status_code == 200
        audit = {r["operation"] for r in conn.execute("select operation from audit_events").fetchall()}
        assert {"competitor_filing_upload", "internal_benchmark_set"} <= audit
        detail = str(conn.execute("select detail from audit_events where operation='internal_benchmark_set'").fetchall())
        assert "15000000" not in detail                                                               # the value is never written to the audit trail
    finally:
        db.close()
