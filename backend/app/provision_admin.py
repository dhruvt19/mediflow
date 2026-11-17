"""Provision an administrator using trusted local operator/database access.

Run from backend: python -m app.provision_admin --email EMAIL --full-name NAME
The password is prompted without echo; no public bootstrap endpoint exists.
This command uses the configured database and never initializes its schema.
"""

from __future__ import annotations

import argparse
from getpass import getpass

from pydantic import ValidationError

from app.models.enums import UserRole
from app.schemas.user import UserCreate
from app.services.auth_service import AuthService


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--full-name", required=True)
    args = parser.parse_args()
    password = getpass("Administrator password: ")
    if password != getpass("Confirm password: "):
        parser.error("Passwords do not match")
    try:
        payload = UserCreate(
            email=args.email, password=password, full_name=args.full_name, role=UserRole.ADMIN
        )
    except ValidationError as exc:
        problems = exc.errors(include_url=False, include_context=False, include_input=False)
        parser.error("; ".join(f"{'.'.join(map(str, p['loc']))}: {p['msg']}" for p in problems))
    from app.db.session import SessionLocal

    with SessionLocal() as session:
        user = AuthService(session).provision_admin(payload)
        print(f"Provisioned administrator {user.id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
