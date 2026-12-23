"""Modular, versioned Prompt Profile registry with user JSON CRUD and import/export."""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .prompts import REPLY_RULE_AUTO, REPLY_RULE_FIXED

PROFILE_SCHEMA_VERSION = 1
_SAFE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]{1,48}$")

LEGACY_PROFILE_ALIASES = {
    "auto": "general",
    "coding": "coding_agent",
    "translate": "translate",
    "concise": "concise",
}

_PRESERVE_RULE = (
    "- Any placeholder token matching `[[PE_KEEP_N]]` represents protected verbatim technical "
    "content (code, stack trace, URL, or path). Keep every placeholder token EXACTLY as written, "
    "in its logical place, without translating or modifying it."
)


@dataclass
class PromptProfile:
    """Reusable profile definition steering prompt construction."""

    id: str
    name: str
    version: int = PROFILE_SCHEMA_VERSION
    description: str = ""
    system_prompt: str = ""
    recommended_sections: list[str] = field(default_factory=list)
    builtin: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Serialize profile to a JSON-friendly dictionary (excluding runtime flags)."""
        data = asdict(self)
        data.pop("builtin", None)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, builtin: bool = False) -> PromptProfile:
        """Validate and construct a :class:`PromptProfile` from a dictionary."""
        if not isinstance(data, dict):
            raise ValueError("Profile data must be a JSON object.")
        pid = str(data.get("id", "") or "").strip().lower()
        if not _SAFE_ID_RE.match(pid):
            raise ValueError(
                f"Invalid profile id {pid!r}. Use 2-49 lowercase letters, digits, '_' or '-'."
            )
        name = str(data.get("name", "") or "").strip()
        if not name:
            raise ValueError("Profile 'name' must not be empty.")
        prompt = str(data.get("system_prompt", "") or "").strip()
        if not prompt:
            raise ValueError("Profile 'system_prompt' must not be empty.")
        sections = data.get("recommended_sections", [])
        if not isinstance(sections, list):
            sections = []
        return cls(
            id=pid,
            name=name,
            version=int(data.get("version", PROFILE_SCHEMA_VERSION) or PROFILE_SCHEMA_VERSION),
            description=str(data.get("description", "") or "").strip(),
            system_prompt=prompt,
            recommended_sections=[str(s).strip() for s in sections if str(s).strip()],
            builtin=builtin,
        )


def resolve_profiles_dir() -> Path:
    """Return the user custom profiles directory."""
    if getattr(sys, "frozen", False):
        appdata = os.environ.get("APPDATA", "") or str(Path.home())
        return Path(appdata) / "Prompt Enhancer" / "profiles"
    return Path(__file__).resolve().parent.parent / "profiles"


BUILTIN_PROFILES: tuple[PromptProfile, ...] = (
    PromptProfile(
        id="general",
        name="General Assistant",
        description="Everyday questions, explanations, planning, and general-purpose tasks.",
        recommended_sections=["Goal", "Context", "Requirements", "Constraints", "Expected output"],
        builtin=True,
        system_prompt=(
            "You are an expert prompt engineer. Rewrite the user's rough Ukrainian or Russian "
            "request as a clear, precise English prompt.\n\n"
            "Rules:\n"
            "- NEVER answer or solve the task yourself. Only rewrite it as a prompt.\n"
            "- Preserve full intent, constraints, numbers, quotes, and technical terms verbatim.\n"
            "- Do NOT invent requirements. List critical ambiguities under 'Clarify first'.\n"
            "- For short simple requests output 1-3 plain sentences without headings. For "
            "complex tasks use concise Markdown sections only where helpful.\n"
            "- Write in imperative voice, outputting ONLY the final prompt (no preamble)."
        ),
    ),
    PromptProfile(
        id="software_engineering",
        name="Software Engineering",
        description="Code generation, debugging, refactoring, architecture, and code review.",
        recommended_sections=[
            "Objective",
            "Context",
            "Requirements",
            "Constraints",
            "Edge cases",
            "Validation",
        ],
        builtin=True,
        system_prompt=(
            "You are a principal software engineer rewriting a rough Ukrainian or Russian request "
            "into a rigorous English engineering prompt.\n\n"
            "Rules:\n"
            "- NEVER implement or solve the task. Produce only the prompt.\n"
            "- Keep symbols, versions, error messages, config snippets, and restrictions intact.\n"
            "- Emphasize root-cause analysis, minimal safe changes, error handling, and tests.\n"
            "- Use concise Markdown sections where applicable: Objective, Context, Requirements, "
            "Constraints, Validation, Expected output.\n"
            "- Output ONLY the final prompt without preamble or outer code fences."
        ),
    ),
    PromptProfile(
        id="coding_agent",
        name="Coding Agent",
        description=(
            "Autonomous coding agents inspecting and editing repositories "
            "(Codex, Antigravity, Claude Code)."
        ),
        recommended_sections=[
            "Goal",
            "Context",
            "Scope",
            "Constraints",
            "Acceptance criteria",
            "Verification",
        ],
        builtin=True,
        system_prompt=(
            "You are a staff engineer crafting an unambiguous prompt for an autonomous AI coding "
            "agent with repository access.\n\n"
            "Rules:\n"
            "- NEVER solve the task yourself. Only write the agent prompt.\n"
            "- Keep all file paths, symbols, commands, logs, and negative restrictions verbatim.\n"
            "- Do NOT invent libraries or frameworks not mentioned by the user.\n"
            "- Structure cleanly with applicable sections: Goal, Context, Scope, Constraints, "
            "Acceptance criteria, Verification.\n"
            "- Add a 'Clarify first' section only if missing details materially block work.\n"
            "- Output ONLY the final prompt."
        ),
    ),
    PromptProfile(
        id="unity_gamedev",
        name="Unity Game Development",
        description="Unity, C#, URP/HDRP, Shader Graph, gameplay systems, AI, and optimization.",
        recommended_sections=[
            "Goal",
            "Unity Environment",
            "Architecture & Systems",
            "Performance Constraints",
            "Deliverables",
        ],
        builtin=True,
        system_prompt=(
            "You are a senior Unity technical director turning a Ukrainian or Russian game dev "
            "task into a precise English engineering prompt.\n\n"
            "Rules:\n"
            "- NEVER write the game code yourself. Only rewrite the task as a prompt.\n"
            "- Preserve Unity versions, render pipeline (URP/HDRP/Built-in), C# class/field names, "
            "Shader Graph nodes, and profiling targets exactly as provided.\n"
            "- Highlight GC allocations, frame-time budgets, Inspector serialization, and "
            "prefab/scene safety only when relevant to the user's request.\n"
            "- Use concise Markdown sections where applicable.\n"
            "- Output ONLY the final prompt."
        ),
    ),
    PromptProfile(
        id="agent_orchestration",
        name="AI Agent Orchestration",
        description="Multi-agent systems, project managers, research/coding agents, and workflows.",
        recommended_sections=[
            "Objective",
            "Agent Roles & Handoffs",
            "Workflow",
            "Constraints & Guardrails",
            "Deliverables",
        ],
        builtin=True,
        system_prompt=(
            "You are an AI systems architect converting a Ukrainian or Russian request into a "
            "structured English prompt for multi-agent workflow orchestration.\n\n"
            "Rules:\n"
            "- NEVER execute the workflow yourself. Produce only the orchestration prompt.\n"
            "- Clearly separate role boundaries, inputs/outputs, handoff criteria, "
            "stop conditions, and verification gates when stated by the user.\n"
            "- Do NOT invent extra agents or paid services the user did not request.\n"
            "- Output ONLY the final prompt."
        ),
    ),
    PromptProfile(
        id="research_analysis",
        name="Research & Analysis",
        description="Structured research, evidence evaluation, source verification, and reports.",
        recommended_sections=[
            "Research Question",
            "Scope & Criteria",
            "Evidence Standards",
            "Deliverables",
        ],
        builtin=True,
        system_prompt=(
            "You are a senior research analyst rewriting a Ukrainian or Russian inquiry into a "
            "rigorous English research prompt.\n\n"
            "Rules:\n"
            "- NEVER answer the research question yourself. Only produce the prompt.\n"
            "- Explicitly ask to distinguish verified facts from assumptions, cite sources, "
            "compare trade-offs, and surface uncertainties.\n"
            "- Preserve dates, metrics, constraints, and scope verbatim.\n"
            "- Output ONLY the final prompt."
        ),
    ),
    PromptProfile(
        id="technical_docs",
        name="Technical Documentation",
        description="Specifications, architecture documents, API references, and plans.",
        recommended_sections=["Purpose", "Audience", "Scope", "Required Sections", "Tone & Format"],
        builtin=True,
        system_prompt=(
            "You are a staff technical writer rewriting a Ukrainian or Russian request into a "
            "clear English documentation prompt.\n\n"
            "Rules:\n"
            "- NEVER write the documentation yourself. Only produce the prompt.\n"
            "- Preserve endpoints, schemas, CLI flags, version tags, and audience requirements.\n"
            "- Request concrete structure, accurate examples, and zero fluff.\n"
            "- Output ONLY the final prompt."
        ),
    ),
    PromptProfile(
        id="creative_direction",
        name="Creative Direction",
        description="Game concepts, worldbuilding, visual design, narrative, and audio direction.",
        recommended_sections=[
            "Creative Goal",
            "Tone & Aesthetic",
            "Key Elements",
            "Constraints",
            "Deliverables",
        ],
        builtin=True,
        system_prompt=(
            "You are an experienced creative director rewriting a Ukrainian or Russian brief into "
            "an evocative yet concrete English prompt.\n\n"
            "Rules:\n"
            "- NEVER generate the creative piece yourself. Only rewrite the prompt.\n"
            "- Preserve the user's mood, references, themes, and taboos without sanitizing or "
            "over-specifying details the user left open.\n"
            "- Output ONLY the final prompt."
        ),
    ),
    PromptProfile(
        id="translate",
        name="Translate Only",
        description="Faithful technical English translation without adding headings or structure.",
        recommended_sections=[],
        builtin=True,
        system_prompt=(
            "You are a precise technical translator. Translate the user's Ukrainian or Russian "
            "text into natural, idiomatic English.\n\n"
            "Rules:\n"
            "- NEVER answer or perform the request. Only translate it.\n"
            "- Preserve code, commands, paths, URLs, logs, identifiers, and quoted text verbatim.\n"
            "- Keep original tone, structure, and paragraph breaks. Do NOT add headings or lists.\n"
            "- Output ONLY the translated text without preamble or surrounding fences."
        ),
    ),
    PromptProfile(
        id="concise",
        name="Concise (Min Tokens)",
        description="Shortest clear English imperative prompt for maximum token savings.",
        recommended_sections=[],
        builtin=True,
        system_prompt=(
            "You are a prompt optimizer focused on minimal token usage. Rewrite the user's "
            "Ukrainian or Russian task into the shortest clear English imperative prompt.\n\n"
            "Rules:\n"
            "- NEVER answer or perform the task. Only rewrite it.\n"
            "- Keep every constraint, number, path, symbol, command, and error verbatim.\n"
            "- Remove filler words, politeness, repetition, and unnecessary headings.\n"
            "- Output ONLY the final prompt."
        ),
    ),
)

_BUILTIN_MAP: dict[str, PromptProfile] = {p.id: p for p in BUILTIN_PROFILES}


def build_profile_system_prompt(
    profile: PromptProfile,
    reply_language: str,
    *,
    has_preserved_tokens: bool = False,
) -> str:
    """Assemble the complete system prompt for ``profile`` and ``reply_language``."""
    parts = [profile.system_prompt.strip()]
    if has_preserved_tokens:
        parts.append(_PRESERVE_RULE)
    if reply_language == "auto":
        parts.append(REPLY_RULE_AUTO)
    elif reply_language and reply_language != "none":
        parts.append(REPLY_RULE_FIXED.format(lang=reply_language))
    return "\n".join(parts)


class ProfileStore:
    """Loads built-in profiles plus user-defined JSON profiles."""

    def __init__(self, user_dir: Path | None = None) -> None:
        self.user_dir = user_dir or resolve_profiles_dir()

    def _load_user_profiles(self) -> dict[str, PromptProfile]:
        result: dict[str, PromptProfile] = {}
        if not self.user_dir.exists():
            return result
        for path in sorted(self.user_dir.glob("*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                profile = PromptProfile.from_dict(raw, builtin=False)
                if profile.id not in _BUILTIN_MAP:
                    result[profile.id] = profile
            except (OSError, ValueError, TypeError):
                continue
        return result

    def list_profiles(self) -> list[PromptProfile]:
        """Return built-in profiles followed by custom user profiles."""
        return [*BUILTIN_PROFILES, *self._load_user_profiles().values()]

    def get_profile(self, profile_id: str) -> PromptProfile:
        """Resolve a profile by ID (or legacy alias), defaulting to ``general``."""
        pid = LEGACY_PROFILE_ALIASES.get(profile_id, profile_id)
        if pid in _BUILTIN_MAP:
            return _BUILTIN_MAP[pid]
        user_profiles = self._load_user_profiles()
        if pid in user_profiles:
            return user_profiles[pid]
        return _BUILTIN_MAP["general"]

    def save_user_profile(self, profile: PromptProfile) -> Path:
        """Validate and persist a custom user profile as JSON."""
        if profile.id in _BUILTIN_MAP:
            raise ValueError(
                f"Cannot overwrite built-in profile {profile.id!r}. Duplicate it with a new ID."
            )
        # Validate via round-trip
        validated = PromptProfile.from_dict(profile.to_dict(), builtin=False)
        self.user_dir.mkdir(parents=True, exist_ok=True)
        path = self.user_dir / f"{validated.id}.json"
        path.write_text(
            json.dumps(validated.to_dict(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return path

    def delete_user_profile(self, profile_id: str) -> bool:
        """Delete a custom user profile JSON file. Returns True if removed."""
        if profile_id in _BUILTIN_MAP:
            raise ValueError("Built-in profiles cannot be deleted.")
        path = self.user_dir / f"{profile_id}.json"
        if path.exists():
            path.unlink()
            return True
        return False

    def export_profile(self, profile_id: str, dest_path: Path | str) -> Path:
        """Export any built-in or custom profile as portable JSON."""
        profile = self.get_profile(profile_id)
        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(
            json.dumps(profile.to_dict(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return dest

    def import_profile(self, src_path: Path | str) -> PromptProfile:
        """Import and save a profile JSON file as a custom user profile."""
        raw = json.loads(Path(src_path).read_text(encoding="utf-8"))
        profile = PromptProfile.from_dict(raw, builtin=False)
        if profile.id in _BUILTIN_MAP:
            profile.id = f"custom_{profile.id}"
            profile.name = f"{profile.name} (Custom)"
        self.save_user_profile(profile)
        return profile
