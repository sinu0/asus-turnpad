"""Lines of text for the Cairo painters, laid out by Pango.

Pango takes letters the dial's font lacks (Chinese, Hebrew, emoji…) from
other fonts; Cairo's own text functions draw boxes for them. draw() is
drawText() in dial.js, keep both in sync.
"""

import gi

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Pango, PangoCairo  # noqa: E402

from config.dial_spec import SPEC  # noqa: E402
from overlay.look import bound_text_scale  # noqa: E402

FONT = SPEC["dial"]["FONT"]
TEXT_FIT_MIN = SPEC["dial"]["TEXT_FIT_MIN"]
_SHIFTS = {"left": 0, "center": 0.5, "right": 1}


class Line:
    """One line of text at a size in user units.

    Laid out without the scale it is painted at, so letters have the same form
    and place at every pixel density, and keep their distance instead of whole pixels."""

    def __init__(self, text, size, bold=False):
        context = PangoCairo.FontMap.get_default().create_context()
        context.set_round_glyph_positions(False)
        self._layout = Pango.Layout.new(context)
        self._layout.set_single_paragraph_mode(True)
        self._layout.set_text(str(text), -1)
        self._font = Pango.FontDescription()
        self._font.set_family(FONT)
        # Small light text on a coloured disc needs more than the regular weight.
        self._font.set_weight(Pango.Weight.BOLD if bold else Pango.Weight.MEDIUM)
        self.set_size(size)

    def set_size(self, size) -> None:
        self._font.set_absolute_size(size * Pango.SCALE)
        self._layout.set_font_description(self._font)

    @property
    def width(self) -> float:
        """How far the line moves the pen."""
        return self._layout.get_extents()[1].width / Pango.SCALE

    @property
    def ink(self):
        """x, width and height of what is painted; x from the start of the line."""
        ink = self._layout.get_extents()[0]
        return ink.x / Pango.SCALE, ink.width / Pango.SCALE, ink.height / Pango.SCALE

    def cut(self, room) -> None:
        """End in "…" where the line is wider than room."""
        self._layout.set_width(round(room * Pango.SCALE))
        self._layout.set_ellipsize(Pango.EllipsizeMode.END)

    def show(self, cr, x, baseline) -> None:
        cr.move_to(x, baseline - self._layout.get_baseline() / Pango.SCALE)
        PangoCairo.show_layout(cr, self._layout)
        # Without a current point the next path starts afresh.
        cr.new_path()


def draw(cr, text, x, y, size, color, room, align="center", bold=False, text_scale=1) -> None:
    """One line vertically centred on y. It grows with the desktop's text
    size (text_scale) as far as the room (a width) allows, gets a little smaller
    to fit and ends in "…" only when that is not enough."""
    wanted = size * bound_text_scale(text_scale)
    line = Line(text, wanted, bold)
    width = line.width
    if width > room:
        smallest, fitting = size * TEXT_FIT_MIN, wanted * room / width
        line.set_size(max(smallest, fitting))
        if fitting < smallest:
            line.cut(room)
    left, width, height = line.ink
    cr.save()
    cr.set_source_rgba(*color)
    line.show(cr, x - _SHIFTS[align] * width - left, y + height / 2)
    cr.restore()
