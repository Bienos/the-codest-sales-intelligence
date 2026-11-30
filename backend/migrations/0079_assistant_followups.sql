-- The assistant ends an answer with up to three follow-up questions the person can ask next (ri/assistant/chat.py); they are kept with the
-- answer so a reopened conversation still offers them. Additive and safe to re-run.
ALTER TABLE assistant_messages ADD COLUMN IF NOT EXISTS followups text[] NOT NULL DEFAULT '{}';
