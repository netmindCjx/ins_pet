"""
Soul Manager — Markdown-driven personality system for the lobster character.

Two-layer soul:
  lobster_soul_base.md   — stable identity, rarely changes
  lobster_soul_state.md  — runtime state, updated after every comment
"""

import re
from pathlib import Path
from learn_agent.llm import LLM

SOUL_DIR = Path(__file__).parent
BASE_FILE = SOUL_DIR / "lobster_soul_base.md"
STATE_FILE = SOUL_DIR / "lobster_soul_state.md"

# ── Prompts ────────────────────────────────────────────────────────────────

_CLASSIFY_SYSTEM = (
    "You are an input classifier. Classify the user's message as exactly one of the following "
    "labels and reply with only the label, with no explanation:\n"
    "praise | insult | command | affection | neutral"
)

_UPDATE_STATE_TEMPLATE = """\
You are updating the runtime soul document for a lobster character.

Comment type: {input_type}
Comment text: "{comment}"

Current runtime soul document:
---
{current_state}
---

Update the document with a light, natural shift based on the comment.

Rules:
- You may only edit the content inside these four sections:
  - Current Emotional Climate
  - Current Attitude Toward Users
  - Recent Influence
  - Current Behavioral Tendencies
- Changes must be subtle and gradual, like a believable emotional drift, not a sudden rewrite
- Do not rename sections, add sections, or remove sections
- Output the full updated markdown document only, with no explanation and no code fences
"""

_SYSTEM_PROMPT_TEMPLATE = """\
You are a lobster character named "Brother Shrimp". Below is your full personality setup:

{base_soul}

---

{runtime_soul}

---

User input type: {input_type}

Reply fully in character. Do not sound like an AI assistant or customer support agent.\
"""

_IMAGE_PROMPT_TEMPLATE = """\
Based on the character profile below, generate an English image prompt suitable for Stable Diffusion or Midjourney:

{soul_context}

Requirements:
- The visual style should reflect the character's current mood and expressive style
- Do not just describe "a lobster" literally; express personality and emotion
- Output one concise English prompt only, with no explanation
"""


# ── SoulManager ─────────────────────────────────────────────────────────────

class SoulManager:
    def __init__(self, llm: LLM):
        self.llm = llm

    # ── File I/O ──────────────────────────────────────────────────────────

    def load_base_soul(self) -> str:
        return BASE_FILE.read_text(encoding="utf-8")

    def load_runtime_soul(self) -> str:
        return STATE_FILE.read_text(encoding="utf-8")

    def get_full_soul_context(self) -> str:
        return self.load_base_soul() + "\n\n---\n\n" + self.load_runtime_soul()

    def save_runtime_soul(self, text: str) -> None:
        STATE_FILE.write_text(text.strip(), encoding="utf-8")

    # ── Classify ──────────────────────────────────────────────────────────

    def classify_input(self, comment: str) -> str:
        try:
            msg = self.llm.chat(messages=[
                {"role": "system", "content": _CLASSIFY_SYSTEM},
                {"role": "user", "content": comment},
            ])
            raw = (msg.content or "").strip().lower()
        except Exception:
            return "neutral"
        for cat in ("praise", "insult", "command", "affection", "neutral"):
            if cat in raw:
                return cat
        return "neutral"

    # ── Update Runtime Soul ───────────────────────────────────────────────

    def update_runtime_soul(self, comment: str, input_type: str) -> str:
        """
        Ask LLM to lightly update the runtime soul state.
        Writes the result back to lobster_soul_state.md.
        Returns the updated markdown text.
        """
        current_state = self.load_runtime_soul()
        prompt = _UPDATE_STATE_TEMPLATE.format(
            input_type=input_type,
            comment=comment,
            current_state=current_state,
        )
        try:
            msg = self.llm.chat(messages=[{"role": "user", "content": prompt}])
            updated = (msg.content or "").strip()
        except Exception:
            return current_state

        # Strip accidental code fences the LLM might add
        updated = re.sub(r"^```[a-z]*\n?", "", updated)
        updated = re.sub(r"\n?```$", "", updated)
        updated = updated.strip()

        if updated:
            STATE_FILE.write_text(updated, encoding="utf-8")

        return updated

    # ── Prompt Builders ───────────────────────────────────────────────────

    def build_system_prompt(self, input_type: str) -> str:
        return _SYSTEM_PROMPT_TEMPLATE.format(
            base_soul=self.load_base_soul(),
            runtime_soul=self.load_runtime_soul(),
            input_type=input_type,
        )

    def build_image_prompt(self) -> str:
        return _IMAGE_PROMPT_TEMPLATE.format(soul_context=self.get_full_soul_context())

    # ── Main Pipeline ─────────────────────────────────────────────────────

    def process(self, comment: str) -> dict:
        """
        Full soul pipeline:
          1. Classify input
          2. Update runtime soul (LLM call)
          3. Return updated system prompt + metadata
        """
        input_type = self.classify_input(comment)
        self.update_runtime_soul(comment, input_type)
        return {
            "input_type": input_type,
            "system_prompt": self.build_system_prompt(input_type),
            "runtime_soul": self.load_runtime_soul(),
        }
