# MySense: job sheet upload, search and export

Django + PostgreSQL. Phase 1: login, roles, users, portals, header mappings, statuses.
Phase 2: Sheets screen, upload / edit (replace) / delete, activity log.
Phase 3: Search page with filters, field chooser, sorting, extra-columns toggle, CSV/Excel export.

## Run on your local network (Windows, SQLite)

One PC is the server. Data stays in `db.sqlite3` on it. Other PCs only need a browser.

First time, in PowerShell:
```powershell
cd D:\jobsheets_app
venv\Scripts\python -m pip install -r requirements.txt
venv\Scripts\python setup_lan.py 192.168.29.88
```
Then right-click `allow_firewall.bat` > **Run as administrator** (once).

Start: double-click `start_server.bat` and keep the window open.
Everyone opens `http://192.168.29.88:8000/` (admin: `/admin/`).

**Do not use `runserver` for others.** It is for development only.

### If the IP changes
```powershell
venv\Scripts\python setup_lan.py NEW.IP.ADDRESS
```
Restart the server and give users the new address. A DHCP reservation on the router stops the IP changing.

### After updating the code
Back up first (`venv\Scripts\python backup.py`): updates can change the database.
Run `setup_lan.py` again (no IP needed), then restart the server. This also collects the style, script and font files from `static\` (Inter font, licence in `static/fonts/LICENSE.txt`).

### Start automatically at log on
```powershell
schtasks /Create /TN "JobSheets Server" /TR "D:\jobsheets_app\start_server.bat" /SC ONLOGON
```
Also set Windows to never sleep (Settings > System > Power).

### Backups
`venv\Scripts\python backup.py` writes a copy to `backups\` and keeps the last 14.
It is safe while the server runs. To run it daily at 18:00 (the PC must be on):
```powershell
schtasks /Create /TN "JobSheets Backup" /TR "D:\jobsheets_app\venv\Scripts\python.exe D:\jobsheets_app\backup.py" /SC DAILY /ST 18:00
```
To keep copies on another drive, add `BACKUP_DIR=E:\jobsheets_backups` to `.env`.
To restore: stop the server, delete `db.sqlite3-wal` and `db.sqlite3-shm` if present, copy a backup over `db.sqlite3`, start again.

### Troubleshooting
| Problem | Check |
|---|---|
| Other PCs cannot open the page | Server window is running; firewall script was run; same network; `ping 192.168.29.88`; no "Block" rule for Python in Windows Firewall inbound rules |
| "Bad Request (400)" | The address typed is not in `ALLOWED_HOSTS` in `.env` |
| "Server Error (500)" | See `logs\errors.log` |
| Page has no styling | Run `setup_lan.py` again |

Traffic is plain `http://`, so use it only on a trusted network.

## Admin setup (Manage pages)
Admins see three categories in the sidebar: **General** (Overview, Users), **Portals** (Portals, Portal Mapping, Statuses) and **System** (Default columns, Activity log). The old Django admin is still at `/admin/` as a backup.

- **Portal Mapping:** the mapping options portals can use. Add your own (it becomes a Search and export column) and reorder them.
- **Add all mappings** on a portal fills every option in that order; reorder, edit headings or remove rows before saving.

1. **Portals:** add a portal, use **Add all mappings** (or keep only the rows you need) and match each heading to the portal's sheet. A portal can only be active if a column is mapped to Job ID; otherwise it saves as inactive. Portals are deactivated, not deleted. Mapping changes apply to the next upload.
2. **Users:** add, edit and reset passwords. Deactivate instead of deleting. You cannot deactivate or demote your own account.
3. **Statuses:** Open, Filled, On Hold, Closed, Pending are pre-loaded; they feed the Status filter on Search (values found in uploaded sheets are added automatically).
4. **Default columns:** which columns Search shows by default.
5. **Activity log:** read-only, filter by user, action, portal and date. Kept permanently.

## Daily flow
1. Admin opens **Sheets** and deletes the old sheets (per portal, or **Delete all sheets**, which also requires typing `DELETE`).
2. Users click **Upload** on an empty portal, pick an `.xlsx`, review the preview, and confirm in the pop-up.
3. A portal with a sheet shows **Edit** (replace). Any user can replace any sheet. Replacing permanently deletes the old sheet and its jobs. Only one upload is saved at a time; a second one made at the same moment gets a pop-up with **Retry**.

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
