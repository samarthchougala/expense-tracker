import csv
import io
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Response, WebSocket, WebSocketDisconnect, status
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import models, schemas
from .database import Base, engine, get_db
from .realtime import hub

STATIC_DIR = Path(__file__).parent / "static"
DEFAULT_CATEGORIES = ["food", "travel", "bills", "shopping", "health", "fun", "other"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title="Expense Tracker API",
    description="Track expenses, set monthly budgets, and see spending update live.",
    version="3.0.0",
    lifespan=lifespan,
)


def get_expense_or_404(expense_id: int, db: Session) -> models.Expense:
    expense = db.get(models.Expense, expense_id)
    if expense is None:
        raise HTTPException(status_code=404, detail="Expense not found")
    return expense


def month_bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    if month == 12:
        return start, date(year + 1, 1, 1)
    return start, date(year, month + 1, 1)


@app.websocket("/ws")
async def live_updates(ws: WebSocket):
    await hub.connect(ws)
    try:
        while True:
            text = await ws.receive_text()
            if text == "ping":
                await ws.send_text("pong")
    except WebSocketDisconnect:
        pass
    finally:
        await hub.disconnect(ws)


@app.post("/expenses", response_model=schemas.ExpenseOut, status_code=status.HTTP_201_CREATED)
def create_expense(payload: schemas.ExpenseCreate, db: Session = Depends(get_db)):
    expense = models.Expense(**payload.model_dump())
    db.add(expense)
    db.commit()
    db.refresh(expense)
    hub.notify("expense", "created")
    return expense


@app.get("/expenses", response_model=list[schemas.ExpenseOut])
def list_expenses(
    category: str | None = None,
    q: str | None = Query(None, max_length=100, description="Search in titles"),
    start: date | None = None,
    end: date | None = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    query = db.query(models.Expense)
    if category:
        query = query.filter(models.Expense.category == category.strip().lower())
    if q:
        query = query.filter(models.Expense.title.ilike(f"%{q.strip()}%"))
    if start:
        query = query.filter(models.Expense.spent_on >= start)
    if end:
        query = query.filter(models.Expense.spent_on <= end)
    return query.order_by(models.Expense.spent_on.desc(), models.Expense.id.desc()).offset(skip).limit(limit).all()


@app.delete("/expenses", status_code=status.HTTP_204_NO_CONTENT)
def clear_expenses(db: Session = Depends(get_db)):
    db.query(models.Expense).delete()
    db.commit()
    hub.notify("expense", "cleared")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get("/expenses/{expense_id}", response_model=schemas.ExpenseOut)
def get_expense(expense_id: int, db: Session = Depends(get_db)):
    return get_expense_or_404(expense_id, db)


@app.patch("/expenses/{expense_id}", response_model=schemas.ExpenseOut)
def update_expense(expense_id: int, payload: schemas.ExpenseUpdate, db: Session = Depends(get_db)):
    expense = get_expense_or_404(expense_id, db)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(expense, field, value)
    db.commit()
    db.refresh(expense)
    hub.notify("expense", "updated")
    return expense


@app.delete("/expenses/{expense_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_expense(expense_id: int, db: Session = Depends(get_db)):
    expense = get_expense_or_404(expense_id, db)
    db.delete(expense)
    db.commit()
    hub.notify("expense", "deleted")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get("/categories")
def list_categories(db: Session = Depends(get_db)):
    used = [c for (c,) in db.query(models.Expense.category).distinct().all()]
    return sorted(set(DEFAULT_CATEGORIES) | set(used))


@app.get("/summary/category")
def summary_by_category(db: Session = Depends(get_db)):
    rows = (
        db.query(
            models.Expense.category,
            func.sum(models.Expense.amount).label("total"),
            func.count(models.Expense.id).label("count"),
        )
        .group_by(models.Expense.category)
        .order_by(models.Expense.category)
        .all()
    )
    return [{"category": c, "total": round(t, 2), "count": n} for c, t, n in rows]


@app.get("/summary/monthly")
def summary_by_month(year: int = Query(..., ge=2000, le=2100), db: Session = Depends(get_db)):
    rows = (
        db.query(models.Expense.spent_on, models.Expense.amount)
        .filter(models.Expense.spent_on >= date(year, 1, 1), models.Expense.spent_on <= date(year, 12, 31))
        .all()
    )
    totals = {m: 0.0 for m in range(1, 13)}
    for spent_on, amount in rows:
        totals[spent_on.month] += amount
    return [{"month": f"{year}-{m:02d}", "total": round(totals[m], 2)} for m in range(1, 13)]


@app.get("/budgets", response_model=list[schemas.BudgetOut])
def list_budgets(db: Session = Depends(get_db)):
    return db.query(models.Budget).order_by(models.Budget.category).all()


@app.put("/budgets/{category}", response_model=schemas.BudgetOut)
def set_budget(category: str, payload: schemas.BudgetIn, db: Session = Depends(get_db)):
    key = category.strip().lower()
    if not key or len(key) > 50:
        raise HTTPException(status_code=422, detail="Invalid category")
    budget = db.get(models.Budget, key)
    if budget is None:
        budget = models.Budget(category=key, amount=payload.amount)
        db.add(budget)
    else:
        budget.amount = payload.amount
    db.commit()
    db.refresh(budget)
    hub.notify("budget", "updated")
    return budget


@app.delete("/budgets/{category}", status_code=status.HTTP_204_NO_CONTENT)
def delete_budget(category: str, db: Session = Depends(get_db)):
    budget = db.get(models.Budget, category.strip().lower())
    if budget is None:
        raise HTTPException(status_code=404, detail="Budget not found")
    db.delete(budget)
    db.commit()
    hub.notify("budget", "deleted")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get("/summary/budgets")
def budget_status(
    year: int = Query(..., ge=2000, le=2100),
    month: int = Query(..., ge=1, le=12),
    db: Session = Depends(get_db),
):
    start, end = month_bounds(year, month)
    spent = dict(
        db.query(models.Expense.category, func.sum(models.Expense.amount))
        .filter(models.Expense.spent_on >= start, models.Expense.spent_on < end)
        .group_by(models.Expense.category)
        .all()
    )
    budgets = {b.category: b.amount for b in db.query(models.Budget).all()}

    rows = []
    for category in sorted(set(budgets) | set(spent)):
        s = round(spent.get(category, 0.0), 2)
        b = budgets.get(category)
        rows.append({
            "category": category,
            "budget": b,
            "spent": s,
            "remaining": None if b is None else round(b - s, 2),
            "percent_used": round(s / b * 100, 1) if b else None,
        })
    return rows


def _csv_safe(value) -> str:
    text = str(value)
    # Stop spreadsheet apps from running a title like =HYPERLINK(...) as a formula.
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


@app.get("/export.csv")
def export_csv(db: Session = Depends(get_db)):
    rows = db.query(models.Expense).order_by(models.Expense.spent_on, models.Expense.id).all()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["id", "spent_on", "title", "category", "amount"])
    for e in rows:
        writer.writerow([e.id, e.spent_on.isoformat(), _csv_safe(e.title), _csv_safe(e.category), e.amount])
    return Response(
        buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="expenses.csv"'},
    )


app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
