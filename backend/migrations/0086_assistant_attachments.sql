-- A question to the assistant can carry files: screenshots, photos (a business card, a whiteboard), PDFs (a tender, a proposal) or text
-- files. Only what the files were (name, type, size) is kept with the message; the files themselves go to the model once and are never
-- stored. Additive, a constant default (no table rewrite), safe to re-run; reversible by dropping the column.
ALTER TABLE assistant_messages ADD COLUMN IF NOT EXISTS attachments jsonb NOT NULL DEFAULT '[]';
