# Spec: Add Expense

## Overview
Let a logged-in user record a new expense through a form. Until now `/expenses/add` is a plain-text placeholder, and the profile page only shows seeded demo data. This step adds the first write path for the `expenses` table: a GET route that renders the form and a POST route that validates the input, stores the expense for the current user, and sends them back to the profile page. Editing and deleting are left for Steps 8 and 9.

## Depends on
- Step 01 — Database setup (`users` and `expenses` tables, `get_db()`, `init_db()`).
- Step 02 — Registration (users exist to own expenses).
- Step 03 — Login and logout (session holds `user_id`; the route is login-protected).
- Step 04 — Profile page (the destination after a successful add, and where new expenses appear).
- Step 06 — Profile filters (new expenses should show up under the existing date filters).

## Routes
- `GET /expenses/add` — render the add-expense form — logged-in
- `POST /expenses/add` — validate and save a new expense for the session user, then redirect to `profile` — logged-in

Anonymous requests to either method redirect to `login`, matching the pattern used by `/profile` and `/analytics`.

## Database changes
No schema changes. The existing `expenses` table already has every needed column: `user_id`, `amount` (REAL), `category` (TEXT), `date` (TEXT, ISO `YYYY-MM-DD`), `description` (TEXT, nullable), `created_at`.

One new helper in `database/db.py`:
- `create_expense(user_id, amount, category, date, description=None, db_path=None)` — inserts one row with a parameterised `INSERT`, commits, and returns the new expense id.

## Templates
- **Create:** `templates/add_expense.html` — extends `base.html`. Contains a form with `amount`, `category` (select), `date` (date input, defaults to today), and `description` (optional text). Shows flashed errors. Uses `url_for()` for the form action and links.
- **Modify:** `templates/base.html` — add an "Add Expense" link to the logged-in nav, between Analytics and Sign out, using `url_for('add_expense')`. The profile page already lists expenses, so it needs no change to show new rows.

## Files to change
- `app.py` — replace the placeholder `add_expense` function with a GET/POST handler. Add a validation helper `_validate_expense(amount, category, iso_date, description)` that takes values the route has already parsed and returns an error string or `None`, mirroring `_validate_registration`. Also set `SESSION_COOKIE_HTTPONLY` and `SESSION_COOKIE_SAMESITE = "Lax"`.
- `database/db.py` — add `create_expense()` and the fixed `EXPENSE_CATEGORIES` tuple.
- `templates/base.html` — add the logged-in nav link to `add_expense`.

## Files to create
- `templates/add_expense.html`
- `static/css/add_expense.css` — form styling, using CSS variables only. Linked from the template only, not from `base.html`.
- `tests/test_add_expense.py` — pytest coverage for the behaviours listed in the Definition of done.

## New dependencies
No new dependencies.

## Rules for implementation
- Categories are a fixed list defined once as `EXPENSE_CATEGORIES` in `database/db.py` and imported by `app.py`: `Food`, `Bills`, `Transport`, `Shopping`, `Health`, `Entertainment`, `Other`. Reject any other value.
- `amount` must parse as a number, be greater than 0, and have at most 2 decimal places. Reject non-numeric, zero, negative, or `NaN`/`inf` values.
- `date` must be a valid ISO date (`YYYY-MM-DD`), must not be in the future, and must not be before 2000-01-01. Parse with the existing `_parse_date()` helper, once, in the route.
- `description` is optional. Strip whitespace, store `NULL` when empty, and reject values longer than 200 characters.
- Validation failures re-render the form with a flashed error (`flash(..., "error")`) and keep the submitted values. Do not return raw strings.
- If the session's user no longer exists, clear the session and redirect to `login`, rather than returning 404. This avoids a dead end where the nav still shows the link.
- Use `abort()` for other HTTP errors. Do not return plain error strings.
- Route functions only fetch or validate input, call `create_expense()` or render, and return. No SQL in `app.py`.
- Parameterised queries only (`?` placeholders). No SQLAlchemy or ORMs.
- Passwords hashed with werkzeug. Not applicable to this step, but do not change the existing hashing code.
- Use CSS variables — never hardcode hex values.
- All templates extend `base.html`.
- Use `url_for()` for every internal link and static file.
- Do not change the existing `/profile`, `/analytics`, or filter behaviour.
- Do not implement `/expenses/<id>/edit` or `/expenses/<id>/delete`.
- Keep the app on port 5001.

## Definition of done
- [ ] Logged-out `GET /expenses/add` redirects to `/login`.
- [ ] Logged-out `POST /expenses/add` redirects to `/login` and writes nothing to the database.
- [ ] Logged-in `GET /expenses/add` renders the form inside the base layout (no plain-text placeholder).
- [ ] The date field defaults to today's date.
- [ ] A valid submission (amount, category, past or today's date, optional description) saves one row for the logged-in user and redirects to `/profile`.
- [ ] The new expense appears in the profile page's recent transactions list.
- [ ] Summary totals and the category breakdown on `/profile` include the new expense when the date filter covers its date.
- [ ] An empty or non-positive amount shows an error and saves nothing.
- [ ] An amount with more than 2 decimal places, or a non-numeric amount, shows an error and saves nothing.
- [ ] A category not in the fixed list shows an error and saves nothing.
- [ ] A missing date or an invalid date string shows an error and saves nothing (no HTTP 500).
- [ ] A future date shows an error and saves nothing.
- [ ] A date before 2000-01-01 shows an error and saves nothing.
- [ ] A session whose user no longer exists is cleared and redirected to login.
- [ ] The session cookie is HTTP-only and uses SameSite=Lax.
- [ ] A description longer than 200 characters shows an error and saves nothing.
- [ ] Leaving description blank stores `NULL`.
- [ ] Error responses keep the entered values in the form.
- [ ] `create_expense()` is the only code that writes to `expenses`, and it uses parameterised SQL.
- [ ] Existing profile, analytics, login and registration behaviour is unchanged.
- [ ] The navbar shows an "Add Expense" link when logged in, and it is absent when logged out.
- [ ] `pytest` passes for the new tests and for the existing test suite.
