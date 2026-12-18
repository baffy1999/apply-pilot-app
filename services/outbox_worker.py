import asyncio
import logging
from uuid import UUID

from openai import APIConnectionError, APIStatusError, AsyncOpenAI
from sqlalchemy import select

from config import OPENAI_API_KEY
from database import AsyncSessionFactory
from models.outbox_event import OutboxEvent
from repositories.resume_repository import ResumeRepository
from services.profile_service import generate_profile_draft_from_resumes


POLL_INTERVAL_SECONDS = 1
MAX_IDLE_INTERVAL_SECONDS = 8
DRAFT_TIMEOUT_SECONDS = 60
MAX_DRAFT_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 1
FAILED_BATCH_DELAY_SECONDS = 10
logger = logging.getLogger(__name__)


async def list_pending_event_ids() -> list[UUID]:
    async with AsyncSessionFactory() as session:
        result = await session.scalars(
            select(OutboxEvent.id)
            .where(OutboxEvent.processed_at.is_(None))
            .order_by(OutboxEvent.created_at, OutboxEvent.id)
        )
        return list(result.all())


async def generate_pending_draft(client: AsyncOpenAI) -> None:
    async with AsyncSessionFactory() as session:
        resume_ids = await ResumeRepository(session).list_active_resume_ids()

    if not resume_ids:
        logger.info("No active résumés. Skipping draft generation.")
        return

    for attempt in range(1, MAX_DRAFT_ATTEMPTS + 1):
        try:
            await asyncio.wait_for(
                generate_profile_draft_from_resumes(
                    resume_ids, session_factory=AsyncSessionFactory, client=client
                ),
                timeout=DRAFT_TIMEOUT_SECONDS,
            )
            logger.info("Generated a profile draft from %d active résumés", len(resume_ids))
            return
        except (asyncio.TimeoutError, APIConnectionError, APIStatusError) as error:
            if isinstance(error, APIStatusError) and (
                error.status_code not in (408, 409, 429) and error.status_code < 500
            ):
                raise
            if attempt == MAX_DRAFT_ATTEMPTS:
                raise
            logger.warning(
                "Draft attempt %d failed (%s). Retrying.", attempt, type(error).__name__
            )
            await asyncio.sleep(RETRY_DELAY_SECONDS)


async def poll_outbox(client: AsyncOpenAI) -> None:
    interval = POLL_INTERVAL_SECONDS
    previous_ids: list[UUID] = []
    handled_ids: list[UUID] = []

    while True:
        pending_ids = await list_pending_event_ids()
        if pending_ids != previous_ids:
            logger.info("Pending outbox event IDs: %s", pending_ids)
            previous_ids = pending_ids

        if pending_ids:
            interval = POLL_INTERVAL_SECONDS
            if pending_ids != handled_ids:
                try:
                    await generate_pending_draft(client)
                except Exception as error:
                    logger.error(
                        "Draft generation failed (%s). Events remain pending.",
                        type(error).__name__,
                    )
                    await asyncio.sleep(FAILED_BATCH_DELAY_SECONDS)
                    continue
                # Until drafts are saved, suppress repeat calls for this batch in memory.
                handled_ids = pending_ids
        else:
            handled_ids = []
        await asyncio.sleep(interval)
        if not pending_ids:
            interval = min(interval * 2, MAX_IDLE_INTERVAL_SECONDS)


async def main() -> None:
    if not OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY is not configured.")
    async with AsyncOpenAI(api_key=OPENAI_API_KEY, max_retries=0) as client:
        await poll_outbox(client)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    logger.info("Polling the outbox for pending events")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Outbox poller stopped")
