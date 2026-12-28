import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TenantProductEntitlement(Base):
    """Платформенное право организации использовать продукт; не является фактом установки."""

    __tablename__ = "tenant_product_entitlements"
    __table_args__ = (
        CheckConstraint(
            "status IN ('granted', 'revoked')",
            name="ck_tenant_product_entitlements_status",
        ),
        CheckConstraint(
            "length(trim(product_code)) > 0",
            name="ck_tenant_product_entitlements_product_code",
        ),
        CheckConstraint(
            "valid_until IS NULL OR valid_from IS NULL OR valid_until > valid_from",
            name="ck_tenant_product_entitlements_validity",
        ),
        Index("ix_tenant_product_entitlements_status", "tenant_id", "status"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    product_code: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="granted", server_default=text("'granted'")
    )
    source: Mapped[str] = mapped_column(
        String(40), nullable=False, default="platform", server_default=text("'platform'")
    )
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    granted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class TenantProductInstallation(Base):
    """Установка продукта в организации с зафиксированной версией manifest."""

    __tablename__ = "tenant_product_installations"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "product_code", name="uq_tenant_product_installations_product"
        ),
        CheckConstraint(
            "status IN ('installing', 'installed', 'active', 'suspended', 'disabling', 'disabled')",
            name="ck_tenant_product_installations_status",
        ),
        CheckConstraint(
            "length(trim(product_code)) > 0",
            name="ck_tenant_product_installations_product_code",
        ),
        Index("ix_tenant_product_installations_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    product_code: Mapped[str] = mapped_column(String(64), nullable=False)
    manifest_version: Mapped[str] = mapped_column(String(32), nullable=False)
    manifest_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="installed", server_default=text("'installed'")
    )
    installed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class TenantProductConfiguration(Base):
    """Tenant-конфигурация установленного продукта без хранения секретов."""

    __tablename__ = "tenant_product_configurations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "product_code"],
            ["tenant_product_installations.tenant_id", "tenant_product_installations.product_code"],
            ondelete="CASCADE",
            name="fk_tenant_product_configurations_installation",
        ),
        CheckConstraint(
            "jsonb_typeof(configuration) = 'object'",
            name="ck_tenant_product_configurations_object",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    product_code: Mapped[str] = mapped_column(String(64), primary_key=True)
    configuration: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
