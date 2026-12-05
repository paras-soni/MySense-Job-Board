# Job Sheets: Phases 1-3 (foundation, upload engine, search & export)

Django + PostgreSQL. Phase 1: login, roles, users, portals, header mappings, statuses.
Phase 2: Sheets screen, upload / edit (replace) / delete, admin lock, activity log.
Phase 3: Search page with filters, field chooser, sorting, extra-columns toggle, CSV/Excel export.

## Run locally
```bash
python -m venv venv && source venv/bin/activate     # Windows: venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser                      # first admin: email, name, password
python manage.py runserver
```
Open http://127.0.0.1:8000/ and log in. Admin area: http://127.0.0.1:8000/admin/

Without `DATABASE_URL`, SQLite is used locally. In production set:

| Variable | Value |
|---|---|
| `DATABASE_URL` | `postgres://user:pass@host:5432/dbname` |
| `SECRET_KEY` | long random string |
| `DEBUG` | `0` |
| `ALLOWED_HOSTS` | your domain, comma-separated |
| `CSRF_TRUSTED_ORIGINS` | `https://your-domain` |

Deploy (Render/Railway): build `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate`, start `gunicorn jobsheets.wsgi`.

## Admin setup (in /admin/)
1. **Portals:** add each portal and list its mappings inline (sheet column heading → standard field). A portal can only be active if a column is mapped to Job ID; otherwise it saves as inactive. Only active portals appear on the Sheets screen.
2. **Users:** add users (name, email, role, password). Deactivate instead of deleting. Only admins reset passwords (open the user, use the password form link).
3. **Statuses:** Open, Filled, On Hold, Closed, Pending are pre-loaded; they feed the Status filter on the Search page (values found in uploaded sheets but not in this list are added to the filter automatically).
4. **Default result fields:** choose which columns the Search page shows by default (all nine to start).
5. **Activity log:** read-only list of who uploaded, replaced or deleted what, and when. Kept permanently.

## Daily flow
1. Admin opens **Sheets** and deletes the old sheets (per portal, or **Delete all sheets**, which also requires typing `DELETE`).
2. Users click **Upload** on an empty portal, pick an `.xlsx`, review the preview, and confirm in the pop-up.
3. A portal with a sheet shows **Edit** (replace). Any user (or admin) can replace any sheet, including one uploaded by an admin. Replacing permanently deletes the old sheet and its jobs.

## Search & export (everyone)
- **Search** in the top menu searches the current sheets of all *active* portals together (deactivating a portal hides its jobs from search).
- Filters (combined with AND): job ID (**exact**; paste several separated by commas or spaces), job title, specialty, degree, city, state (case-insensitive "contains"), bill rate min/max, status and portal (multi-select, case-insensitive).
- **Fields to show:** tick the columns you want. Your choice is remembered for your browser session; otherwise the admin default is used.
- **Show extra columns** (off by default) adds the unmapped columns from the uploaded sheets after the chosen fields. Portals without a given column show `-`.
- Click a column heading to sort (job IDs sort numerically; empty bill rates always last). 50 rows per page.
- **Export CSV / Export Excel** download *all* filtered rows (not just the page) with the same fields, order, sort and extra columns. Text that starts with `=`, `+`, `-` or `@` is neutralised so spreadsheet apps never run it as a formula. In Excel the bill rate is a real number.

## Import rules
- `.xlsx`, first sheet, headers in row 1; columns can be in any order (case and extra spaces ignored).
- File is rejected only if the Job ID column is missing. Other mapped columns that are missing import as `-`.
- Blank cells show `-`. Bill rate accepts `55`, `55.5`, `$55`, `1,200`; anything else shows `-`. Shown as a plain number.
- Rows with no Job ID are skipped. Duplicate Job IDs: first row kept, later ones skipped. Both counts appear in the preview.
- Unmapped columns are stored as extra data (shown via the "Show extra columns" toggle in Phase 3).
- The original .xlsx file is not stored, only the parsed jobs and the file name.
- Everything is all-or-nothing: if an import fails, the old sheet stays untouched and the user can retry.
- Unconfirmed previews are discarded after 24 hours.

## Tests
```bash
python manage.py test
```
