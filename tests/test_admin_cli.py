import pytest

from claimwise.core.password_hasher import PasswordHasher
from claimwise.db.database import Database
from claimwise.modules.users.admin_cli import AdminCli
from claimwise.modules.users.models import User
from claimwise.modules.users.repository import UserRepository
from claimwise.modules.users.service import UserService


@pytest.fixture
async def cli(database: Database) -> AdminCli:
    await UserRepository(database.sessions).add(User(username="asha", email="asha@example.com", password_hash="x"))
    return AdminCli(UserService(UserRepository(database.sessions), PasswordHasher()), access_token_minutes=15)


async def role_of(database: Database, username: str) -> str:
    user = await UserRepository(database.sessions).get_by_username(username)
    assert user is not None
    return user.role


async def test_promote_then_demote(cli: AdminCli, database: Database, capsys: pytest.CaptureFixture[str]) -> None:
    assert await cli.run(["promote", "asha"]) == 0
    assert await role_of(database, "asha") == "admin"
    assert capsys.readouterr().out == "asha is now an admin. It takes effect within 15 minutes.\n"

    assert await cli.run(["demote", "asha"]) == 0
    assert await role_of(database, "asha") == "user"
    assert capsys.readouterr().out == "asha is now a normal user. It takes effect within 15 minutes.\n"


async def test_running_it_twice_is_safe(cli: AdminCli, database: Database, capsys: pytest.CaptureFixture[str]) -> None:
    await cli.run(["promote", "asha"])
    capsys.readouterr()

    assert await cli.run(["promote", "asha"]) == 0
    assert capsys.readouterr().out == "asha is already an admin.\n"
    assert await cli.run(["demote", "asha"]) == 0
    assert await cli.run(["demote", "asha"]) == 0
    assert capsys.readouterr().out.endswith("asha is already a normal user.\n")


async def test_an_unknown_username_exits_1_and_creates_nothing(
    cli: AdminCli, database: Database, capsys: pytest.CaptureFixture[str]
) -> None:
    assert await cli.run(["promote", "nobody"]) == 1
    assert capsys.readouterr().err == "No user named 'nobody'.\n"
    assert await UserRepository(database.sessions).get_by_username("nobody") is None


async def test_the_username_must_match_exactly(cli: AdminCli) -> None:
    assert await cli.run(["promote", "ASHA"]) == 1  # usernames keep their case; no guessing


@pytest.mark.parametrize("argv", [[], ["promote"], ["make-god", "asha"]])
async def test_bad_arguments_print_usage_and_exit_2(cli: AdminCli, argv: list[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        await cli.run(argv)
    assert exit_info.value.code == 2
