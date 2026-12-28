"""Проверки предварительного контроля конфигурации без инфраструктуры."""

import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from deploy.tdm.preflight import check_environment, main


class PreflightTests(unittest.TestCase):
    def setUp(self) -> None:
        # Все значения синтетические и существуют только в unit-проверке.
        self.environment = {
            "CRYSTAL_ENVIRONMENT": "staging",
            "CRYSTAL_DEBUG": "false",
            "CRYSTAL_CORE_DATABASE_URL": (
                "postgresql+asyncpg://unit_user:unit_password@core.test/crystal_core_tdm_isolated"
            ),
            "CRYSTAL_EVENT_WORKER_ENABLED": "false",
            "CRYSTAL_TDM_WORKER_ENABLED": "false",
            "CRYSTAL_SECRET_KEY": "unit-only-api-secret",
            "CRYSTAL_VAULT_ADDRESS": "https://vault.test:8200",
            "CRYSTAL_VAULT_TOKEN_FILE": "/unit-only/api-token",
            "CRYSTAL_VAULT_KV_MOUNT": "secret",
            "CRYSTAL_TDM_TENANT_SECRET_PREFIX": "crystal/tdm-isolated/tenants",
            "CRYSTAL_TDM_DEFAULT_CLUSTER_CODE": "tdm-isolated",
            "CRYSTAL_TDM_PLATFORM_ADMIN_USER_IDS": (
                "00000000-0000-0000-0000-000000000001,00000000-0000-0000-0000-000000000002"
            ),
        }

    def results(self, profile: str = "api") -> dict[str, bool]:
        return {
            check.code: check.passed
            for check in check_environment(
                self.environment,
                profile=profile,
                core_host="core.test",
                vault_host="vault.test",
                backup_bucket="unit-isolated-bucket",
                find_tool=lambda _name: "/unit-only/tool",
            )
        }

    def test_api_with_separate_worker_disabled_is_valid(self) -> None:
        self.assertTrue(all(self.results().values()))

    def test_worker_profile_has_independent_flag_and_requirements(self) -> None:
        self.environment.update(
            {
                "CRYSTAL_TDM_WORKER_ENABLED": "true",
                "CRYSTAL_TDM_BACKUP_S3_BUCKET": "unit-isolated-bucket",
                "CRYSTAL_TDM_BACKUP_S3_KMS_KEY_ID": "unit-only-kms-key",
            }
        )
        self.assertTrue(all(self.results("worker").values()))
        self.assertFalse(self.results("api")["worker_flag"])

    def test_production_and_local_profiles_are_rejected(self) -> None:
        for value in ("production", "local", "test"):
            with self.subTest(environment=value):
                self.environment["CRYSTAL_ENVIRONMENT"] = value
                self.assertFalse(self.results()["environment"])

    def test_database_name_and_host_must_match_isolated_target(self) -> None:
        for url in (
            "postgresql+asyncpg://user:password@other.test/crystal_core_tdm_isolated",
            "postgresql+asyncpg://user:password@core.test/crystal_crm",
            "postgresql+asyncpg://user:password@core.test/crystal_core_tdm_isolated_extra",
        ):
            with self.subTest(url=url):
                self.environment["CRYSTAL_CORE_DATABASE_URL"] = url
                self.assertFalse(self.results()["core_database"])

    def test_placeholder_credentials_are_rejected(self) -> None:
        self.environment["CRYSTAL_CORE_DATABASE_URL"] = (
            "postgresql+asyncpg://user:REPLACE_ME@core.test/crystal_core_tdm_isolated"
        )
        self.assertFalse(self.results()["core_database"])

    def test_malformed_url_is_reported_without_exception(self) -> None:
        self.environment["CRYSTAL_CORE_DATABASE_URL"] = (
            "postgresql+asyncpg://user:unit_password@core.test:invalid/database"
        )
        self.assertFalse(self.results()["core_database"])

    def test_vault_credentials_in_url_and_wrong_host_are_rejected(self) -> None:
        for value in (
            "https://user:password@vault.test",
            "https://other.test",
            "http://vault.test",
        ):
            with self.subTest(address=value):
                self.environment["CRYSTAL_VAULT_ADDRESS"] = value
                self.assertFalse(self.results()["vault_address"])

    def test_legacy_database_and_event_worker_are_rejected(self) -> None:
        self.environment["CRYSTAL_DATABASE_URL"] = "unit-only-legacy-url"
        self.environment["CRYSTAL_EVENT_WORKER_ENABLED"] = "true"
        self.assertFalse(self.results()["legacy_url"])
        self.assertFalse(self.results()["event_worker"])

    def test_missing_cluster_and_nonisolated_prefix_are_rejected(self) -> None:
        self.environment.pop("CRYSTAL_TDM_DEFAULT_CLUSTER_CODE")
        self.environment["CRYSTAL_TDM_TENANT_SECRET_PREFIX"] = "crystal/tenants"
        self.assertFalse(self.results()["default_cluster"])
        self.assertFalse(self.results()["tenant_prefix"])

    def test_duplicate_operators_are_rejected(self) -> None:
        self.environment["CRYSTAL_TDM_PLATFORM_ADMIN_USER_IDS"] = ",".join(
            ["00000000-0000-0000-0000-000000000001"] * 2
        )
        self.assertFalse(self.results()["operators"])

    def test_missing_tools_are_reported_without_running_them(self) -> None:
        checks = check_environment(
            self.environment,
            profile="worker",
            core_host="core.test",
            vault_host="vault.test",
            find_tool=lambda _name: None,
        )
        self.assertFalse(next(check.passed for check in checks if check.code == "tool_pg_dump"))

    def test_cli_output_does_not_contain_secret_values(self) -> None:
        output = StringIO()
        arguments = [
            "preflight",
            "--profile",
            "api",
            "--core-host",
            "core.test",
            "--vault-host",
            "vault.test",
        ]
        with (
            patch.dict("os.environ", self.environment, clear=True),
            patch("sys.argv", arguments),
            redirect_stdout(output),
        ):
            self.assertEqual(main(), 0)
        result = json.loads(output.getvalue())
        self.assertTrue(result["configuration_valid"])
        self.assertFalse(result["migration_permission"])
        for secret in ("unit_password", "unit-only-api-secret", "/unit-only/api-token"):
            self.assertNotIn(secret, output.getvalue())
