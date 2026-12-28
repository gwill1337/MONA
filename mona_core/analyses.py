"""Shared report storage. The caller owns the transaction."""

from sqlalchemy import Select, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from mona_core.db.tables import Agent, AgentAnalysis


def report_query(
    before_id: int | None, limit: int, *, anomaly_id: int | None = None
) -> Select[tuple[AgentAnalysis]]:
    """Select one extra report for the HTTP and MCP pagination cursors."""
    query = select(AgentAnalysis)
    if anomaly_id is not None:
        query = query.where(AgentAnalysis.anomaly_id == anomaly_id)
    if before_id is not None:
        query = query.where(AgentAnalysis.id < before_id)
    return query.order_by(AgentAnalysis.id.desc()).limit(limit + 1)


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
