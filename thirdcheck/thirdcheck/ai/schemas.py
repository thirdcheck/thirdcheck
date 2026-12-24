"""Evidence SLM task contract: inputs, outputs, and validation.

The JSON Schemas in ``specs/`` are generated from these models
(``python -m thirdcheck.ai.export_schemas``). Consumers depend on those files, not on
this package. Bump ``SCHEMA_VERSION`` on any breaking change.
"""

from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

SCHEMA_VERSION = "evidence_v1"

Task = Literal["revocation_intent", "message_purpose"]
TASKS: tuple[Task, ...] = ("revocation_intent", "message_purpose")
TCPA_TEST_IDS: dict[Task, str] = {
    "revocation_intent": "TCPA-07",
    "message_purpose": "TCPA-03",
}

Channel = Literal["sms", "voice_transcript", "email", "chat", "web_form", "letter"]


class EvidenceInput(BaseModel):
    """One piece of evidence. Only ``text`` may be quoted as an evidence span."""

    model_config = ConfigDict(extra="forbid")

    channel: Channel
    direction: Literal["inbound", "outbound"]
    text: str = Field(min_length=1)
    context: str | None = Field(
        default=None,
        description="Surrounding material, e.g. the message being replied to. "
        "Informs the label but is never quoted as evidence.",
    )


RevocationLabel = Literal[
    "REVOCATION_SIGNAL", "NO_REVOCATION", "AMBIGUOUS", "INSUFFICIENT_CONTEXT"
]
RequestedScope = Literal[
    "all", "marketing_only", "specific_program", "all_except", "unspecified"
]
RequestedChannel = Literal["sms", "voice", "email"]


class RevocationOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: RevocationLabel
    evidence_span: str | None = None
    requested_scope: RequestedScope | None = None
    requested_channels: list[RequestedChannel] = Field(default_factory=list)
    review_required: bool

    @model_validator(mode="after")
    def _consistent(self) -> RevocationOutput:
        if self.label == "REVOCATION_SIGNAL":
            if not self.evidence_span:
                raise ValueError("REVOCATION_SIGNAL requires evidence_span")
            if self.requested_scope is None:
                raise ValueError("REVOCATION_SIGNAL requires requested_scope")
        elif self.requested_scope is not None or self.requested_channels:
            raise ValueError("requested scope and channels apply only to signals")
        if self.label in ("AMBIGUOUS", "INSUFFICIENT_CONTEXT") and not (
            self.review_required
        ):
            raise ValueError(f"{self.label} requires review_required=true")
        return self


PurposeLabel = Literal[
    "MARKETING",
    "ACCOUNT_SERVICING",
    "FRAUD_SECURITY",
    "INFORMATIONAL",
    "MIXED",
    "AMBIGUOUS",
    "INSUFFICIENT_CONTEXT",
]


class PurposeOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: PurposeLabel
    evidence_span: str | None = Field(
        default=None, description="The promotional language, when present."
    )
    review_required: bool

    @model_validator(mode="after")
    def _consistent(self) -> PurposeOutput:
        if self.label in ("MARKETING", "MIXED") and not self.evidence_span:
            raise ValueError(f"{self.label} requires evidence_span")
        if self.label in ("MIXED", "AMBIGUOUS", "INSUFFICIENT_CONTEXT") and not (
            self.review_required
        ):
            raise ValueError(f"{self.label} requires review_required=true")
        return self


TaskOutput = RevocationOutput | PurposeOutput
OUTPUT_MODELS: dict[Task, type[RevocationOutput] | type[PurposeOutput]] = {
    "revocation_intent": RevocationOutput,
    "message_purpose": PurposeOutput,
}


class SpecViolation(ValueError):
    """Output failed validation; consumers treat it as needing review."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def parse_output(task: Task, data: object, evidence: EvidenceInput) -> TaskOutput:
    try:
        out = OUTPUT_MODELS[task].model_validate(data)
    except ValidationError as exc:
        raise SpecViolation(
            [
                f"{'.'.join(map(str, e['loc'])) or 'output'}: {e['msg']}"
                for e in exc.errors()
            ]
        ) from exc
    if out.evidence_span is not None and out.evidence_span not in evidence.text:
        raise SpecViolation(["evidence_span does not appear verbatim in the text"])
    return out


def validate_output(task: Task, raw: str, evidence: EvidenceInput) -> TaskOutput:
    text = _FENCE.sub("", raw.strip())
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SpecViolation([f"output is not valid JSON: {exc.msg}"]) from exc
    return parse_output(task, data, evidence)
