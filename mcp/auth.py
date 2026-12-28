import hashlib
from datetime import UTC, datetime, timedelta

from fastmcp.server.auth import AccessToken, AuthContext, TokenVerifier
from sqlalchemy import select, update
from starlette.concurrency import run_in_threadpool

from mona_core.db.session import SessionLocal
from mona_core.db.tables import ApiKey


class ApiKeyVerifier(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        return await run_in_threadpool(self._lookup, token)

    @staticmethod
    def _lookup(token: str) -> AccessToken | None:
        key_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with SessionLocal() as session:
            key = session.scalar(select(ApiKey).where(ApiKey.key_hash == key_hash))
            if key is None or key.status != "active":
                return None
            # The MCP transport binds each SSE session to this key's identity.
            access = AccessToken(
                token=token,
                client_id=f"mona-key-{key.id}",
                scopes=["read", "write"] if key.write_access else ["read"],
            )
            now = datetime.now(UTC)
            cutoff = now - timedelta(minutes=1)
            last = key.last_used_at
            if last is not None and last.tzinfo is None:
                last = last.replace(tzinfo=UTC)
            if last is None or last <= cutoff:
                session.execute(
                    update(ApiKey)
                    .where(
                        ApiKey.id == key.id,
                        ApiKey.revoked_at.is_(None),
                        ApiKey.last_used_at == key.last_used_at,
                    )
                    .values(last_used_at=now)
                    .execution_options(synchronize_session=False)
                )
                session.commit()
            return access


def can_access(ctx: AuthContext) -> bool:
    if ctx.token is None:
        return False
    if ctx.tool is None:
        return "read" in ctx.token.scopes  # Documentation and prompt templates.
    required = ctx.tool.tags & {"read", "write"}
    return bool(required) and required.issubset(ctx.token.scopes)
