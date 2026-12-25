"""Who may sign in: a small file on the server with names and scrambled passwords.

    python -m nora.users add NAME        (asks for the password without showing it)
    python -m nora.users password NAME
    python -m nora.users remove NAME
    python -m nora.users list

The file never holds a password, only a salted scrypt hash. Git and Docker both ignore it.
"""

import argparse
import base64
import getpass
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sys
import tempfile
import unicodedata
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from nora.config import MIN_PASSWORD, Settings, get_settings

log = logging.getLogger(__name__)

DEMO = "demo"  # both the name and the password, on purpose: anyone may use this account
MAX_NAME, MAX_PASSWORD = 40, 128
_NAME = re.compile(r"[^\W_][\w .'-]*")

# How slow the hash is. Kept with each password, so raising these never locks anyone out.
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**15, 8, 3


class UsersError(RuntimeError):
    """A problem with the file or a request, in words safe to show the owner."""


class User(BaseModel):
    """One person who may sign in."""

    model_config = ConfigDict(extra="forbid")
    name: str  # as the owner typed it, for the page
    id: str  # random, so saved dates in a browser carry no name
    salt: str
    hash: str
    n: int = Field(ge=2**14, le=2**20)
    r: int = Field(ge=1, le=16)
    p: int = Field(ge=1, le=16)


def tidy(name: str) -> str:
    """How a name is compared: without outer spaces, or capital letters."""
    return unicodedata.normalize("NFKC", name).strip().casefold()


def _scramble(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    """The slow hash. It needs a lot of memory, which makes guessing expensive."""
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r, dklen=32)


def new_user(name: str, password: str, shortest: int = MIN_PASSWORD) -> User:
    """A user with a fresh salt, so the same password never looks the same twice."""
    name = unicodedata.normalize("NFKC", name).strip()
    if not _NAME.fullmatch(name) or len(name) > MAX_NAME:
        raise UsersError(f"Use a name of 1 to {MAX_NAME} letters or digits.")
    if not shortest <= len(password) <= MAX_PASSWORD:
        raise UsersError(f"Use a password of {shortest} to {MAX_PASSWORD} characters.")
    salt = secrets.token_bytes(16)
    hashed = _scramble(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    return User(
        name=name,
        id=secrets.token_hex(8),
        salt=base64.b64encode(salt).decode(),
        hash=base64.b64encode(hashed).decode(),
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
    )


# Checked when the name is unknown, so that takes as long as a wrong password.
_NOBODY = User(
    name="-", id="-", salt="AAAAAAAAAAAAAAAAAAAAAA==", hash="", n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P
)


class Users:
    """Reads and changes the file. Changes made by the command are seen without a restart."""

    def __init__(self, path: Path, demo_account: bool = True, shortest: int = MIN_PASSWORD):
        """Nothing is read until someone signs in, so a missing file is no error.

        `shortest` is the least number of characters a password may have on this copy.
        """
        self._path = path
        self._shortest = shortest
        self._demo_account = demo_account
        self._read_at: tuple[int, int] | None = None  # the file's time and size when last read
        self._users: dict[str, User] = {}

    def set_up(self) -> None:
        """Create the file with the demo account, only if there is no file yet."""
        if self._path.exists():
            return
        first = {DEMO: new_user("Demo", DEMO)} if self._demo_account else {}
        self.save(first)
        log.info("users_file_created demo_account=%s", self._demo_account)

    def all(self) -> dict[str, User]:
        """Everyone in the file. Fails if it is damaged, rather than letting anyone in."""
        try:
            now = self._path.stat()
        except FileNotFoundError:
            self._read_at, self._users = None, {}
            return {}
        if self._read_at != (now.st_mtime_ns, now.st_size):
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
                self._users = {tidy(key): User(**value) for key, value in data["users"].items()}
            except (ValueError, KeyError, TypeError, AttributeError, ValidationError, OSError):
                # The error's text could quote the file, so it is left out.
                raise UsersError(f"The users file {self._path.name} is damaged.") from None
            self._read_at = (now.st_mtime_ns, now.st_size)
        return self._users

    def find(self, name: str) -> User | None:
        """Someone who may sign in now. The demo account can be switched off in the settings."""
        name = tidy(name)
        if name == DEMO and not self._demo_account:
            return None
        return self.all().get(name)

    def check(self, name: str, password: str) -> User | None:
        """The user, if the password is right. Unknown names take just as long."""
        user = self.find(name)
        against = user or _NOBODY
        salt = base64.b64decode(against.salt)
        given = _scramble(password, salt, against.n, against.r, against.p)
        right = hmac.compare_digest(given, base64.b64decode(against.hash) or bytes(32))
        if not user or not right:
            return None
        if len(password) < self._shortest and tidy(name) != DEMO:
            # It was set on a private copy. The demo account has the access code to protect it.
            log.warning("password_too_short_for_hosting fix='python -m nora.users password NAME'")
            return None
        return user

    def save(self, users: dict[str, User]) -> None:
        """Replace the file in one move, readable by its owner only."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps({"users": {k: u.model_dump() for k, u in users.items()}}, indent=1)
        # mkstemp makes a file that only its owner can read.
        handle, temporary = tempfile.mkstemp(dir=self._path.parent, prefix="users-", suffix=".json")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                file.write(text)
            Path(temporary).replace(self._path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise

    def add(self, name: str, password: str) -> None:
        """Add someone new."""
        if tidy(name) in self.all():
            raise UsersError("That name is taken. Use the password command to change it.")
        self.save({**self.all(), tidy(name): new_user(name, password, self._shortest)})

    def change_password(self, name: str, password: str) -> None:
        """Give someone a new password. Their id stays, so their saved dates do too."""
        old = self.all().get(tidy(name))
        if old is None:
            raise UsersError("There is no user with that name.")
        new = new_user(old.name, password, self._shortest).model_copy(update={"id": old.id})
        self.save({**self.all(), tidy(name): new})

    def remove(self, name: str) -> None:
        """Take someone off the list."""
        if tidy(name) not in self.all():
            raise UsersError("There is no user with that name.")
        self.save({key: user for key, user in self.all().items() if key != tidy(name)})


def for_settings(settings: Settings) -> Users:
    """The users file that the settings name."""
    return Users(settings.users_file, settings.demo_account, settings.min_password)


def _ask_password() -> str:
    """Ask twice without showing it. It is never a command argument, which others could read."""
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Again: "):
        raise UsersError("Those were not the same.")
    return password


def main(arguments: list[str] | None = None) -> int:
    """Run one command on the users file."""
    parser = argparse.ArgumentParser(prog="python -m nora.users", description="Who may sign in.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, about in (
        ("add", "add someone"),
        ("password", "change a password"),
        ("remove", "remove someone"),
    ):
        commands.add_parser(name, help=about).add_argument("name")
    commands.add_parser("list", help="show the names")
    chosen = parser.parse_args(arguments)
    users = for_settings(get_settings())
    try:
        users.set_up()
        if chosen.command == "list":
            print("\n".join(user.name for user in users.all().values()) or "Nobody yet.")
        elif chosen.command == "remove":
            users.remove(chosen.name)
            print("Removed. Any browser signed in with that name is signed out.")
        elif chosen.command == "add":
            if tidy(chosen.name) in users.all():
                raise UsersError("That name is taken. Use the password command to change it.")
            users.add(chosen.name, _ask_password())
            print("Added.")
        else:
            users.change_password(chosen.name, _ask_password())
            print("Changed. Any browser signed in with that name is signed out.")
    except UsersError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
