import json
import os
import stat
import sys
import textwrap

import pytest

FAKE_CLI = textwrap.dedent('''\
    #!{python}
    import json, sys
    spec = json.load(open({spec!r}))
    argv = sys.argv[1:]
    with open({log!r}, "a") as log:
        log.write(json.dumps(argv) + "\\n")
    for rule in spec:
        prefix = rule["args"]
        if argv[:len(prefix)] == prefix:
            if rule.get("writes_key_file"):
                open(argv[len(prefix)], "w").write(json.dumps(rule["writes_key_file"]))
            sys.stdout.write(rule.get("stdout", ""))
            sys.exit(rule.get("returncode", 0))
    sys.exit(0)
''')


class FakeCli:
    """An executable on PATH that answers a cloud CLI's subcommands with canned
    output and records every invocation."""

    def __init__(self, bin_dir, name, rules):
        self.log = bin_dir / f"{name}.calls"
        spec = bin_dir / f"{name}.json"
        spec.write_text(json.dumps(rules))
        exe = bin_dir / name
        exe.write_text(FAKE_CLI.format(python=sys.executable, spec=str(spec), log=str(self.log)))
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)

    @property
    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def called(self, *prefix):
        return any(call[:len(prefix)] == list(prefix) for call in self.calls)


AWS_SECRET = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYSECRETKEY"
AWS_ACCESS_KEY_ID = "AKIAIOSFODNN7EXAMPLE"


@pytest.fixture
def fake_bin(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return bin_dir


@pytest.fixture
def fake_aws(fake_bin):
    return FakeCli(fake_bin, "aws", [
        {"args": ["sts", "get-caller-identity"],
         "stdout": json.dumps({"Account": "123456789012", "Arn": "arn:aws:iam::123456789012:user/alice",
                               "UserId": "AIDAEXAMPLE"})},
        {"args": ["iam", "create-access-key"],
         "stdout": json.dumps({"AccessKey": {"AccessKeyId": AWS_ACCESS_KEY_ID, "SecretAccessKey": AWS_SECRET}})},
    ])


AZURE_SECRET = "azure~client~SECRET~value~0123456789"
AZURE_CLIENT_ID = "00000000-0000-0000-0000-00000000c11e"


@pytest.fixture
def fake_az(fake_bin):
    return FakeCli(fake_bin, "az", [
        {"args": ["account", "show"],
         "stdout": json.dumps({"id": "00000000-0000-0000-0000-000000000001", "name": "demo-subscription",
                               "tenantId": "00000000-0000-0000-0000-000000000002", "state": "Enabled",
                               "user": {"name": "alice@example.com"}})},
        {"args": ["ad", "sp", "create-for-rbac"],
         "stdout": json.dumps({"appId": AZURE_CLIENT_ID, "password": AZURE_SECRET,
                               "tenant": "00000000-0000-0000-0000-000000000002"})},
    ])


GCP_PRIVATE_KEY = "-----BEGIN PRIVATE KEY-----\nGCPSECRETKEYMATERIAL\n-----END PRIVATE KEY-----\n"
GCP_KEY = {
    "type": "service_account",
    "project_id": "demo-project",
    "private_key_id": "0123456789abcdef",
    "private_key": GCP_PRIVATE_KEY,
    "client_email": "cirun-test@demo-project.iam.gserviceaccount.com",
    "client_id": "100000000000000000001",
}


@pytest.fixture
def fake_gcloud(fake_bin):
    return FakeCli(fake_bin, "gcloud", [
        {"args": ["config", "get-value", "project"], "stdout": "demo-project\n"},
        {"args": ["auth", "list"], "stdout": "alice@example.com\n"},
        {"args": ["iam", "service-accounts", "keys", "create"], "writes_key_file": GCP_KEY},
    ])


ONLY_TEAM = {"uuid": "33333333-3333-4333-8333-333333333333", "name": "alice", "github_org": "", "member_count": 1}


class FakeCirunApi:
    """A local HTTP server standing in for the cirun API. Records every request;
    replies come from ``routes``: {(method, path): (status, json_body)}."""

    def __init__(self):
        import http.server
        import threading

        self.requests = []
        self.routes = {
            ("POST", "/api/v1/cloud-connect"): (201, {"message": "Auth saved"}),
            ("GET", "/api/team"): (200, {"teams": [ONLY_TEAM]}),
        }
        api = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def _reply(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                api.requests.append({"method": self.command, "path": self.path, "json": body,
                                     "auth": self.headers.get("Authorization")})
                status, payload = api.routes.get((self.command, self.path), (404, {"error": "not found"}))
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = _reply

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def posted(self, path):
        return [r["json"] for r in self.requests if r["method"] == "POST" and r["path"] == path]


@pytest.fixture
def cirun_api(monkeypatch):
    api = FakeCirunApi()
    monkeypatch.setenv("CIRUN_API_ENDPOINT", f"{api.url}/api/v1")
    monkeypatch.setenv("CIRUN_API_KEY", "test-api-key")
    yield api
    api.server.shutdown()
    api.server.server_close()
