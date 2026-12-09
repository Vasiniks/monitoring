"""The one widget of the app: it shows the data frame over the water, a row at a time.

Two layers of cells, each a ``Buffer`` the size of the screen. The data layer is the frame the
views drew. The water layer is what swims behind it (the aquarium fills it in; until then there
is none). A cell shows the data where a section claimed it and the water everywhere else; with
no water layer an open cell is a space on the ground colour.

Textual asks for one row at a time (``render_line``). Each row's ``Strip`` is built once and
kept until that row changes in either layer, and only the rows that changed are repainted: a
clock tick is one row.
"""

from __future__ import annotations

from rich.style import Style
from textual import events
from textual.geometry import Region
from textual.message import Message
from textual.strip import Strip
from textual.widget import Widget

from .cells import Buffer
from .palette import C


class Canvas(Widget):
    """Draws a ``Buffer``. Posts ``Canvas.Hit`` for a click on a target a view registered, and
    ``Canvas.Resized`` when it needs a frame of another size."""

    ALLOW_SELECT = False
    DEFAULT_CSS = f"""
    Canvas {{ width: 1fr; height: 1fr; background: {C["bg0"]}; }}
    """

    class Hit(Message):
        """A click landed on a target; ``action`` is what the view registered for it."""

        def __init__(self, action: str) -> None:
            super().__init__()
            self.action = action

    class Resized(Message):
        """The widget has another size: the frame it shows no longer fits it."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._data: Buffer | None = None
        self._strips: list[Strip | None] = []
        self._blank = Style(bgcolor=C["bg0"])
        self.water: Buffer | None = None
        """The water layer, or ``None``. After writing into it, call ``water_rows_changed``."""

    # ── the two layers ──

    @property
    def frame(self) -> Buffer | None:
        """The data layer now on show: its ``open_mask`` says where the water may draw."""
        return self._data

    def set_frame(self, buf: Buffer) -> None:
        """Show ``buf`` as the data layer and repaint the rows that differ from the frame before."""
        rows = buf.changed_rows(self._data)
        self._data = buf
        if len(self._strips) != buf.rows:
            self._strips = [None] * buf.rows
            rows = set(range(buf.rows))
        self._repaint(rows)

    def water_rows_changed(self, rows: set[int]) -> None:
        """Repaint ``rows`` after the water layer changed in them."""
        self._repaint({y for y in rows if 0 <= y < len(self._strips)})

    def _repaint(self, rows: set[int]) -> None:
        if not rows or self._data is None:
            return
        for y in rows:
            self._strips[y] = None
        width = self._data.cols
        regions = []
        for y in sorted(rows):                          # rows next to each other go as one region
            if regions and regions[-1][0] + regions[-1][1] == y:
                regions[-1][1] += 1
            else:
                regions.append([y, 1])
        self.refresh(*[Region(0, y, width, h) for y, h in regions])

    # ── rendering ──

    def render_line(self, y: int) -> Strip:
        """Row ``y``: the data cell where a section claimed it, otherwise the water cell."""
        data, width = self._data, self.size.width
        if data is None or not 0 <= y < data.rows:
            return Strip.blank(width, self._blank)
        strip = self._strips[y]
        if strip is None:
            strip = data.strip(y, self.water)
            self._strips[y] = strip
        if width and strip.cell_length != width:        # a frame from before a resize
            return strip.adjust_cell_length(width, self._blank)
        return strip

    # ── reading ──

    def text_dump(self) -> str:
        """The data layer as plain text, one line per row."""
        data = self._data
        return "" if data is None else "\n".join(data.row_text(y) for y in range(data.rows))

    def hit_at(self, x: int, y: int) -> str | None:
        """The action of the click target under (x, y), if there is one."""
        return self._data.hit_at(x, y) if self._data is not None else None

    def on_resize(self) -> None:
        self.post_message(self.Resized())

    def on_mouse_down(self, event: events.MouseDown) -> None:
        if event.button != 1:
            return
        action = self.hit_at(event.x, event.y)
        if action is not None:
            event.stop()
            self.post_message(self.Hit(action))
