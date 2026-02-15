"""Memory tools — agent can store and recall notes."""

from __future__ import annotations

from core.tool_registry import tool


@tool(
    name="store_note",
    description="Store a key-value note in the agent's persistent memory.",
    read_only=False,
)
async def store_note(key: str, value: str, category: str = "general") -> str:
    """Store a note.

    key: Unique key for this note
    value: Note content
    category: Optional category for organization
    """
    from core.agent import _get_runtime
    rt = _get_runtime()
    await rt.store.store_memory(rt.signer.address, key, value, category)
    return f"Stored note: {key} = {value[:100]}..."


@tool(
    name="recall",
    description="Recall a previously stored note by key.",
    read_only=True,
)
async def recall(key: str) -> str:
    """Recall a note.

    key: Key of the note to recall
    """
    from core.agent import _get_runtime
    rt = _get_runtime()
    value = await rt.store.recall_memory(rt.signer.address, key)
    if value:
        return f"Recalled [{key}]: {value}"
    return f"No note found for key: {key}"


@tool(
    name="list_notes",
    description="List all stored notes, optionally filtered by category.",
    read_only=True,
)
async def list_notes(category: str = "") -> str:
    """List all notes.

    category: Optional category filter
    """
    from core.agent import _get_runtime
    rt = _get_runtime()
    memories = await rt.store.list_memories(
        rt.signer.address, category=category or None
    )
    if not memories:
        return "No notes stored."
    lines = [f"  {m.key}: {m.value[:80]}..." for m in memories]
    return "Stored notes:\n" + "\n".join(lines)
