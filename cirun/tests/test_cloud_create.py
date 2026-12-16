import pytest
from typer.testing import CliRunner

from cirun.main import app

runner = CliRunner()

# cloud -> (fake CLI fixture, the CLI call that creates the cloud identity)
CREATE = {
    "aws": ("fake_aws", ("iam", "create-user", "--user-name", "cirun-test")),
    "azure": ("fake_az", ("ad", "sp", "create-for-rbac", "--name", "cirun-test")),
    "gcp": ("fake_gcloud", ("iam", "service-accounts", "create", "cirun-test")),
}


@pytest.fixture(params=sorted(CREATE))
def cloud(request, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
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
