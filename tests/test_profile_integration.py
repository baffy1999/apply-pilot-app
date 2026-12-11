import asyncio
import json
from uuid import uuid4

import httpx
import pytest
from openai import AsyncOpenAI
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection, async_sessionmaker, create_async_engine

from config import DATABASE_URL
from models.resume_extraction import Experience, ResumeContentExtraction
from repositories.resume_repository import ResumeRepository
from services.profile_service import generate_profile_draft_from_resumes


def test_generate_profile_draft_from_two_saved_resumes() -> None:
    async def scenario() -> None:
        engine = create_async_engine(DATABASE_URL, connect_args={"timeout": 2})
        try:
            try:
                connection = await engine.connect()
            except (OSError, SQLAlchemyError) as error:
                pytest.skip(f"PostgreSQL is unavailable: {type(error).__name__}")

            try:
                transaction = await connection.begin()
                # Repository commits release savepoints. Roll back the test's outer
                # transaction so the synthetic rows never stay in the database.
                try:
                    await generate_from_saved_resumes(connection)
                finally:
                    await transaction.rollback()
            finally:
                await connection.close()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


async def generate_from_saved_resumes(connection: AsyncConnection) -> None:
    first_id, second_id = uuid4(), uuid4()
    descriptions = ["Built Angular screens.", "Developed Angular interfaces."]
    session_factory = async_sessionmaker(connection, join_transaction_mode="create_savepoint")
    async with session_factory() as session:
        repository = ResumeRepository(session)
        for resume_id, description in zip((first_id, second_id), descriptions):
            await repository.create(
                resume_id=resume_id,
                content_hash=resume_id.hex * 2,
                file_url=f"/synthetic/{resume_id}.pdf",
                extraction=ResumeContentExtraction(
                    experiences=[
                        Experience(
                            company="Example Software",
                            title="Software Engineer",
                            description=description,
                        ),
                    ],
                ),
            )

    received_source_ids = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/responses"
        body = json.loads(request.content)
        sent_evidence = json.loads(body["input"])
        assert [item["resume_id"] for item in sent_evidence] == [str(first_id), str(second_id)]
        assert [item["fields"]["description"] for item in sent_evidence] == descriptions
        assert all(item["section"] == "experience" for item in sent_evidence)
        received_source_ids.extend(item["source_id"] for item in sent_evidence)
        assert len(set(received_source_ids)) == 2
        for resume_id, source_id in zip((first_id, second_id), received_source_ids):
            assert source_id.startswith(f"{resume_id}:experience:")

        draft = {
            "personalInfo": {
                "fullName": None, "email": None, "phone": None, "location": None, "links": [],
            },
            "experiences": [{
                "company": "Example Software",
                "title": "Software Engineer",
                "location": None,
                "startDate": None,
                "endDate": None,
                "sourceIds": received_source_ids,
                "claims": [{
                    "text": "Built Angular screens.",
                    "skills": ["Angular"],
                    "sourceIds": received_source_ids,
                }],
            }],
            "projects": [],
            "education": [],
            "certifications": [],
            "skills": [],
            "conflicts": [],
        }
        return httpx.Response(200, json={
            "id": "resp_profile_test",
            "object": "response",
            "created_at": 0,
            "model": body["model"],
            "status": "completed",
            "output": [{
                "id": "msg_profile_test",
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": json.dumps(draft), "annotations": []}],
            }],
        })

    transport = httpx.MockTransport(respond)
    async with AsyncOpenAI(
        api_key="test-key",
        base_url="https://profile-test.invalid/v1",
        http_client=httpx.AsyncClient(transport=transport),
    ) as client:
        draft = await generate_profile_draft_from_resumes(
            [first_id, second_id], session_factory=session_factory, client=client
        )

    assert len(draft.experiences) == 1
    claim = draft.experiences[0].claims[0]
    assert claim.text == "Built Angular screens."
    assert claim.source_ids == received_source_ids
