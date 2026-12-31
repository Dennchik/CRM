"""Границы изоляции пакета без контейнеров, секретов и баз данных."""

import copy
import json
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from deploy.tdm.local import initialize, inspect_package


def package():
    return json.loads((inspect_package.ROOT / "compose.json").read_text(encoding="utf-8"))


def test_real_package_has_separate_data_roles_and_tls():
    document = package()
    inspect_package.validate_package(document)
    services = document["services"]
    assert services["core-db"]["volumes"][0] != services["tenant-db"]["volumes"][0]
    for role in ("core-db", "tenant-db"):
        assert "ssl=on" in services[role]["command"]
    assert services["worker"]["environment"]["PGSSLROOTCERT"]
    assert services["api"]["env_file"] != services["worker"]["env_file"]
    assert services["worker"]["profiles"] == ["application"]
    assert services["migrator"]["profiles"] == ["tools"]


@pytest.mark.parametrize(
    "mutation",
    [
        lambda d: d.update(name="crystal-main"),
        lambda d: d["networks"]["isolated"].update(internal=False),
        lambda d: d["volumes"]["core-data"].update(external=True),
        lambda d: d["services"]["api"].update(ports=["0.0.0.0:18001:8001"]),
        lambda d: d["services"]["worker"].update(privileged=True),
        lambda d: d["services"]["vault"].update(image="hashicorp/vault:latest"),
        lambda d: d["services"]["api"]["volumes"].append("./state:/all-secrets:ro"),
        lambda d: d["services"]["worker"]["volumes"].append(
            "/var/run/docker.sock:/var/run/docker.sock"
        ),
        lambda d: d["services"]["copy-private"]["volumes"].append("../existing-db:/data"),
        lambda d: d["services"]["copy-private"]["volumes"].append("~/existing-db:/data"),
        lambda d: d["services"]["storage"]["environment"].update(RUSTFS_KMS_BACKEND="local"),
        lambda d: d["services"]["core-db"]["environment"].update(POSTGRES_DB="crystal_crm"),
    ],
)
def test_rejects_loss_of_isolation(mutation):
    document = copy.deepcopy(package())
    mutation(document)
    with pytest.raises(ValueError):
        inspect_package.validate_package(document)


@pytest.mark.parametrize("stage", ["vault", "storage", "check-storage"])
def test_plan_does_not_read_credentials_or_call_services(stage, monkeypatch, capsys):
    guard = Mock(side_effect=AssertionError("Не обращаться к частным материалам"))
    monkeypatch.setattr(initialize, "require_identity", guard)
    monkeypatch.setattr("sys.argv", ["initialize", stage])
    assert initialize.main() == 0
    assert json.loads(capsys.readouterr().out)["changes"] is False
    guard.assert_not_called()


def test_apply_requires_project_confirmation_before_reading_secrets(monkeypatch, capsys):
    guard = Mock()
    monkeypatch.setattr(initialize, "require_identity", guard)
    monkeypatch.setattr("sys.argv", ["initialize", "vault", "--apply"])
    assert initialize.main() == 1
    guard.assert_not_called()
    assert json.loads(capsys.readouterr().out)["code"] == "explicit_project_confirmation_required"


def test_does_not_expose_provider_exception_or_secret(monkeypatch, capsys):
    monkeypatch.setattr(initialize, "require_identity", Mock())
    monkeypatch.setattr(
        initialize, "vault_setup", Mock(side_effect=RuntimeError("SECRET_PASSWORD"))
    )
    monkeypatch.setattr(
        "sys.argv", ["initialize", "vault", "--apply", "--confirm-project", "crystal-p4"]
    )
    assert initialize.main() == 1
    result = capsys.readouterr().out
    assert "SECRET_PASSWORD" not in result
    assert json.loads(result)["code"] == "local_setup_failed"


def test_private_path_cannot_escape_state():
    with pytest.raises(initialize.SetupError):
        initialize.private_path("../outside")


def test_secrets_and_virtual_environment_are_outside_image_build_context():
    policy = (inspect_package.ROOT / "Runtime.Dockerfile.dockerignore").read_text()
    assert policy.splitlines()[0] == "**"
    assert "deploy/tdm/local/state/" in policy
    assert "!.venv" not in policy


def test_vault_initialization_uses_versioned_paths_and_separate_service_tokens(monkeypatch):
    requests = []
    token_count = 0
    material = {"root_token": "unit-root", "keys_base64": ["unit-unseal"]}

    def handle(request):
        nonlocal token_count
        requests.append(request)
        path = request.url.path
        if path == "/v1/sys/init":
            return httpx.Response(
                200, json={"initialized": False} if request.method == "GET" else material
            )
        if path == "/v1/sys/seal-status":
            return httpx.Response(200, json={"sealed": True})
        if path == "/v1/sys/unseal":
            return httpx.Response(200, json={"sealed": False})
        if path == "/v1/sys/mounts":
            return httpx.Response(200, json={"data": {}})
        if path == "/v1/auth/token/create-orphan":
            token_count += 1
            return httpx.Response(
                200, json={"auth": {"client_token": f"unit-service-{token_count}"}}
            )
        return httpx.Response(204)

    original_client = httpx.Client
    transport = httpx.MockTransport(handle)

    def client(**kwargs):
        kwargs.pop("verify")
        return original_client(**kwargs, transport=transport)

    monkeypatch.setattr(initialize.httpx, "Client", client)
    monkeypatch.setattr(initialize.ssl, "create_default_context", Mock())
    monkeypatch.setattr(
        initialize,
        "private_path",
        lambda _: SimpleNamespace(exists=lambda: False, is_file=lambda: False),
    )
    monkeypatch.setattr(
        initialize,
        "read_private",
        lambda path: json.dumps(material) if path == "vault-init.json" else "unit-password",
    )
    writes = Mock()
    monkeypatch.setattr(initialize, "write_new", writes)
    initialize.vault_setup()
    assert token_count == 3
    assert all(
        request.url.host == "127.0.0.1" and request.url.path.startswith("/v1/")
        for request in requests
    )
    saved = {call.args[0]: call.args[1] for call in writes.call_args_list}
    tokens = [saved[f"identity/{role}/vault.token"] for role in ("api", "worker", "storage")]
    assert len(set(tokens)) == 3 and "unit-root" not in tokens
