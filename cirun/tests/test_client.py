import pytest

from cirun import Cirun


def test_raise_error_when_key_not_set():
    with pytest.raises(KeyError):
        Cirun()


def test_not_raise_error_when_token_set():
    Cirun(token="cirun-token-foo-bar")


def test_cloud_connect_returns_error_json_instead_of_raising(cirun_api):
    cirun_api.routes[("POST", "/api/v1/cloud-connect")] = (500, {"error": "failed to save credentials"})

    response = Cirun().cloud_connect(name="aws", credentials={"access_key": "a", "secret_key": "s"})

    assert response == {"error": "failed to save credentials"}


def test_cloud_connect_prints_error_json_when_asked(cirun_api, capsys):
    cirun_api.routes[("POST", "/api/v1/cloud-connect")] = (403, {"error": "insufficient team permissions"})

    response = Cirun().cloud_connect(name="aws", credentials={"access_key": "a", "secret_key": "s"},
                                     print_error=True)

    assert response == {"error": "insufficient team permissions"}
    assert "insufficient team permissions" in capsys.readouterr().err
