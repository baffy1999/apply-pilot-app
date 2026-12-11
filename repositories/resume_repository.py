from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID
from uuid import uuid4

from sqlalchemy import delete as sql_delete
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from models import (
    Certification,
    Education,
    Experience,
    OutboxEvent,
    Project,
    Resume,
    ResumeStatus,
    Skill,
    UserInfo,
)
from models.resume_extraction import ResumeContentExtraction


class DuplicateResumeError(Exception):
    """Raised when a resume with the same content hash already exists."""


class ResumeNotFoundError(Exception):
    """Raised when a resume cannot be found."""


class ResumeDeletionInProgressError(Exception):
    """Raised when another request has already claimed the resume deletion."""


@dataclass(frozen=True)
class ResumeDeletionTarget:
    resume_id: UUID
    file_url: Optional[str]


@dataclass(frozen=True)
class ResumeEvidence:
    source_id: str
    resume_id: UUID
    section: str
    fields: dict[str, str]


class ResumeRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def exists_by_content_hash(self, content_hash: str) -> bool:
        resume_id = await self.session.scalar(
            select(Resume.id).where(Resume.content_hash == content_hash).limit(1)
        )
        return resume_id is not None

    async def list_active_resume_ids(self) -> list[UUID]:
        result = await self.session.scalars(
            select(Resume.id).where(Resume.status == ResumeStatus.ACTIVE)
        )
        return list(result.all())

    async def load_profile_evidence(self, resume_ids: list[UUID]) -> list[ResumeEvidence]:
        """Read evidence from selected active resumes without merging their facts."""
        selected_ids = list(dict.fromkeys(resume_ids))
        if not selected_ids:
            return []

        result = await self.session.scalars(
            select(Resume)
            .where(Resume.id.in_(selected_ids), Resume.status == ResumeStatus.ACTIVE)
            .options(
                selectinload(Resume.user_info),
                selectinload(Resume.experiences),
                selectinload(Resume.projects),
                selectinload(Resume.education),
                selectinload(Resume.certifications),
                selectinload(Resume.skills),
            )
        )
        resumes = {resume.id: resume for resume in result.all()}
        if len(resumes) != len(selected_ids):
            raise ResumeNotFoundError("One or more selected resumes are missing or inactive.")

        evidence = []
        for resume_id in selected_ids:
            resume = resumes[resume_id]
            sections = (
                (
                    "personal_info",
                    [resume.user_info] if resume.user_info else [],
                    ("name", "email", "phone", "address"),
                ),
                (
                    "experience",
                    resume.experiences,
                    ("company", "title", "location", "start_date", "end_date", "description"),
                ),
                ("project", resume.projects, ("name", "description")),
                (
                    "education",
                    resume.education,
                    ("institution", "degree", "field_of_study", "start_date", "end_date"),
                ),
                ("certification", resume.certifications, ("name", "issuer", "date")),
                ("skill", resume.skills, ("name",)),
            )
            for section, rows, field_names in sections:
                for row in sorted(rows, key=lambda row: row.id):
                    fields = {
                        name: value
                        for name in field_names
                        if (value := getattr(row, name)) is not None and value.strip()
                    }
                    if fields:
                        evidence.append(
                            ResumeEvidence(
                                source_id=f"{resume_id}:{section}:{row.id}",
                                resume_id=resume_id,
                                section=section,
                                fields=fields,
                            )
                        )
        return evidence

    async def claim_for_deletion(self, resume_id: UUID) -> ResumeDeletionTarget:
        try:
            resume = await self.session.scalar(
                select(Resume)
                .where(Resume.id == resume_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if resume is None:
                raise ResumeNotFoundError
            if resume.status == ResumeStatus.DELETING:
                raise ResumeDeletionInProgressError

            was_active = resume.status == ResumeStatus.ACTIVE
            resume.status = ResumeStatus.DELETING
            resume.deletion_attempts += 1
            resume.last_deletion_attempt_at = datetime.now(timezone.utc)

            if was_active:
                self.session.add(
                    OutboxEvent(
                        resume_id=resume_id, event_type="RESUME_DELETION_REQUESTED"
                    )
                )

            target = ResumeDeletionTarget(resume_id=resume.id, file_url=resume.file_url)
            await self.session.commit()
            return target
        except Exception:
            await self.session.rollback()
            raise

    async def mark_deletion_failed(self, resume_id: UUID) -> None:
        try:
            await self.session.execute(
                update(Resume)
                .where(Resume.id == resume_id)
                .values(status=ResumeStatus.DELETE_FAILED)
            )
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise

    async def delete(self, resume_id: UUID) -> None:
        try:
            await self.session.execute(
                sql_delete(Resume).where(Resume.id == resume_id)
            )
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise

    async def create(
        self,
        *,
        resume_id: UUID,
        content_hash: str,
        file_url: str,
        extraction: ResumeContentExtraction,
    ) -> None:
        try:
            resume = Resume(
                id=resume_id,
                content_hash=content_hash,
                file_url=file_url,
            )

            if extraction.user_info is not None:
                resume.user_info = UserInfo(**extraction.user_info.model_dump())

            if extraction.experiences:
                resume.experiences = [
                    Experience(**experience.model_dump())
                    for experience in extraction.experiences
                ]

            if extraction.projects:
                resume.projects = [
                    Project(**project.model_dump())
                    for project in extraction.projects
                ]

            if extraction.education:
                resume.education = [
                    Education(**education.model_dump())
                    for education in extraction.education
                ]

            if extraction.certifications:
                resume.certifications = [
                    Certification(**certification.model_dump())
                    for certification in extraction.certifications
                ]

            if extraction.skills:
                resume.skills = await self._get_or_create_skills(extraction.skills)

            self.session.add(resume)
            self.session.add(
                OutboxEvent(resume_id=resume_id, event_type="RESUME_CREATED")
            )
            await self.session.commit()
        except IntegrityError as error:
            await self.session.rollback()
            if await self.exists_by_content_hash(content_hash):
                raise DuplicateResumeError from error
            raise
        except Exception:
            await self.session.rollback()
            raise

    async def _get_or_create_skills(self, skill_names: list[str]) -> list[Skill]:
        unique_names = list(
            dict.fromkeys(name.strip() for name in skill_names if name.strip())
        )
        if not unique_names:
            return []

        await self.session.execute(
            insert(Skill)
            .values(
                [
                    {"id": uuid4(), "name": name}
                    for name in unique_names
                ]
            )
            .on_conflict_do_nothing(index_elements=[Skill.name])
        )
        skills = list(
            (
                await self.session.scalars(
                    select(Skill).where(Skill.name.in_(unique_names))
                )
            ).all()
        )
        skills_by_name = {skill.name: skill for skill in skills}
        return [skills_by_name[name] for name in unique_names]
