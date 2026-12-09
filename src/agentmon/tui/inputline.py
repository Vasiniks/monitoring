"""The one-line text input that opens in the key bar: ``/`` to search, ``e`` to rename.

An ``InputLine`` is a value: a prompt, the text typed so far and where the cursor is. A key
gives back a new line, or says the input is over. ``side.draw_key_bar`` draws it.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from textual.keys import REPLACED_KEYS, key_to_character

PASTE_MOST = 500    # the characters one paste may add to the line


def _character(key: str) -> str | None:
    """The character a key types, by its Textual name (``a``, ``A``, ``space``, ``slash``, ``full_stop``)."""
    if len(key) != 1:
        # Textual renames six keys (solidus to slash, ...) and looks characters up by the first name.
        key = key_to_character(REPLACED_KEYS.get(key, key)) or ""
    return key if len(key) == 1 and key.isprintable() else None


@dataclass(frozen=True)
class InputLine:
    """``prompt`` is shown before the text; ``cursor`` counts the characters to its left."""

    prompt: str
    text: str = ""
    cursor: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "cursor", min(len(self.text), max(0, self.cursor)))

    def key(self, k: str) -> InputLine | str:
        """The line after key ``k`` (a Textual key name), or ``"submit"`` for enter, ``"cancel"`` for escape.

        Printable keys type at the cursor; ``backspace`` and ``delete`` remove the character
        before and under it; ``left``, ``right``, ``home`` and ``end`` move it; ``ctrl+u``
        clears the text. Any other key leaves the line as it is.
        """
        text, at = self.text, self.cursor
        if k == "enter":
            return "submit"
        if k == "escape":
            return "cancel"
        if k == "backspace":
            return replace(self, text=text[:at - 1] + text[at:], cursor=at - 1) if at else self
        if k == "delete":
            return replace(self, text=text[:at] + text[at + 1:])
        if k == "left":
            return replace(self, cursor=at - 1)
        if k == "right":
            return replace(self, cursor=at + 1)
        if k == "home":
            return replace(self, cursor=0)
        if k == "end":
            return replace(self, cursor=len(text))
        if k == "ctrl+u":
            return replace(self, text="", cursor=0)
        ch = _character(k)
        return self if ch is None else self.insert(ch)

    def insert(self, s: str) -> InputLine:
        """The line with ``s`` put in at the cursor, as a paste does, and the cursor after it.

        Only what can be printed goes in: line breaks, tabs and control characters are left
        out. At most ``PASTE_MOST`` characters of a paste are taken.
        """
        s = "".join(ch for ch in s if ch.isprintable())[:PASTE_MOST]
        if not s:
            return self
        at = self.cursor
        return replace(self, text=self.text[:at] + s + self.text[at:], cursor=at + len(s))
