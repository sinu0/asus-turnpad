"""Where the pointer is. Blender tells it only to an operator that an event
starts, and a timer has no event, so a small internal operator reads it."""

import bpy


class TURNPAD_OT_read_pointer(bpy.types.Operator):
    bl_idname = "turnpad.read_pointer"
    bl_label = "Read the pointer position"
    bl_options = {"INTERNAL"}

    found = None

    def invoke(self, _context, event):
        TURNPAD_OT_read_pointer.found = (event.mouse_x, event.mouse_y)
        return {"FINISHED"}


def position(window):
    """(x, y) in the window as Blender last saw it, None when it cannot tell."""
    TURNPAD_OT_read_pointer.found = None
    try:
        with bpy.context.temp_override(window=window):
            bpy.ops.turnpad.read_pointer("INVOKE_DEFAULT")
    except Exception:       # no events in a background session
        return None
    return TURNPAD_OT_read_pointer.found


def is_over(area, point):
    return point is not None and \
        area.x <= point[0] < area.x + area.width and area.y <= point[1] < area.y + area.height
