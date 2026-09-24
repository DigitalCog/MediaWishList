"""
CLI to set a new password for an existing account (TODO 30) - the way back
in after a forgotten password, since the built-in login has no email-based
reset. Inside the container:

    docker exec -it <container> python -m app.reset_password <username>

Safe to run while the app is up: it only touches that one account, and
signs it out of every existing session (app.auth.set_password).

Usage: python -m app.reset_password <username>
"""
import argparse
import getpass
import sys

from sqlmodel import Session, select

from app import auth, database
from app.models import User


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Set a new password for a MediaWishList account.")
    parser.add_argument("username", help="The account to reset (case-insensitive).")
    args = parser.parse_args(argv)

    with Session(database.engine) as session:
        users = session.exec(select(User).order_by(User.username)).all()
        if not users:
            print("No accounts exist yet - open the app in a browser to create the first admin account at /setup.")
            return 1

        user = auth.find_user(session, args.username)
        if user is None:
            print(f"No account named {args.username!r}. Existing accounts: {', '.join(u.username for u in users)}")
            return 1

        password = getpass.getpass(f"New password for {user.username}: ")
        if getpass.getpass("Confirm new password: ") != password:
            print("Passwords don't match - nothing changed.")
            return 1
        try:
            auth.set_password(session, user, password)
        except ValueError as exc:
            print(f"{exc} Nothing changed.")
            return 1
        print(f"Password updated for {user.username}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
