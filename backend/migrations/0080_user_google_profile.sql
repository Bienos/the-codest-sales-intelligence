-- The person's own name and profile picture from their Google account, saved each time they sign in with Google, so the account row at the
-- foot of the sidebar shows who is signed in (name, photo, role) instead of a bare email address. The name goes into users.display_name.
-- Only the address of the picture is kept (Google serves it), never the image itself; when it no longer loads the app shows initials.
ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar_url text;
