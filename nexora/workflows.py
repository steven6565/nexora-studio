"""Workflow model and validation for allow-listed QA runs.

Supported steps are read-only or assertion-based. Interaction steps such as
click, scroll and refresh are intentionally absent: they are the building
blocks of engagement inflation and are out of scope for this tool.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

STEP_KINDS = ("open", "wait", "assert_selector", "assert_text", "screenshot", "extract")
STEP_LABELS = {
    "open": "Open test URL",
    "wait": "Wait",
    "assert_selector": "Selector must exist",
    "assert_text": "Page must contain text",
    "screenshot": "Capture screenshot",
    "extract": "Extract page metadata",
}
EXTRACT_KEYS = ("title", "url", "meta_description", "h1", "text_length", "links")
MAX_STEPS = 20


@dataclass
class WorkflowStep:
    kind: str
    value: str = ""
    timeout_ms: int = 10000

    def to_dict(self) -> dict:
        return {"kind": self.kind, "value": self.value, "timeout_ms": int(self.timeout_ms)}

    @classmethod
    def from_dict(cls, data: dict) -> "WorkflowStep":
        return cls(kind=str(data.get("kind", "")), value=str(data.get("value", "")),
                   timeout_ms=int(data.get("timeout_ms", 10000) or 10000))


@dataclass
class Workflow:
    id: int = 0
    name: str = "New workflow"
    description: str = ""
    steps: list[WorkflowStep] = field(default_factory=list)
    updated_at: str = ""

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "description": self.description,
                "steps": [s.to_dict() for s in self.steps], "updated_at": self.updated_at}


def workflow_from_json(raw: str) -> list[WorkflowStep]:
    try:
        data = json.loads(raw or "[]")
    except (json.JSONDecodeError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    steps = []
    for item in data:
        if isinstance(item, dict):
            steps.append(WorkflowStep.from_dict(item))
    return steps


def validate_workflow(workflow: Workflow) -> list[str]:
    errors: list[str] = []
    if not workflow.name.strip():
        errors.append("Workflow name is required.")
    if not workflow.steps:
        errors.append("Add at least one step.")
    if len(workflow.steps) > MAX_STEPS:
        errors.append(f"At most {MAX_STEPS} steps are allowed.")
    for index, step in enumerate(workflow.steps, 1):
        if step.kind not in STEP_KINDS:
            errors.append(f"Step {index}: unsupported kind {step.kind!r}.")
            continue
        if step.kind == "assert_selector" and not step.value.strip():
            errors.append(f"Step {index}: a CSS selector is required.")
        if step.kind == "assert_text" and not step.value.strip():
            errors.append(f"Step {index}: search text is required.")
        if step.kind == "wait":
            try:
                ms = int(step.value or step.timeout_ms)
            except (TypeError, ValueError):
                errors.append(f"Step {index}: wait duration must be a number.")
                continue
            if not 0 <= ms <= 30000:
                errors.append(f"Step {index}: wait must be between 0 and 30000 ms.")
        if step.kind == "open" and step.value.strip():
            lowered = step.value.strip().lower()
            if not lowered.startswith(("http://", "https://")):
                errors.append(f"Step {index}: open URL must start with http:// or https://.")
        if step.kind == "extract" and step.value.strip():
            unknown = [k for k in step.value.split(",") if k.strip() and k.strip() not in EXTRACT_KEYS]
            if unknown:
                errors.append(f"Step {index}: unknown extract keys {', '.join(unknown)}.")
    return errors


def template_workflow() -> Workflow:
    return Workflow(
        name="Smoke test",
        description="Open the page, wait for load, assert a heading, capture a screenshot.",
        steps=[
            WorkflowStep("open", ""),
            WorkflowStep("wait", "1200"),
            WorkflowStep("assert_selector", "h1", 8000),
            WorkflowStep("screenshot", ""),
            WorkflowStep("extract", "title,url,h1,text_length"),
        ],
    )
