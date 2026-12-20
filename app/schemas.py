from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _clean_category(value: str) -> str:
    value = value.strip().lower()
    if not value:
        raise ValueError("category cannot be blank")
    return value


class ExpenseCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    amount: float = Field(gt=0)
    category: str = Field(min_length=1, max_length=50)
    spent_on: date

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("title cannot be blank")
        return value

    @field_validator("category")
    @classmethod
    def clean_category(cls, value: str) -> str:
        return _clean_category(value)

    @field_validator("spent_on")
    @classmethod
    def not_in_future(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("spent_on cannot be in the future")
        return value


class ExpenseUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=100)
    amount: float | None = Field(default=None, gt=0)
    category: str | None = Field(default=None, min_length=1, max_length=50)
    spent_on: date | None = None

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("title cannot be blank")
        return value

    @field_validator("category")
    @classmethod
    def clean_category(cls, value: str | None) -> str | None:
        return None if value is None else _clean_category(value)

    @field_validator("spent_on")
    @classmethod
    def not_in_future(cls, value: date | None) -> date | None:
        if value is not None and value > date.today():
            raise ValueError("spent_on cannot be in the future")
        return value


class ExpenseOut(BaseModel):
    id: int
    title: str
    amount: float
    category: str
    spent_on: date

    model_config = ConfigDict(from_attributes=True)


class BudgetIn(BaseModel):
    amount: float = Field(ge=0)


class BudgetOut(BaseModel):
    category: str
    amount: float

    model_config = ConfigDict(from_attributes=True)
