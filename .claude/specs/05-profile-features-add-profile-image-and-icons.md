# Spec: Profile Features: Add Profile Image and Icons

## Overview
This step improves the profile page's appearance and usability. Allow logged-in users to upload a profile picture through a modern interface with an image cropping feature. Store the cropped image in the database and display it dynamically instead of the initials avatar, retaining it across sessions and page refreshes.

Add category-specific icons next to expense category names in the category breakdown and recent-expenses table.The category icons are display-only and use the category data already available on the profile page. Also, redesign the existing filter section with a cleaner, more modern UI while preserving its functionality.

## Depends on
- Step 01 — Database setup (`users` table, `init_db()`)
- Step 02 — Registration (users exist)
- Step 03 — Login and logout (`session["user_id"]` identifies the user who uploads)
- Step 04 — Profile page design (`profile.html`, `profile.css`, initials avatar)
- Step 05 — Backend routes for profile page (`/profile` passes `user`, `categories` and `expenses` to the template)

## Routes
- `POST /profile/picture` — accept a single image upload, save it, store its filename on the user row, redirect to `/profile` — logged-in only

No other new routes. `GET /profile` is unchanged apart from the avatar and icon output.

## Database changes
- Add a nullable column to `users`: `profile_image TEXT` (stores the saved filename only, e.g. `3-a1b2c3.png`; `NULL` means use the initials avatar).
- `init_db()` must add the column to an existing database. `CREATE TABLE IF NOT EXISTS` does not change existing tables, so add an idempotent migration: check `PRAGMA table_info(users)` and run `ALTER TABLE users ADD COLUMN profile_image TEXT` only if the column is missing.
- New helper in `database/db.py`: `update_profile_image(user_id, filename)` — parameterised `UPDATE users SET profile_image = ? WHERE id = ?`.
- `get_user_by_id()` must also return `profile_image`.
- No new constraints. No changes to `expenses`.

## Templates
- **Modify:** `templates/profile.html`
  - User card: if `user.profile_image` is set, show `<img>` with `url_for('static', filename='uploads/' ~ user.profile_image)` in place of the initials; otherwise keep the initials avatar.
  - Add a small upload form (`method="post"`, `enctype="multipart/form-data"`, `action="{{ url_for('upload_profile_picture') }}"`, a file input with `accept="image/png,image/jpeg,image/webp"`).
  - Category breakdown rows and recent-expenses category badges: show the category icon before the category name.
- **Modify:** `static/css/profile.css`
  - Styles for the avatar image (round crop, same size as initials avatar), the upload form, and the icon slot. Colours come from existing CSS variables only.
- **Create:** none. Icons are inline SVG, defined in one partial so each one is written once.
  - `templates/partials/category_icon.html` — a macro `category_icon(name)` that outputs the SVG for each of the 7 categories (Food, Transport, Bills, Health, Entertainment, Shopping, Other). Unknown names fall back to the Other icon.

## Files to change
- `app.py` — add `POST /profile/picture` (`upload_profile_picture`); keep it to: check login, read the file, validate it, call the helper, redirect. Validation and saving logic goes in `database/db.py` or a small helper in `app.py` that does no SQL.
- `database/db.py` — add the `profile_image` migration to `init_db()`, add `update_profile_image()`, and add `profile_image` to the `get_user_by_id()` select.
- `templates/profile.html` — avatar image, upload form, category icons.
- `static/css/profile.css` — avatar image and icon styles.
- `tests/test_profile.py` — tests for the upload route and the avatar/icon output.
- `tests/test_db.py` — tests for the migration and `update_profile_image()`.
- `.gitignore` — ignore the uploads directory (`static/uploads/`).

## Files to create
- `templates/partials/category_icon.html` — SVG icon macro for the 7 categories.
- `static/uploads/.gitkeep` — keeps the uploads folder in git; the uploaded files themselves are ignored.

## Upload rules
- Accepted types: PNG, JPEG, WebP only. Check the file extension and the first bytes (magic numbers) — do not trust the browser's `Content-Type`.
- Maximum size: 2 MB. Reject larger files with an error flash, not a 500.
- Saved name: `<user_id>-<random hex>.<ext>` generated with `secrets.token_hex`. Never use the original filename.
- Save into `static/uploads/`. Create the folder if it is missing.
- An invalid or missing file flashes an error and redirects back to `/profile`. Nothing is saved and the DB is not changed.
- Replacing a picture deletes the old file after the new one is saved and the DB update succeeds.

## New dependencies
No new dependencies. Use `werkzeug.utils.secure_filename` only if it is needed; the saved name is generated, so it is not required.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only — never use f-strings in SQL
- Passwords hashed with werkzeug (no auth changes in this step)
- Use CSS variables — never hardcode hex values; no inline `<style>` tags
- All templates extend `base.html`
- Use `url_for()` for every internal link and for static files — never hardcode `/static/...`
- Route functions only fetch or save data, pick the template and render it or redirect; DB logic stays in `database/db.py`
- Use `abort()` for HTTP errors (e.g. 404 for an unknown user), not bare string returns
- Currency stays in ₹ (INR); this step does not change amounts

## Definition of done
- [ ] Opening `/profile` for a user with no picture shows the initials avatar, as before
- [ ] Uploading a PNG, JPEG or WebP under 2 MB as a logged-in user replaces the avatar with the image and redirects to `/profile`
- [ ] Uploading a `.txt` file, or a `.png` extension on non-image bytes, shows an error flash and the avatar does not change
- [ ] Uploading a file over 2 MB shows an error flash and the avatar does not change
- [ ] Uploading a second picture replaces the first and the old file is removed from `static/uploads/`
- [ ] `POST /profile/picture` with no session redirects to `/login`
- [ ] The saved filename is `<user_id>-<hex>.<ext>`; the original filename is not used anywhere
- [ ] Each category in the breakdown and in the recent-expenses table shows its own icon; an unknown category shows the Other icon
- [ ] On an existing database created before this step, starting the app adds `profile_image` without losing data, and running `init_db()` twice does not fail
- [ ] `venv/bin/python -m pytest` passes, including new tests for the upload route, the migration and `update_profile_image()`
- [ ] `static/uploads/` contents are not listed by `git status` after an upload
