-- Finding the earlier copy of an article (ri.events.origin.assign_origin) without reading every grouped document of the window.
--
-- Until now each new article's full text was compared with pg_trgm's similarity() against every grouped document of four weeks: about 3,200
-- rows, the new text re-read for each, no index possible (1,337 calls at 1.8 s on average, 6.8 s for a 20,000-character article, Dec 2026).
-- And it found almost nothing by text: a licence-restricted article's text is deleted once its events are read, so the earlier copies were
-- down to their titles (none of the 3,177 grouped documents still had text or an excerpt).
--
-- Each article now keeps a fingerprint of its text, taken before the text is deleted: 128 MinHash values (estimates how much two texts share)
-- and 32 band keys (two texts sharing at least half their wording share a band key with ~95 % probability). The fingerprint is numbers only;
-- the text cannot be rebuilt from it. The candidates are the window's grouped documents with the same title or a shared band key: an array
-- overlap costs next to nothing, so the check is a few milliseconds (3,200 grouped documents: 2.8 ms; 33,000 over a year: 4 ms, using the
-- index below to read only the four-week window).
ALTER TABLE source_documents ADD COLUMN IF NOT EXISTS text_minhash integer[];
ALTER TABLE source_documents ADD COLUMN IF NOT EXISTS text_bands bigint[];

CREATE INDEX IF NOT EXISTS source_documents_grouped_at_idx ON source_documents ((coalesce(published_at, fetched_at)))
  WHERE independent_origin_group IS NOT NULL;
