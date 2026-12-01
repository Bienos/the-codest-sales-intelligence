-- Watching every ICP company's own pages item by item (ri.sources.page_items, ri.sources.account_scan, ri.sources.scan_rotation).
--
-- * account_endpoints gets two more kinds: 'blog' (a company blog or insights section) and 'investor' (investor relations). The other
--   kinds stay. A URL is still unique per company (the existing UNIQUE (organization_id, url) implies unique (organization_id, kind, url)).
-- * account_endpoints gets the state the item-by-item check needs: when the endpoint's first list of items was taken (baseline_at), when
--   a new item was last seen (last_new_item_at), and how many checks in a row failed (fail_streak: 5 in a row pause it for 14 days).
-- * endpoint_items: the last-seen set of items per endpoint (job adverts on a careers page, posts on a newsroom or blog, links on an
--   investor page, feed items, new job-board adverts), keyed on a fingerprint of the normalised address and title. Only items not in the
--   set go on to reading; the first check of an endpoint records its items as the baseline (only items dated within 30 days count as new).
-- * page_watch_discovery: when a company's pages were last looked for, so a weekly check does not read the home page again every time.
--
-- Additive: new columns with defaults, two new tables, a wider CHECK. Existing rows keep their meaning; endpoints that are newsroom rows
-- pointing at a blog index are re-labelled 'blog'. Safe to re-run.

ALTER TABLE account_endpoints DROP CONSTRAINT IF EXISTS account_endpoints_kind_check;
ALTER TABLE account_endpoints ADD CONSTRAINT account_endpoints_kind_check
  CHECK (kind IN ('feed','newsroom','careers','job_board','procurement','blog','investor'));

ALTER TABLE account_endpoints ADD COLUMN IF NOT EXISTS baseline_at timestamptz;
ALTER TABLE account_endpoints ADD COLUMN IF NOT EXISTS last_new_item_at timestamptz;
ALTER TABLE account_endpoints ADD COLUMN IF NOT EXISTS fail_streak integer NOT NULL DEFAULT 0;

UPDATE account_endpoints SET kind = 'blog'
 WHERE kind = 'newsroom' AND url ~* '/(blogs?|insights|stories)/?$';

CREATE TABLE IF NOT EXISTS endpoint_items (
  endpoint_id     uuid NOT NULL REFERENCES account_endpoints(id) ON DELETE CASCADE,
  fp              text NOT NULL,                       -- fingerprint: normalised address + normalised title (job boards: the advert id)
  url             text,
  title           text,
  published_at    timestamptz,                         -- the date the page or feed shows, when it shows one
  first_seen_at   timestamptz NOT NULL DEFAULT now(),
  last_seen_at    timestamptz NOT NULL DEFAULT now(),
  baseline        boolean NOT NULL DEFAULT false,      -- there at the first check: never reported as new
  missed          integer NOT NULL DEFAULT 0,          -- successful checks in a row that did not list it (a careers advert closes after 2)
  document_id     uuid REFERENCES source_documents(id) ON DELETE SET NULL,
  job_posting_id  uuid REFERENCES job_postings(id) ON DELETE SET NULL,
  PRIMARY KEY (endpoint_id, fp)
);
CREATE INDEX IF NOT EXISTS endpoint_items_new_idx ON endpoint_items (endpoint_id, first_seen_at DESC) WHERE NOT baseline;

CREATE TABLE IF NOT EXISTS page_watch_discovery (
  organization_id uuid PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
  discovered_at   timestamptz NOT NULL DEFAULT now(),
  endpoints       integer NOT NULL DEFAULT 0,
  note            text
);

DO $$
BEGIN
  EXECUTE 'ALTER TABLE public.endpoint_items ENABLE ROW LEVEL SECURITY';
  EXECUTE 'ALTER TABLE public.page_watch_discovery ENABLE ROW LEVEL SECURITY';
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    EXECUTE 'REVOKE ALL ON public.endpoint_items FROM anon';
    EXECUTE 'REVOKE ALL ON public.page_watch_discovery FROM anon';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    EXECUTE 'REVOKE ALL ON public.endpoint_items FROM authenticated';
    EXECUTE 'REVOKE ALL ON public.page_watch_discovery FROM authenticated';
  END IF;
END $$;
