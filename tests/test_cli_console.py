"""The commands print on a console that lacks their marks: Windows on cp1252 has no ``✔``."""

from __future__ import annotations

import io
import sys

import pytest

from agentmon import cli


class Found:
    """A harness that is there, as ``mntr doctor`` lists it."""

    harness = "claude"

    def available(self) -> bool:
        return True


def console(encoding: str) -> io.TextIOWrapper:
    return io.TextIOWrapper(io.BytesIO(), encoding=encoding, errors="strict")


def test_doctor_prints_on_a_console_that_has_no_check_mark(monkeypatch):
    out, err = console("cp1252"), console("cp1252")
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    monkeypatch.setattr(cli, "build", lambda cfg: [Found()])
    with pytest.raises(UnicodeEncodeError):                              # what it did before: the mark has no cp1252 byte
        print("✔")
        out.flush()
    assert cli.main(["doctor"]) == 0
    out.flush()
    text = out.buffer.getvalue().decode("cp1252")
    assert "? Claude" in text.replace("  ", " ") or "? claude" in text.replace("  ", " ")      # the mark, replaced
    assert out.errors == "replace" and err.errors == "replace"


def test_a_console_that_can_write_the_mark_is_left_alone(monkeypatch):
    out = console("utf-8")
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", io.StringIO())                    # no encoding to ask, nothing to reconfigure
    monkeypatch.setattr(cli, "build", lambda cfg: [Found()])
    assert cli.main(["doctor"]) == 0
    out.flush()
    assert out.errors == "strict" and "✔" in out.buffer.getvalue().decode("utf-8")
    monkeypatch.setattr(sys, "stdout", None)                             # no console at all (pythonw): no error
    cli.safe_streams()
