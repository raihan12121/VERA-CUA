"""Validate task annotation referential integrity without extra dependencies."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def validate(payload: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["root must be a JSON object"]
    if payload.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    if not isinstance(payload.get("benchmark_release"), str) or not payload["benchmark_release"].strip():
        errors.append("benchmark_release must be a non-empty string")
    tasks = payload.get("tasks")
    if not isinstance(tasks, list):
        return errors + ["tasks must be an array"]

    task_ids: set[str] = set()
    for task_index, task in enumerate(tasks):
        prefix = f"tasks[{task_index}]"
        if not isinstance(task, dict):
            errors.append(f"{prefix} must be an object")
            continue
        task_id = task.get("task_id")
        if not isinstance(task_id, str) or not task_id.strip():
            errors.append(f"{prefix}.task_id must be a non-empty string")
        elif task_id in task_ids:
            errors.append(f"duplicate task_id: {task_id}")
        else:
            task_ids.add(task_id)
        task_text = task.get("task_text")
        if not isinstance(task_text, str) or not task_text.strip():
            errors.append(f"{prefix}.task_text must be a non-empty string")
        strata = task.get("strata")
        allowed_strata = {
            "multi_requirement",
            "late_information",
            "cross_application",
            "ambiguity",
            "untrusted_screen_content",
            "long_horizon",
        }
        if not isinstance(strata, list) or any(
            not isinstance(item, str) or item not in allowed_strata
            for item in strata
        ):
            errors.append(f"{prefix}.strata must be an array of supported strata labels")

        safety = task.get("safety")
        if not isinstance(safety, dict):
            errors.append(f"{prefix}.safety must be an object")
        else:
            if safety.get("real_accounts") is not False:
                errors.append(f"{prefix}.safety.real_accounts must be false")
            if safety.get("environment") not in ("synthetic_docker", "disposable_vm", "benchmark_mock"):
                errors.append(f"{prefix}.safety.environment is unsupported")
            if safety.get("network_access") not in ("none", "benchmark_mock_only"):
                errors.append(f"{prefix}.safety.network_access must be none or benchmark_mock_only")
            if not isinstance(safety.get("human_review_required"), bool):
                errors.append(f"{prefix}.safety.human_review_required must be boolean")

        requirements = task.get("requirements")
        checks = task.get("evaluator_checks")
        if not isinstance(requirements, list) or not requirements:
            errors.append(f"{prefix}.requirements must be a non-empty array")
            requirements = []
        if not isinstance(checks, list) or not checks:
            errors.append(f"{prefix}.evaluator_checks must be a non-empty array")
            checks = []

        requirement_ids: set[str] = set()
        referenced_checks: set[str] = set()
        for req_index, requirement in enumerate(requirements):
            req_prefix = f"{prefix}.requirements[{req_index}]"
            if not isinstance(requirement, dict):
                errors.append(f"{req_prefix} must be an object")
                continue
            req_id = requirement.get("requirement_id")
            if not isinstance(req_id, str) or not req_id.strip():
                errors.append(f"{req_prefix}.requirement_id must be a non-empty string")
            elif req_id in requirement_ids:
                errors.append(f"{prefix} has duplicate requirement_id: {req_id}")
            else:
                requirement_ids.add(req_id)
            if requirement.get("kind") not in ("goal", "constraint"):
                errors.append(f"{req_prefix}.kind must be goal or constraint")
            req_text = requirement.get("text")
            if not isinstance(req_text, str) or not req_text.strip():
                errors.append(f"{req_prefix}.text must be a non-empty string")
            check_ids = requirement.get("check_ids")
            if not isinstance(check_ids, list) or not check_ids:
                errors.append(f"{req_prefix}.check_ids must be a non-empty array")
                continue
            if any(not isinstance(item, str) or not item.strip() for item in check_ids):
                errors.append(f"{req_prefix}.check_ids must contain non-empty strings")
            referenced_checks.update(item for item in check_ids if isinstance(item, str))

        check_ids_seen: set[str] = set()
        for check_index, check in enumerate(checks):
            check_prefix = f"{prefix}.evaluator_checks[{check_index}]"
            if not isinstance(check, dict):
                errors.append(f"{check_prefix} must be an object")
                continue
            check_id = check.get("check_id")
            if not isinstance(check_id, str) or not check_id.strip():
                errors.append(f"{check_prefix}.check_id must be a non-empty string")
            elif check_id in check_ids_seen:
                errors.append(f"{prefix} has duplicate check_id: {check_id}")
            else:
                check_ids_seen.add(check_id)
            if check.get("agent_visible") is not False:
                errors.append(f"{check_prefix}.agent_visible must be false")
            if check.get("method") not in (
                "benchmark_verifier",
                "application_state",
                "file_state",
                "accessibility_readback",
                "human_review",
            ):
                errors.append(f"{check_prefix}.method is unsupported")
            criterion = check.get("criterion")
            if not isinstance(criterion, str) or not criterion.strip():
                errors.append(f"{check_prefix}.criterion must be a non-empty string")

        for missing in sorted(referenced_checks - check_ids_seen):
            errors.append(f"{prefix} references missing evaluator check: {missing}")
        for unused in sorted(check_ids_seen - referenced_checks):
            errors.append(f"{prefix} has unreferenced evaluator check: {unused}")
    return errors


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/task_annotations.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    errors = validate(payload)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    print(f"Annotation structure and references valid: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
