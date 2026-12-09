"""The one-line text input of the key bar: what each key does to the text and the cursor."""

from __future__ import annotations

import dataclasses

import pytest

from agentmon.tui.inputline import InputLine


def typed(keys, line: InputLine | None = None):
    """The line after the keys, or the word a key answered with."""
    line = line or InputLine("/")
    for k in keys:
        line = line.key(k)
        if isinstance(line, str):
            break
    return line


def test_starts_empty_with_the_cursor_at_the_start():
    line = InputLine("/")
    assert (line.prompt, line.text, line.cursor) == ("/", "", 0)


def test_printable_keys_insert_at_the_cursor():
    line = typed("retry")
    assert (line.text, line.cursor) == ("retry", 5)
    line = typed(["left", "left", "X"], line)
    assert (line.text, line.cursor) == ("retXry", 4)


def test_upper_case_and_other_scripts_are_text():
    assert typed(["W", "é", "日", "本"]).text == "Wé日本"


@pytest.mark.parametrize("key,ch", [("space", " "), ("slash", "/"), ("full_stop", "."), ("minus", "-"),
                                    ("underscore", "_"), ("at", "@"), ("left_parenthesis", "("),
                                    ("question_mark", "?"), ("colon", ":"), ("backslash", "\\"), ("plus", "+")])
def test_textual_names_of_printable_keys(key, ch):
    assert typed(["a", key, "b"]).text == f"a{ch}b"


@pytest.mark.parametrize("key", ["up", "down", "tab", "f5", "ctrl+c", "ctrl+p", "pageup", "shift+home", "insert", ""])
def test_other_keys_change_nothing(key):
    line = InputLine("/", "abc", 1)
    assert line.key(key) == line


def test_backspace_and_delete():
    line = InputLine("/", "abcd", 2)
    assert line.key("backspace") == InputLine("/", "acd", 1)
    assert line.key("delete") == InputLine("/", "abd", 2)
    assert InputLine("/", "abcd", 0).key("backspace") == InputLine("/", "abcd", 0)
    assert InputLine("/", "abcd", 4).key("delete") == InputLine("/", "abcd", 4)


def test_left_right_home_end_stay_inside_the_text():
    line = InputLine("/", "abc", 1)
    assert line.key("left").cursor == 0 and line.key("left").key("left").cursor == 0
    assert line.key("right").cursor == 2 and typed(["right"] * 5, line).cursor == 3
    assert line.key("home").cursor == 0 and line.key("end").cursor == 3
    assert line.key("end").text == "abc"


def test_ctrl_u_clears():
    assert InputLine("rename a ▸", "Work (ACME)", 4).key("ctrl+u") == InputLine("rename a ▸", "", 0)


def test_enter_submits_and_escape_cancels():
    line = InputLine("/", "abc", 3)
    assert line.key("enter") == "submit" and line.key("escape") == "cancel"
    assert typed(["a", "enter", "b"]) == "submit"


def test_a_key_returns_a_new_line_and_leaves_the_old_one():
    line = InputLine("/", "ab", 2)
    after = line.key("c")
    assert after is not line and (line.text, line.cursor) == ("ab", 2) and after.text == "abc"
    with pytest.raises(dataclasses.FrozenInstanceError):
        line.text = "x"


def test_the_prompt_is_kept():
    assert typed(["a", "backspace", "b", "home", "ctrl+u"], InputLine("rename work@acme ▸")).prompt == "rename work@acme ▸"


def test_a_cursor_outside_the_text_is_brought_inside():
    assert InputLine("/", "abc", 99).cursor == 3 and InputLine("/", "abc", -4).cursor == 0
    assert InputLine("/", "abc", 99).key("x").text == "abcx"


def test_control_characters_are_not_text():
    line = InputLine("/", "ab", 2)
    assert line.key("\x1b") == line and line.key("\n") == line and line.key("\t") == line
