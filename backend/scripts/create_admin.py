"""Secure CLI utility to create or promote a FinBase administrator account.

Usage (from backend/):
    .\\venv\\Scripts\\python.exe scripts\\create_admin.py
"""

from __future__ import annotations

import getpass
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.database import get_session_factory  # noqa: E402
from backend.app.models import User  # noqa: E402
from backend.app.services.auth_service import hash_password  # noqa: E402


def main() -> int:
    email = input("Admin email: ").strip().lower()
    if not email or "@" not in email:
        print("ERROR: Enter a valid email address.")
        return 1

    db = get_session_factory()()
    try:
        user = db.query(User).filter(User.email == email).first()
        if user is not None:
            user.role = "admin"
            user.is_active = True
            db.commit()
            print(f"Promoted existing user '{email}' to role='admin'.")
            return 0

        full_name = input("Full name: ").strip()
        password = getpass.getpass("Password (min 8 chars, letters & numbers): ")
        if len(password) < 8 or not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
            print("ERROR: Password does not meet minimum strength requirements.")
            return 1

        new_admin = User(
            full_name=full_name or "FinBase Admin",
            email=email,
            password_hash=hash_password(password),
            role="admin",
            is_active=True,
        )
        db.add(new_admin)
        db.commit()
        print(f"Created new administrator account '{email}'.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
