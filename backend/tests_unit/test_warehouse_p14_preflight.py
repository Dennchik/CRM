"""Ограничения проверки изолированного приёмочного контура."""

import pytest

from deploy.warehouse_p14_preflight import require_isolated_target, require_local_core


def test_local_core_is_accepted():
    require_local_core("local", "postgresql+asyncpg://127.0.0.1:5434/core")


@pytest.mark.parametrize(
    "environment,url",
    [
        ("production", "postgresql+asyncpg://127.0.0.1:5434/core"),
        ("local", None),
        ("local", "postgresql+asyncpg://external.example:5434/core"),
        ("local", "postgresql+asyncpg://127.0.0.1:5432/core"),
        ("local", "postgresql://127.0.0.1:5434/core"),
    ],
)
def test_other_environments_and_connections_are_rejected(environment, url):
    with pytest.raises(ValueError):
        require_local_core(environment, url)


def test_isolated_ready_local_target_is_accepted():
    require_isolated_target("wms-p14-acceptance", "127.0.0.1", 5434, "ready")


@pytest.mark.parametrize(
    "slug,host,port,state",
    [
        ("current-organization", "127.0.0.1", 5434, "ready"),
        ("wms-p14-", "127.0.0.1", 5434, "ready"),
        ("wms-p14-acceptance", "external.example", 5434, "ready"),
        ("wms-p14-acceptance", "127.0.0.1", 5432, "ready"),
        ("wms-p14-acceptance", "127.0.0.1", 5434, "provisioning"),
    ],
)
def test_working_remote_or_unready_target_is_rejected(slug, host, port, state):
    with pytest.raises(ValueError):
        require_isolated_target(slug, host, port, state)
