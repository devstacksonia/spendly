# Spec: Improve Profile Page Filters

## Overview
Improve the existing profile page filters without changing their core functionality. Fix the Apply button, ensure all date presets work correctly, add validation alerts, introduce a Clear button, and add an **All** option to display every expense regardless of date.

## Expected Behaviour

### 1. Apply Button
- Apply the selected From/To date range and refresh the profile data.
- If the user clicks Apply without selecting either date, show an alert: **"Please select a date range before applying filters."**
- Validate date ranges and prevent invalid submissions.
- Preserve existing date input validation.

### 2. Date Presets
Ensure all preset filters work correctly and automatically populate the date inputs before applying:

- **All:** Display all expenses without date restrictions.
- **This Month:** From the first day of the current month to today.
- **Last 30 Days:** From today minus 29 days to today.
- **This Year:** From January 1 of the current year to today.

The selected preset must be visibly highlighted.

### 3. Clear Button
- Add a clearly visible Clear button.
- Clear both date inputs and remove the active preset.
- Reset the profile data to show all expenses.
- Return the filter to its default All state.

### 4. Dynamic Updates
The selected date range must correctly update:
- Summary statistics.
- Category breakdown.
- Recent transactions.

Display readable dates in the filter summary instead of raw ISO dates.

## Dependencies
- Step 01 — Database setup.
- Step 02 — Registration.
- Step 03 — Login and logout.
- Step 04 — Profile page design.
- Step 05 — Profile features and existing date filter implementation.

## Files to Modify
- `app.py` — Handle date parameters and determine the active preset.
- `templates/partials/date_filter.html` — Update filter controls, Apply, Clear and All options.
- `templates/profile.html` — Pass the active preset to the filter partial.
- `static/js/profile_filter.js` — Fix Apply, preset selection, validation alerts and Clear behaviour.
- `static/css/profile_filter.css` — Improve filter styling using existing CSS variables.
- `tests/test_profile_filter.py` — Add tests for all filter behaviours.

## Implementation Rules
- Preserve existing functionality and database logic.
- Keep query parameters `date_from` and `date_to` unchanged.
- Use parameterised SQL queries.
- Do not introduce new dependencies.
- Use CSS variables; do not hardcode hex colours.
- Use `url_for()` for internal links and static files.
- Invalid dates must not cause HTTP 500 errors.
- Do not modify unrelated profile functionality.

## Definition of Done
- [ ] Apply works with valid date selections.
- [ ] Clicking Apply with no dates displays the validation alert.
- [ ] This Month works correctly.
- [ ] Last 30 Days works correctly.
- [ ] This Year works correctly.
- [ ] All displays every expense without date restrictions.
- [ ] Clear resets the filters and displays all expenses.
- [ ] Active presets are visually highlighted.
- [ ] Filter summary displays readable dates.
- [ ] Statistics, category breakdown and recent transactions update according to the selected range.
- [ ] Invalid and reversed date ranges are handled safely.
- [ ] Existing profile functionality remains unchanged.
- [ ] All relevant pytest tests pass.