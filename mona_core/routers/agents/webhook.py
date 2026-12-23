"""Admin-only test delivery using the current webhook form."""

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from mona_core import custom_agent, webhook_delivery
from mona_core.routers.agents.crud import AGENTS, request_key
from mona_core.schemas.agent import WebhookTest
from mona_core.security import admin_router, get_db


@admin_router.post(AGENTS + "/webhook/test")
async def test_webhook(body: WebhookTest, db: Session = Depends(get_db)):
    try:
        key = request_key(body, db, "webhook")
        status_code = await webhook_delivery.send(
            body.base_url, key, body.prompt, webhook_delivery.SAMPLE
        )
        return {"status": status_code}
    except custom_agent.AgentError as exc:
        raise HTTPException(400, str(exc)) from None
