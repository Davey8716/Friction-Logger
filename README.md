# Friction Logger

A small PySide6 desktop app for keeping everyday annoyances in one place.
Write an entry, click **Add entry**, and browse it later using the calendar.
Entries have automatic local date/time stamps and appear newest first.
Times use a 12-hour clock with AM/PM.
The calendar beside the input field starts on today and shows today's entries. Select
a day to view its entries, or click **Show all dates** to view the entire log.
Click **Go to today** to jump back to the current month and day and view today's entries.
Use the matching month and year dropdowns in the calendar header to jump directly to another month or year.
Browsing away from the selected day's month clears the list until you choose a
day in that month. **Show all dates** keeps the full log visible while browsing.
Below the calendar buttons, all 12 months of the displayed year have entry counts,
along with the year's total. These include entries hidden by the selected-day filter.
Click an underlined month with entries to jump the calendar to that month in the
listed year. Empty months stay grey and cannot be clicked.
New entries always use the current date/time and return the view to today.
Select an entry to edit or delete it; double-click also opens the editor.
Editing preserves its original timestamp. Deleting requires confirmation.
**Delete all** removes every saved entry, including entries hidden by date,
after confirmation.

## Run on Windows

Requires Python 3.10 or newer.

```powershell
python -m pip install -r requirements.txt
python main.py
```

Use **Enter** to add an entry and **Shift+Enter** for a new line.

## Your data

Entries are saved immediately in a plain UTF-8 JSON file:

```text
%LOCALAPPDATA%\PC Friction Logger\friction entries.json
```

The data folder keeps its original name so existing entries remain available.
An existing `entries.json` is automatically renamed on startup if the new file
does not already exist.
Click **Open data folder** in the top-right corner to open it in your file manager.
When using `--data-file`, this opens the folder containing that file instead.

The app creates the folder automatically on the first save. Each entry contains
`id`, `text`, and `created_at` (an ISO timestamp with a timezone).
There is no database, account, or cloud connection.
Close the app before manually editing, copying, or restoring this file. Run one
instance at a time. Copy the file somewhere safe to back up your entries.
Saves replace the file atomically. An unreadable or malformed file is reported
at startup and left untouched.

## Code structure

- `main.py`: entry point, command-line options, and application startup.
- `main_window.py`: main window, entry actions, and calendar filtering/summary.
- `entry_calendar.py`: calendar navigation and date highlighting.
- `entry_editor.py`: entry input and keyboard handling.
- `dialogs.py`: saved-entry edit dialog.
- `storage.py`: entry model and local JSON persistence.

## Verify

```powershell
python -m unittest discover -s tests -v
```

Tests use temporary JSON files and an offscreen Qt window; they do not touch
your saved entries.
