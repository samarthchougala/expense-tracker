# Expense Tracker (Live)

A real-time expense tracker. Changes made in one browser appear instantly in every other open browser, with a live viewer count. It has a FastAPI backend, SQLite storage, and a web app served by the same server.

## Features

- **Real-time sync:** adding, editing, or deleting an expense updates every open window immediately (WebSockets)
- **Live viewer count** and connection status, with automatic reconnection
- Add, edit, search, and delete expenses, grouped by day, with undo
- Categories with icons, and input normalization (`Food` and `food` are the same)
- Monthly budgets per category, with spent, remaining, and percent-used status
- Dashboard: monthly total, daily average, top category, budget left, category donut, 12-month chart
- Spending summaries by month and by category
- CSV export, safe for Excel and Google Sheets
- Validation: positive amounts, no future dates, no blank titles
- Dark mode, currency choice, and keyboard shortcuts (`n` to add, `/` to search)
- Automated tests with Pytest

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000 in two browser windows and add an expense in one. It appears in the other right away.

On Windows, use `py -m` in place of `python -m` if `python` isn't recognized.

## Run the tests

```bash
python -m pytest
```

## API

| Method | Path | Description |
|--------|------|-------------|
| WS | `/ws` | Live updates: presence count and change events |
| POST | `/expenses` | Create an expense |
| GET | `/expenses` | List expenses (`category`, `q`, `start`, `end`, `skip`, `limit`) |
| GET | `/expenses/{id}` | Get one expense |
| PATCH | `/expenses/{id}` | Update fields of an expense |
| DELETE | `/expenses/{id}` | Delete an expense |
| DELETE | `/expenses` | Delete all expenses |
| GET | `/categories` | Default and used categories |
| GET | `/budgets` | List monthly budgets |
| PUT | `/budgets/{category}` | Set a budget for a category |
| DELETE | `/budgets/{category}` | Remove a budget |
| GET | `/summary/budgets?year=&month=` | Budget status for a month |
| GET | `/summary/monthly?year=` | Total spent per month |
| GET | `/summary/category` | Total and count per category |
| GET | `/export.csv` | Download all expenses as CSV |

Interactive docs are at http://127.0.0.1:8000/docs.

## How the real-time part works

When an expense or budget changes, the API sends a short message to every connected browser over a WebSocket. Each browser then reloads its data. The messages carry only the type of change, never the data itself, so the page always shows what the database holds.

## Project structure

```
app/
  main.py        # routes, WebSocket endpoint, static files
  realtime.py    # WebSocket hub: tracks clients and broadcasts changes
  models.py      # Expense and Budget tables
  schemas.py     # request/response models and validation
  database.py    # engine, session, Base
  static/
    index.html   # web app
tests/
  test_expenses.py
```

## Next ideas

- User accounts, so each person sees only their own expenses
- Import from CSV
- Deploy to a server so it can be used from a phone
