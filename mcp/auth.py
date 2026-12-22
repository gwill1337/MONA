import hashlib

from fastmcp.server.auth import AccessToken, AuthContext, TokenVerifier
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from mona_core.db import ApiKey, SessionLocal


class ApiKeyVerifier(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        return await run_in_threadpool(self._lookup, token)

    @staticmethod
    def _lookup(token: str) -> AccessToken | None:
        key_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with SessionLocal() as session:
            key = session.scalar(select(ApiKey).where(ApiKey.key_hash == key_hash))
            if key is None:
                return None
            # The MCP transport binds each SSE session to this key's identity.
            return AccessToken(
                token=token,
                client_id=f"mona-key-{key.id}",
                scopes=["read", "write"] if key.write_access else ["read"],
            )


def can_access(ctx: AuthContext) -> bool:
    if ctx.token is None:
        return False
    if ctx.tool is None:
        return "read" in ctx.token.scopes  # Documentation and prompt templates.
    required = ctx.tool.tags & {"read", "write"}
    return bool(required) and required.issubset(ctx.token.scopes)
