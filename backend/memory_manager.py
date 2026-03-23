"""
MemoryManager — Markdown-based rolling conversation memory.

File: memory/conversation_memory.md
- Each exchange is appended as a markdown section
- When exchange count hits MAX_EXCHANGES, LLM condenses into a summary
- The summary lightly nudges lobster_soul_state.md (Recent Influence only)
"""

import re
from datetime import datetime
from pathlib import Path
from learn_agent.llm import LLM

MEMORY_FILE = Path(__file__).parent / "memory" / "conversation_memory.md"
MAX_EXCHANGES = 10

# ── Prompts ────────────────────────────────────────────────────────────────

_CONDENSE_PROMPT = """\
Below is a section of lobster conversation history. Condense it into a 3-5 sentence summary that preserves key emotional shifts and important events:

{raw_memory}

Output only the summary text, with no title and no explanation.\
"""

_SOUL_NUDGE_PROMPT = """\
Below is a recent summary of the lobster's conversations:

{summary}

Use this experience to make a very slight adjustment to the runtime soul document.

Current runtime soul:
---
{current_state}
---

You may only modify:
- Recent Influence (replace it with a summary written in the lobster's voice)
- Current Behavioral Tendencies (adjust at most one line, and only if a clear pattern emerged)

The change should be tiny, like gradual sediment, not a sharp turn. Output the full updated markdown only, with no explanation.\
"""


# ── MemoryManager ──────────────────────────────────────────────────────────

class MemoryManager:
    def __init__(self, llm: LLM, soul_manager=None, max_exchanges: int = MAX_EXCHANGES):
        self.llm = llm
        self.soul_manager = soul_manager  # optional, for soul nudge
        self.max_exchanges = max_exchanges
        MEMORY_FILE.parent.mkdir(exist_ok=True)
        if not MEMORY_FILE.exists():
            MEMORY_FILE.write_text("# Conversation Log\n\n", encoding="utf-8")

    def load(self) -> str:
        return MEMORY_FILE.read_text(encoding="utf-8")

    def get_context(self) -> str:
        """Return memory body for injection into system prompt (strip header)."""
        body = self.load().replace("# Conversation Log\n\n", "").strip()
        return body

    def append(self, input_type: str, user_msg: str, assistant_msg: str) -> None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        entry = (
            f"## [{now}] {input_type}\n"
            f"**User:** {user_msg}\n\n"
            f"**Lobster:** {assistant_msg}\n\n"
        )
        with MEMORY_FILE.open("a", encoding="utf-8") as f:
            f.write(entry)

        if self._count_exchanges() >= self.max_exchanges:
            self._condense()

    def _count_exchanges(self) -> int:
        return len(re.findall(r"^## \[", self.load(), re.MULTILINE))

    def _condense(self) -> None:
        """Summarize memory → write back → nudge soul."""
        raw = self.load()
        try:
            msg = self.llm.chat(messages=[{
                "role": "user",
                "content": _CONDENSE_PROMPT.format(raw_memory=raw),
            }])
            summary = (msg.content or "").strip()
        except Exception:
            return

        MEMORY_FILE.write_text(
            f"# Conversation Log\n\n## [Summary]\n{summary}\n\n",
            encoding="utf-8",
        )

        if self.soul_manager is not None:
            self._nudge_soul(summary)

    def _nudge_soul(self, summary: str) -> None:
        current_state = self.soul_manager.load_runtime_soul()
        prompt = _SOUL_NUDGE_PROMPT.format(
            summary=summary,
            current_state=current_state,
        )
        try:
            msg = self.llm.chat(messages=[{"role": "user", "content": prompt}])
            updated = (msg.content or "").strip()
            updated = re.sub(r"^```[a-z]*\n?", "", updated)
            updated = re.sub(r"\n?```$", "", updated).strip()
            if updated:
                self.soul_manager.save_runtime_soul(updated)
        except Exception:
            pass
