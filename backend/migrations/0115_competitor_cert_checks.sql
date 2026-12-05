-- Competitor tracker: a person's check of a firm's certificate in the public register (IAF CertSearch for ISO 27001 and ISO 22301,
-- the IASME register for Cyber Essentials), so the bank due-diligence view can tell a verified certificate from a claim on the firm's
-- own pages (docs/competitor-tab-research-2026-12-05.md, gap 1). One row per firm and standard; a new check replaces the old one.
SET LOCAL lock_timeout = '15s';

CREATE TABLE IF NOT EXISTS competitor_cert_checks (
    competitor_key text NOT NULL REFERENCES competitors(key) ON DELETE CASCADE,
    standard text NOT NULL CHECK (standard IN ('iso27001', 'soc2', 'iso22301', 'cyber', 'dora')),
    status text NOT NULL CHECK (status IN ('valid', 'not_found', 'expired')),
    cert_no text CHECK (cert_no IS NULL OR length(cert_no) <= 80),
    cert_body text CHECK (cert_body IS NULL OR length(cert_body) <= 120),
    expires_on date,
    note text CHECK (note IS NULL OR length(note) <= 300),
    checked_on date NOT NULL DEFAULT current_date,
    checked_by text NOT NULL,
    PRIMARY KEY (competitor_key, standard)
);
