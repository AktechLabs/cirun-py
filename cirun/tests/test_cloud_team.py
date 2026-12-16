import pytest
from typer.testing import CliRunner

from cirun.main import app

runner = CliRunner()

PERSONAL = {"uuid": "11111111-1111-4111-8111-111111111111", "name": "alice", "github_org": "", "member_count": 1}
ACME = {"uuid": "22222222-2222-4222-8222-222222222222", "name": "acme", "github_org": "acme", "member_count": 3}


@pytest.fixture
def api(cirun_api, monkeypatch):
    monkeypatch.setenv("COLUMNS", "200")
    cirun_api.routes[("GET", "/api/team")] = (200, {"teams": [PERSONAL, ACME]})
    return cirun_api


def connect_aws(*extra):
    return runner.invoke(app, ["cloud", "connect", "aws", "--access-key", "AKIAEXAMPLE",
                               "--secret-key", "example-secret", *extra])


def test_connect_with_team_name_saves_credential_to_that_team(api):
    result = connect_aws("--team", "acme")

    assert result.exit_code == 0, result.output
    [sent] = api.posted("/api/v1/cloud-connect")
    assert sent["team_uuid"] == ACME["uuid"]
    assert "acme" in result.output


def test_connect_without_team_sends_no_team_and_hints_at_team_option(api):
    api.routes[("GET", "/api/team")] = (401, {"error": "unauthorized"})
    result = connect_aws()

    assert result.exit_code == 0, result.output
    [sent] = api.posted("/api/v1/cloud-connect")
    assert "team_uuid" not in sent
    assert not [r for r in api.requests if r["path"] == "/api/team"]
    assert "--team <uuid>" in result.output


def test_connect_without_team_prints_the_team_cirun_reports(api):
    api.routes[("POST", "/api/v1/cloud-connect")] = (
        201, {"message": "aws Auth saved", "team_uuid": PERSONAL["uuid"], "team_name": "alice"})
    result = connect_aws()

    assert result.exit_code == 0, result.output
    assert f"Saved aws credentials to cirun team 'alice' ({PERSONAL['uuid']})" in result.output


def test_connect_with_unknown_team_name_stops_and_lists_teams(api):
    result = connect_aws("--team", "nope")

    assert result.exit_code == 1
    assert "No cirun team named 'nope'" in result.output
    assert "acme" in result.output
    assert api.posted("/api/v1/cloud-connect") == []


def test_connect_with_team_uuid_does_not_need_the_team_list(api):
    api.routes[("GET", "/api/team")] = (401, {"error": "unauthorized"})
    result = connect_aws("--team", ACME["uuid"])

    assert result.exit_code == 0, result.output
    [sent] = api.posted("/api/v1/cloud-connect")
    assert sent["team_uuid"] == ACME["uuid"]
    assert ACME["uuid"] in result.output


def test_connect_with_team_name_stops_with_clear_error_when_team_list_is_unavailable(api):
    api.routes[("GET", "/api/team")] = (401, {"error": "unauthorized"})
    result = connect_aws("--team", "acme")

    assert result.exit_code == 1
    assert "Could not list your cirun teams" in result.output
    assert "--team" in result.output
    assert "https://cirun.io/admin/teams" in result.output
    assert api.posted("/api/v1/cloud-connect") == []


def _connect_args(cloud, tmp_path):
    if cloud == "gcp":
        key = tmp_path / "key.json"
        key.write_text('{"type": "service_account", "project_id": "demo-project"}')
        return ["--key-file", str(key)]
    if cloud == "oracle":
        (tmp_path / "config").write_text("[DEFAULT]\nuser=ocid1.user.example\n")
        (tmp_path / "key.pem").write_text("example-key")
        return ["--config-file", str(tmp_path / "config"), "--key-file", str(tmp_path / "key.pem")]
    if cloud == "azure":
        return ["--subscription-id", "s", "--tenant-id", "t", "--client-id", "c", "--client-secret", "x"]
    return ["--username", "u", "--password", "p", "--auth-url", "https://openstack.example.com",
            "--project-id", "p", "--domain-id", "d", "--network", "n"]


@pytest.mark.parametrize("cloud", ["aws", "azure", "gcp", "openstack", "oracle"])
def test_every_connect_command_accepts_team(cloud, api, tmp_path):
    args = ["--access-key", "a", "--secret-key", "s"] if cloud == "aws" else _connect_args(cloud, tmp_path)
    result = runner.invoke(app, ["cloud", "connect", cloud, *args, "--team", "acme"])

    assert result.exit_code == 0, result.output
    [sent] = api.posted("/api/v1/cloud-connect")
    assert (sent["cloud"], sent["team_uuid"]) == (cloud, ACME["uuid"])
