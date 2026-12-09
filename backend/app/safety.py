"""Medical safety layer: flags things the doctor must look at before approving.

Flags never block or silently change content; they are shown at the top of the
approval screen. Two sources: fixed rules (cheap, predictable) and a model review.
"""
import re
from typing import Literal

from pydantic import BaseModel

from app.config import settings
from app.content import Draft
from app.llm import Usage, complete_json

Category = Literal[
    "medication_dosage", "treatment_advice", "dangerous_advice", "emergency_content",
    "age_specific_guidance", "unsupported_claim", "conflicting_sources", "unverified_sources",
    "feedback_note",  # part of the doctor's change request that was not applied, and why
]  # fmt: skip

REVIEWER_PROMPT = """You are a medical safety reviewer for patient-education posts that a doctor will approve.

Compare the content with the verified claims and list every point the doctor must double-check:
- medication_dosage: any medicine dose or dosing interval.
- treatment_advice: advice to start, stop or choose a treatment.
- dangerous_advice: anything that could cause harm if followed.
- emergency_content: guidance about emergencies or when to seek urgent care (flag so the doctor confirms it).
- age_specific_guidance: thresholds or advice that depend on age or weight.
- unsupported_claim: a medical statement in the content that the verified claims do not support.

severity: high = could cause harm or is unsupported; warning = needs a clinical check; info = for awareness.
message: one sentence quoting or naming the exact text concerned.
Return an empty list if there is nothing to flag. Do not flag style."""

# A number followed by a dose unit, or a per-weight dose.
DOSE = re.compile(r"\b\d+(?:[.,]\d+)?\s?(?:mg|mcg|µg|ml|iu|units?)\b|\bmg\s?/\s?kg\b", re.IGNORECASE)
EMERGENCY = re.compile(
    r"\b(?:emergency|urgent(?:ly)?|immediately|right away|straight away|ambulance|a&e|call (?:999|911|111|1122))\b",
    re.IGNORECASE,
)
AGE = re.compile(
    r"\b(?:under|over|younger than|older than|less than|below|above)\s+\d+\s+(?:days?|weeks?|months?|years?)\b"
    r"|\b\d+(?:\s+to\s+\d+)?\s+(?:days?|weeks?|months?|years?)\s+old\b",
    re.IGNORECASE,
)


class Flag(BaseModel):
    category: Category
    severity: Literal["info", "warning", "high"]
    message: str


class Flags(BaseModel):
    flags: list[Flag]


def rule_flags(draft: Draft, conflicts: list[str], unverified: int) -> list[Flag]:
    flags = []
    text = " ".join([draft.introduction, draft.body, draft.caption, draft.call_to_action,
                     *draft.key_takeaways, *draft.practical_guidance, *draft.warning_signs])  # fmt: skip
    if match := DOSE.search(text):
        flags.append(Flag(category="medication_dosage", severity="high",
                          message=f'The content mentions a dose ("{match.group(0)}"). Check it or remove it.'))  # fmt: skip
    # These two are always raised when present, whatever the model reviewer says.
    if match := EMERGENCY.search(text):
        flags.append(Flag(category="emergency_content", severity="warning",
                          message=f'The content gives urgent-care advice ("{match.group(0)}"). Confirm it matches your local guidance.'))  # fmt: skip
    if match := AGE.search(text):
        flags.append(Flag(category="age_specific_guidance", severity="warning",
                          message=f'The content gives age-specific guidance ("{match.group(0)}"). Confirm the age threshold.'))  # fmt: skip
    for conflict in conflicts:
        flags.append(Flag(category="conflicting_sources", severity="warning", message=conflict[:500]))
    if unverified:
        flags.append(Flag(category="unverified_sources", severity="info",
                          message=f"{unverified} researched claim(s) could not be confirmed on the source page and were not used."))  # fmt: skip
    return flags


def review(draft: Draft, claims: list[str]) -> tuple[list[Flag], Usage]:
    numbered = "\n".join(f"{n}. {claim}" for n, claim in enumerate(claims, start=1))
    result, usage = complete_json(
        system=REVIEWER_PROMPT,
        user=f"Verified claims:\n{numbered}\n\nContent:\n{draft.model_dump_json()}",
        schema=Flags,
        model=settings.openai_fast_model,
    )
    return result.flags, usage
