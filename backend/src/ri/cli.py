"""Operational CLI:  python -m ri.cli <command>
(migrate | seed | import-sheets A|B|C|D | import-dry-run <file.xlsx>|A|B|C|D | sync-crm | repair-lemlist-people [dry-run] | fold-linkedin-duplicates [dry-run] | schedule | worker | digest | serve)"""
from __future__ import annotations

import argparse
import os
import sys
import time

from .config import Settings
from .db import connect


def _seed_competitors(conn) -> dict[str, int]:
    """The competitor tracker's research seed (rules/competitors_seed.json); never overwrites a row a person edited."""
    from .competitors import load_seed
    out = load_seed(conn)
    conn.commit()
    try:      # facts already on profiles become observations once (append-only history; idempotent)
        from .competitor_observations import backfill
        out["observations"] = backfill(conn)
        conn.commit()
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        out["observations_error"] = f"{type(exc).__name__}: {exc}"[:200]
    try:      # link new firms to their company in organizations (database only, never creates a company); kept current by the daily checks
        from .competitor_identity import link_all
        out["identity"] = link_all(conn)
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        out["identity_error"] = f"{type(exc).__name__}: {exc}"[:200]
    try:      # the competitor read model (overview, paginated list): built here once, then kept current by the scheduler; never blocks a deploy
        from .competitor_readmodel import rebuild
        out["read_model"] = rebuild(conn).get("firms", 0)
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        out["read_model_error"] = f"{type(exc).__name__}: {exc}"[:200]
    return out


def _seed_proofs(conn) -> dict:
    """The proof library's reviewed case studies (rules/proof_seed.yaml); never overwrites a row a person edited. A failure here is reported
    and rolled back on its own, so it can never stop the service from starting."""
    from .proof_library import load_seed
    try:
        with conn.transaction():
            return load_seed(conn)
    except Exception as exc:  # noqa: BLE001 - the seed must not block a deploy
        return {"error": f"{type(exc).__name__}: {exc}"[:300]}


def _seed_geo(conn) -> dict:
    """AI search & brand intelligence: brands and the peer cohort from the competitor tracker, the spec's prompts as PROPOSED and draft panels
    (rules/geo_prompts.yaml). Nothing is approved or run here; a failure is reported and rolled back on its own."""
    from .aisearch.registry import seed
    try:
        with conn.transaction():
            return seed(conn)
    except Exception as exc:  # noqa: BLE001 - the seed must not block a deploy
        return {"error": f"{type(exc).__name__}: {exc}"[:300]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ri")
    ap.add_argument("cmd", choices=["migrate", "seed", "import-sheets", "import-dry-run", "sync-crm", "backfill-deal-history", "repair-lemlist-people", "fold-linkedin-duplicates", "sheet-writeback", "schedule", "worker", "digest", "daily-brief", "slack-brief", "serve"])
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--send", action="store_true", help="daily-brief: send it now (even on a quiet day) instead of printing it")
    a = ap.parse_args(argv)
    s = Settings.from_env(require_auth=(a.cmd == "serve"))      # only the web app handles logins; worker/scheduler/migrate must not need them
    if a.cmd == "migrate":
        from .migrate import migrate
        print("applied:", migrate(s.database_url) or "nothing to do")
        # data the database can only start enforcing once it is clean (migration 0095): one person record per LinkedIn profile
        from .people_merge import one_record_per_profile
        conn = connect(s.database_url)
        try:
            print("one record per LinkedIn profile:", one_record_per_profile(conn))
        except Exception as exc:  # noqa: BLE001 - never blocks a deploy; the next deploy tries again
            conn.rollback()
            print(f"one record per LinkedIn profile: not done ({type(exc).__name__}: {exc})"[:300], file=sys.stderr)
        finally:
            conn.close()
        return 0
    if a.cmd == "serve":
        import uvicorn
        from .api.app import create_app
        from .api.static import mount_frontend
        writer_factory = None
        if s.pipedrive_write_token and s.pipedrive_domain:
            from .crm.pipedrive import PipedriveWriter

            def writer_factory():          # noqa: E306  (built per call so a rotated token is picked up without a restart)
                return PipedriveWriter(s.pipedrive_domain, s.pipedrive_write_token)
        app = create_app(s, writer_factory=writer_factory)
        mount_frontend(app)
        import logging

        from .api.app import RedactSecretsInAccessLog
        logging.getLogger("uvicorn.access").addFilter(RedactSecretsInAccessLog())     # the Lemlist webhook secret travels in the path
        uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))  # noqa: S104
        return 0
    conn = connect(s.database_url)
    try:
        if a.cmd == "seed":
            from .signals.baseline import import_baseline, import_extensions
            from .signals.persist import sync_rule_versions
            from .sources.registry import seed_registry
            for em in s.bootstrap_admin_emails:
                conn.execute("INSERT INTO users(email, display_name, role, team) VALUES (%s,%s,'admin','default') ON CONFLICT (email) DO NOTHING", (em, em.split("@")[0]))
            print({"bootstrap_admins": list(s.bootstrap_admin_emails), "legacy_signals_inserted": import_baseline(conn), "extension_rules_inserted": import_extensions(conn), "rules": sync_rule_versions(conn), "sources_seeded": seed_registry(conn), "competitors": _seed_competitors(conn), "proof_library": _seed_proofs(conn), "geo": _seed_geo(conn)})
            conn.commit()
        elif a.cmd == "import-sheets":
            from .sheets.client import ConnectorBlocked, GoogleSheetsClient
            from .sheets.importer import import_workbook
            try:
                client = GoogleSheetsClient(s.google_credentials_file)
            except ConnectorBlocked as exc:
                print(f"BLOCKED: {exc}\nSee docs/runbooks/connect-google-sheets.md", file=sys.stderr)
                return 3
            r = import_workbook(conn, client, a.arg or "A")
            print(r.status, r.tabs)
        elif a.cmd == "import-dry-run":       # what an import would do, nothing kept: an uploaded export (.xlsx) or a workbook key read from Google
            import json

            from .sheets import contracts as C
            from .sheets.client import ConnectorBlocked, GoogleSheetsClient, detect_workbook, xlsx_client
            from .sheets.importer import import_workbook
            arg = a.arg or ""
            if arg.lower().endswith(".xlsx"):
                with open(arg, "rb") as fh:
                    data = fh.read()
                try:
                    key = detect_workbook(data)
                except ValueError as exc:
                    print(f"NOT IMPORTED: {exc}", file=sys.stderr)
                    return 2
                client = xlsx_client(key, C.WORKBOOK_IDS[key], data)
            elif arg in C.WORKBOOK_IDS:
                key = arg
                try:
                    client = GoogleSheetsClient(s.google_credentials_file, credentials_json=s.google_service_account_json)
                except ConnectorBlocked as exc:
                    print(f"BLOCKED: {exc}", file=sys.stderr)
                    return 3
            else:
                print("usage: ri import-dry-run <export.xlsx> | A | B | C | D", file=sys.stderr)
                return 2
            r = import_workbook(conn, client, key, actor="cli:dry-run", dry_run=True)
            print(json.dumps({"status": r.status, "summary": r.summary,
                              "drift": {t: v for t, v in r.tabs.items() if v.get("status") in ("drift", "missing", "failed")},
                              "errors": (r.reconcile.get("errors") or [])[:20]}, indent=2, default=str))
        elif a.cmd == "sync-crm":
            from .crm.pipedrive import PipedriveReader, process_inbox, sync_incremental
            try:
                reader = PipedriveReader(os.environ.get("PIPEDRIVE_DOMAIN"), s.pipedrive_api_token)
            except Exception as exc:  # noqa: BLE001
                print(f"BLOCKED: {exc}", file=sys.stderr)
                return 3
            print(sync_incremental(conn, reader), process_inbox(conn))
            conn.commit()
        elif a.cmd == "backfill-deal-history":      # one call per deal to Pipedrive's history; re-run until "remaining" is 0
            from .crm.pipedrive import PipedriveReader, backfill_deal_history
            try:
                reader = PipedriveReader(os.environ.get("PIPEDRIVE_DOMAIN"), s.pipedrive_api_token)
            except Exception as exc:  # noqa: BLE001
                print(f"BLOCKED: {exc}", file=sys.stderr)
                return 3
            print(backfill_deal_history(conn, reader, limit=int(a.arg or 500)))
        elif a.cmd == "repair-lemlist-people":      # fold ghost duplicates a reply from another address left, and name people made from an address; "dry-run" writes nothing
            import json

            from .people_merge import repair_lemlist_people
            print(json.dumps(repair_lemlist_people(conn, dry_run=(a.arg or "") == "dry-run"), indent=2, default=str))
        elif a.cmd == "sheet-writeback":     # what the hourly write-back would write; "write" writes, and only with RI_SHEET_WRITES_ENABLED=true
            import json

            from .sheets.client import ConnectorBlocked
            from .sheets.writeback import GoogleSheetsWriter, run as writeback
            write = (a.arg or "") == "write"
            if write and not s.sheet_writes_enabled:
                print("refused: RI_SHEET_WRITES_ENABLED is not true", file=sys.stderr)
                return 2
            try:
                res = writeback(conn, GoogleSheetsWriter(s.google_credentials_file, credentials_json=s.google_service_account_json), write=write, actor="cli")
            except ConnectorBlocked as exc:
                print(f"blocked: {exc}", file=sys.stderr)
                return 2
            conn.commit()
            print(json.dumps(res, indent=2, default=str))
        elif a.cmd == "fold-linkedin-duplicates":   # what `migrate` does after the migrations; "dry-run" only counts
            import json

            from .people_merge import one_record_per_profile
            print(json.dumps(one_record_per_profile(conn, dry_run=(a.arg or "") == "dry-run"), indent=2, default=str))
        elif a.cmd == "schedule":
            from .scheduler import crm_sync_step, exa_budget_set, lemlist_sync_step, run_maintenance, schedule_due, sheet_writeback_step
            from .heartbeat import beat
            from .scheduler import schedule_discovery
            res = {"enqueued": schedule_due(conn), "discovery": schedule_discovery(conn, enabled=exa_budget_set(conn)), **run_maintenance(conn)}
            try:      # missing company facts: an hourly Exa fill-in while companies wait (the run itself caps the work and the spend)
                from .research.company_facts import schedule as schedule_company_facts
                with conn.transaction():
                    res["company_facts_queued"] = schedule_company_facts(conn)
            except Exception as exc:  # noqa: BLE001  (never stops scheduling)
                res["company_facts_error"] = f"{type(exc).__name__}: {exc}"[:200]
            try:      # saved searches: find what is new for each person and tell them (email or Slack), once per item
                from .competitor_digest import email_sink as alerts_sink
                from .notify.digest import SlackWebhookSink  # noqa: F401  (the Slack alerts are direct messages from the bot, below)
                from .saved_searches import SlackDmSink, step as saved_search_step
                res.update(saved_search_step(conn, s, email=alerts_sink("Your alerts"), slack=SlackDmSink(s.slack_bot_token) if s.slack_bot_token else None))
                conn.commit()
            except Exception as exc:  # noqa: BLE001  (a notification failure must never stop scheduling)
                conn.rollback()
                res["saved_search_alerts_error"] = f"{type(exc).__name__}: {exc}"[:200]
            res.update(crm_sync_step(conn, s))
            res.update(lemlist_sync_step(conn, s))
            res.update(sheet_writeback_step(conn, s))
            conn.commit()
            try:      # once a day: the open pipeline as it stands, and the day's forecast (scored later against what closed)
                from .forecast.service import daily_step
                res.update(daily_step(conn, s))
                conn.commit()
            except Exception as exc:  # noqa: BLE001  (never stops scheduling)
                conn.rollback()
                res["forecast_daily_error"] = f"{type(exc).__name__}: {exc}"[:200]
            try:
                from .canary import run_canary
                from .notify.digest import SlackWebhookSink
                sink = SlackWebhookSink(s.slack_webhook_url) if s.slack_webhook_url else None
                res.update(run_canary(conn, s, sink=sink))
                from .precision import weekly_review_step
                res.update(weekly_review_step(conn, s, sink=sink))
                conn.commit()
            except Exception as exc:  # noqa: BLE001  (the self-test must never stop scheduling)
                conn.rollback()
                res["canary_error"] = f"{type(exc).__name__}: {exc}"[:200]
            try:      # pilot board: the frozen Monday rows, and this week's in Slack when a webhook is set
                from datetime import datetime, timezone
                from .pilots import weekly_step as pilot_weekly_step
                from .notify.digest import SlackWebhookSink
                res.update(pilot_weekly_step(conn, datetime.now(timezone.utc), slack=SlackWebhookSink(s.slack_webhook_url) if s.slack_webhook_url else None,
                                             base_url=s.public_url))
                conn.commit()
            except Exception as exc:  # noqa: BLE001  (never stops scheduling)
                conn.rollback()
                res["pilot_weeks_error"] = f"{type(exc).__name__}: {exc}"[:200]
            try:      # past champions: the monthly look-up of where they work now (switched off by default; capped; see ri/champions.py)
                from .champions import lookup_for, recheck as champion_recheck
                if s.champion_recheck_enabled:
                    look, how = lookup_for(conn, s)
                    res["champion_recheck"] = champion_recheck(conn, enabled=True, cap=how["cap"], lookup=look,
                                                               **({"provider": how["provider"], "unit": how["unit"], "est": how["est"]} if look else {}))
                    conn.commit()
            except Exception as exc:  # noqa: BLE001  (never stops scheduling)
                conn.rollback()
                res["champion_recheck_error"] = f"{type(exc).__name__}: {exc}"[:200]
            try:      # Monday competitor digest to Slack and/or email; once per recipient per week
                from .competitor_digest import email_sink, weekly_step as competitor_digest_step
                from .notify.digest import SlackWebhookSink
                res.update(competitor_digest_step(conn, base_url=s.public_url, slack=SlackWebhookSink(s.slack_webhook_url) if s.slack_webhook_url else None, email=email_sink()))
                conn.commit()
            except Exception as exc:  # noqa: BLE001  (a notification failure must never stop scheduling)
                conn.rollback()
                res["competitor_digest_error"] = f"{type(exc).__name__}: {exc}"[:200]
            try:      # the daily brief email, only to RI_DAILY_BRIEF_TO; once per person per working day from RI_DAILY_BRIEF_AT
                from .competitor_digest import email_sink as brief_sink
                from .notify.daily_brief import step as daily_brief_step
                res.update(daily_brief_step(conn, s, brief_sink("Your day")))
                conn.commit()
            except Exception as exc:  # noqa: BLE001  (a notification failure must never stop scheduling)
                conn.rollback()
                res["daily_brief_error"] = f"{type(exc).__name__}: {exc}"[:200]
            try:      # the team brief in Slack: opt-in (RI_SLACK_BRIEF_ENABLED), once per working day from RI_SLACK_BRIEF_AT
                from .notify.digest import SlackWebhookSink
                from .notify.slack_brief import step as slack_brief_step
                res.update(slack_brief_step(conn, SlackWebhookSink(s.slack_webhook_url) if s.slack_webhook_url else None, s.public_url))
                conn.commit()
            except Exception as exc:  # noqa: BLE001  (a notification failure must never stop scheduling)
                conn.rollback()
                res["slack_brief_error"] = f"{type(exc).__name__}: {exc}"[:200]
            if s.slack_webhook_url and os.environ.get("RI_BASE_URL") and os.environ.get("RI_LINK_SECRET"):     # the digest dedupes by material change, so calling it each tick is safe
                try:
                    from .notify.digest import SlackWebhookSink, send_digest
                    res["digest"] = send_digest(conn, SlackWebhookSink(s.slack_webhook_url), base_url=os.environ["RI_BASE_URL"], secret=os.environ["RI_LINK_SECRET"])
                    conn.commit()
                except Exception as exc:  # noqa: BLE001  (a notification failure must never stop scheduling)
                    conn.rollback()
                    res["digest_error"] = f"{type(exc).__name__}: {exc}"[:200]
            beat(conn, "scheduler", {k: v for k, v in res.items() if isinstance(v, (int, str, bool))})
            conn.commit()
            print(res)
        elif a.cmd == "worker":
            from .jobs.handlers import build_handlers
            from .jobs.queue import run_one

            from .sources.factory import build_connector

            from . import budget
            from .events.budgeted import BudgetedExtractor
            from .events.extract import AnthropicExtractor
            from .identity.resolver import resolve
            from .heartbeat import beat
            from .verify.run import sync_fetch
            import threading
            period = BudgetedExtractor.period()
            budget.set_cap(conn, "anthropic", "monthly", period, s.anthropic_monthly_token_cap, "tokens")
            budget.set_cap(conn, "exa", "monthly", period, s.exa_monthly_cap_usd, "usd")
            conn.commit()
            print(f"caps for {period}: anthropic={s.anthropic_monthly_token_cap} tokens, exa=${s.exa_monthly_cap_usd}")

            def make_handlers(c):
                """Handlers bound to one database connection: each lane has its own, so a long background job never holds up a button press."""
                def extractor_factory(cc):
                    if not s.anthropic_api_key:
                        return None
                    return BudgetedExtractor(AnthropicExtractor(None, s.anthropic_api_key, model=s.anthropic_model), cc, price_in=s.anthropic_price_in_per_mtok, price_out=s.anthropic_price_out_per_mtok,
                                            ledger_url=s.database_url)

                def resolve_factory(cc):
                    return lambda name: (lambda d: d.org_id if d.action == "auto_link" else None)(resolve(cc, name=name, allow_create=False)) if name else None

                def discovery_factory(cc):
                    from .research.web_search import web_search
                    from .sources.exa import ExaClient
                    ws = web_search(cc, s)                 # Exa, or Claude web search in its place (RI_WEB_SEARCH / RI_COMPETITOR_SEARCH)
                    if ws is None:
                        return None
                    cc.commit()
                    post, provider, est = ws
                    client = ExaClient(None, s.exa_api_key) if provider == "exa" else ExaClient(None, None, post=post, provider=provider)
                    return {"exa": client, "max_searches": s.discovery_max_searches_per_run,
                            "max_new_requests": s.discovery_max_new_requests_per_run, "interval_days": s.discovery_interval_days,
                            "est_cost": est or s.exa_est_cost_per_search}
                from .research import company_facts
                from .sources.article import article_fetcher
                return {**build_handlers(connector_factory=lambda sid: build_connector(c, sid), extractor_factory=extractor_factory, resolve_org_factory=resolve_factory,
                                         fetch_factory=lambda: sync_fetch(lambda: None), discovery_factory=discovery_factory, article_factory=article_fetcher),
                        company_facts.KIND: company_facts.job}      # background lane: fills in missing company facts with Exa

            # lanes: what a person is waiting for runs on its own worker; the check of companies' own pages has its own threads (page-watch);
            # scheduled reading and maintenance run on the background lane, which never takes a page check (feeds and syncs are never held up)
            INTERACTIVE = ["account_scan", "verify_url", "sheet_import_xlsx", "sheet_sync", "sources_validate_all", "evaluate_event", "add_company", "account_brief", "campaign_draft",
                           "account_profile", "vendor_intel", "person_profile", "people_search", "competitor_refresh",
                           "meeting_drafts"]
            from .sources.scan_rotation import PAGE_WATCH_KINDS, page_watch_threads
            PAGE_WATCH = list(PAGE_WATCH_KINDS)          # a person's "Check pages now" first, then the rotation (and a new company's first look)
            from .research.web_search import ready as web_ready
            can = {"exa": bool(s.exa_api_key and s.exa_monthly_cap_usd > 0), "web": web_ready(s), "ai": bool(s.anthropic_api_key), "vault": bool(s.vault_key),
                   "gmail": bool(s.vault_key and s.google_client_id and s.google_client_secret)}
            threads = page_watch_threads()
            shared = {"lock": threading.Lock(), "done": 0, "last_beat": 0.0}       # the page-watch threads report as one lane

            from .jobs.wake import Waker
            # A ready job wakes its lane at once (migration 0091: NOTIFY on the jobs table); idle lanes no longer ask the database every few
            # seconds. Without notifications (an old database, a lost connection) the lanes poll as before, by themselves. All page-watch threads
            # share one wake-up: a "Check pages now" wakes every idle thread at once.
            waker = Waker(s.database_url, lambda kind: "interactive" if kind in INTERACTIVE else "page-watch" if kind in PAGE_WATCH else "background",
                          ("interactive", "background", "page-watch"),
                          max_idle={"interactive": 15.0, "page-watch": 15.0})       # a button press never waits long, even if a notification is lost
            waker.start()

            def lane(name: str, own_conn, kinds_fn, prefer: list[str] | None = None):
                handlers = make_handlers(own_conn)
                kinds = kinds_fn(list(handlers))
                page_watch = name.startswith("page-watch")
                print(f"lane {name} started; jobs: {kinds}")
                last_beat, done, idle = 0.0, 0, 0
                while True:
                    try:
                        r = run_one(own_conn, f"{name}-{time.time_ns()}", handlers, kinds, prefer)
                    except Exception as exc:  # noqa: BLE001 - a lane never dies: log, reconnect-safe rollback, carry on
                        print(f"lane {name} error: {type(exc).__name__}: {exc}")
                        try:
                            own_conn.rollback()
                        except Exception:  # noqa: BLE001
                            pass
                        time.sleep(5)
                        continue
                    done += r is not None
                    idle = 0 if r is not None else idle + 1
                    if page_watch:
                        with shared["lock"]:
                            shared["done"] += r is not None
                            due = time.time() - shared["last_beat"] > 60
                            if due:
                                shared["last_beat"] = time.time()
                            total = shared["done"]
                        if due:
                            beat(own_conn, "worker-page-watch", {"jobs_since_start": total, "threads": threads, "can": can})
                            own_conn.commit()
                    elif time.time() - last_beat > 60:
                        # what this worker can do: the web app enables research buttons from this, since the keys live here
                        beat(own_conn, "worker" if name == "background" else f"worker-{name}", {"jobs_since_start": done, "can": can})
                        own_conn.commit()
                        last_beat = time.time()
                    if r is None:
                        # Woken at once by a new job (ri.jobs.wake), else a look every minute. Without notifications: interactive jobs (someone
                        # pressed a button) within 3 seconds; the background and page-watch lanes 5 s, then up to 30 s the longer they find nothing.
                        waker.wait("page-watch" if page_watch else name, 3 if name == "interactive" else min(5 * (1 + idle // 6), 30))

            threading.Thread(target=lane, args=("interactive", connect(s.database_url), lambda all_: [k for k in INTERACTIVE if k in all_]), daemon=True).start()
            # page-watch: N threads, one database connection each (worker total: background + interactive + N). Two jobs for one company never
            # run at once (a claim locks its row, SKIP LOCKED; the rotation never queues a company with a scan waiting or running); requests to
            # one host stay one a second across threads (account_scan.SHARED_PACER).
            for i in range(threads):
                threading.Thread(target=lane, args=(f"page-watch-{i + 1}", connect(s.database_url), lambda all_: [k for k in PAGE_WATCH if k in all_], PAGE_WATCH[:1]),
                                 daemon=True).start()
            print(f"page-watch lane: {threads} threads; database connections held by this worker: {threads + 3} (lanes and the job waker)")
            lane("background", conn, lambda all_: [k for k in all_ if k not in INTERACTIVE and k not in PAGE_WATCH])
        elif a.cmd == "slack-brief":      # ri slack-brief [--send]: print the team brief, or post it to Slack now (not recorded)
            from .notify.digest import SlackWebhookSink
            from .notify.slack_brief import compose, render
            d = compose(conn)
            text = render(d, s.public_url or "")
            print(text if not d["quiet"] else "(nothing to say today)\n" + text)
            if a.send:
                if not s.slack_webhook_url:
                    print("BLOCKED: set SLACK_WEBHOOK_URL to post", file=sys.stderr)
                    return 3
                SlackWebhookSink(s.slack_webhook_url).send("#team", text)
                print("posted")
        elif a.cmd == "daily-brief":      # ri daily-brief <user email> [--send]: print one person's brief, or send it now
            from .competitor_digest import email_sink
            from .db import q1
            from .notify.daily_brief import compose, deliver, render
            user = q1(conn, "SELECT * FROM users WHERE active AND lower(email)=lower(%s)", (a.arg or "",))
            if not user:
                print("usage: ri daily-brief <email of an active user> [--send]", file=sys.stderr)
                return 2
            if a.send:
                sink = email_sink("Your day")
                if not sink:
                    print("BLOCKED: set RI_SMTP_HOST and RI_SMTP_FROM (and RI_SMTP_USER / RI_SMTP_PASSWORD) to send email", file=sys.stderr)
                    return 3
                print(deliver(conn, s, user, sink, force=True))
            else:
                msg = render(compose(conn, s, user), s.public_url or "")
                print("Subject:", msg["subject"], "\n")
                print(msg["text"])
            conn.commit()
        elif a.cmd == "digest":
            from .notify.digest import SlackWebhookSink, send_digest
            from .sheets.client import ConnectorBlocked
            try:
                sink = SlackWebhookSink(s.slack_webhook_url)
            except ConnectorBlocked as exc:
                print(f"BLOCKED: {exc}", file=sys.stderr)
                return 3
            print(send_digest(conn, sink, base_url=os.environ["RI_BASE_URL"], secret=os.environ["RI_LINK_SECRET"]))
            conn.commit()
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
