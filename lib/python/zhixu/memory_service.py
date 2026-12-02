"""Memory orchestration service (M2): thin wrapper over zhixu_memory, A model.

A model: memory = cross-session verified knowledge. Only medium{task,project}
and long{global} are retrieved/injected; short process entries are excluded.
In-flight state lives in workspace. Settling produces comparison suggestions
(duplicate/review with scope hints) for human approval - nothing auto-promotes.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from zhixu_memory.locking import locked_project
from zhixu_memory.memory_models import project_memory_key, task_topic


def _load_memory_ctx(root: Path, uris: list[str]) -> dict[str, Any]:
    """Load injectable memory context for candidate URIs via existing engine."""
    from zhixu_memory import memory_context as mc

    ctx = mc.build_memory_context(root, uris) if uris else {}
    return ctx if isinstance(ctx, dict) else {}


def candidate_uris(task: dict[str, Any]) -> list[str]:
    """A-model candidate URIs: medium{task,project} + long{global}.

    short/session is deliberately excluded (process state lives in workspace).
    """
    uris: list[str] = []
    project = task.get("project")
    task_id = task.get("id", "")
    if task_id:
        topic = task_topic(task_id)
        uris.append(f"memory://task/{topic}/medium")
        if topic != task_id:
            uris.append(f"memory://task/{task_id}/medium")
    if project:
        key = project_memory_key(project)
        uris.append(f"memory://project/{key}/medium")
        uris.append(f"memory://project/{key}/long")
    # cross-project stable knowledge lives in global scope (long)
    uris.append("memory://global/knowledge/long")
    return uris


def retrieve(root: Path, task: dict[str, Any], budget: int = 5) -> dict[str, Any]:
    """Inject A-model memory as inline summary + reference info.

    Returns:
      present  - whether any memory was found
      summary  - inline entries (bounded by budget)
      uris     - candidate uris probed
      refs     - {"total", "inline", "uris"} for over-budget read-by-reference
    """
    uris = candidate_uris(task)
    ctx = _load_memory_ctx(root, uris)
    entries_map = ctx.get("entries", {}) if isinstance(ctx, dict) else {}
    if not isinstance(entries_map, dict):
        entries_map = {}
    total = 0
    summary: list[dict[str, Any]] = []
    for uri, entries in entries_map.items():
        for e in entries if isinstance(entries, list) else []:
            if not isinstance(e, dict):
                continue
            total += 1
            if len(summary) < budget:
                summary.append({
                    "uri": e.get("uri") or uri,
                    "summary": str(e.get("content", ""))[:120],
                })
    return {
        "present": total > 0,
        "summary": summary,
        "uris": uris,
        "refs": {"total": total, "inline": len(summary), "uris": list(entries_map.keys())},
    }


def _existing_task_contents(root: Path) -> list[dict[str, Any]]:
    """Read every medium task-scope entry content (for settle comparison)."""
    entries: list[dict[str, Any]] = []
    d = root / ".agent" / "memory" / "medium"
    if not d.exists():
        return entries
    for path in sorted(d.glob("task-*.md")):
        for e in read_all_entries(path):
            entries.append(e)
    return entries


def read_all_entries(path: Path) -> list[dict[str, Any]]:
    import yaml
    try:
        text = path.read_text(encoding="utf-8")
        return [e for e in yaml.safe_load_all(text) if isinstance(e, dict)]
    except Exception:
        return []


def _norm(text: str) -> str:
    return "".join(str(text).split())


def compare_candidates(root: Path, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compare settle candidates against existing medium task memory.

    Each suggestion: {text, action: duplicate|review, existing_uri?, scope}.
    scope hint comes from the candidate (project-level facts -> project scope,
    topic conclusions -> task scope); the human decides in the end.
    Nothing auto-writes.
    """
    existing = _existing_task_contents(root)
    existing_norm = {_norm(e.get("content", "")): e.get("uri", "") for e in existing}
    suggestions: list[dict[str, Any]] = []
    for cand in candidates:
        text = str(cand.get("text", ""))
        scope = cand.get("scope") if cand.get("scope") in ("task", "project") else "task"
        if _norm(text) in existing_norm and text:
            suggestions.append({
                "text": text[:120],
                "action": "duplicate",
                "existing_uri": existing_norm[_norm(text)],
                "scope": scope,
                "reason": "same conclusion already stored",
            })
        else:
            suggestions.append({
                "text": text[:120],
                "action": "review",
                "existing_uri": None,
                "scope": scope,
                "reason": ("project-level fact -> project scope" if scope == "project"
                           else "topic conclusion -> task scope"),
            })
    return suggestions


@locked_project
def confirm(root: Path, text: str | None, scope: str = "task",
            project: str | None = None, task_id: str | None = None,
            evidence: str | None = None, candidate_id: str | None = None) -> dict[str, Any]:
    """Persist an evidence-backed, human-approved conclusion through policy."""
    from zhixu import workspace
    from zhixu_memory.memory_policy import MemoryPolicyError, write_entry

    if scope not in ("task", "project"):
        return {"ok": False, "error": "scope must be task or project"}
    if candidate_id:
        if not task_id:
            return {"ok": False, "error": "candidate confirmation requires --task-id"}
        candidate = next((entry for entry in workspace.read_settlement(root, task_id)
                          if entry["id"] == candidate_id), None)
        if candidate is None:
            return {"ok": False, "error": "candidate not found in the task settlement"}
        if scope != candidate["scope"] or (text is not None and text != candidate["text"]):
            return {"ok": False, "error": "confirmation does not match the candidate text or scope"}
        text = candidate["text"]
    if not text or not text.strip() or not evidence or not evidence.strip():
        return {"ok": False, "error": "confirmation requires a conclusion and non-empty --evidence"}

    if scope == "task":
        if not task_id:
            return {"ok": False, "error": "task scope needs task_id (topic)"}
        uri = f"memory://task/{task_topic(task_id)}/medium"
    else:
        if not project:
            return {"ok": False, "error": "project scope needs project"}
        uri = f"memory://project/{project_memory_key(project)}/medium"
    source = {"evidence": evidence.strip()}
    if project:
        source["project"] = project
    if task_id:
        source["task"] = task_id
    if candidate_id:
        source["candidate_id"] = candidate_id
    try:
        item = write_entry(root, uri, text, source=source, status="verified",
                           confirmed=True, evidence=[evidence.strip()],
                           approved_conclusion=True, reason="confirmed conclusion")
    except MemoryPolicyError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "uri": uri, "scope": scope, "content": text[:120],
            "item": item}


@locked_project
def suggest_settle(root: Path, task_id: str,
                   candidates: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Persist explicit candidates with stable IDs and compare them to memory."""
    from zhixu import workspace

    cands = [cand for cand in (candidates or []) if str(cand.get("text") or "").strip()]
    suggestions = compare_candidates(root, cands)
    settlement = []
    for cand, suggestion in zip(cands, suggestions):
        text = str(cand["text"])
        scope = suggestion["scope"]
        data = json.dumps([task_id, scope, text], ensure_ascii=False).encode("utf-8")
        candidate_id = f"candidate-{hashlib.sha256(data).hexdigest()[:24]}"
        settlement.append({"id": candidate_id, "scope": scope, "text": text})
        suggestion["candidate_id"] = candidate_id
    if workspace.workspace_exists(root, task_id):
        workspace.write_settlement(root, task_id, settlement)
        if not cands and workspace.read_result_status(root, task_id):
            suggestions = compare_candidates(
                root, [{"text": f"task {task_id} outcome; review result.md"}])
    return {"task_id": task_id, "suggestions": suggestions,
            "policy": "all_promotions_manual"}
