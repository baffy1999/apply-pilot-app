import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from evals.profile_eval import CASES, check_profile
from models.user_profile import UserProfileDraft
from services.profile_service import generate_profile_draft


def load_case(name):
    return json.loads((CASES / f"{name}.json").read_text(encoding="utf-8"))


def test_profile_generation_sends_only_evidence_and_returns_a_draft():
    case = load_case("overlap_with_date_conflict")
    draft = UserProfileDraft.model_validate(case["reference"])
    parse = AsyncMock(return_value=SimpleNamespace(output_parsed=draft))
    client = SimpleNamespace(responses=SimpleNamespace(parse=parse))

    result = asyncio.run(generate_profile_draft(case["evidence"], client=client))

    assert result is draft
    assert json.loads(parse.await_args.kwargs["input"]) == case["evidence"]
    assert parse.await_args.kwargs["text_format"] is UserProfileDraft
    assert check_profile(case, result.model_dump(by_alias=True)) == []


def test_profile_generation_rejects_a_claim_with_an_unknown_source():
    case = load_case("overlap_with_date_conflict")
    case["reference"]["experiences"][0]["claims"][0]["sourceIds"] = ["invented"]
    draft = UserProfileDraft.model_validate(case["reference"])
    client = SimpleNamespace(
        responses=SimpleNamespace(
            parse=AsyncMock(return_value=SimpleNamespace(output_parsed=draft))
        )
    )

    with pytest.raises(ValueError, match="outside the supplied evidence"):
        asyncio.run(generate_profile_draft(case["evidence"], client=client))


@pytest.mark.parametrize("name", ["overlap_with_date_conflict", "distinct_roles"])
def test_reference_profile_passes_deterministic_checks(name):
    case = load_case(name)

    assert check_profile(case, case["reference"]) == []


def test_evaluator_rejects_invalid_output_and_invented_facts():
    case = load_case("overlap_with_date_conflict")
    assert check_profile(case, {})[0].startswith("Invalid profile schema")

    output = case["reference"]
    output["experiences"][0]["location"] = "Atlanta"
    output["experiences"][0]["claims"][0]["sourceIds"] = ["unselected:experience:1"]

    errors = check_profile(case, output)
    assert any("location: value absent" in error for error in errors)
    assert any("unknown source IDs" in error for error in errors)


def test_evaluator_rejects_dropped_conflict_and_duplicate_claim():
    case = load_case("overlap_with_date_conflict")
    output = case["reference"]
    output["conflicts"] = []
    angular_claim = output["experiences"][0]["claims"][0]
    output["experiences"][0]["claims"][1] = dict(angular_claim)

    errors = check_profile(case, output)
    assert any("duplicate claim text" in error for error in errors)
    assert any("Conflicts differ" in error for error in errors)


def test_evaluator_rejects_collapsing_distinct_roles():
    case = load_case("distinct_roles")
    output = case["reference"]
    first, second = output["experiences"]
    first["claims"].extend(second["claims"])
    first["sourceIds"].extend(second["sourceIds"])
    output["experiences"] = [first]

    errors = check_profile(case, output)
    assert "Unexpected number of experiences or claims per experience" in errors
