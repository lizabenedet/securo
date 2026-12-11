"""Cards: the several plastics that share one credit-card account.

The account is the bill; the card is who spent. The cards themselves are
upstream's (`account_cards`, filled by the sync from the final four the
provider attaches to each charge, which lands on
`transactions.card_masked_number`); this file answers "who spent what, month
by month" with the same definition of spend the rest of the app uses.

Charges no card was named for — interest, the annual fee, an imported
statement, a manual entry, a card the provider never reported — belong to
the account rather than to any one plastic. They are shown under a catch-all
entry per account whose id is the account's own id (there is no row for it),
named after the account.
"""
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Optional

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.app_clock import app_today
from app.models.account import Account
from app.models.account_card import AccountCard
from app.models.category import Category
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.card import (
    CardCategoryItem,
    CardMonthlyPoint,
    CardRead,
    CardSummaryItem,
    CardSummaryResponse,
    CardUpdate,
)
from app.services._query_filters import (
    CATEGORY_LINE,
    counts_as_user_pnl,
    has_already_happened,
    line_category_id,
    line_primary_or_amount,
    reporting_date_col,
    with_category_lines,
)
from app.services.admin_service import get_credit_card_accounting_mode
from app.services.report_service import _report_start_date


@dataclass
class CardEntry:
    """One tab of the cards page: a registered card or an account's catch-all."""

    id: uuid.UUID
    account: Account
    last4: Optional[str] = None
    name: Optional[str] = None
    is_default: bool = False

    def to_read(self) -> CardRead:
        return CardRead(
            id=self.id,
            account_id=self.account.id,
            account_name=self.account.display_name or self.account.name,
            card_brand=self.account.card_brand,
            last4=self.last4,
            name=self.name,
            is_default=self.is_default,
        )


async def _open_card_accounts(session: AsyncSession, workspace_id: uuid.UUID) -> list[Account]:
    return list(
        (
            await session.execute(
                select(Account).where(
                    Account.workspace_id == workspace_id,
                    Account.type == "credit_card",
                    Account.is_closed == False,  # noqa: E712 — SQL, not Python truthiness
                )
            )
        ).scalars().all()
    )


async def get_cards(session: AsyncSession, workspace_id: uuid.UUID) -> list[CardEntry]:
    """Every card of every open credit-card account, plus one catch-all each."""
    accounts = await _open_card_accounts(session, workspace_id)
    if not accounts:
        return []
    by_id = {account.id: account for account in accounts}
    linked = (
        await session.execute(
            select(AccountCard).where(AccountCard.account_id.in_(list(by_id)))
        )
    ).scalars().all()
    entries = [
        CardEntry(
            id=card.id,
            account=by_id[card.account_id],
            last4=card.masked_number,
            name=card.label,
        )
        for card in linked
    ]
    entries.extend(
        CardEntry(id=account.id, account=account, is_default=True) for account in accounts
    )
    return sorted(entries, key=_card_sort_key)


def _card_sort_key(card: CardEntry) -> tuple:
    account_name = card.account.display_name or card.account.name or ""
    # Within an account: named cards first, then numbered ones, then the
    # catch-all — which is the order of how much a person recognises them.
    return (account_name, card.is_default, card.name is None, card.name or card.last4 or "")


async def update_card(
    session: AsyncSession, card_id: uuid.UUID, workspace_id: uuid.UUID, data: CardUpdate
) -> Optional[CardEntry]:
    """Name a card: writes upstream's `account_cards.label`, the one place
    the name lives (the account page edits the same field). The catch-all
    has no row and is named after its account, so it cannot be renamed here."""
    card = (
        await session.execute(
            select(AccountCard).where(
                AccountCard.id == card_id, AccountCard.workspace_id == workspace_id
            )
        )
    ).scalar_one_or_none()
    if card is None:
        return None

    if data.name is not None:
        # An empty name clears it rather than storing blank, so the display
        # falls back to the digits instead of showing nothing at all.
        card.label = data.name.strip() or None
    await session.commit()
    account = await session.get(Account, card.account_id)
    return CardEntry(id=card.id, account=account, last4=card.masked_number, name=card.label)


def _known_numbers(account_id):
    return select(AccountCard.masked_number).where(AccountCard.account_id == account_id)


def card_filter(card: CardEntry):
    """SQL filter matching the charges that belong to `card`.

    The catch-all owns every charge of its account that no registered card
    claims, which is why it is not simply "no number".
    """
    if card.is_default:
        return and_(
            Transaction.account_id == card.account.id,
            or_(
                Transaction.card_masked_number.is_(None),
                Transaction.card_masked_number.notin_(_known_numbers(card.account.id)),
            ),
        )
    return and_(
        Transaction.account_id == card.account.id,
        Transaction.card_masked_number == card.last4,
    )


async def get_card_summary(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    months: int = 12,
    period: Optional[str] = None,
    days: Optional[int] = None,
    card_id: Optional[uuid.UUID] = None,
) -> CardSummaryResponse:
    """Spend per card, per month, and per category.

    Deliberately built from the same fragments as the income/expenses
    report — `reporting_date_col`, `has_already_happened`, `counts_as_user_pnl`
    — so a month here shows the same number a month there does. A card
    payment sits in a `treat_as_transfer` category and is already excluded by
    that definition, which is what keeps the account the bill is paid from
    out of the ranking.
    """
    user = await session.get(User, user_id)
    primary_currency = user.primary_currency if user else "USD"

    today = app_today()
    start = _report_start_date(today, months, period, days)

    cards = await get_cards(session, workspace_id)
    by_id = {card.id: card for card in cards}
    by_number = {
        (card.account.id, card.last4): card.id for card in cards if not card.is_default
    }

    def resolve(account_id: uuid.UUID, number: Optional[str]) -> uuid.UUID:
        # A number no registered card claims reads as the catch-all, the
        # same rule `card_filter` applies to the transaction list.
        return by_number.get((account_id, number), account_id)

    selected = by_id.get(card_id) if card_id else None

    accounting_mode = await get_credit_card_accounting_mode(session)
    report_date = reporting_date_col(accounting_mode)
    # Read part by part: a charge split across categories counts each part
    # in its own category, as the income/expenses report does, so the
    # per-category breakdown here matches the categories screen. Card totals
    # are unaffected (the parts add back up to the charge).
    amount_expr = line_primary_or_amount()
    category_expr = line_category_id()
    # A split charge yields one row per part; count it once, on its first.
    charge_count = func.sum(
        case((or_(CATEGORY_LINE.id.is_(None), CATEGORY_LINE.position == 0), 1), else_=0)
    )
    period_expr = func.to_char(report_date, "YYYY-MM")

    # One pass, grouped finely enough to serve all three shapes. The row
    # count is bounded by cards × months × categories, which stays small
    # enough that aggregating in Python beats three round-trips.
    rows = (
        await session.execute(
            with_category_lines(
                select(
                    Transaction.card_masked_number,
                    Transaction.account_id,
                    period_expr,
                    category_expr,
                    func.sum(amount_expr),
                    charge_count,
                ).select_from(Transaction)
            )
            .join(Account, Transaction.account_id == Account.id)
            .where(
                Transaction.workspace_id == workspace_id,
                Account.type == "credit_card",
                Account.is_closed == False,  # noqa: E712
                Transaction.type == "debit",
                Transaction.source != "opening_balance",
                report_date >= start,
                report_date <= today,
                has_already_happened(today),
                counts_as_user_pnl(category_expr),
            )
            .group_by(
                Transaction.card_masked_number,
                Transaction.account_id,
                period_expr,
                category_expr,
            )
        )
    ).all()

    totals: dict[uuid.UUID, float] = {}
    counts: dict[uuid.UUID, int] = {}
    monthly: dict[str, dict[uuid.UUID, float]] = {}
    categories: dict[Optional[uuid.UUID], float] = {}

    for number, account_id, bucket, category_id, total, count in rows:
        resolved = resolve(account_id, number)
        if resolved not in by_id:
            continue
        value = float(total or 0)
        totals[resolved] = totals.get(resolved, 0.0) + value
        counts[resolved] = counts.get(resolved, 0) + int(count or 0)
        monthly.setdefault(bucket, {})
        monthly[bucket][resolved] = monthly[bucket].get(resolved, 0.0) + value
        if selected is None or resolved == selected.id:
            categories[category_id] = categories.get(category_id, 0.0) + value

    # Last use ignores the window on purpose: a card that stopped being used
    # in February should say so, not go blank.
    last_used_rows = (
        await session.execute(
            select(
                Transaction.card_masked_number,
                Transaction.account_id,
                func.max(Transaction.date),
            )
            .join(Account, Transaction.account_id == Account.id)
            .where(
                Transaction.workspace_id == workspace_id,
                Account.type == "credit_card",
                Account.is_closed == False,  # noqa: E712
                Transaction.source != "opening_balance",
                Transaction.date <= today,
            )
            .group_by(Transaction.card_masked_number, Transaction.account_id)
        )
    ).all()
    last_used: dict[uuid.UUID, date] = {}
    for number, account_id, seen in last_used_rows:
        resolved = resolve(account_id, number)
        if seen is None:
            continue
        current = last_used.get(resolved)
        if current is None or seen > current:
            last_used[resolved] = seen

    grand_total = sum(totals.values())

    items = [
        CardSummaryItem(
            **card.to_read().model_dump(),
            total=round(totals.get(card.id, 0.0), 2),
            share=(totals.get(card.id, 0.0) / grand_total) if grand_total else 0.0,
            transaction_count=counts.get(card.id, 0),
            last_used=last_used.get(card.id),
        )
        for card in cards
    ]
    items.sort(key=lambda item: (-item.total, item.account_name or "", item.last4 or ""))

    category_rows = await _load_categories(session, list(categories.keys()))
    category_total = sum(categories.values())
    category_items = [
        CardCategoryItem(
            category_id=cat_id,
            name=category_rows.get(cat_id).name if category_rows.get(cat_id) else None,
            icon=category_rows.get(cat_id).icon if category_rows.get(cat_id) else None,
            color=category_rows.get(cat_id).color if category_rows.get(cat_id) else None,
            total=round(value, 2),
            share=(value / category_total) if category_total else 0.0,
        )
        for cat_id, value in categories.items()
    ]
    category_items.sort(key=lambda item: -item.total)

    return CardSummaryResponse(
        currency=primary_currency,
        start=start,
        end=today,
        total=round(grand_total, 2),
        cards=items,
        monthly=[
            CardMonthlyPoint(
                period=bucket,
                totals={cid: round(value, 2) for cid, value in per_card.items()},
            )
            for bucket, per_card in sorted(monthly.items())
        ],
        categories=category_items,
    )


async def _load_categories(
    session: AsyncSession, ids: list[Optional[uuid.UUID]]
) -> dict[Optional[uuid.UUID], Category]:
    real_ids = [cat_id for cat_id in ids if cat_id is not None]
    if not real_ids:
        return {}
    rows = (
        await session.execute(select(Category).where(Category.id.in_(real_ids)))
    ).scalars().all()
    return {row.id: row for row in rows}


async def resolve_card_filter(
    session: AsyncSession, workspace_id: uuid.UUID, card_id: uuid.UUID
):
    """Filter for the transaction list, or None when the card is unknown.

    `card_id` is a registered card's id or, for the catch-all, its account's.
    """
    card = (
        await session.execute(
            select(AccountCard).where(
                AccountCard.id == card_id, AccountCard.workspace_id == workspace_id
            )
        )
    ).scalar_one_or_none()
    if card is not None:
        account = await session.get(Account, card.account_id)
        return card_filter(CardEntry(id=card.id, account=account, last4=card.masked_number))
    account = (
        await session.execute(
            select(Account).where(
                Account.id == card_id,
                Account.workspace_id == workspace_id,
                Account.type == "credit_card",
            )
        )
    ).scalar_one_or_none()
    if account is None:
        return None
    return card_filter(CardEntry(id=account.id, account=account, is_default=True))


__all__ = [
    "CardEntry",
    "card_filter",
    "get_card_summary",
    "get_cards",
    "resolve_card_filter",
    "update_card",
]
