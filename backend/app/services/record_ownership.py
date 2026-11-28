"""Who may change a clinician-authored patient record (AUD-045 / BE-22).

One rule for every patient-scoped clinical record a clinician writes about a
patient (medication entries, counselling sessions): **the clinician who
recorded it, or an administrator.** Other doctors with a care relationship may
read the record (see ``patient_access``) but not rewrite another clinician's
account; a correction is theirs to request, not to make silently.
"""

from __future__ import annotations

import uuid

from app.models.enums import UserRole
from app.models.user import User


def may_edit_clinical_record(user: User, *, recorded_by_id: uuid.UUID | None) -> bool:
    return user.role is UserRole.ADMIN or (recorded_by_id is not None and user.id == recorded_by_id)
