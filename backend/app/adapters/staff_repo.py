"""SQL for role changes. Matches `docs/db/queries.sql`."""

import json

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


async def has_authenticator(conn: AsyncConnection, uid: str) -> bool:
    found = await conn.scalar(
        text("SELECT 1 FROM totp_secrets WHERE uid = :uid AND confirmed_at IS NOT NULL"),
        {"uid": uid},
    )
    return found is not None


async def record_role_change(
    conn: AsyncConnection, actor: str, uid: str, role: str, department: str | None
) -> None:
    detail = json.dumps({"target": uid, "role": role, "department": department})
    await conn.execute(
        text(
            "INSERT INTO case_events (actor_uid, action, detail) "
            "VALUES (:actor, 'role_changed', CAST(:detail AS jsonb))"
        ),
        {"actor": actor, "detail": detail},
    )


async def save_staff(conn: AsyncConnection, uid: str, role: str, department: str | None) -> None:
    await conn.execute(
        text(
            "INSERT INTO staff (uid, role, department) VALUES (:uid, :role, :department) "
            "ON CONFLICT (uid) DO UPDATE SET role = excluded.role, department = excluded.department"
        ),
        {"uid": uid, "role": role, "department": department},
    )


async def delete_staff(conn: AsyncConnection, uid: str) -> None:
    await conn.execute(text("DELETE FROM staff WHERE uid = :uid"), {"uid": uid})
