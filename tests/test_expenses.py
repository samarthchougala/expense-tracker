from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import pytest

from app import models  # noqa: F401  (registers the table)
from app.database import Base, get_db
from app.main import app

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


def make_expense(**overrides):
    data = {
        "title": "Lunch",
        "amount": 150.0,
        "category": "food",
        "spent_on": "2026-03-10",
    }
    data.update(overrides)
    return client.post("/expenses", json=data)


def test_create_and_get_expense():
    response = make_expense()
    assert response.status_code == 201
    expense_id = response.json()["id"]

    response = client.get(f"/expenses/{expense_id}")
    assert response.status_code == 200
    assert response.json()["title"] == "Lunch"


def test_list_filters_by_category():
    make_expense(category="food")
    make_expense(category="travel", title="Bus")
    response = client.get("/expenses", params={"category": "travel"})
    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["category"] == "travel"


def test_update_expense():
    expense_id = make_expense().json()["id"]
    response = client.patch(f"/expenses/{expense_id}", json={"amount": 200})
    assert response.status_code == 200
    assert response.json()["amount"] == 200
    assert response.json()["title"] == "Lunch"


def test_delete_expense():
    expense_id = make_expense().json()["id"]
    assert client.delete(f"/expenses/{expense_id}").status_code == 204
    assert client.get(f"/expenses/{expense_id}").status_code == 404


def test_invalid_amount_is_rejected():
    response = make_expense(amount=-5)
    assert response.status_code == 422


def test_missing_expense_returns_404():
    assert client.get("/expenses/999").status_code == 404


def test_monthly_summary():
    make_expense(amount=100, spent_on="2026-03-01")
    make_expense(amount=50, spent_on="2026-03-20")
    make_expense(amount=75, spent_on="2026-07-04")
    response = client.get("/summary/monthly", params={"year": 2026})
    assert response.status_code == 200
    totals = {row["month"]: row["total"] for row in response.json()}
    assert totals["2026-03"] == 150
    assert totals["2026-07"] == 75
    assert totals["2026-01"] == 0


def test_category_summary():
    make_expense(amount=100, category="food")
    make_expense(amount=50, category="food")
    make_expense(amount=30, category="travel")
    response = client.get("/summary/category")
    rows = {row["category"]: row for row in response.json()}
    assert rows["food"] == {"category": "food", "total": 150, "count": 2}
    assert rows["travel"]["count"] == 1


def test_category_is_normalized():
    assert make_expense(category="  Food ").json()["category"] == "food"


def test_future_date_is_rejected():
    assert make_expense(spent_on="2999-01-01").status_code == 422


def test_blank_title_is_rejected():
    assert make_expense(title="   ").status_code == 422


def test_budget_crud_and_status():
    make_expense(amount=400, category="food", spent_on="2026-03-05")
    make_expense(amount=100, category="travel", spent_on="2026-03-06")
    assert client.put("/budgets/food", json={"amount": 500}).status_code == 200
    rows = client.get("/summary/budgets", params={"year": 2026, "month": 3}).json()
    food = next(r for r in rows if r["category"] == "food")
    assert food["spent"] == 400
    assert food["remaining"] == 100
    assert food["percent_used"] == 80.0
    travel = next(r for r in rows if r["category"] == "travel")
    assert travel["budget"] is None
    assert client.get("/budgets").json() == [{"category": "food", "amount": 500}]
    assert client.delete("/budgets/food").status_code == 204
    assert client.get("/budgets").json() == []


def test_export_csv_escapes_formulas():
    make_expense(title="Lunch, big", amount=150, spent_on="2026-03-10")
    make_expense(title="=1+1", amount=5, spent_on="2026-03-11")
    response = client.get("/export.csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.text.splitlines()[0] == "id,spent_on,title,category,amount"
    assert "Lunch, big" in response.text
    assert "'=1+1" in response.text


def test_categories_include_defaults_and_used():
    make_expense(category="coffee")
    categories = client.get("/categories").json()
    assert "food" in categories and "coffee" in categories


def test_frontend_is_served():
    response = client.get("/")
    assert response.status_code == 200
    assert "Expense Tracker" in response.text


def test_websocket_presence_and_ping():
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "presence"
        ws.send_text("ping")
        assert ws.receive_text() == "pong"


def test_clear_all_expenses():
    make_expense()
    make_expense(title="Bus", category="travel")
    assert client.delete("/expenses").status_code == 204
    assert client.get("/expenses").json() == []


def test_date_range_filter():
    make_expense(spent_on="2026-03-10")
    make_expense(spent_on="2026-04-10")
    rows = client.get("/expenses", params={"start": "2026-03-01", "end": "2026-03-31"}).json()
    assert len(rows) == 1
    assert rows[0]["spent_on"] == "2026-03-10"
