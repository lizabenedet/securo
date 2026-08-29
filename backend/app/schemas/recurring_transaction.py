import uuid
from datetime import date as _Date
from decimal import Decimal
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.money import bounded_money
from app.schemas.transaction_category_line import (
    TransactionCategoryLineRead,
    TransactionCategoryLinesInput,
)

WeekendAdjustment = Literal["none", "previous_friday", "next_monday"]
RecurringFrequency = Literal["weekly", "biweekly", "monthly", "quarterly", "semiannual", "yearly"]
DayOfMonth = Annotated[int, Field(ge=1, le=31)]


class RecurringTransactionCreate(BaseModel):
    description: str
    amount: Decimal
    currency: str = "USD"
    type: str  # debit, credit
    frequency: str  # weekly, biweekly, monthly, quarterly, semiannual, yearly
    weekend_adjustment: WeekendAdjustment = "none"
    day_of_month: Optional[DayOfMonth] = None
    start_date: _Date
    end_date: Optional[_Date] = None
    account_id: uuid.UUID
    category_id: Optional[uuid.UUID] = None
    skip_first: bool = False  # Set true when first occurrence already created as a transaction
    auto_generate: bool = True  # Materialize occurrences; when false, wait for the real charge
    # The existing transaction this bill is made from. It is linked to the new
    # bill, so it stops offering "make recurring" and counts as the first
    # occurrence the series already has.
    source_transaction_id: Optional[uuid.UUID] = None
    # Split across categories; every occurrence starts with these parts.
    category_lines: Optional[TransactionCategoryLinesInput] = None

    @field_validator("amount")
    @classmethod
    def check_amount_bounds(cls, value: Decimal) -> Decimal:
        return bounded_money(value)


class RecurringTransactionUpdate(BaseModel):
    description: Optional[str] = None
    amount: Optional[Decimal] = None
    currency: Optional[str] = None
    type: Optional[str] = None
    frequency: Optional[RecurringFrequency] = None
    weekend_adjustment: Optional[WeekendAdjustment] = None
    day_of_month: Optional[DayOfMonth] = None
    start_date: Optional[_Date] = None
    end_date: Optional[_Date] = None
    account_id: Optional[uuid.UUID] = None
    category_id: Optional[uuid.UUID] = None
    is_active: Optional[bool] = None
    auto_generate: Optional[bool] = None
    category_lines: Optional[TransactionCategoryLinesInput] = None

    @field_validator("amount")
    @classmethod
    def check_amount_bounds(cls, value: Optional[Decimal]) -> Decimal:
        # The column is NOT NULL; left out, the amount is not changed.
        if value is None:
            raise ValueError("amount cannot be null")
        return bounded_money(value)


class RecurringTransactionRead(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    account_id: Optional[uuid.UUID] = None
    category_id: Optional[uuid.UUID] = None
    description: str
    amount: Decimal
    currency: str
    type: str
    frequency: str
    weekend_adjustment: WeekendAdjustment = "none"
    day_of_month: Optional[int] = None
    start_date: _Date
    end_date: Optional[_Date] = None
    is_active: bool
    auto_generate: bool = True
    next_occurrence: _Date
    amount_primary: Optional[float] = None
    fx_rate_used: Optional[float] = None
    has_category_lines: bool = False
    category_lines: list[TransactionCategoryLineRead] = []

    model_config = ConfigDict(from_attributes=True)


class RecurringMonthSummary(BaseModel):
    """What the active recurring definitions add up to in one month, in the
    primary currency, counting each occurrence that falls in it."""

    month: _Date
    currency: str
    income: Decimal
    expenses: Decimal
    net: Decimal
    # Occurrences of transfer-like categories, kept out of the totals.
    transfer_count: int
    # Occurrences left out because no exchange rate could be found.
    unconverted_count: int


class RecurringSuggestionRead(BaseModel):
    """A commitment the ledger shows but no bill covers yet.

    Carries what the create form needs to be prefilled plus what the row shows
    for the user to judge: how many charges back it, how regular they were, and
    whether the amount moves.
    """

    fingerprint: str
    description: str
    amount: Decimal
    amount_varies: bool
    currency: str
    type: str
    frequency: str
    # Share of the gaps that landed on schedule (0..1).
    confidence: float
    occurrences: int
    first_date: _Date
    last_date: _Date
    next_date: _Date
    day_of_month: Optional[int] = None
    # The account that paid most recently; the create form needs exactly one.
    account_id: uuid.UUID
    # Every account the charges came from. More than one means the same
    # commitment moved between accounts over time.
    account_ids: list[uuid.UUID] = []
    category_id: Optional[uuid.UUID] = None

    model_config = ConfigDict(from_attributes=True)


class RecurringSuggestionDismiss(BaseModel):
    """Hide one suggestion, or everything in a category.

    The category flavour retires bank fees and interest without naming a
    category in code — they arrive under whatever the user called them.
    """

    fingerprint: Optional[str] = None
    category_id: Optional[uuid.UUID] = None
