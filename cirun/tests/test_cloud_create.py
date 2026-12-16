import json
import stat

import pytest
from typer.testing import CliRunner

from cirun.main import app
from cirun.tests.conftest import AWS_ACCESS_KEY_ID, AWS_SECRET, AZURE_SECRET

runner = CliRunner()

# cloud -> the secret the cloud CLI hands back, which must never be printed
SECRETS = {"aws": AWS_SECRET, "azure": AZURE_SECRET, "gcp": "GCPSECRETKEYMATERIAL"}

# cloud -> (fake CLI fixture, the CLI call that creates the cloud identity)
CREATE = {
    "aws": ("fake_aws", ("iam", "create-user", "--user-name", "cirun-test")),
    "azure": ("fake_az", ("ad", "sp", "create-for-rbac", "--name", "cirun-test")),
    "gcp": ("fake_gcloud", ("iam", "service-accounts", "create", "cirun-test")),
}


@pytest.fixture(params=sorted(CREATE))
def cloud(request, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("COLUMNS", "200")
    fixture, create_call = CREATE[request.param]
    return request.param, request.getfixturevalue(fixture), create_call


def test_create_with_yes_does_not_prompt(cloud):
    name, fake, create_call = cloud
    result = runner.invoke(app, ["cloud", "create", name, "--name", "cirun-test", "--yes"], input="")
    assert result.exit_code == 0, result.output
    assert "[y/N]" not in result.output
    assert fake.called(*create_call)


def test_create_without_yes_aborts_on_non_interactive_stdin(cloud):
    name, fake, create_call = cloud
    result = runner.invoke(app, ["cloud", "create", name, "--name", "cirun-test"], input="")
    assert result.exit_code != 0
    assert not fake.called(*create_call)


def _unwrapped(text):
    """Join wrapped terminal lines so a secret split across lines is still found."""
    return "".join(text.split())


def test_create_without_auto_connect_saves_secret_to_private_file_and_never_prints_it(cloud, tmp_path):
    name, _, _ = cloud
    result = runner.invoke(app, ["cloud", "create", name, "--name", "cirun-test", "--yes"])
    assert result.exit_code == 0, result.output

    assert _unwrapped(SECRETS[name]) not in _unwrapped(result.output)
    saved = tmp_path / f"cirun-{name}-cirun-test.json"
    assert str(saved) in _unwrapped(result.output)
    assert stat.S_IMODE(saved.stat().st_mode) == 0o600
    assert SECRETS[name] in saved.read_text()


def test_create_with_auto_connect_sends_credentials_to_cirun_and_never_prints_secret(cloud, cirun_api, tmp_path):
    name, _, _ = cloud
    result = runner.invoke(app, ["cloud", "create", name, "--name", "cirun-test", "--yes", "--auto-connect"])
    assert result.exit_code == 0, result.output

    assert _unwrapped(SECRETS[name]) not in _unwrapped(result.output)
    [sent] = cirun_api.posted("/api/v1/cloud-connect")
    assert sent["cloud"] == name
    assert SECRETS[name] in json.dumps(sent["credentials"])
    assert not list(tmp_path.glob("cirun-*.json"))


def test_create_aws_with_auto_connect_prints_access_key_id(fake_aws, cirun_api, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["cloud", "create", "aws", "--name", "cirun-test", "--yes", "--auto-connect"])
    assert result.exit_code == 0, result.output
    assert AWS_ACCESS_KEY_ID in result.output


def test_create_saves_credentials_to_private_file_when_auto_connect_fails(cloud, cirun_api, tmp_path):
    name, _, _ = cloud
    cirun_api.routes[("POST", "/api/v1/cloud-connect")] = (500, {"error": "failed to save credentials"})
    result = runner.invoke(app, ["cloud", "create", name, "--name", "cirun-test", "--yes", "--auto-connect"])

    assert result.exit_code == 1
    assert _unwrapped(SECRETS[name]) not in _unwrapped(result.output)
    saved = tmp_path / f"cirun-{name}-cirun-test.json"
    assert str(saved) in _unwrapped(result.output)
    assert stat.S_IMODE(saved.stat().st_mode) == 0o600
    assert SECRETS[name] in saved.read_text()


def test_create_refuses_to_overwrite_existing_credentials_file(cloud, tmp_path):
    name, fake, create_call = cloud
    existing = tmp_path / f"cirun-{name}-cirun-test.json"
    existing.write_text("keep me")
    result = runner.invoke(app, ["cloud", "create", name, "--name", "cirun-test", "--yes"])

    assert result.exit_code == 1
    assert existing.read_text() == "keep me"
    assert not fake.called(*create_call)


TEAMS = [
    {"uuid": "11111111-1111-4111-8111-111111111111", "name": "alice", "github_org": "", "member_count": 1},
    {"uuid": "22222222-2222-4222-8222-222222222222", "name": "acme", "github_org": "acme", "member_count": 3},
]


def test_create_with_auto_connect_saves_to_the_given_team(cloud, cirun_api):
    name, _, _ = cloud
    cirun_api.routes[("GET", "/api/team")] = (200, {"teams": TEAMS})
    result = runner.invoke(app, ["cloud", "create", name, "--name", "cirun-test", "--yes",
                                 "--auto-connect", "--team", "acme"])

    assert result.exit_code == 0, result.output
    [sent] = cirun_api.posted("/api/v1/cloud-connect")
    assert sent["team_uuid"] == TEAMS[1]["uuid"]
    assert _unwrapped(f"Saved {name} credentials to cirun team 'acme'") in _unwrapped(result.output)


def test_create_with_auto_connect_without_team_sends_no_team(cloud, cirun_api):
    name, _, _ = cloud
    result = runner.invoke(app, ["cloud", "create", name, "--name", "cirun-test", "--yes", "--auto-connect"])

    assert result.exit_code == 0, result.output
    [sent] = cirun_api.posted("/api/v1/cloud-connect")
    assert "team_uuid" not in sent


def test_create_with_unresolvable_team_name_stops_before_creating_anything(cloud, cirun_api):
    name, fake, create_call = cloud
    result = runner.invoke(app, ["cloud", "create", name, "--name", "cirun-test", "--yes",
                                 "--auto-connect", "--team", "acme"])

    assert result.exit_code == 1
    assert "Could not list your cirun teams" in result.output
    assert not fake.called(*create_call)
    assert cirun_api.posted("/api/v1/cloud-connect") == []
