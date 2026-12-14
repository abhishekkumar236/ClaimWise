import argparse
import asyncio
import sys
from collections.abc import Sequence

from claimwise.core.config import get_settings
from claimwise.core.password_hasher import PasswordHasher
from claimwise.db.database import Database
from claimwise.modules.users.models import Role
from claimwise.modules.users.repository import UserRepository
from claimwise.modules.users.service import UserNotFoundError, UserService


class AdminCli:
    """The only way to make or unmake an admin; there is no API route for it, so nobody can make themselves one.

        uv run claimwise-admin promote asha   -> "asha is now an admin. …"            exit 0
        uv run claimwise-admin promote asha   -> "asha is already an admin."           exit 0
        uv run claimwise-admin demote asha    -> "asha is now a normal user. …"        exit 0
        uv run claimwise-admin promote nobody -> "No user named 'nobody'." (stderr)    exit 1
    """

    def __init__(self, users: UserService, access_token_minutes: int) -> None:
        self._users = users
        self._access_token_minutes = access_token_minutes

    async def run(self, argv: Sequence[str]) -> int:
        args = self._parser().parse_args(argv)  # bad arguments: prints usage and exits with 2
        command: str = args.command
        username: str = args.username
        role = Role.ADMIN if command == "promote" else Role.USER
        role_name = "an admin" if role is Role.ADMIN else "a normal user"
        try:
            changed = await self._users.set_role(username, role)
        except UserNotFoundError:
            print(f"No user named {username!r}.", file=sys.stderr)
            return 1
        if not changed:
            print(f"{username} is already {role_name}.")
        else:
            # The access token carries the role, so the change shows at the user's next refresh.
            print(f"{username} is now {role_name}. It takes effect within {self._access_token_minutes} minutes.")
        return 0

    def _parser(self) -> argparse.ArgumentParser:
        parser = argparse.ArgumentParser(prog="claimwise-admin", description="Manage ClaimWise admins.")
        commands = parser.add_subparsers(dest="command", required=True)
        commands.add_parser("promote", help="make a user an admin").add_argument("username")
        commands.add_parser("demote", help="make an admin a normal user again").add_argument("username")
        return parser


async def _run(argv: Sequence[str]) -> int:
    settings = get_settings()
    database = Database(settings.database_url)  # connects on first use, so --help needs no database
    try:
        users = UserService(UserRepository(database.sessions), PasswordHasher())
        return await AdminCli(users, settings.access_token_minutes).run(argv)
    finally:
        await database.close()


def main() -> None:
    sys.exit(asyncio.run(_run(sys.argv[1:])))
