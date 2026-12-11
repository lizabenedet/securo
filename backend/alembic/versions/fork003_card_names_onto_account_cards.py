"""carry the fork's card names onto upstream's account_cards

Revision ID: fork003
Revises: fork002
Create Date: 2026-12-10

Until v0.18.0 the fork kept its own `cards` table (revision fork001), with
`transactions.card_id` pointing at it and a name per card. Upstream v0.25.0
does the same job with `account_cards` (121), keyed by the final four on
`transactions.card_masked_number` (120), and the cards page now reads that.

Migration 121 only registers numbers already on `card_masked_number`, which
on a database synced before 120 is empty: the sync fills it for new charges
only. So this migration first does what upstream's
`scripts/backfill_transaction_card_numbers.py --apply` does — the final four
from each stored Pluggy payload, normalized as `mask_last4` does — and
registers each (account, number) of a credit card. Then, where the old
`cards` table exists, it copies each name onto the matching card's `label`,
never over a label already set.

The `cards` table and `transactions.card_id` stay in the database, unread,
as the way back to the fork's page (tag archive/cards-page-v0.18.0).

Idempotent: a rebase stamps back to upstream's head and upgrades through the
fork's migrations again (see CLAUDE.md).
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "fork003"
down_revision: Union[str, None] = "fork002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# `mask_last4`: keep letters and digits, need at least four, take the last four.
_TAIL = (
    "right(regexp_replace(tx.raw_data -> 'creditCardMetadata' ->> 'cardNumber',"
    " '[^[:alnum:]]', '', 'g'), 4)"
)
_CLEANED_LENGTH = (
    "length(regexp_replace(tx.raw_data -> 'creditCardMetadata' ->> 'cardNumber',"
    " '[^[:alnum:]]', '', 'g'))"
)


def upgrade() -> None:
    op.execute(
        f"""
        UPDATE transactions AS tx
        SET card_masked_number = {_TAIL}
        WHERE tx.card_masked_number IS NULL
          AND jsonb_typeof(tx.raw_data::jsonb) = 'object'
          AND jsonb_typeof(tx.raw_data::jsonb -> 'creditCardMetadata') = 'object'
          AND {_CLEANED_LENGTH} >= 4
        """
    )
    op.execute(
        """
        INSERT INTO account_cards (id, workspace_id, account_id, masked_number)
        SELECT gen_random_uuid(), tx.workspace_id, tx.account_id, tx.card_masked_number
        FROM transactions AS tx
        JOIN accounts AS account ON account.id = tx.account_id
        WHERE account.type = 'credit_card'
          AND tx.card_masked_number IS NOT NULL
        GROUP BY tx.workspace_id, tx.account_id, tx.card_masked_number
        ON CONFLICT (account_id, masked_number) DO NOTHING
        """
    )
    if "cards" in sa.inspect(op.get_bind()).get_table_names():
        op.execute(
            """
            UPDATE account_cards AS ac
            SET label = c.name
            FROM cards AS c
            WHERE c.account_id = ac.account_id
              AND c.last4 = ac.masked_number
              AND c.name IS NOT NULL
              AND btrim(c.name) <> ''
              AND ac.label IS NULL
            """
        )


def downgrade() -> None:
    # Nothing to undo: the numbers and cards are upstream's own data, which
    # its sync would have written anyway, and the labels are the user's.
    pass
