"""Проверки запрета чужой базы и конфликтующего bootstrap без PostgreSQL."""

import asyncio
import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import AsyncMock, patch

from deploy.tdm.bootstrap import (
    BootstrapError,
    execute,
    main,
    operator_password,
    parse_config,
    record_exists,
    validate_target,
)

CONFIG_PATH = Path(__file__).resolve().parents[1] / "deploy/tdm/bootstrap.isolated.example.json"


class BootstrapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.payload = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.config = parse_config(self.payload)
        # Синтетические значения; реальное окружение и сервисы не используются.
        self.environment = {
            "CRYSTAL_ENVIRONMENT": "staging",
            "CRYSTAL_CORE_DATABASE_URL": (
                f"postgresql+asyncpg://unit_user:unit_password@{self.config.core_host}"
                "/crystal_core_tdm_isolated"
            ),
            "CRYSTAL_TDM_PLATFORM_ADMIN_USER_IDS": ",".join(
                str(operator.id) for operator in self.config.operators
            ),
        }

    def test_example_contains_two_distinct_operators(self) -> None:
        self.assertNotEqual(self.config.operators[0].id, self.config.operators[1].id)

    def test_json_passwords_are_forbidden(self) -> None:
        self.payload["password"] = "unit-only-secret"
        with self.assertRaises(BootstrapError):
            parse_config(self.payload)

    def test_operator_password_in_json_is_forbidden(self) -> None:
        self.payload["operators"][0]["password"] = "unit-only-secret"
        with self.assertRaises(BootstrapError):
            parse_config(self.payload)

    def test_duplicate_operator_ids_are_rejected(self) -> None:
        self.payload["operators"][1]["id"] = self.payload["operators"][0]["id"]
        with self.assertRaises(BootstrapError):
            parse_config(self.payload)

    def test_duplicate_email_is_case_insensitive(self) -> None:
        self.payload["operators"][1]["email"] = self.payload["operators"][0]["email"].upper()
        with self.assertRaises(BootstrapError):
            parse_config(self.payload)

    def test_nonisolated_secret_reference_is_rejected(self) -> None:
        self.payload["provisioning_secret_ref"] = "crystal/production/provisioning"
        with self.assertRaises(BootstrapError):
            parse_config(self.payload)

    def test_disabled_tls_is_rejected(self) -> None:
        self.payload["tenant_ssl_mode"] = "disable"
        with self.assertRaises(BootstrapError):
            parse_config(self.payload)

    def test_boolean_port_is_not_an_integer_port(self) -> None:
        self.payload["tenant_port"] = True
        with self.assertRaises(BootstrapError):
            parse_config(self.payload)

    def test_matching_isolated_target_is_accepted(self) -> None:
        self.assertEqual(
            validate_target(self.config, self.environment),
            self.environment["CRYSTAL_CORE_DATABASE_URL"],
        )

    def test_working_database_is_rejected_before_driver_import(self) -> None:
        self.environment["CRYSTAL_CORE_DATABASE_URL"] = (
            f"postgresql+asyncpg://unit_user:unit_password@{self.config.core_host}/crystal_crm"
        )
        with self.assertRaises(BootstrapError):
            asyncio.run(execute(self.config, self.environment, apply=True))

    def test_wrong_host_is_rejected(self) -> None:
        self.environment["CRYSTAL_CORE_DATABASE_URL"] = (
            "postgresql+asyncpg://unit_user:unit_password@other.test/crystal_core_tdm_isolated"
        )
        with self.assertRaises(BootstrapError):
            validate_target(self.config, self.environment)

    def test_legacy_url_is_rejected(self) -> None:
        self.environment["CRYSTAL_DATABASE_URL"] = "unit-only-legacy-url"
        with self.assertRaises(BootstrapError):
            validate_target(self.config, self.environment)

    def test_missing_staging_is_rejected(self) -> None:
        self.environment.pop("CRYSTAL_ENVIRONMENT")
        with self.assertRaises(BootstrapError):
            validate_target(self.config, self.environment)

    def test_allowlist_must_match_seed_operators(self) -> None:
        self.environment["CRYSTAL_TDM_PLATFORM_ADMIN_USER_IDS"] = str(self.config.cluster_id)
        with self.assertRaises(BootstrapError):
            validate_target(self.config, self.environment)

    def test_placeholder_credentials_are_rejected(self) -> None:
        self.environment["CRYSTAL_CORE_DATABASE_URL"] = (
            f"postgresql+asyncpg://user:REPLACE_ME@{self.config.core_host}"
            "/crystal_core_tdm_isolated"
        )
        with self.assertRaises(BootstrapError):
            validate_target(self.config, self.environment)

    def test_absent_record_can_be_inserted(self) -> None:
        self.assertFalse(record_exists([], {"id": self.config.cluster_id}))

    def test_matching_record_is_reused_without_mutation(self) -> None:
        row = {"id": self.config.cluster_id, "is_active": True}
        before = dict(row)
        self.assertTrue(record_exists([row], before))
        self.assertEqual(row, before)

    def test_conflicting_record_is_not_overwritten(self) -> None:
        with self.assertRaises(BootstrapError):
            record_exists([{"is_active": False}], {"is_active": True})

    def test_two_matching_rows_are_a_conflict(self) -> None:
        with self.assertRaises(BootstrapError):
            record_exists([{"id": 1}, {"id": 2}], {"id": 1})

    def test_password_is_required_only_through_environment(self) -> None:
        with self.assertRaises(BootstrapError):
            operator_password({}, 1)
        self.assertEqual(
            operator_password(
                {"CRYSTAL_TDM_ISOLATED_OPERATOR_1_PASSWORD": "unit-only-password"}, 1
            ),
            "unit-only-password",
        )

    def test_default_mode_is_a_plan_without_execution(self) -> None:
        output = StringIO()
        with (
            patch("sys.argv", ["bootstrap", "--config", str(CONFIG_PATH)]),
            patch("deploy.tdm.bootstrap.execute", new_callable=AsyncMock) as execute_mock,
            redirect_stdout(output),
        ):
            self.assertEqual(main(), 0)
        execute_mock.assert_not_called()
        self.assertFalse(json.loads(output.getvalue())["database_connection_opened"])

    def test_apply_requires_exact_database_confirmation(self) -> None:
        output = StringIO()
        with (
            patch("sys.argv", ["bootstrap", "--config", str(CONFIG_PATH), "--apply"]),
            patch("deploy.tdm.bootstrap.execute", new_callable=AsyncMock) as execute_mock,
            redirect_stdout(output),
        ):
            self.assertEqual(main(), 1)
        execute_mock.assert_not_called()

    def test_database_exception_does_not_expose_credentials(self) -> None:
        output = StringIO()
        with (
            patch("sys.argv", ["bootstrap", "--config", str(CONFIG_PATH), "--check"]),
            patch(
                "deploy.tdm.bootstrap.execute",
                new=AsyncMock(side_effect=RuntimeError("unit-secret-password")),
            ),
            redirect_stdout(output),
        ):
            self.assertEqual(main(), 1)
        self.assertNotIn("unit-secret-password", output.getvalue())
        self.assertEqual(json.loads(output.getvalue())["code"], "core_bootstrap_failed")
