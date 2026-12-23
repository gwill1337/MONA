"""Shared report storage. The caller owns the transaction."""

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from mona_core.db import Agent, AgentAnalysis


def save_analysis(
    db: Session, agent: Agent, anomaly_id: int, response: str, duration_ms: int | None
) -> int | None:
    return db.scalar(
        insert(AgentAnalysis)
        .values(
            anomaly_id=anomaly_id,
            agent_id=agent.id,
            agent_name=agent.name,
            provider=agent.provider,
            model=agent.model,
            response=response,
            duration_ms=duration_ms,
        )
        .on_conflict_do_nothing(index_elements=["anomaly_id", "agent_id"])
        .returning(AgentAnalysis.id)
    )
