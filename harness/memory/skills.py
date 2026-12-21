"""Skill extraction and category-plus-keyword retrieval."""

from typing import Any, Dict, List, Optional

from harness.memory.retrieval import keywords
from harness.memory.store import MemoryStore
from harness.models import Task, Trace


def retrieve_skills(store: MemoryStore, category: str, query: str,
                    top_k: int) -> List[Dict[str, Any]]:
    """Return category-matched skills ranked by keyword overlap and recency."""
    if top_k < 0:
        raise ValueError("top_k cannot be negative")
    query_words = keywords(query)
    ranked = []
    for position, skill in enumerate(store.skills(category)):
        overlap = len(query_words.intersection(set(skill["keywords"])))
        if overlap:
            ranked.append((overlap, position, skill))
    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [skill for _, _, skill in ranked[:top_k]]


def extract_skill(task: Task, trace: Trace, store: MemoryStore,
                  max_steps: int = 6) -> Optional[Dict[str, Any]]:
    """Store a reusable action template only after a short verified success."""
    if trace.score != 1.0 or len(trace.steps) > max_steps or not trace.steps:
        return None
    action_steps = []
    source_number = 0
    for step in trace.steps:
        if step.action is None or step.action.get("action") == "finish":
            continue
        name = step.action["action"]
        arguments = dict(step.action.get("arguments", {}))
        if name == "read_file":
            source_number += 1
            arguments["path"] = "{{source_file_" + str(source_number) + "}}"
        elif name == "write_file":
            arguments = {"path": "{{output_file}}", "content": "{{task_specific_content}}"}
        elif name == "python":
            if task.category == "file":
                instruction = "{{transform the source data according to the task goal and write the requested output}}"
            elif task.category == "codefix":
                instruction = "{{repair the named function in place and preserve its public interface}}"
            else:
                instruction = "{{combine requested facts and write the structured answer}}"
            arguments = {"code": instruction}
        action_steps.append({"action": name, "arguments": arguments})
    if not action_steps:
        return None
    descriptions = {
        "file": "Read source data, apply the requested transformation, and verify the output.",
        "codefix": "Read the faulty source, repair the implementation, and verify behavior.",
        "research": "Read source documents, combine requested facts, and verify a structured answer.",
    }
    preconditions = {
        "file": "Task category is file and source and output files are declared.",
        "codefix": "Task category is codefix and behavior cases define the required repair.",
        "research": "Task category is research and the requested facts are in local documents.",
    }
    words = sorted(keywords(task.goal).union({task.category}))
    skill = {
        "name": task.id + "-verified-workflow",
        "category": task.category,
        "description": descriptions.get(task.category, task.goal),
        "steps_template": action_steps,
        "preconditions": preconditions.get(task.category, "Task category is " + task.category),
    }
    return store.add_skill(skill, words)
