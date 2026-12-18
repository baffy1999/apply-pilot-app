import asyncio
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy import select

from models.outbox_event import OutboxEvent
from services import outbox_worker


def test_lists_only_pending_event_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    event_ids = [uuid4(), uuid4()]
    result = MagicMock()
    result.all.return_value = event_ids
    session = MagicMock()
    session.scalars = AsyncMock(return_value=result)
    session_context = MagicMock()
    session_context.__aenter__.return_value = session
    monkeypatch.setattr(outbox_worker, "AsyncSessionFactory", lambda: session_context)

    assert asyncio.run(outbox_worker.list_pending_event_ids()) == event_ids

    session.scalars.assert_awaited_once()
    query = session.scalars.await_args.args[0]
    assert query.compare(
        select(OutboxEvent.id)
        .where(OutboxEvent.processed_at.is_(None))
        .order_by(OutboxEvent.created_at, OutboxEvent.id)
    )
    session_context.__aexit__.assert_awaited_once()


def test_poller_backs_off_when_empty_and_resets_when_work_arrives(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    event_id = uuid4()
    polls = AsyncMock(side_effect=[[], [], [], [], [], [event_id], []])
    delays = []

    async def record_delay(seconds: int) -> None:
        delays.append(seconds)
        if len(delays) == 7:
            raise asyncio.CancelledError

    monkeypatch.setattr(outbox_worker, "list_pending_event_ids", polls)
    monkeypatch.setattr(outbox_worker, "generate_pending_draft", AsyncMock())
    monkeypatch.setattr(outbox_worker.asyncio, "sleep", record_delay)
    caplog.set_level("INFO", logger=outbox_worker.__name__)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(outbox_worker.poll_outbox(MagicMock()))

    assert delays == [1, 2, 4, 8, 8, 1, 1]
    assert any(str(event_id) in message for message in caplog.messages)


@pytest.mark.parametrize(("failure_count", "expected_attempts"), [(0, 1), (2, 3), (3, 3)])
def test_draft_generation_retries_timeouts(
    monkeypatch: pytest.MonkeyPatch, failure_count: int, expected_attempts: int
) -> None:
    resume_ids = [uuid4(), uuid4()]
    repository = MagicMock()
    repository.list_active_resume_ids = AsyncMock(return_value=resume_ids)
    monkeypatch.setattr(outbox_worker, "ResumeRepository", lambda session: repository)
    session_context = MagicMock()
    monkeypatch.setattr(outbox_worker, "AsyncSessionFactory", lambda: session_context)
    delays = AsyncMock()
    monkeypatch.setattr(outbox_worker.asyncio, "sleep", delays)

    async def generate(*args, **kwargs):
        session_context.__aexit__.assert_awaited_once()
        if generator.await_count <= failure_count:
            raise asyncio.TimeoutError

    generator = AsyncMock(side_effect=generate)
    monkeypatch.setattr(outbox_worker, "generate_profile_draft_from_resumes", generator)
    client = MagicMock()

    if failure_count == 3:
        with pytest.raises(asyncio.TimeoutError):
            asyncio.run(outbox_worker.generate_pending_draft(client))
    else:
        asyncio.run(outbox_worker.generate_pending_draft(client))

    repository.list_active_resume_ids.assert_awaited_once()
    assert generator.await_count == expected_attempts
    assert delays.await_count == expected_attempts - 1
    for call in generator.await_args_list:
        assert call.args == (resume_ids,)
        assert call.kwargs["client"] is client


@pytest.mark.parametrize("fails", [False, True])
def test_poller_cools_down_on_failure_and_skips_completed_batches(
    monkeypatch: pytest.MonkeyPatch, fails: bool
) -> None:
    batch = [uuid4(), uuid4()]
    monkeypatch.setattr(
        outbox_worker, "list_pending_event_ids", AsyncMock(side_effect=[batch, batch])
    )
    build = AsyncMock(side_effect=[ValueError("bad draft") if fails else None, None])
    monkeypatch.setattr(outbox_worker, "generate_pending_draft", build)
    delays = []

    async def record_delay(seconds: int) -> None:
        delays.append(seconds)
        if len(delays) == 2:
            raise asyncio.CancelledError

    monkeypatch.setattr(outbox_worker.asyncio, "sleep", record_delay)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(outbox_worker.poll_outbox(MagicMock()))

    assert delays == ([10, 1] if fails else [1, 1])
    assert build.await_count == (2 if fails else 1)
