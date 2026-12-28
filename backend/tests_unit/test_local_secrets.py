"""Файловый провайдер локального API/Worker без внешнего Vault."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from app.platform_core.database_registry.ports import DatabaseCredentials
from app.platform_core.database_registry.secrets import FileSecretProvider


class LocalSecretsTests(unittest.IsolatedAsyncioTestCase):
    async def test_credentials_are_shared_by_independent_instances(self) -> None:
        with TemporaryDirectory() as directory:
            first = FileSecretProvider(root=Path(directory), environment="local")
            second = FileSecretProvider(root=Path(directory), environment="local")
            credentials = DatabaseCredentials(username="unit_role", password="unit-only-secret")
            await first.store("crystal/tenant/runtime", credentials)
            self.assertEqual(await second.resolve("crystal/tenant/runtime"), credentials)
            self.assertNotIn(credentials.password, repr(credentials))

    async def test_update_and_delete_are_visible_to_other_instances(self) -> None:
        with TemporaryDirectory() as directory:
            first = FileSecretProvider(root=Path(directory), environment="test")
            second = FileSecretProvider(root=Path(directory), environment="test")
            await first.store("a/runtime", DatabaseCredentials("one", "unit-old"))
            await first.store("a/runtime", DatabaseCredentials("two", "unit-new"))
            self.assertEqual((await second.resolve("a/runtime")).username, "two")
            await first.delete("a/runtime")
            with self.assertRaises(RuntimeError):
                await second.resolve("a/runtime")

    async def test_path_escape_is_rejected(self) -> None:
        with TemporaryDirectory() as directory:
            provider = FileSecretProvider(root=Path(directory), environment="test")
            for reference in ("../escape", "/absolute", "a/../escape", "a//runtime"):
                with self.subTest(reference=reference), self.assertRaises(ValueError):
                    await provider.store(reference, DatabaseCredentials("unit", "unit-secret"))

    async def test_dotted_references_do_not_collide(self) -> None:
        with TemporaryDirectory() as directory:
            provider = FileSecretProvider(root=Path(directory), environment="test")
            await provider.store("a/runtime.one", DatabaseCredentials("one", "unit-secret"))
            await provider.store("a/runtime.two", DatabaseCredentials("two", "unit-secret"))
            self.assertEqual((await provider.resolve("a/runtime.one")).username, "one")
            self.assertEqual((await provider.resolve("a/runtime.two")).username, "two")

    async def test_production_cannot_use_file_provider(self) -> None:
        with TemporaryDirectory() as directory, self.assertRaises(RuntimeError):
            FileSecretProvider(root=Path(directory), environment="production")
