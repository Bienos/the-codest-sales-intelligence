-- "Send from my Gmail": a separate Google connection with only the gmail.send scope, used to send the person's own daily brief over the
-- Gmail API (HTTPS) instead of SMTP. Nothing is stored from it but the sealed token.
ALTER TABLE user_connections DROP CONSTRAINT IF EXISTS user_connections_provider_check;
ALTER TABLE user_connections ADD CONSTRAINT user_connections_provider_check CHECK (provider IN ('gmail', 'lemlist', 'bluedot', 'gcal', 'gmail_send'));
