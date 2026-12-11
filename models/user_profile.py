from __future__ import annotations

from typing import Annotated, Literal, Optional

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints
from pydantic.alias_generators import to_camel

from models.resume_extraction import validate_resume_date


def validate_end_date(value: Optional[str]) -> Optional[str]:
    return validate_resume_date(value, allow_present=True)


ProfileDate = Annotated[Optional[str], AfterValidator(validate_resume_date)]
ProfileEndDate = Annotated[Optional[str], AfterValidator(validate_end_date)]
NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
SourceIds = Annotated[list[NonEmptyText], Field(min_length=1)]
SkillCategory = Literal["language", "framework", "database", "cloud", "tool", "other"]


class ProfileModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )


class ProfileLink(ProfileModel):
    type: Literal["linkedin", "github", "portfolio", "other"]
    url: NonEmptyText


class ProfilePersonalInfo(ProfileModel):
    full_name: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    location: Optional[str]
    links: list[ProfileLink]


class ProfileClaim(ProfileModel):
    text: NonEmptyText
    skills: list[NonEmptyText]
    source_ids: SourceIds


class ProfileExperience(ProfileModel):
    company: Optional[str]
    title: Optional[str]
    location: Optional[str]
    start_date: ProfileDate
    end_date: ProfileEndDate
    source_ids: SourceIds
    claims: list[ProfileClaim]


class ProfileProject(ProfileModel):
    name: Optional[str]
    description: Optional[str]
    source_ids: SourceIds
    claims: list[ProfileClaim]


class ProfileEducation(ProfileModel):
    institution: Optional[str]
    degree: Optional[str]
    field_of_study: Optional[str]
    start_date: ProfileDate
    end_date: ProfileEndDate
    source_ids: SourceIds


class ProfileCertification(ProfileModel):
    name: Optional[str]
    issuer: Optional[str]
    date: ProfileDate
    source_ids: SourceIds


class ProfileSkill(ProfileModel):
    name: NonEmptyText
    category: SkillCategory
    source_ids: SourceIds


class ProfileConflictValue(ProfileModel):
    value: NonEmptyText
    source_ids: SourceIds


class ProfileConflict(ProfileModel):
    field: NonEmptyText = Field(description="Path to the conflicting field in the draft.")
    values: list[ProfileConflictValue] = Field(min_length=2)


class UserProfileDraft(ProfileModel):
    """Consolidated career evidence before permanent profile IDs are assigned."""

    personal_info: ProfilePersonalInfo
    experiences: list[ProfileExperience]
    projects: list[ProfileProject]
    education: list[ProfileEducation]
    certifications: list[ProfileCertification]
    skills: list[ProfileSkill]
    conflicts: list[ProfileConflict]
