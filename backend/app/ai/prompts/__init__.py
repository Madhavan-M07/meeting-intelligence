"""Prompts are versioned text files in this folder (`<name>_v<N>.md`), never strings in code.
A changed prompt gets a new version file, so eval results stay comparable (ADR 0007).
"""

from functools import cache
from pathlib import Path

PROMPTS_DIR = Path(__file__).parent


@cache
def load_prompt(name: str) -> str:
    """The text of `<name>.md`, e.g. load_prompt("router_v1")."""
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8").strip()
