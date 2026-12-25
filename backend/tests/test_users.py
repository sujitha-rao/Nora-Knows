"""The file of people who may sign in, and the command that changes it."""

import json
import stat
import subprocess

import pytest
from nora import users as users_module
from nora.config import ROOT, Settings
from nora.users import Users, UsersError

WORD = "made-up-words"


@pytest.fixture
def users(tmp_path):
    """An empty place for a users file."""
    return Users(tmp_path / "data" / "users.json")


@pytest.fixture
def command(tmp_path, monkeypatch, capsys):
    """Run the command with passwords typed as given, and return its exit code and output."""
    settings = Settings(_env_file=None, users_file=tmp_path / "users.json")
    monkeypatch.setattr(users_module, "get_settings", lambda: settings)

    def run(*arguments, typed=()):
        """Run the command as if typed."""
        answers = iter(typed)
        monkeypatch.setattr(users_module.getpass, "getpass", lambda _: next(answers))
        code = users_module.main(list(arguments))
        printed = capsys.readouterr()
        return code, printed.out + printed.err

    return run


def test_the_file_holds_no_password(users, tmp_path):
    """Two people with one password must not look alike either."""
    users.set_up()
    users.add("Sam", WORD)
    users.add("Alex", WORD)
    path = tmp_path / "data" / "users.json"
    text = path.read_text()
    assert WORD not in text
    saved = json.loads(text)["users"]
    assert saved["sam"]["hash"] != saved["alex"]["hash"]
    assert saved["sam"]["salt"] != saved["alex"]["salt"]
    assert stat.S_IMODE(path.stat().st_mode) == 0o600  # only its owner can read it
    assert [p.name for p in path.parent.iterdir()] == ["users.json"]  # nothing left behind


def test_set_up_adds_the_demo_account_only_to_a_new_file(users):
    """A demo account that the owner removed must stay removed."""
    users.set_up()
    assert users.check("demo", "demo")
    users.remove("demo")
    users.set_up()
    assert users.check("demo", "demo") is None


def test_a_failed_save_keeps_the_old_file(users, monkeypatch):
    """A full disk must not lock everyone out."""
    users.set_up()

    def full(*_):
        """Fail as a full disk would."""
        raise OSError("disk full")

    monkeypatch.setattr(users_module.Path, "replace", full)
    with pytest.raises(OSError, match="full"):
        users.add("Sam", WORD)
    assert list(users.all()) == ["demo"]


def test_a_new_password_keeps_the_id(users):
    """Saved dates in a browser belong to the id."""
    users.add("Sam", WORD)
    before = users.find("sam")
    users.change_password("SAM", "new-made-up-words")
    after = users.find("sam")
    assert after.id == before.id and after.name == "Sam"
    assert users.check("sam", WORD) is None and users.check("sam", "new-made-up-words")


@pytest.mark.parametrize("name", ["", "  ", "x" * 41, "a\nb", "<b>", "../up"])
def test_strange_names_are_refused(users, name):
    """The name is shown on the page."""
    with pytest.raises(UsersError):
        users.add(name, WORD)


@pytest.mark.parametrize("password", ["abc", "x" * 129])
def test_passwords_have_a_length(users, password):
    """Too short is easy to guess, and too long keeps the server busy."""
    with pytest.raises(UsersError):
        users.add("Sam", password)


@pytest.mark.parametrize(
    "text", ["", "[]", "{}", '{"users": 5}', '{"users": {"sam": {"name": "Sam"}}}', "not json"]
)
def test_a_damaged_file_is_an_error(tmp_path, text):
    """Never an empty list, which the next change would then save over the real one."""
    path = tmp_path / "users.json"
    path.write_text(text)
    with pytest.raises(UsersError):
        Users(path).check("demo", "demo")
    with pytest.raises(UsersError):
        Users(path).add("Sam", WORD)
    assert path.read_text() == text


def test_the_command(command):
    """Add, change, list and remove, with every password typed out of sight."""
    assert command("add", "Sam Sample", typed=[WORD, WORD]) == (0, "Added.\n")
    code, said = command("list")
    assert (code, said) == (0, "Demo\nSam Sample\n")
    assert command("password", "sam sample", typed=["new-words", "new-words"])[0] == 0
    assert command("add", "SAM SAMPLE")[0] == 1  # taken, whatever its capital letters
    assert command("add", "Alex", typed=[WORD, "typo"])[0] == 1
    assert command("remove", "Sam Sample")[0] == 0
    assert command("remove", "Sam Sample")[0] == 1
    assert command("list")[1] == "Demo\n"


def test_a_hosted_copy_wants_longer_passwords(tmp_path):
    """Strangers can try to guess there."""
    hosted = Settings(_env_file=None, users_file=tmp_path / "users.json", hosted=True)
    users = users_module.for_settings(hosted)
    with pytest.raises(UsersError, match="12 to 128"):
        users.add("Sam", "elevenchars")
    users.add("Sam", "twelve-chars")
    with pytest.raises(UsersError, match="12 to 128"):
        users.change_password("Sam", "elevenchars")


def test_a_password_is_never_an_argument(command):
    """Other programs on the computer can read arguments, and shells keep them."""
    with pytest.raises(SystemExit):
        command("add", "Sam", WORD)


def test_git_and_docker_leave_the_file_out():
    """The repository is public."""
    ignored = subprocess.run(
        ["git", "check-ignore", "data/users.json", "data/users-abc.json"],
        cwd=ROOT, capture_output=True, text=True,
    )  # fmt: skip
    if ignored.returncode == 128:
        pytest.skip("not a Git checkout")
    assert len(ignored.stdout.split()) == 2
    assert "data/users*" in (ROOT / ".dockerignore").read_text().split()
