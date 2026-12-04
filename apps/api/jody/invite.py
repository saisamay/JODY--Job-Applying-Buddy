"""Operator-only invitation. Recovery requires independently verified tenant ownership."""

import argparse
import getpass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import create_engine, delete, insert, select, update

from .config import database_url
from .security import audit
from .tables import identities, sessions, users


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", type=UUID, help="Existing, independently verified tenant UUID")
    parser.add_argument(
        "--recover", action="store_true", help="Revoke devices and replace a binding"
    )
    args = parser.parse_args()
    if args.recover and not args.tenant:
        parser.error("Recovery requires the verified tenant UUID.")
    email = getpass.getpass("Invited verified Google email (hidden): ").strip().lower()
    if len(email) > 254 or email.count("@") != 1 or any(v.isspace() for v in email):
        parser.error("Provide one valid Google account email.")
    owner = args.tenant or uuid4()
    db = create_engine(database_url(), hide_parameters=True)
    try:
        with db.begin() as c:
            if args.tenant:
                if not c.scalar(
                    select(users.c.is_active).where(users.c.id == owner).with_for_update()
                ):
                    parser.error("Active tenant required.")
            else:
                c.execute(insert(users).values(id=owner, email=email, full_name=""))
            expires = datetime.now(UTC) + timedelta(hours=24)
            if args.recover:
                if not c.scalar(select(identities.c.user_id).where(identities.c.user_id == owner)):
                    parser.error("No binding to recover.")
                c.execute(delete(sessions).where(sessions.c.user_id == owner))
                c.execute(
                    update(identities)
                    .where(identities.c.user_id == owner)
                    .values(subject=None, invite_email=email, invite_until=expires)
                )
            else:
                c.execute(
                    insert(identities).values(
                        user_id=owner, invite_email=email, invite_until=expires
                    )
                )
            audit(c, owner, "identity.recovery" if args.recover else "identity.invited")
        print("Invitation issued for 24 hours. Tenant:", owner)
    finally:
        db.dispose()


if __name__ == "__main__":
    main()
