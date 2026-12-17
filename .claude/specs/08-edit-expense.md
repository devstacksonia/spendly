# Spec: Edit Expense

## Overview
Let a logged-in user change an expense they already recorded. Until now `/expenses/<id>/edit` is a plain-text placeholder. This step adds a GET route that renders the edit form pre-filled with the expense's current values, and a POST route that validates the changes and updates the row. Only the owner of an expense can view or change it; anyone else gets a 404. Deleting is left for Step 9. This is the second write path for the `expenses` table, following Step 7's add-expense, and it reuses the same validation rules so the two forms behave identically.

## Depends on
- Step 01 — Database setup (`expenses` table, `get_db()`, `init_db()`).
- Step 03 — Login and logout (session holds `user_id`; the route is login-protected).
- Step 04 — Profile page (where edited expenses appear, and the redirect target after a save).
- Step 06 — Profile filters (edited expenses should respect the existing date filters).
- Step 07 — Add expense (shared validation helpers `_parse_amount`, `_validate_expense`, `_parse_date`, the `EXPENSE_CATEGORIES` tuple, and the form layout/CSS to mirror).

## Routes
- `GET /expenses/<int:id>/edit` — render the edit form pre-filled with the expense — logged-in, owner only
- `POST /expenses/<int:id>/edit` — validate and update the expense, then redirect to `profile` — logged-in, owner only

Anonymous requests to either method redirect to `login`, matching `/expenses/add`. A logged-in request for an expense that does not exist, or that belongs to another user, returns `abort(404)`. Returning 404 for both cases avoids revealing which expense ids exist.

## Database changes
No schema changes. The `expenses` table already has every needed column.

Two new helpers in `database/db.py`, both parameterised and taking `db_path=None` like the existing helpers:
- `get_expense_for_user(expense_id, user_id, db_path=None)` — returns the expense row (`id`, `amount`, `category`, `date`, `description`) if it exists and `user_id` owns it, else `None`. The ownership check lives in the SQL `WHERE` clause (`WHERE id = ? AND user_id = ?`).
- `update_expense(expense_id, user_id, amount, category, date, description=None, db_path=None)` — updates the row matching both `id` and `user_id`, commits, and returns the number of rows changed (`cursor.rowcount`). The route treats `0` as not found.

## Templates
- **Create:** `templates/edit_expense.html` — extends `base.html`. Same fields as `add_expense.html` (`amount`, `category` select, `date`, `description`), with values pre-filled from the expense on GET and from the submitted values on a failed POST. Submits to `url_for('edit_expense', id=...)`. Shows flashed errors. Includes a Cancel link back to `url_for('profile')`. Links `add_expense.css` for the form styling, as the add-expense template does.
- **Modify:** `templates/add_expense.html` — only if the implementer chooses to extract a shared form partial into `templates/partials/`. This is optional; duplicating the markup is acceptable for this step.

## Files to change
- `app.py` — replace the placeholder `edit_expense` function with a GET/POST handler that reuses `_parse_amount`, `_parse_date`, `_validate_expense` and `_render_add_expense`-style rendering. Add `methods=["GET", "POST"]` to the route. Do not change `delete_expense`.
- `database/db.py` — add `get_expense_for_user()` and `update_expense()`.

## Files to create
- `templates/edit_expense.html`
- `tests/test_edit_expense.py` — pytest coverage for the behaviours listed in the Definition of done.

## New dependencies
No new dependencies.

## Rules for implementation
- Ownership is enforced in SQL: `get_expense_for_user()` and `update_expense()` both filter on `user_id`. Do not fetch by id first and compare in Python.
- A missing expense and another user's expense both return `abort(404)`. Do not redirect or flash for these cases.
- Reuse the Step 7 validation exactly: `EXPENSE_CATEGORIES` for category, `_parse_amount` for amount (positive, max 2 decimals, finite), `_parse_date` once for the date (not in the future, not before 2000-01-01), and a 200-character limit on description. Do not duplicate these rules in the route.
- Description is optional. Strip whitespace and store `NULL` when empty.
- Validation failures re-render the edit form with a flashed error (`flash(..., "error")`) and keep the submitted values. Do not return raw strings.
- GET pre-fills the form from the stored row. `amount` is shown as stored, without a currency symbol. Dates are shown in `YYYY-MM-DD`.
- If the session's user no longer exists, clear the session and redirect to `login`, the same as `/expenses/add`.
- Route functions only fetch or validate input, call the DB helpers or render, and return. No SQL in `app.py`.
- Parameterised queries only (`?` placeholders). No SQLAlchemy or ORMs.
- Use `abort()` for HTTP errors. Do not return plain error strings.
- Use CSS variables — never hardcode hex values.
- All templates extend `base.html`.
- Use `url_for()` for every internal link, form action and static file.
- Do not change the existing `/expenses/add`, `/profile`, `/analytics`, or filter behaviour.
- Do not implement `/expenses/<id>/delete`.
- Keep the app on port 5001.

## Definition of done
- [ ] Logged-out `GET /expenses/1/edit` redirects to `/login`.
- [ ] Logged-out `POST /expenses/1/edit` redirects to `/login` and changes nothing in the database.
- [ ] Logged-in `GET /expenses/<id>/edit` for the user's own expense renders the form inside the base layout (no plain-text placeholder).
- [ ] The form is pre-filled with the expense's amount, category, date and description.
- [ ] A valid POST updates that one row and redirects to `/profile`.
- [ ] The updated values appear in the profile page's recent transactions list.
- [ ] Summary totals and the category breakdown on `/profile` reflect the change when the date filter covers the expense's date.
- [ ] Logged-in `GET` or `POST` for an expense id that does not exist returns 404.
- [ ] Logged-in `GET` or `POST` for an expense owned by a different user returns 404, and that other user's row is unchanged.
- [ ] An empty or non-positive amount shows an error and changes nothing.
- [ ] An amount with more than 2 decimal places, or a non-numeric amount, shows an error and changes nothing.
- [ ] A category not in the fixed list shows an error and changes nothing.
- [ ] A missing or invalid date shows an error and changes nothing (no HTTP 500).
- [ ] A future date shows an error and changes nothing.
- [ ] A date before 2000-01-01 shows an error and changes nothing.
- [ ] A description longer than 200 characters shows an error and changes nothing.
- [ ] Clearing the description and saving stores `NULL`.
- [ ] Error responses keep the submitted values in the form.
- [ ] A session whose user no longer exists is cleared and redirected to login.
- [ ] `update_expense()` and `get_expense_for_user()` are the only code that touches these rows for edit, and both use parameterised SQL.
- [ ] The add-expense, profile, analytics, login and registration behaviour is unchanged.
- [ ] `pytest` passes for the new tests and for the existing test suite.
