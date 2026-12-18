"""Environment-driven settings. Secrets are read from env / mounted files, never from the repo."""
from __future__ import annotations

import dataclasses
import os
from dataclasses import dataclass, field


def _b(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _f(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


def _i(name: str, default: int) -> int:
    """A whole number of at least 0 from the environment; a missing or unreadable value gives the default, so a typo never stops the app."""
    try:
        return max(0, int((os.environ.get(name) or "").strip()))
    except ValueError:
        return default


SECRET_FILES_DIR = "/etc/secrets"          # where Render mounts Secret Files


def read_secret(name: str) -> str | None:
    """`NAME` env var, the file named by `NAME_FILE` (Docker/K8s secrets), or a Render Secret File named `NAME`."""
    v = (os.environ.get(name) or "").strip()
    if v:
        return v
    for p in (os.environ.get(f"{name}_FILE"), os.path.join(SECRET_FILES_DIR, name)):      # NAME_FILE, or a Render "Secret File" named NAME
        if p and os.path.isfile(p):
            with open(p, encoding="utf-8") as fh:
                return fh.read().strip() or None
    return None


# list prices in dollars per million tokens (input, output), prompts up to 100K tokens; from the published price list, check before relying on them
LIST_PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0), "claude-opus-5-5": (4.0, 20.0)}


GEO_PROVIDERS = ("anthropic", "openai", "gemini", "perplexity")
GEO_PRICE_KEYS = ("price_in_per_mtok", "price_out_per_mtok", "price_per_search", "price_per_request")


def _geo_models() -> dict[str, str]:
    return {p: v.strip() for p in GEO_PROVIDERS if (v := os.environ.get(f"RI_GEO_{p.upper()}_MODEL") or "").strip()}


def _geo_prices() -> dict[str, float]:
    """Configured list prices, keyed "<provider>.<price key>". A missing price is absent (unknown), never zero."""
    out: dict[str, float] = {}
    for p in GEO_PROVIDERS:
        for k in GEO_PRICE_KEYS:
            raw = (os.environ.get(f"RI_GEO_{p.upper()}_{k.upper()}") or "").strip()
            try:
                if raw and float(raw) >= 0:
                    out[f"{p}.{k}"] = float(raw)
            except ValueError:
                pass
    return out


DEV_ENVS = frozenset({"development", "test"})


@dataclass(frozen=True)
class Settings:
    env: str = "development"  # development | staging | production
    database_url: str = "postgresql://postgres@localhost:5432/ri"
    # Hard safety switches. Production writes are OFF unless explicitly enabled per system.
    crm_writes_enabled: bool = False
    outbound_enabled: bool = False
    sheet_writes_enabled: bool = False          # Lemlist outcomes written back to the Global lead database (sheets/writeback.py); off = report only
    paid_enrichment_enabled: bool = False
    apollo_credits_per_reveal: float | None = None             # unknown price means no paid reveal can be approved
    # Budgets (EUR-agnostic "units"; provider rates are NOT assumed - see docs/14)
    default_monthly_provider_budget: float = 0.0
    default_hypothesis_research_budget: float = 0.0
    # Auth
    auth_mode: str = "oidc"  # oidc | dev (dev only allowed when env != production)
    oidc_issuer: str | None = None
    oidc_audience: str | None = None
    oidc_jwks_url: str | None = None
    dev_auth_secret: str | None = None
    # Secrets (resolved lazily; absence => integration reported 'blocked', never faked)
    google_credentials_file: str | None = field(default=None, repr=False)
    google_service_account_json: str | None = field(default=None, repr=False)
    anthropic_research_model: str = "claude-sonnet-5-5"       # writes account briefs (low volume, so quality over price); falls back to the reading model on any error
    session_secret: str | None = field(default=None, repr=False)      # signs sign-in sessions; falls back to RI_LINK_SECRET
    anthropic_model: str = "claude-haiku-5-5"      # reads and verifies pages; switch with RI_ANTHROPIC_MODEL (prices below follow the model unless overridden)
    pipedrive_api_token: str | None = field(default=None, repr=False)
    pipedrive_webhook_secret: str | None = field(default=None, repr=False)
    pipedrive_write_token: str | None = field(default=None, repr=False)     # falls back to the API token: one key is enough to start
    pipedrive_domain: str | None = None                      # the part before .pipedrive.com (yours is shown in Pipedrive's address bar)
    public_url: str | None = None                            # where the app is reached from outside (Pipedrive sends its webhook here)
    pipedrive_pipeline_id: int = 2                            # Business Pipeline: where new outreach deals are created
    forecast_pipeline_id: int | None = None                   # RI_FORECAST_PIPELINE_ID: the pipeline the Forecast and client book read (10 = New Business Pipeline); unset: pipedrive_pipeline_id
    pipedrive_stage_id: int = 7                               # Discovery: where a deal starts when a prospect replies positively
    lemlist_api_key: str | None = field(default=None, repr=False)
    lemlist_webhook_secret: str | None = field(default=None, repr=False)
    apollo_api_key: str | None = field(default=None, repr=False)
    companies_house_api_key: str | None = field(default=None, repr=False)   # COMPANIES_HOUSE_API_KEY: free key; new technology leaders at UK accounts
    companies_house_daily_requests: int = 1000      # RI_COMPANIES_HOUSE_DAILY_REQUESTS: calls a day to Companies House (its own limit is 600 per 5 minutes)
    people_autosearch_per_day: int = 40             # RI_PEOPLE_AUTOSEARCH_PER_DAY: companies a day given a free Apollo people search (0 switches it off)
    champion_recheck_enabled: bool = False          # RI_CHAMPION_RECHECK_ENABLED: look-up of past champions' employers every 30 days (Exa and Claude, else Apollo)
    champion_recheck_monthly_cap: float = 100.0     # RI_CHAMPION_RECHECK_MONTHLY_CAP: Apollo credits a month for that look-up (the Apollo fallback)
    champion_recheck_monthly_cap_usd: float = 3.0   # RI_CHAMPION_RECHECK_MONTHLY_CAP_USD: dollars a month for the Exa and Claude look-up
    ai_visibility_enabled: bool = False             # RI_AI_VISIBILITY_ENABLED: the quarterly AI-search check (build 15; off until the spend is approved)
    ai_visibility_runs: int = 10                    # RI_AI_VISIBILITY_RUNS: how many times each question is asked per check
    # --- AI Search & Brand Intelligence (ri/aisearch; docs/AI_SEARCH_BRAND_INTELLIGENCE_SPEC.md). Everything off / zero until approved ---
    geo_enabled: bool = False                       # RI_GEO_ENABLED: the module and its pages (the API answers 404 when off)
    geo_paid_runs_enabled: bool = False             # RI_GEO_PAID_RUNS_ENABLED: any paid provider call; off = estimates only
    geo_monthly_cap_usd: float = 0.0                # RI_GEO_MONTHLY_CAP_USD: hard monthly cap for GEO collection; 0 = nothing paid runs
    geo_schedule_enabled: bool = False              # RI_GEO_SCHEDULE_ENABLED: the weekly benchmark of the approved panel (needs the two above)
    openai_api_key: str | None = field(default=None, repr=False)        # OPENAI_API_KEY: GEO collection only
    gemini_api_key: str | None = field(default=None, repr=False)        # GEMINI_API_KEY: GEO collection only
    perplexity_api_key: str | None = field(default=None, repr=False)    # PERPLEXITY_API_KEY: GEO collection only
    geo_models: dict[str, str] = field(default_factory=dict)            # RI_GEO_<PROVIDER>_MODEL; Anthropic falls back to RI_ANTHROPIC_MODEL
    geo_prices: dict[str, float] = field(default_factory=dict)          # RI_GEO_<PROVIDER>_PRICE_IN_PER_MTOK / _OUT_PER_MTOK / _PER_SEARCH / _PER_REQUEST
    recording_retention_days: int = 0               # RI_RECORDING_RETENTION_DAYS: how long call recordings and transcripts are kept, said in the invite (0: not set)
    note_taker_no_training: bool = False            # RI_NOTE_TAKER_NO_TRAINING: the note-taker's terms say it does not train on our recordings (checked by a person)
    exa_api_key: str | None = field(default=None, repr=False)
    elevenlabs_api_key: str | None = field(default=None, repr=False)     # the assistant's voice input: speech to text that detects the language
    anthropic_api_key: str | None = field(default=None, repr=False)
    slack_webhook_url: str | None = field(default=None, repr=False)
    slack_signing_secret: str | None = field(default=None, repr=False)      # the Slack agent: proves an event came from Slack
    slack_bot_token: str | None = field(default=None, repr=False)           # the Slack agent: posts its answers
    approval_ttl_hours: int = 72
    google_client_id: str | None = None
    google_client_secret: str | None = field(default=None, repr=False)   # Gmail authorisation (code flow); the sign-in itself needs only the client id
    vault_key: str | None = field(default=None, repr=False)               # RI_VAULT_KEY: seals each person's own connection credentials
    anthropic_monthly_token_cap: float = 0.0     # tokens/month; 0 = model extraction cannot run
    exa_monthly_cap_usd: float = 0.0
    exa_est_cost_per_search: float | None = None  # reservation estimate only; real cost is taken from each Exa response. None => 0.01 default
    anthropic_price_in_per_mtok: float | None = 0.10   # list price, Claude Haiku 5.5 (prompts up to 100K tokens); override with RI_ANTHROPIC_PRICE_IN_PER_MTOK
    anthropic_price_out_per_mtok: float | None = 0.50
    discovery_interval_days: int = 7
    discovery_max_searches_per_run: int = 16
    discovery_max_new_requests_per_run: int = 30
    # --- round 7, area 2: web search for target accounts with no finding in the last 90 days (backend/src/ri/discovery) ---
    discovery_coverage_searches_per_run: int = 25           # RI_DISCOVERY_COVERAGE_SEARCHES_PER_RUN, one search per account a day; 0 switches the lane off
    discovery_coverage_max_new_requests_per_run: int = 45   # RI_DISCOVERY_COVERAGE_MAX_NEW_REQUESTS_PER_RUN, new pages sent to the page check
    discovery_coverage_cycle_days: int = 35                 # RI_DISCOVERY_COVERAGE_CYCLE_DAYS, an account is searched again after this many days
    discovery_auto_budget_share: float = 0.60               # RI_DISCOVERY_AUTO_BUDGET_SHARE, automatic searches stop at this share of the monthly Exa cap
    # --- end of the area 2 settings ---
    discovery_watch_searches_per_run: int = 35              # RI_DISCOVERY_WATCH_SEARCHES_PER_RUN, weekly targeted search of P1 accounts (discovery.run.watch_pass); 0 switches it off
    exa_followup_per_day: int = 15                          # RI_EXA_FOLLOWUP_PER_DAY, one Exa search for an account whose first free signal just fired (discovery.followup); 0 switches it off
    allowed_email_domain: str | None = None
    api_rate_per_minute: int = 600              # per caller; 0 switches the limiter off
    google_require_workspace: bool = False      # true: only accounts managed by the company's Google Workspace (token `hd` = allowed domain)
    bootstrap_admin_emails: tuple[str, ...] = ()
    auto_join_role: str | None = "bdm"          # anyone from the allowed domain signing in for the first time gets an account with this role; RI_AUTO_JOIN_ROLE=off turns it off

    @classmethod
    def from_env(cls, require_auth: bool = True) -> Settings:
        env = os.environ.get("RI_ENV", "development")
        s = cls(
            env=env,
            database_url=os.environ.get("DATABASE_URL", cls.database_url),
            crm_writes_enabled=_b("RI_CRM_WRITES_ENABLED"),
            outbound_enabled=_b("RI_OUTBOUND_ENABLED"),
            sheet_writes_enabled=_b("RI_SHEET_WRITES_ENABLED"),
            paid_enrichment_enabled=_b("RI_PAID_ENRICHMENT_ENABLED"),
            apollo_credits_per_reveal=float(os.environ["RI_APOLLO_CREDITS_PER_REVEAL"]) if os.environ.get("RI_APOLLO_CREDITS_PER_REVEAL") else None,
            default_monthly_provider_budget=_f("RI_DEFAULT_MONTHLY_PROVIDER_BUDGET", 0.0),
            default_hypothesis_research_budget=_f("RI_DEFAULT_HYPOTHESIS_BUDGET", 0.0),
            auth_mode=os.environ.get("RI_AUTH_MODE", "oidc"),
            oidc_issuer=os.environ.get("RI_OIDC_ISSUER"),
            oidc_audience=os.environ.get("RI_OIDC_AUDIENCE"),
            oidc_jwks_url=os.environ.get("RI_OIDC_JWKS_URL"),
            dev_auth_secret=read_secret("RI_DEV_AUTH_SECRET"),
            google_credentials_file=os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"),
            google_service_account_json=read_secret("GOOGLE_SERVICE_ACCOUNT_JSON"),
            pipedrive_domain=os.environ.get("PIPEDRIVE_DOMAIN") or None,
            public_url=(os.environ.get("RI_PUBLIC_URL") or os.environ.get("RI_BASE_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").rstrip("/") or None,
            pipedrive_pipeline_id=int(os.environ.get("RI_PIPEDRIVE_PIPELINE_ID") or 2),
            forecast_pipeline_id=int(os.environ["RI_FORECAST_PIPELINE_ID"]) if os.environ.get("RI_FORECAST_PIPELINE_ID") else None,
            pipedrive_stage_id=int(os.environ.get("RI_PIPEDRIVE_STAGE_ID") or 7),
            lemlist_api_key=read_secret("LEMLIST_API_KEY"),
            lemlist_webhook_secret=read_secret("RI_LEMLIST_WEBHOOK_SECRET"),
            apollo_api_key=read_secret("APOLLO_API_KEY"),
            companies_house_api_key=read_secret("COMPANIES_HOUSE_API_KEY"),
            companies_house_daily_requests=_i("RI_COMPANIES_HOUSE_DAILY_REQUESTS", 1000),
            people_autosearch_per_day=_i("RI_PEOPLE_AUTOSEARCH_PER_DAY", 40),
            ai_visibility_enabled=_b("RI_AI_VISIBILITY_ENABLED"),
            ai_visibility_runs=max(1, min(20, int(os.environ.get("RI_AI_VISIBILITY_RUNS") or 10))),
            geo_enabled=_b("RI_GEO_ENABLED"),
            geo_paid_runs_enabled=_b("RI_GEO_PAID_RUNS_ENABLED"),
            geo_monthly_cap_usd=max(0.0, _f("RI_GEO_MONTHLY_CAP_USD", 0.0)),
            geo_schedule_enabled=_b("RI_GEO_SCHEDULE_ENABLED"),
            openai_api_key=read_secret("OPENAI_API_KEY"),
            gemini_api_key=read_secret("GEMINI_API_KEY"),
            perplexity_api_key=read_secret("PERPLEXITY_API_KEY"),
            geo_models=_geo_models(),
            geo_prices=_geo_prices(),
            champion_recheck_enabled=(os.environ.get("RI_CHAMPION_RECHECK_ENABLED") or "").strip().lower() in ("1", "true", "yes", "on"),
            champion_recheck_monthly_cap=_f("RI_CHAMPION_RECHECK_MONTHLY_CAP", 100.0),
            champion_recheck_monthly_cap_usd=_f("RI_CHAMPION_RECHECK_MONTHLY_CAP_USD", 3.0),
            recording_retention_days=_i("RI_RECORDING_RETENTION_DAYS", 0),
            note_taker_no_training=(os.environ.get("RI_NOTE_TAKER_NO_TRAINING") or "").strip().lower() in ("1", "true", "yes", "on"),
            session_secret=read_secret("RI_SESSION_SECRET") or read_secret("RI_LINK_SECRET"),
            anthropic_model=os.environ.get("RI_ANTHROPIC_MODEL") or "claude-haiku-5-5",
            anthropic_research_model=os.environ.get("RI_RESEARCH_MODEL") or "claude-sonnet-5-5",
            pipedrive_api_token=read_secret("PIPEDRIVE_API_TOKEN"),
            pipedrive_webhook_secret=read_secret("PIPEDRIVE_WEBHOOK_SECRET"),
            pipedrive_write_token=read_secret("PIPEDRIVE_WRITE_TOKEN") or read_secret("PIPEDRIVE_API_TOKEN"),
            exa_api_key=read_secret("EXA_API_KEY"),
            elevenlabs_api_key=read_secret("ELEVENLABS_API_KEY"),
            anthropic_api_key=read_secret("ANTHROPIC_API_KEY"),
            slack_webhook_url=read_secret("SLACK_WEBHOOK_URL"),
            slack_signing_secret=read_secret("SLACK_SIGNING_SECRET"),
            slack_bot_token=read_secret("SLACK_BOT_TOKEN"),
            approval_ttl_hours=int(os.environ.get("RI_APPROVAL_TTL_HOURS", "72")),
            google_client_id=os.environ.get("RI_GOOGLE_CLIENT_ID") or None,
            google_client_secret=read_secret("RI_GOOGLE_CLIENT_SECRET"),
            vault_key=read_secret("RI_VAULT_KEY"),
            anthropic_monthly_token_cap=_f("RI_ANTHROPIC_MONTHLY_TOKEN_CAP", 0.0),
            exa_monthly_cap_usd=_f("RI_EXA_MONTHLY_CAP_USD", 0.0),
            anthropic_price_in_per_mtok=float(os.environ.get("RI_ANTHROPIC_PRICE_IN_PER_MTOK") or LIST_PRICES.get(os.environ.get("RI_ANTHROPIC_MODEL") or "claude-haiku-5-5", (0.10, 0.50))[0]),
            anthropic_price_out_per_mtok=float(os.environ.get("RI_ANTHROPIC_PRICE_OUT_PER_MTOK") or LIST_PRICES.get(os.environ.get("RI_ANTHROPIC_MODEL") or "claude-haiku-5-5", (0.10, 0.50))[1]),
            discovery_interval_days=int(os.environ.get("RI_DISCOVERY_INTERVAL_DAYS", "7")),
            discovery_max_searches_per_run=int(os.environ.get("RI_DISCOVERY_MAX_SEARCHES_PER_RUN", "16")),
            discovery_max_new_requests_per_run=int(os.environ.get("RI_DISCOVERY_MAX_NEW_REQUESTS_PER_RUN", "30")),
            # round 7, area 2 (web search for accounts without a recent finding)
            discovery_coverage_searches_per_run=int(os.environ.get("RI_DISCOVERY_COVERAGE_SEARCHES_PER_RUN", "25")),
            discovery_coverage_max_new_requests_per_run=int(os.environ.get("RI_DISCOVERY_COVERAGE_MAX_NEW_REQUESTS_PER_RUN", "45")),
            discovery_coverage_cycle_days=int(os.environ.get("RI_DISCOVERY_COVERAGE_CYCLE_DAYS", "35")),
            discovery_auto_budget_share=_f("RI_DISCOVERY_AUTO_BUDGET_SHARE", 0.60),
            discovery_watch_searches_per_run=int(os.environ.get("RI_DISCOVERY_WATCH_SEARCHES_PER_RUN", "35")),
            exa_followup_per_day=_i("RI_EXA_FOLLOWUP_PER_DAY", 15),
            exa_est_cost_per_search=float(os.environ["RI_EXA_EST_COST_PER_SEARCH"]) if os.environ.get("RI_EXA_EST_COST_PER_SEARCH") else None,
            allowed_email_domain=(os.environ.get("RI_ALLOWED_EMAIL_DOMAIN") or "").lower() or None,
            api_rate_per_minute=int(os.environ.get("RI_API_RATE_PER_MINUTE", "600")),
            google_require_workspace=_b("RI_GOOGLE_REQUIRE_WORKSPACE"),
            auto_join_role=(None if (os.environ.get("RI_AUTO_JOIN_ROLE") or "bdm").strip().lower() in {"off", "none", "false", "0", ""}
                            else (os.environ.get("RI_AUTO_JOIN_ROLE") or "bdm").strip().lower()),
            bootstrap_admin_emails=tuple(e.strip().lower() for e in os.environ.get("RI_BOOTSTRAP_ADMIN_EMAILS", "").split(",") if e.strip()),
        )
        if s.google_client_id and s.auth_mode == "oidc":      # Google Sign-In: ID tokens are RS256 JWTs signed with Google's published keys
            s = dataclasses.replace(s, oidc_audience=s.oidc_audience or s.google_client_id,
                                    oidc_issuer=s.oidc_issuer or "https://accounts.google.com,accounts.google.com",
                                    oidc_jwks_url=s.oidc_jwks_url or "https://www.googleapis.com/oauth2/v3/certs")
        if not s.vault_key and s.session_secret:
            # No separate vault key set: derive one from the session secret the platform already generated, so no key ever has to be typed or shown.
            # (Rotating the session secret then means people reconnect their accounts; nothing stored in the database is lost.)
            import base64 as _b64, hashlib as _hl, hmac as _hm
            s = dataclasses.replace(s, vault_key=_b64.urlsafe_b64encode(_hm.new(s.session_secret.encode(), b"ri-vault-v1", _hl.sha256).digest()).decode("ascii"))
        if not s.pipedrive_webhook_secret and s.session_secret:
            # The Pipedrive webhook password, derived the same way, so the web app (which checks it) and the scheduler (which registers the
            # webhook with Pipedrive) agree on it without anyone creating, typing or showing a secret.
            import hashlib as _hl2, hmac as _hm2
            s = dataclasses.replace(s, pipedrive_webhook_secret=_hm2.new(s.session_secret.encode(), b"ri-pipedrive-webhook-v1", _hl2.sha256).hexdigest())
        s.validate(require_auth=require_auth)
        return s

    @property
    def dev_auth_allowed(self) -> bool:
        """Development tokens only in an environment explicitly named development or test: a typo such as "prod" fails closed."""
        return self.env in DEV_ENVS

    def validate(self, require_auth: bool = True) -> None:
        if self.auth_mode == "dev" and not self.dev_auth_allowed:
            raise RuntimeError(f"RI_AUTH_MODE=dev is only allowed when RI_ENV is one of {sorted(DEV_ENVS)}")
        if self.env == "production":
            if require_auth and self.auth_mode == "oidc" and not (self.oidc_issuer and self.oidc_jwks_url and self.oidc_audience):
                raise RuntimeError("production requires RI_OIDC_ISSUER, RI_OIDC_AUDIENCE and RI_OIDC_JWKS_URL")
