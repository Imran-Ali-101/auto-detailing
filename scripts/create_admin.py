"""Interactive CLI that prints a ready-to-paste SQL INSERT for a new admin.

Run it locally, then paste the printed statement into the Supabase SQL editor.

The tool never talks to the database and never prints the password. The admin
created by the statement starts with must_change_password = true and must set
a password at first login.
"""

from __future__ import annotations

import getpass
import io
import re
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from index import ADMIN_PASSWORD_MIN, hash_password  # noqa: E402

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def _prompt_email() -> str:
    """Ask for a valid admin email, retrying politely until one is given."""
    while True:
        if sys.stdin.isatty():
            sys.stderr.write("Email: ")
            sys.stderr.flush()
        email = input("").strip()
        if EMAIL_RE.fullmatch(email):
            return email
        print("That does not look like a valid email address. Please try again.")


def _getpass(prompt: str) -> str:
    """Read a hidden password, staying quiet when there is no TTY."""
    if sys.stdin.isatty():
        return getpass.getpass(prompt)
    with warnings.catch_warnings():
        # Without a TTY there is no echo control; do not warn on piped runs.
        warnings.simplefilter("ignore", UserWarning)
        # Fallback reads stdin and echoes the warning through the stream.
        return getpass.getpass(prompt, stream=io.StringIO())


def _prompt_password() -> str:
    """Ask for a password twice (hidden input), enforcing the project minimum."""
    while True:
        password = _getpass("Password: ")
        confirmation = _getpass("Confirm password: ")
        if password != confirmation:
            print("Passwords do not match. Please try again.")
            continue
        if len(password) < ADMIN_PASSWORD_MIN:
            print(f"Password must be at least {ADMIN_PASSWORD_MIN} characters long. Please try again.")
            continue
        return password


def main() -> int:
    email = _prompt_email()
    password = _prompt_password()
    password_hash = hash_password(password)
    email_sql = email.replace("'", "''")
    hash_sql = password_hash.replace("'", "''")
    print("Paste this in the Supabase SQL editor:")
    print(
        f"insert into public.admins (email, password_hash, must_change_password) "
        f"values ('{email_sql}', '{hash_sql}', true);"
    )
    print("The admin must change the password at first login.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        print("Aborted. No admin was created.")
        sys.exit(1)
