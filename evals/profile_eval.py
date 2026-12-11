"""Run deterministic checks on a profile JSON response for one golden case."""

import argparse
import asyncio
import json
from pathlib import Path

from openai import AsyncOpenAI, OpenAIError
from pydantic import ValidationError

from config import OPENAI_API_KEY
from models.user_profile import UserProfileDraft
from services.profile_service import generate_profile_draft


CASES = Path(__file__).with_name("profile_cases")
STRUCTURED_FIELDS = {
    "experience": ("company", "title", "location", "start_date", "end_date"),
    "project": ("name",),
    "education": ("institution", "degree", "field_of_study", "start_date", "end_date"),
    "certification": ("name", "issuer", "date"),
}


def normalize(value: str) -> str:
    return " ".join(value.casefold().split())


def check_profile(case: dict, output: dict) -> list[str]:
    try:
        draft = UserProfileDraft.model_validate(output)
    except ValidationError as error:
        return [f"Invalid profile schema: {error}"]

    evidence = {item["source_id"]: item for item in case["evidence"]}
    errors = []

    def cited_rows(source_ids, label):
        unknown = set(source_ids) - evidence.keys()
        if unknown:
            errors.append(f"{label}: unknown source IDs {sorted(unknown)}")
        return [evidence[source_id] for source_id in source_ids if source_id in evidence]

    sections = (
        ("experience", draft.experiences),
        ("project", draft.projects),
        ("education", draft.education),
        ("certification", draft.certifications),
    )
    for section, items in sections:
        for index, item in enumerate(items):
            label = f"{section}[{index}]"
            sources = cited_rows(item.source_ids, label)
            if any(source["section"] != section for source in sources):
                errors.append(f"{label}: cited a source from a different section")
            for field in STRUCTURED_FIELDS[section]:
                value = getattr(item, field)
                if value is not None and not any(
                    source["section"] == section
                    and normalize(source["fields"].get(field, "")) == normalize(value)
                    for source in sources
                ):
                    errors.append(f"{label}.{field}: value absent from cited evidence")

            claim_texts = set()
            for claim_index, claim in enumerate(getattr(item, "claims", [])):
                claim_label = f"{label}.claims[{claim_index}]"
                cited_rows(claim.source_ids, claim_label)
                if set(claim.source_ids) - set(item.source_ids):
                    errors.append(f"{claim_label}: cited a source outside its parent")
                text = normalize(claim.text).rstrip(".!?")
                if text in claim_texts:
                    errors.append(f"{claim_label}: duplicate claim text")
                claim_texts.add(text)

    personal_sources = [
        row["fields"] for row in evidence.values() if row["section"] == "personal_info"
    ]
    for output_field, source_field in (
        ("full_name", "name"), ("email", "email"), ("phone", "phone"), ("location", "address")
    ):
        value = getattr(draft.personal_info, output_field)
        if value is not None and not any(
            normalize(source.get(source_field, "")) == normalize(value)
            for source in personal_sources
        ):
            errors.append(f"personal_info.{output_field}: value absent from evidence")
    if draft.personal_info.links:
        errors.append("personal_info.links: the current evidence format has no typed links")

    for index, skill in enumerate(draft.skills):
        cited_rows(skill.source_ids, f"skills[{index}]")
    for conflict in draft.conflicts:
        for value in conflict.values:
            cited_rows(value.source_ids, conflict.field)

    expected = case["expected"]
    if sorted(len(item.claims) for item in draft.experiences) != sorted(
        expected["experience_claim_counts"]
    ):
        errors.append("Unexpected number of experiences or claims per experience")

    def conflict_signature(conflict):
        return (
            conflict["field"],
            sorted((value["value"], sorted(value["sourceIds"])) for value in conflict["values"]),
        )

    serialized = draft.model_dump(by_alias=True)
    actual_conflicts = sorted(map(conflict_signature, serialized["conflicts"]))
    if actual_conflicts != sorted(map(conflict_signature, expected["conflicts"])):
        errors.append("Conflicts differ from the expected fields, values, or citations")
    return errors


async def generate_eval_output(evidence: list[dict]) -> dict:
    if not OPENAI_API_KEY:
        raise ValueError("Set OPENAI_API_KEY before running a live eval.")
    async with AsyncOpenAI(api_key=OPENAI_API_KEY) as client:
        draft = await generate_profile_draft(evidence, client=client)
    return draft.model_dump(mode="json", by_alias=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=sorted(path.stem for path in CASES.glob("*.json")))
    parser.add_argument("output", nargs="?", type=Path, help="Defaults to the case's reference JSON")
    parser.add_argument("--generate", action="store_true", help="Generate and check a live model response")
    args = parser.parse_args()
    if args.generate and args.output:
        parser.error("Choose either --generate or a saved output file.")
    case = json.loads((CASES / f"{args.case}.json").read_text(encoding="utf-8"))
    if args.generate:
        try:
            output = asyncio.run(generate_eval_output(case["evidence"]))
        except (OpenAIError, ValueError) as error:
            print(f"Generation failed ({type(error).__name__}): {error}")
            return 1
        print(json.dumps(output, indent=2))
    else:
        output = json.loads(args.output.read_text(encoding="utf-8")) if args.output else case["reference"]
    errors = check_profile(case, output)
    print(f"{case['name']}: {'FAIL' if errors else 'PASS'} (deterministic checks)")
    for error in errors:
        print(f"- {error}")
    print("Manual review:")
    for item in case["expected"]["review"]:
        print(f"- {item}")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
