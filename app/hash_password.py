"""Utility CLI to generate a bcrypt hash for ADMIN_PASSWORD_HASH."""

from __future__ import annotations

import getpass
import sys

import bcrypt


def main() -> None:
    if len(sys.argv) > 1:
        password = sys.argv[1]
    else:
        password = getpass.getpass("Mot de passe administrateur ScenarIA : ")
        confirm = getpass.getpass("Confirmer le mot de passe : ")
        if password != confirm:
            print("Erreur : les mots de passe ne correspondent pas.", file=sys.stderr)
            sys.exit(1)
    if not password:
        print("Erreur : le mot de passe ne peut pas être vide.", file=sys.stderr)
        sys.exit(1)
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")
    print(hashed)


if __name__ == "__main__":
    main()
