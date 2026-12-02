# RB-backup: database backups and restoring one

## What runs

`.github/workflows/backup.yml` runs every night at 02:23 UTC. You can also start it from the Actions tab with "Run workflow". Each run:

1. **Dumps** the production database's `public` schema with `pg_dump` 17. This is every table the app owns; Supabase's own schemas are not included.
2. **Restores** the dump into a throw-away PostgreSQL 17 and checks it. The run fails if any of these don't hold:
   - every table came back;
   - 14 key tables have the same row counts as production, within 5 % or 50 rows;
   - the audit log is still append-only.
3. **Encrypts** the dump with the team's public GPG key, deletes the unencrypted copy, and keeps the encrypted file as a workflow artifact. Artifacts are kept for 7 days by default; set the `BACKUP_RETENTION_DAYS` variable to change that.

A backup that cannot be restored never counts as a backup: if the check fails, the run goes red and nothing is kept.

Supabase's own daily backups or point-in-time recovery, depending on the plan (Dashboard > Database > Backups), are a second, independent copy. This workflow covers losing the Supabase project itself, or a backup that turns out to be unusable.

## Set up once

1. **Make a key pair** on a trusted machine. The private key never goes to GitHub or Render.
   ```bash
   gpg --quick-generate-key "RI backups <ops@thecodest.co>" rsa4096 encrypt never
   gpg --armor --export "RI backups"              # -> secret BACKUP_GPG_PUBLIC_KEY
   gpg --armor --export-secret-keys "RI backups"  # -> the password manager, with its passphrase
   ```
2. **Add the repository secrets:**
   - `BACKUP_GPG_PUBLIC_KEY`: the armoured public key from step 1.
   - `BACKUP_DATABASE_URL`: the same Supabase session-pooler connection string as `DATABASE_URL` on Render. Every table has row-level security, so a narrower role without BYPASSRLS would dump empty tables.
3. **Keep `RI_VAULT_KEY` somewhere safe as well**, in the same password manager. People's own credentials (Gmail, Lemlist, their Anthropic key) are sealed with it. A restored database without that key still works, but everyone has to connect those accounts again.
4. **Run the workflow once by hand** (Actions > backup > Run workflow) and check that it goes green.

## Restore

```bash
gh run download <run-id> -n db-backup-<stamp>      # or download the artifact from the run page
sha256sum -c ri-<stamp>.dump.gpg.sha256
gpg --output ri.dump --decrypt ri-<stamp>.dump.gpg   # needs the private key
# into an empty database (never over a live one):
psql "$TARGET" -c 'DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA IF NOT EXISTS extensions;
  CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA extensions; CREATE EXTENSION IF NOT EXISTS pgcrypto SCHEMA extensions;'
pg_restore --no-owner --no-privileges --exit-on-error -d "$TARGET" ri.dump
```

On a new Supabase project, `extensions` already exists and is on the search path. On plain PostgreSQL, also run:

```sql
ALTER DATABASE <db> SET search_path = "$user", public, extensions;
```

Then point `DATABASE_URL` on Render at the new database and deploy. `python -m ri.cli migrate` finds every migration already applied.

`deploy/backup.sh` and `deploy/restore_drill.sh` still work for a backup taken by hand.
