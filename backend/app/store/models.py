"""Console store tables: data the console owns itself (requirements 4.1).

admin_users, admin_sessions, permission_grants, favorites, audit_log, content_items,
content_publications, app_versions, scheduled_changes.
They deliberately have no foreign keys to provider tables (regions, operators):
in M3 those live in the dispatch system, so the IDs here are plain strings.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, RecordMixin, new_id, utcnow


class AdminUserRow(RecordMixin, Base):
    __tablename__ = "admin_users"

    username: Mapped[str] = mapped_column(String(40), unique=True)
    display_name: Mapped[str] = mapped_column(String(60))
    role: Mapped[str] = mapped_column(String(20))
    affiliation_operator_id: Mapped[str | None] = mapped_column(String(36))
    region_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    default_region_id: Mapped[str | None] = mapped_column(String(36))
    locale: Mapped[str] = mapped_column(String(10), default="en")
    is_active: Mapped[bool] = mapped_column(default=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    must_change_password: Mapped[bool] = mapped_column(default=False)
    last_login_at: Mapped[datetime | None]
    # Login lockout (FR-AUTH-02): 5 failures within 15 minutes lock for 15 minutes.
    failed_login_count: Mapped[int] = mapped_column(default=0)
    first_failed_login_at: Mapped[datetime | None]
    locked_until: Mapped[datetime | None]


class AdminSessionRow(Base):
    """Server-side session (FR-AUTH-03). Only a hash of the cookie token is stored."""

    __tablename__ = "admin_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("admin_users.id", ondelete="CASCADE"))
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(default=utcnow)

    __table_args__ = (Index("ix_admin_sessions_user_id", "user_id"),)


class PermissionGrantRow(RecordMixin, Base):
    """Allowed actions per module for a role (defaults) or a user (override)."""

    __tablename__ = "permission_grants"

    role: Mapped[str | None] = mapped_column(String(20))
    user_id: Mapped[str | None] = mapped_column(ForeignKey("admin_users.id", ondelete="CASCADE"))
    module: Mapped[str] = mapped_column(String(30))
    actions: Mapped[list[str]] = mapped_column(JSON, default=list)

    __table_args__ = (
        CheckConstraint("(role IS NULL) <> (user_id IS NULL)", name="role_xor_user"),
        UniqueConstraint("role", "user_id", "module", name="uq_permission_grants_target_module"),
    )


class FavoriteRow(Base):
    """A page a user starred in the sidebar (FR-SHELL-02)."""

    __tablename__ = "favorites"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("admin_users.id", ondelete="CASCADE"))
    page_key: Mapped[str] = mapped_column(String(100))
    sort_order: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    __table_args__ = (UniqueConstraint("user_id", "page_key", name="uq_favorites_user_page"),)


class AuditLogRow(RecordMixin, Base):
    """Every create, update, delete and status change (requirements 7.1)."""

    __tablename__ = "audit_log"

    region_id: Mapped[str | None] = mapped_column(String(36))
    actor_user_id: Mapped[str | None] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(20))
    entity: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(36))
    before: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    ts: Mapped[datetime] = mapped_column(default=utcnow, index=True)

    __table_args__ = (Index("ix_audit_log_entity", "entity", "entity_id"),)


class ContentItemRow(RecordMixin, Base):
    """Rider-app content written in the console (requirements 5.2 ContentItem, FR-APP-01..05).

    One table for every kind (banner, spot_bubble, popup, notice, faq); each item is in one
    language. created_by and updated_by are console user IDs. Notices use locale, title,
    body (cleaned HTML) and status; the other fields arrive with their pages (PLAN 10.2,
    10.3).
    """

    __tablename__ = "content_items"

    region_id: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(20))
    locale: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String(500))
    link_url: Mapped[str | None] = mapped_column(String(500))
    category: Mapped[str | None] = mapped_column(String(40))
    popup_type: Mapped[str | None] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10), default="off")
    sort_order: Mapped[int] = mapped_column(default=0)
    publish_from: Mapped[datetime | None]
    publish_to: Mapped[datetime | None]
    created_by: Mapped[str | None] = mapped_column(String(36))
    updated_by: Mapped[str | None] = mapped_column(String(36))

    __table_args__ = (
        Index("ix_content_items_region_kind_created", "region_id", "kind", "created_at"),
    )


class ContentPublicationRow(Base):
    """One Publish of an ordered kind of app content (FR-APP-01): when, by whom, and a
    fingerprint of what was sent, so the page can say whether anything changed since."""

    __tablename__ = "content_publications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    region_id: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(20))
    published_at: Mapped[datetime] = mapped_column(default=utcnow)
    published_by: Mapped[str | None] = mapped_column(String(36))
    item_count: Mapped[int] = mapped_column(default=0)
    fingerprint: Mapped[str] = mapped_column(String(64))

    __table_args__ = (
        Index("ix_content_publications_region_kind_at", "region_id", "kind", "published_at"),
    )


class AppVersionRow(RecordMixin, Base):
    """A registered release of the rider or driver app on one platform (FR-APP-04)."""

    __tablename__ = "app_versions"

    region_id: Mapped[str] = mapped_column(String(36))
    app: Mapped[str] = mapped_column(String(10))
    platform: Mapped[str] = mapped_column(String(10))
    version_name: Mapped[str] = mapped_column(String(20))
    version_code: Mapped[int]
    min_required_code: Mapped[int]
    download_url: Mapped[str] = mapped_column(String(500))
    released_at: Mapped[datetime] = mapped_column(default=utcnow)
    release_notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(String(36))

    __table_args__ = (
        UniqueConstraint(
            "region_id", "app", "platform", "version_code", name="uq_app_versions_code"
        ),
        Index("ix_app_versions_region_released", "region_id", "released_at"),
    )


class ScheduledChangeRow(RecordMixin, Base):
    """A file to apply at a set time (FR-ADM-01, FR-OPS-04): what it holds is kept, checked,
    in `payload` (a schedule's operator and blocks; a service-area file's areas), so the
    change applies exactly what was previewed. `summary` is what lists show."""

    __tablename__ = "scheduled_changes"

    region_id: Mapped[str] = mapped_column(String(36))
    # A schedule's operator (operator accounts see only their own operator's schedules).
    operator_id: Mapped[str | None] = mapped_column(String(36))
    change_type: Mapped[str] = mapped_column(String(30))
    file_name: Mapped[str] = mapped_column(String(200))
    apply_at: Mapped[datetime]
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="scheduled")
    created_by: Mapped[str | None] = mapped_column(String(36))
    applied_at: Mapped[datetime | None]
    failure: Mapped[str | None] = mapped_column(String(60))
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)

    __table_args__ = (
        Index("ix_scheduled_changes_region_status", "region_id", "status", "apply_at"),
        Index("ix_scheduled_changes_due", "status", "apply_at"),
    )
