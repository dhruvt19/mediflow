"""Phase 11C-9: decision reason is only valid for a rejection.

The 11C-4 application schema already rejects this combination, so this is
defence-in-depth rather than a behaviour change. It is added because every
other invariant on these tables is enforced at the database as well as in
application code, and a check constraint is the repository's established way
to say so.

Additive and reversible: no existing column, row or constraint is touched.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "f2a3b4c5d62c"
down_revision: str | None = "e1a2b3c4d51c"
branch_labels: str | None = None
depends_on: str | None = None

_CONSTRAINT = "proposal_decision_reason_only_for_rejection"
_STATEMENT = "decision <> 'accepted' OR (decision_reason IS NULL OR btrim(decision_reason) = '')"


def upgrade() -> None:
    op.create_check_constraint(_CONSTRAINT, "proposal_decisions", _STATEMENT)


def downgrade() -> None:
    op.drop_constraint(_CONSTRAINT, "proposal_decisions", type_="check")
