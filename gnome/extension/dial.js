// Painting of the on-screen dial. Shared by the Shell extension and the
// preview renderer in tools/, so it imports nothing from GNOME Shell.
import Cairo from 'cairo';
import GLib from 'gi://GLib';

// Sizes, names and rules this file shares with the Python dial (overlay/,
// config/skins.py, config/labels.py): dial_spec.json next to it. Read once
// with the module and without creating GObjects, so it works the same in the
// Shell, in gjs and in tools/; without the file the import fails by name.
const [SOURCE] = GLib.filename_from_uri(import.meta.url);
const [, SPEC_BYTES] = GLib.file_get_contents(GLib.build_filenamev([GLib.path_get_dirname(SOURCE), 'dial_spec.json']));
export const SPEC = JSON.parse(new TextDecoder().decode(SPEC_BYTES));

// Logical geometry; everything is multiplied by the configured scale.
export const { DIAL_D, HINT_H, DEFAULT_ACCENT } = SPEC.dial;
export const DIAL_R = DIAL_D / 2;
// OUTER_R leaves room around the disc for its symmetric shadow.
const {
    OUTER_R, ICON_R, BUBBLE_R, HIGHLIGHT_R, GAUGE_R, GAUGE_W, GAUGE_STEPS, CENTER_R, POINTER_GLOW_R,
    ICON_SIZE, CENTER_ICON_SIZE, HINT_W, FONT,
} = SPEC.dial;
// Half the size of the square around the centre disc and its halo.
const CENTER_EXTENT = CENTER_R + 12;
// Side of the square the finger dot is painted in.
export const POINTER_SIZE = 2 * POINTER_GLOW_R;
// Level gauges open at the bottom like a knob scale.
const GAUGE_START = 0.75 * Math.PI;
const GAUGE_SWEEP = 1.5 * Math.PI;

// A group's list beside the dial: rows of functions, a header with the
// group's name and, with hints on, a footer saying how to use it. The
// panel sits in a margin for its shadow; that margin may overlap the
// dial's own empty margin. More than LIST_ROWS_MAX functions scroll, the
// highlight stays near the middle; LIST_SCALE_MIN is the smallest a list
// gets to fit beside a large dial on a small screen.
const {
    LIST_W, LIST_ROW_H, LIST_HEADER_H, LIST_FOOTER_H, LIST_PAD, LIST_MARGIN, LIST_RADIUS, LIST_ICON_SIZE,
    LIST_ROWS_MAX, LIST_SCALE_MIN, LIST_FOOTER,
} = SPEC.list;

// The overlay section of config.json the dial reads.
export const DEFAULT_APPEARANCE = SPEC.appearance;
export const DEFAULT_SKIN = DEFAULT_APPEARANCE.skin;

// Outline of the disc. 'custom' is drawn in the settings app: points
// spread evenly around the centre, each at its own distance (a fraction of
// the full radius), joined straight or smoothly. Every outline stays inside
// the dial's square, so icons and the touch ring keep their places.
// Points may reach the corners of the dial's square (half its width is
// OUTLINE_BOX times the radius), so a full-size square fits.
// TILE_SHAPES: outline of a function in the bubble menu. FALLBACK_SKIN: the
// dark glass look, used when skins.json cannot be read.
const {
    MENU_STYLES, DIAL_SHAPES, TILE_SHAPES, TILE_SIZE_MIN, TILE_SIZE_MAX,
    OUTLINE_POINTS_MIN, OUTLINE_POINTS_MAX, OUTLINE_RADIUS_MIN, OUTLINE_BOX, FALLBACK_SKIN,
} = SPEC.skins;

// Farthest a point at this position may go, as a fraction of the radius.
export function outlineLimit(index, count) {
    const angle = index / count * 2 * Math.PI - Math.PI / 2;
    return Math.min(1.5, OUTLINE_BOX / Math.max(Math.abs(Math.cos(angle)), Math.abs(Math.sin(angle))));
}
// A background picture is a PNG next to the skin file, named plainly.
const IMAGE_NAME = /^[\w.-]+\.png$/i;

// Sides the dial may take around the pointer (position "pointer") with their
// [vertical, horizontal] directions: 1 below or right of the pointer, -1
// above or left, 0 centred on it. The gap (up to POINTER_GAP_MAX logical
// pixels) is not multiplied by the dial's scale: it is what the user set.
const { LOOK_POSITIONS, LOOK_VISIBILITIES, POINTER_SIDES, POINTER_DIRECTIONS, POINTER_GAP_MAX } = SPEC.look;

// Where a box (width × height) goes next to the pointer ([x, y] on the
// monitor): on the given side, gap pixels away; middle is the height of the
// line centred on the pointer for "right" and "left" (the dial's centre,
// not its hints). A side without room gives way to the opposite one, a
// straight side then to the two across it; the box stays on the monitor
// and covers the pointer only when no side leaves room.
export function besidePointer(monitor, pointer, side, gap, width, height, middle) {
    const [px, py] = pointer;
    const [v, h] = POINTER_DIRECTIONS[Math.max(0, POINTER_SIDES.indexOf(side))];
    let candidates;
    if (v && h)
        candidates = [[v, h], [v, -h], [-v, h], [-v, -h]];
    else if (v)
        candidates = [[v, 0], [-v, 0], [0, 1], [0, -1]];
    else
        candidates = [[0, h], [0, -h], [1, 0], [-1, 0]];
    const clamp = (value, maximum) => Math.max(0, Math.min(maximum, Math.round(value)));
    let best = null;
    for (const [cv, ch] of candidates) {
        const wantedX = ch > 0 ? px + gap : ch < 0 ? px - gap - width : px - width / 2;
        const wantedY = cv > 0 ? py + gap : cv < 0 ? py - gap - height : py - middle;
        // Room on the side's own axes; the other one may be pushed in.
        const fits = (!ch || (wantedX >= 0 && wantedX + width <= monitor.width)) &&
            (!cv || (wantedY >= 0 && wantedY + height <= monitor.height));
        const x = clamp(wantedX, monitor.width - width);
        const y = clamp(wantedY, monitor.height - height);
        // How far the pointer is outside the box, up to the gap (negative
        // when it is inside).
        const away = Math.min(gap, Math.max(x - px, px - x - width, y - py, py - y - height));
        if (!best || away > best.away || (away === best.away && fits && !best.fits))
            best = { x, y, away, fits };
    }
    return { x: best.x, y: best.y };
}

// Where the overlay goes on a monitor ({width, height} in logical pixels):
// centred horizontally, at the chosen height, never past an edge.
// custom: [x, y], the dial's centre as fractions of the monitor, used
// with position "custom". pointer: [x, y] on the monitor for position
// "pointer", with side and gap (besidePointer()); unknown, the dial goes
// to "lower".
export function overlayPlacement(monitor, scale, position, custom = null, pointer = null,
    side = DEFAULT_APPEARANCE.pointer_side, gap = DEFAULT_APPEARANCE.pointer_gap) {
    const width = Math.round(DIAL_D * scale);
    const height = Math.round((DIAL_D + HINT_H) * scale);
    const clamp = (value, maximum) => Math.max(0, Math.min(maximum, Math.round(value)));
    if (position === 'pointer' && pointer)
        return { ...besidePointer(monitor, pointer, side, gap, width, height, width / 2), width, height };
    if (position === 'custom' && custom) {
        return {
            x: clamp(monitor.width * custom[0] - width / 2, monitor.width - width),
            y: clamp(monitor.height * custom[1] - width / 2, monitor.height - height),
            width,
            height,
        };
    }
    const centred = (monitor.height - width) / 2;
    // A slightly lower placement mirrors the unobtrusive Windows ASUS
    // Dial overlay without obscuring the focused application's toolbar.
    const lower = centred + Math.min(84, monitor.height * 0.08);
    // A large dial on a small screen: "top" and "bottom" never pass the
    // centre or "lower", so the four choices keep their order.
    const positions = {
        center: centred,
        lower,
        bottom: Math.max(lower, monitor.height - height - Math.round(monitor.height * 0.06)),
        top: Math.min(centred, Math.round(monitor.height * 0.08)),
    };
    const wanted = Math.round(positions[position] ?? positions.lower);
    return {
        x: Math.round((monitor.width - width) / 2),
        y: Math.max(0, Math.min(monitor.height - height, wanted)),
        width,
        height,
    };
}

// Size of a group's list with count functions, shadow margin included
// (unscaled).
export function submenuSize(count, hints = true) {
    const rows = Math.max(1, Math.min(LIST_ROWS_MAX, count));
    return {
        width: LIST_W + 2 * LIST_MARGIN,
        height: LIST_HEADER_H + rows * LIST_ROW_H + 2 * LIST_PAD + (hints ? LIST_FOOTER_H : 0) + 2 * LIST_MARGIN,
    };
}

// Where a group's list goes on a monitor: beside the dial (its
// overlayPlacement()), on the side of the group's sector when that side
// has room, else on the other one. Where neither side has room for it at
// the dial's scale, the list gets smaller (scale in the result) rather
// than cover the dial; it never passes an edge. size comes from
// submenuSize().
export function submenuPlacement(monitor, dial, scale, size, preferRight = true) {
    // The shadow margin may overlap the dial's own empty margin.
    const reach = size.width - LIST_MARGIN;
    const room = {
        right: (monitor.width - dial.x - dial.width) / reach,
        left: dial.x / reach,
    };
    const preferred = preferRight ? 'right' : 'left';
    const other = preferRight ? 'left' : 'right';
    let side = preferred;
    if (room[preferred] < scale)
        side = room[other] >= scale || room[other] > room[preferred] ? other : preferred;
    const fitted = Math.max(LIST_SCALE_MIN, Math.min(scale, room[side], monitor.height / size.height));
    const width = Math.round(size.width * fitted);
    const height = Math.round(size.height * fitted);
    const inset = Math.round(LIST_MARGIN * fitted);
    const clamp = (value, maximum) => Math.max(0, Math.min(maximum, Math.round(value)));
    return {
        x: clamp(side === 'right' ? dial.x + dial.width - inset : dial.x - width + inset, monitor.width - width),
        y: clamp(dial.y + dial.width / 2 - height / 2, monitor.height - height),
        width,
        height,
        side,
        scale: fitted,
    };
}

// Where and how the dial shows: the overlay section of config.json
// (appearance) with the profile's and function's overrides from the
// driver (look) on top; invalid values fall back a level.
export function effectiveLook(appearance, look) {
    const levels = [look && typeof look === 'object' ? look : {}, appearance, DEFAULT_APPEARANCE];
    const pick = (key, valid) => levels.find(level => valid(level[key]))[key];
    const fraction = value => typeof value === 'number' && value >= 0 && value <= 1;
    return {
        position: pick('position', value => LOOK_POSITIONS.includes(value)),
        custom: [pick('custom_x', fraction), pick('custom_y', fraction)],
        visibility: pick('visibility', value => LOOK_VISIBILITIES.includes(value)),
        fadeOpacity: pick('fade_opacity', value => typeof value === 'number' && value >= 0 && value <= 100) / 100,
        pointerSide: pick('pointer_side', value => POINTER_SIDES.includes(value)),
        pointerGap: pick('pointer_gap', value => typeof value === 'number' && value >= 0 && value <= POINTER_GAP_MAX),
    };
}

// What the small label shows in place of the dial (visibility "pill"):
// the selected function and its value, the function under the finger in
// the menu, or the profile.
export function pillContent(view) {
    const { state, details } = view;
    const { titles, icons } = segmentState(state);
    const configured = title => icons[titles.indexOf(title)] || '';
    const submenu = openSubmenu(view);
    if (submenu) {
        return {
            title: state.title,
            value: `${submenu.selected + 1}/${submenu.items.length}`,
            configured: submenu.icons[submenu.selected],
            color: submenu.colors[submenu.selected],
        };
    }
    if (isSelectedMode(state)) {
        const value = !state.valueShowOnlyProgress && state.unit ? `${state.value}${state.unit}` : '';
        const icon = typeof details.icon === 'string' ? details.icon : configured(state.title);
        return { title: state.title, value, configured: icon, color: functionColor(view) };
    }
    if (state.title && state.title !== 'Menu')
        return { title: state.title, value: '', configured: configured(state.title), color: activeColor(view) };
    return { title: details.profile || 'Dial', value: '', configured: '', color: view.accent };
}

// The pill sits where the dial's centre would be, inside the monitor; a
// custom point near an edge puts it at that edge. Near the pointer it takes
// the dial's side of it.
export function pillPlacement(monitor, scale, look, width, height, pointer = null) {
    if (look.position === 'pointer' && pointer)
        return besidePointer(monitor, pointer, look.pointerSide, look.pointerGap, width, height, height / 2);
    let [cx, cy] = [monitor.width * look.custom[0], monitor.height * look.custom[1]];
    if (look.position !== 'custom') {
        const dial = overlayPlacement(monitor, scale, look.position);
        [cx, cy] = [dial.x + dial.width / 2, dial.y + dial.width / 2];
    }
    const clamp = (value, maximum) => Math.max(0, Math.min(maximum, Math.round(value)));
    return {
        x: clamp(cx - width / 2, monitor.width - width),
        y: clamp(cy - height / 2, monitor.height - height),
    };
}

// Sizes of the pill's text, icon and frame at a scale.
export function pillSizes(scale) {
    return Object.fromEntries(Object.entries(SPEC.pill).map(([name, size]) => [name, Math.round(size * scale)]));
}

// Function names map to GNOME (Adwaita) symbolic icons, the same set the
// settings app uses. First match wins, so specific words come first.
export function iconNameFor(title) {
    const name = (title || '').toLowerCase();
    for (const [words, icon] of SPEC.iconRules) {
        if (words.some(word => name.includes(word)))
            return `${icon}-symbolic`;
    }
    return 'input-dialpad-symbolic';
}

export function parseColor(text, fallback) {
    const match = /^#?([0-9a-f]{6})$/i.exec(String(text || '').trim());
    if (!match)
        return fallback;
    const value = parseInt(match[1], 16);
    return [(value >> 16 & 255) / 255, (value >> 8 & 255) / 255, (value & 255) / 255, 1];
}

// Skin colours are [r, g, b, a] with channels from 0 to 1, or "#rrggbb" /
// "#rrggbbaa" strings; anything else falls back.
function skinColor(value, fallback) {
    if (Array.isArray(value) && value.length >= 3 && value.every(channel => Number.isFinite(Number(channel)))) {
        const [r, g, b, a = 1] = value.map(channel => Math.max(0, Math.min(1, Number(channel))));
        return [r, g, b, a];
    }
    const match = /^#?([0-9a-f]{6})([0-9a-f]{2})?$/i.exec(String(value ?? '').trim());
    if (!match)
        return fallback;
    const rgb = parseColor(match[1], fallback);
    return [rgb[0], rgb[1], rgb[2], match[2] ? parseInt(match[2], 16) / 255 : 1];
}

// Picks a skin by id from { id: skin }. A skin may name a "base" skin and
// override only some colours; missing colours come from the base, then from
// the fallback, so a partial or broken skin never breaks painting. The
// loader stores the directory of each skin file in "__dir"; a background
// picture is looked up there.
export function resolveSkin(skins, id) {
    const chain = [];
    let current = skins?.[id] ?? skins?.[DEFAULT_SKIN];
    while (current && typeof current === 'object' && !chain.includes(current) && chain.length < 8) {
        chain.unshift(current);
        current = typeof current.base === 'string' ? skins?.[current.base] : null;
    }
    let { menu, shape, tile, tileSize } = FALLBACK_SKIN;
    let background = null;
    let outline = null;
    const palette = { ...FALLBACK_SKIN.palette };
    for (const skin of chain) {
        if (MENU_STYLES.includes(skin.menu))
            menu = skin.menu;
        if (DIAL_SHAPES.includes(skin.shape))
            shape = skin.shape;
        if (TILE_SHAPES.includes(skin.tile))
            tile = skin.tile;
        if (typeof skin.tileSize === 'number' && Number.isFinite(skin.tileSize))
            tileSize = Math.max(TILE_SIZE_MIN, Math.min(TILE_SIZE_MAX, Number(skin.tileSize)));
        if (skin.outline && typeof skin.outline === 'object')
            outline = resolveOutline(skin.outline) ?? outline;
        if (skin.background === null) {
            background = null;
        } else if (skin.background && IMAGE_NAME.test(String(skin.background.image ?? '')) && skin.__dir) {
            const opacity = Number(skin.background.opacity ?? 1);
            background = {
                path: `${skin.__dir}/${skin.background.image}`,
                opacity: Number.isFinite(opacity) ? Math.max(0, Math.min(1, opacity)) : 1,
            };
        }
        for (const [key, fallback] of Object.entries(FALLBACK_SKIN.palette)) {
            const value = skin.palette?.[key];
            if (value === undefined)
                continue;
            if (key === 'shadow') {
                const number = Number(value);
                palette.shadow = Number.isFinite(number) ? Math.max(0, Math.min(1, number)) : palette.shadow;
            } else {
                palette[key] = skinColor(value, palette[key] ?? fallback);
            }
        }
    }
    if (shape === 'custom' && !outline)
        shape = 'circle';
    return { menu, shape, tile, tileSize, outline, background, palette };
}

// { points: [radius fractions, clockwise from the top], smooth } or null.
function resolveOutline(outline) {
    const points = Array.isArray(outline.points) ? outline.points.map(Number) : [];
    if (points.length < OUTLINE_POINTS_MIN || points.length > OUTLINE_POINTS_MAX || !points.every(Number.isFinite))
        return null;
    return {
        points: points.map((point, index) =>
            Math.max(OUTLINE_RADIUS_MIN, Math.min(outlineLimit(index, points.length), point))),
        smooth: outline.smooth !== false,
    };
}

function truncate(text, length) {
    text = String(text || '');
    return text.length > length ? `${text.slice(0, length - 1)}…` : text;
}

// --- state helpers ------------------------------------------------------
//
// A view is { state, details, appearance, accent, skin }: the driver's
// overlay state and details, the overlay section of config.json, the parsed
// accent colour and a resolved skin.

export function segmentState(state) {
    const menu = state.titles.some(label => Boolean(label));
    const titles = menu ? state.titles : state.menuTitles;
    const icons = menu ? state.icons : state.menuIcons;
    return { titles, icons, count: Math.max(titles.length, 4) };
}

export function isSelectedMode(state) {
    return Boolean(state.title) && state.title !== 'Menu' && !state.titles.some(label => Boolean(label));
}

function segmentColor(view, index) {
    return parseColor(view.details.colors?.[index], view.accent);
}

// The group whose list is open beside the menu, from details.submenu, or
// null: { title, index (its sector), items, icons, colors (parsed),
// selected, first (top visible row), rows (visible), preferRight }.
export function openSubmenu(view) {
    const { state, details } = view;
    const submenu = details.submenu;
    if (!submenu || typeof submenu !== 'object' || !Array.isArray(submenu.items) || !submenu.items.length)
        return null;
    if (!state.enabled || isSelectedMode(state) || !state.titles.some(label => Boolean(label)))
        return null;
    const items = submenu.items.map(item => String(item ?? ''));
    const count = items.length;
    const selected = Math.max(0, Math.min(count - 1, Math.round(Number(submenu.selected) || 0)));
    const rows = Math.min(LIST_ROWS_MAX, count);
    const first = Math.max(0, Math.min(count - rows, selected - Math.floor(rows / 2)));
    const { titles } = segmentState(state);
    const index = titles.indexOf(String(submenu.title ?? ''));
    const sectors = Math.max(titles.length, 4);
    return {
        title: String(submenu.title ?? ''),
        index,
        items,
        icons: items.map((_, position) => String(submenu.icons?.[position] ?? '')),
        colors: items.map((_, position) => parseColor(submenu.colors?.[position], view.accent)),
        selected,
        first,
        rows,
        // A sector on the right half of the dial opens its list to the right.
        preferRight: index < 0 || (index + 0.5) / sectors <= 0.5,
    };
}

// The highlighted sector: the group of an open list, else the title.
function activeTitle(view) {
    const submenu = openSubmenu(view);
    if (submenu)
        return submenu.title;
    return view.state.title === 'Menu' ? '' : view.state.title;
}

function functionColor(view) {
    return parseColor(view.details.color, view.accent);
}

function activeColor(view) {
    const submenu = openSubmenu(view);
    if (submenu)
        return submenu.colors[submenu.selected];
    const { titles } = segmentState(view.state);
    const index = titles.indexOf(view.state.title);
    return index >= 0 ? segmentColor(view, index) : view.accent;
}

// Where the extension places its icon actors, relative to the dial's top
// left corner and already scaled: menu icons (hidden while a function is
// selected, its gauge takes their place) and the centre icon.
export function iconLayout(view) {
    const { state, appearance, skin } = view;
    const { titles, icons, count } = segmentState(state);
    const active = activeTitle(view);
    const submenu = openSubmenu(view);
    const scale = appearance.scale;
    const selected = isSelectedMode(state);
    const slice = (2 * Math.PI) / count;
    const size = Math.round(ICON_SIZE * scale);
    const menu = [];
    for (let index = 0; index < count; index++) {
        if (!titles[index])
            continue;
        const angle = (index + 0.5) * slice - Math.PI / 2;
        const highlighted = titles[index] === active;
        menu.push({
            title: titles[index],
            configured: icons[index] || '',
            x: Math.round((DIAL_R + Math.cos(angle) * ICON_R) * scale - size / 2),
            y: Math.round((DIAL_R + Math.sin(angle) * ICON_R) * scale - size / 2),
            size,
            color: highlighted ? skin.palette.iconOnColor : skin.palette.icon,
        });
    }

    let center = null;
    const hovered = Boolean(state.title) && state.title !== 'Menu' && !selected;
    if (selected || hovered) {
        const index = titles.indexOf(state.title);
        const centerSize = Math.round(CENTER_ICON_SIZE * scale);
        const offset = selected ? 34 : 26;
        let configured = index >= 0 ? icons[index] || '' : '';
        if (submenu)
            configured = submenu.icons[submenu.selected];
        // A function of a group is not in the menu; the driver sends its icon.
        else if (selected && typeof view.details.icon === 'string')
            configured = view.details.icon;
        center = {
            title: state.title,
            configured,
            x: Math.round(DIAL_R * scale - centerSize / 2),
            y: Math.round((DIAL_R - offset) * scale - centerSize / 2),
            size: centerSize,
            color: selected ? functionColor(view) : activeColor(view),
        };
    }
    return { menu, menuVisible: !selected, center };
}

// --- painting -----------------------------------------------------------

// The dial in one go (previews). The Shell extension paints the three
// layers separately so a moving finger repaints nothing: the background
// only changes with the skin or scale, the content with the state, and the
// finger dot is an actor that moves.
export function paintDial(cr, view) {
    paintBackground(cr, view);
    paintContent(cr, view);
    const pointer = pointerPlacement(view);
    if (pointer) {
        cr.save();
        cr.scale(view.appearance.scale, view.appearance.scale);
        drawPointer(cr, view, pointer.x, pointer.y, pointer.color);
        cr.restore();
    }
}

export function paintBackground(cr, view) {
    cr.save();
    cr.scale(view.appearance.scale, view.appearance.scale);
    drawSurface(cr, view, DIAL_R, DIAL_R);
    cr.restore();
}

// cache: optional object the caller keeps between calls; it holds the
// centre disc, the most expensive part, as a ready-made image.
export function paintContent(cr, view, cache = null) {
    cr.save();
    cr.scale(view.appearance.scale, view.appearance.scale);
    if (isSelectedMode(view.state))
        drawGauge(cr, view, DIAL_R, DIAL_R);
    else if (view.skin.menu === 'segments')
        drawSegmentMenu(cr, view, DIAL_R, DIAL_R);
    else
        drawBubbleMenu(cr, view, DIAL_R, DIAL_R);
    drawCenter(cr, view, DIAL_R, DIAL_R, cache);
    drawHints(cr, view, DIAL_R, DIAL_D + HINT_H / 2);
    cr.restore();
}

// Everything paintContent() depends on besides the skin and the overlay
// settings; equal keys paint equal content.
export function contentKey(view) {
    const { state, details } = view;
    return JSON.stringify([
        state.enabled, state.title, state.titles, state.menuTitles, state.value,
        state.valueAngleStart, state.unit, state.centerPressed, state.valueShowOnlyProgress,
        details.profile, details.mode, details.colors, details.color, details.hints,
        details.parent, details.submenu,
    ]);
}

// Centre of the finger dot in unscaled dial units and its glow colour, or
// null when no dot is shown.
export function pointerPlacement(view) {
    const pointer = Number(view.details.pointer);
    if (!view.appearance.show_pointer || !view.state.touching || !(pointer >= 0))
        return null;
    const selected = isSelectedMode(view.state);
    const radius = selected ? GAUGE_R : HIGHLIGHT_R;
    const angle = pointer * Math.PI / 180 - Math.PI / 2;
    return {
        x: DIAL_R + Math.cos(angle) * radius,
        y: DIAL_R + Math.sin(angle) * radius,
        color: selected ? functionColor(view) : view.skin.palette.pointer,
    };
}

// The finger dot centred in a POINTER_SIZE square (scaled).
export function paintPointer(cr, view, color) {
    cr.save();
    cr.scale(view.appearance.scale, view.appearance.scale);
    drawPointer(cr, view, POINTER_GLOW_R, POINTER_GLOW_R, color);
    cr.restore();
}

// --- group list -----------------------------------------------------------

// Top left corner of a row of the list and its size, unscaled.
function listRow(row) {
    return {
        x: LIST_MARGIN + LIST_PAD,
        y: LIST_MARGIN + LIST_HEADER_H + row * LIST_ROW_H,
        width: LIST_W - 2 * LIST_PAD,
        height: LIST_ROW_H - 4,
    };
}

// Rows hidden above or below fade the row at that edge.
function listRowFaded(submenu, row) {
    return (row === 0 && submenu.first > 0)
        || (row === submenu.rows - 1 && submenu.first + submenu.rows < submenu.items.length);
}

// Where the extension places the list's icon actors, relative to the
// list's top left corner and already scaled (scale: from
// submenuPlacement()); null without an open list.
export function submenuLayout(view, scale = view.appearance.scale) {
    const submenu = openSubmenu(view);
    if (!submenu)
        return null;
    const palette = view.skin.palette;
    const size = Math.round(LIST_ICON_SIZE * scale);
    const rows = [];
    for (let row = 0; row < submenu.rows; row++) {
        const position = submenu.first + row;
        const box = listRow(row);
        const [r, g, b, a] = position === submenu.selected ? palette.iconOnColor : palette.icon;
        rows.push({
            title: submenu.items[position],
            configured: submenu.icons[position],
            x: Math.round((box.x + 22) * scale - size / 2),
            y: Math.round((box.y + box.height / 2) * scale - size / 2),
            size,
            color: [r, g, b, a * (listRowFaded(submenu, row) ? 0.4 : 1)],
        });
    }
    return { rows };
}

// Everything paintSubmenu() depends on besides the skin and the scale.
export function submenuKey(view, side) {
    const submenu = openSubmenu(view);
    return JSON.stringify(submenu
        ? [submenu, side, view.appearance.show_hints, view.details.colors]
        : null);
}

// The open group's list in a submenuSize() box; side and scale come from
// submenuPlacement(), the colour edge goes on the side facing the dial.
export function paintSubmenu(cr, view, side = 'right', scale = view.appearance.scale) {
    const submenu = openSubmenu(view);
    if (!submenu)
        return;
    cr.save();
    cr.scale(scale, scale);
    drawSubmenu(cr, view, submenu, side);
    cr.restore();
}

function drawSubmenu(cr, view, submenu, side) {
    const palette = view.skin.palette;
    const hints = view.appearance.show_hints !== false;
    const { width, height } = submenuSize(submenu.items.length, hints);
    const left = LIST_MARGIN;
    const top = LIST_MARGIN;
    const panelW = width - 2 * LIST_MARGIN;
    const panelH = height - 2 * LIST_MARGIN;
    cr.save();

    // Soft shadow, slightly lower like the dial's.
    for (let step = 5; step >= 0; step--) {
        const grow = step * 1.8 - 3;
        roundedRect(cr, left - grow, top + 3 - grow, panelW + 2 * grow, panelH + 2 * grow, LIST_RADIUS + grow);
        cr.setSourceRGBA(0, 0, 0, palette.shadow * 0.12);
        cr.fill();
    }
    const surface = new Cairo.LinearGradient(0, top, 0, top + panelH);
    surface.addColorStopRGBA(0, ...palette.surfaceTop);
    surface.addColorStopRGBA(1, ...palette.surfaceBottom);
    roundedRect(cr, left, top, panelW, panelH, LIST_RADIUS);
    cr.setSource(surface);
    cr.fill();
    roundedRect(cr, left + 0.5, top + 0.5, panelW - 1, panelH - 1, LIST_RADIUS - 0.5);
    cr.setLineWidth(1);
    cr.setSourceRGBA(...palette.rim);
    cr.stroke();

    // The group's colour on the edge that faces the dial.
    const groupColor = submenu.index >= 0 ? segmentColor(view, submenu.index) : view.accent;
    const edge = side === 'left' ? left + panelW - 2.5 : left + 2.5;
    cr.newPath();
    cr.setLineCap(Cairo.LineCap.ROUND);
    cr.setLineWidth(3);
    cr.setSourceRGBA(...groupColor);
    cr.moveTo(edge, top + LIST_RADIUS + 4);
    cr.lineTo(edge, top + panelH - LIST_RADIUS - 4);
    cr.stroke();

    const headerY = top + LIST_HEADER_H / 2 + 1;
    drawAlignedText(cr, truncate(submenu.title.toUpperCase(), 22), left + 18, headerY, 9.5, palette.muted, 'left', true);
    if (submenu.items.length > submenu.rows) {
        drawAlignedText(cr, `${submenu.selected + 1} / ${submenu.items.length}`,
            left + panelW - 18, headerY, 9.5, palette.muted, 'right');
    }

    for (let row = 0; row < submenu.rows; row++) {
        const position = submenu.first + row;
        const box = listRow(row);
        const color = submenu.colors[position];
        const selected = position === submenu.selected;
        const iconX = box.x + 22;
        const middle = box.y + box.height / 2;
        cr.pushGroup();
        if (selected) {
            roundedRect(cr, box.x, box.y, box.width, box.height, 12);
            cr.setSourceRGBA(...color);
            cr.fill();
        } else {
            cr.newPath();
            cr.arc(iconX, middle, 14, 0, 2 * Math.PI);
            cr.setSourceRGBA(...palette.bubble);
            cr.fill();
            cr.arc(iconX, middle, 13.25, Math.PI - 0.6, Math.PI + 0.6);
            cr.setLineWidth(1.5);
            cr.setSourceRGBA(color[0], color[1], color[2], 0.75);
            cr.stroke();
        }
        drawAlignedText(cr, truncate(submenu.items[position], 20), box.x + 44, middle, 13,
            selected ? palette.iconOnColor : palette.text, 'left', selected);
        cr.popGroupToSource();
        cr.paintWithAlpha(listRowFaded(submenu, row) ? 0.4 : 1);
    }

    if (hints) {
        const footerY = top + LIST_HEADER_H + submenu.rows * LIST_ROW_H + LIST_FOOTER_H / 2;
        drawCenteredText(cr, LIST_FOOTER, left + panelW / 2, footerY, 8.5, palette.muted, false);
    }
    cr.restore();
}

// --- shapes ---------------------------------------------------------------

// Background pictures, loaded once per path; the extension clears the cache
// when skins reload, so a replaced picture shows up.
const images = new Map();

export function clearImageCache() {
    images.clear();
}

function loadImage(path) {
    if (!images.has(path)) {
        let image = null;
        try {
            image = Cairo.ImageSurface.createFromPNG(path);
        } catch (_) {
            // A missing or broken picture leaves the plain disc.
        }
        images.set(path, image);
    }
    return images.get(path);
}

// Points of a custom outline, clockwise from the top, in dial units.
export function outlinePoints(outline, cx, cy, radius) {
    const count = outline.points.length;
    return outline.points.map((fraction, index) => {
        const angle = index / count * 2 * Math.PI - Math.PI / 2;
        return [cx + Math.cos(angle) * radius * fraction, cy + Math.sin(angle) * radius * fraction];
    });
}

// Closed Catmull-Rom spline through the points, as Bézier curves.
function smoothPath(cr, points) {
    const count = points.length;
    cr.moveTo(...points[0]);
    for (let index = 0; index < count; index++) {
        const [p0, p1, p2, p3] = [-1, 0, 1, 2].map(offset => points[(index + offset + count) % count]);
        cr.curveTo(
            p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6,
            p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6,
            p2[0], p2[1]);
    }
    cr.closePath();
}

// Path of the skin's disc outline around (cx, cy); radius is half the width.
function shapePath(cr, cx, cy, radius, skin) {
    cr.newPath();
    const shape = skin.shape;
    if (shape === 'square') {
        roundedRect(cr, cx - radius, cy - radius, 2 * radius, 2 * radius, radius * 0.22);
    } else if (shape === 'octagon') {
        polygon(cr, cx, cy, radius / Math.cos(Math.PI / 8), 8, Math.PI / 8);
    } else if (shape === 'knurled' || shape === 'scalloped') {
        // Knurled: 60 fine teeth like a knob's grip; scalloped: 16 soft waves.
        const steps = shape === 'knurled' ? 120 : 192;
        for (let index = 0; index < steps; index++) {
            const angle = index / steps * 2 * Math.PI;
            const r = shape === 'knurled'
                ? radius - (index % 2 ? 4 : 0)
                : radius - 3 + 3 * Math.cos(16 * angle);
            cr.lineTo(cx + Math.cos(angle) * r, cy + Math.sin(angle) * r);
        }
        cr.closePath();
    } else if (shape === 'custom' && skin.outline) {
        const points = outlinePoints(skin.outline, cx, cy, radius);
        if (skin.outline.smooth) {
            smoothPath(cr, points);
        } else {
            points.forEach(point => cr.lineTo(...point));
            cr.closePath();
        }
    } else {
        cr.arc(cx, cy, radius, 0, 2 * Math.PI);
    }
}

function polygon(cr, cx, cy, radius, sides, rotation) {
    for (let index = 0; index < sides; index++) {
        const angle = rotation + index / sides * 2 * Math.PI;
        cr.lineTo(cx + Math.cos(angle) * radius, cy + Math.sin(angle) * radius);
    }
    cr.closePath();
}

// Path of a function tile of radius r at (x, y).
function tilePath(cr, x, y, r, tile) {
    cr.newPath();
    if (tile === 'square')
        roundedRect(cr, x - r * 0.9, y - r * 0.9, r * 1.8, r * 1.8, r * 0.38);
    else if (tile === 'diamond')
        polygon(cr, x, y, r * 1.12, 4, -Math.PI / 2);
    else if (tile === 'hexagon')
        polygon(cr, x, y, r * 1.04, 6, -Math.PI / 2);
    else
        cr.arc(x, y, r, 0, 2 * Math.PI);
}

function drawSurface(cr, view, cx, cy) {
    const skin = view.skin;
    const { palette, background } = skin;
    const image = background ? loadImage(background.path) : null;
    cr.save();

    // Soft shadow, slightly lower like a light from above.
    if (skin.shape === 'circle') {
        const shadow = new Cairo.RadialGradient(cx, cy + 4, OUTER_R - 6, cx, cy + 4, OUTER_R + 16);
        shadow.addColorStopRGBA(0, 0, 0, 0, palette.shadow);
        shadow.addColorStopRGBA(1, 0, 0, 0, 0);
        cr.arc(cx, cy + 4, OUTER_R + 16, 0, 2 * Math.PI);
        cr.setSource(shadow);
        cr.fill();
    } else {
        // Other outlines: the same outline, grown in steps, as a soft edge.
        for (let step = 5; step >= 0; step--) {
            shapePath(cr, cx, cy + 4, OUTER_R + step * 2.4 - 4, skin);
            cr.setSourceRGBA(0, 0, 0, palette.shadow * 0.12);
            cr.fill();
        }
    }

    const surface = new Cairo.LinearGradient(cx, cy - OUTER_R, cx, cy + OUTER_R);
    surface.addColorStopRGBA(0, ...palette.surfaceTop);
    surface.addColorStopRGBA(1, ...palette.surfaceBottom);
    shapePath(cr, cx, cy, OUTER_R, skin);
    cr.setSource(surface);
    cr.fill();

    if (image) {
        // The picture covers the disc and is cut to its outline.
        const width = image.getWidth();
        const height = image.getHeight();
        const scale = Math.max(2 * OUTER_R / width, 2 * OUTER_R / height);
        cr.save();
        shapePath(cr, cx, cy, OUTER_R, skin);
        cr.clip();
        cr.translate(cx - width * scale / 2, cy - height * scale / 2);
        cr.scale(scale, scale);
        cr.setSourceSurface(image, 0, 0);
        cr.getSource().setFilter(Cairo.Filter.GOOD);
        cr.paintWithAlpha(background.opacity);
        cr.restore();
    }

    shapePath(cr, cx, cy, OUTER_R - 0.5, skin);
    cr.setLineWidth(1);
    cr.setSourceRGBA(...palette.rim);
    cr.stroke();
    cr.restore();
}

function menuSlices(view) {
    const { titles, count } = segmentState(view.state);
    const slice = (2 * Math.PI) / count;
    const active = activeTitle(view);
    return Array.from({ length: count }, (_, index) => {
        const label = titles[index] || '';
        return {
            index,
            label,
            active: Boolean(label) && label === active,
            start: index * slice - Math.PI / 2,
            end: (index + 1) * slice - Math.PI / 2,
            mid: (index + 0.5) * slice - Math.PI / 2,
        };
    });
}

function wedge(cr, cx, cy, inner, outer, start, end) {
    cr.newPath();
    cr.moveTo(cx + Math.cos(start) * inner, cy + Math.sin(start) * inner);
    cr.arc(cx, cy, outer, start, end);
    cr.arcNegative(cx, cy, inner, end, start);
    cr.closePath();
}

function drawBubbleMenu(cr, view, cx, cy) {
    const palette = view.skin.palette;
    cr.save();
    cr.setLineCap(Cairo.LineCap.ROUND);

    for (const { index, label, active, start, end, mid } of menuSlices(view)) {
        const x = cx + Math.cos(mid) * ICON_R;
        const y = cy + Math.sin(mid) * ICON_R;

        if (!label) {
            // A free slot is a quiet dot, not a dark hole in the ring.
            cr.arc(x, y, 3, 0, 2 * Math.PI);
            cr.setSourceRGBA(...palette.freeSlot);
            cr.fill();
            continue;
        }

        const color = segmentColor(view, index);
        if (active) {
            // Glow of the chosen slice and an arc on the rim.
            wedge(cr, cx, cy, CENTER_R + 8, OUTER_R - 3, start + 0.06, end - 0.06);
            cr.setSourceRGBA(color[0], color[1], color[2], 0.07);
            cr.fill();

            cr.setLineWidth(4);
            cr.setSourceRGBA(...color);
            cr.arc(cx, cy, HIGHLIGHT_R, start + 0.1, end - 0.1);
            cr.stroke();
        }

        const radius = BUBBLE_R * view.skin.tileSize;
        tilePath(cr, x, y, radius, view.skin.tile);
        if (active) {
            cr.setSourceRGBA(...color);
            cr.fill();
        } else {
            cr.setSourceRGBA(...palette.bubble);
            cr.fill();
            // A small colour key keeps functions recognisable: an arc
            // towards the centre on round tiles, the outline on others.
            if (view.skin.tile === 'circle')
                cr.arc(x, y, radius - 0.75, mid + Math.PI - 0.55, mid + Math.PI + 0.55);
            else
                tilePath(cr, x, y, radius - 0.75, view.skin.tile);
            cr.setLineWidth(1.5);
            cr.setSourceRGBA(color[0], color[1], color[2], view.skin.tile === 'circle' ? 0.75 : 0.5);
            cr.stroke();
        }
    }
    cr.restore();
}

function drawSegmentMenu(cr, view, cx, cy) {
    // The ASUS Dial look: one sector per function with a colour key on its
    // inner edge; the chosen sector fills with its colour.
    const palette = view.skin.palette;
    const inner = CENTER_R + 8;
    const outer = OUTER_R - 6;
    cr.save();
    for (const { index, label, active, start, end } of menuSlices(view)) {
        const from = start + 0.02;
        const to = end - 0.02;
        wedge(cr, cx, cy, inner, outer, from, to);
        if (!label) {
            cr.setSourceRGBA(...palette.freeSlot);
            cr.fill();
            continue;
        }
        const color = segmentColor(view, index);
        cr.setSourceRGBA(...(active ? color : palette.segment));
        cr.fill();
        if (!active) {
            cr.newPath();
            cr.arc(cx, cy, inner + 3, from + 0.04, to - 0.04);
            cr.setLineWidth(3);
            cr.setSourceRGBA(...color);
            cr.stroke();
        }
    }
    cr.restore();
}

function drawGauge(cr, view, cx, cy) {
    const { state } = view;
    const palette = view.skin.palette;
    const color = functionColor(view);
    const number = Number(state.value);
    const value = Number.isFinite(number) ? number : null;
    const level = !state.valueShowOnlyProgress && state.unit === '%' && value !== null;
    cr.save();
    cr.setLineCap(Cairo.LineCap.ROUND);
    cr.setLineWidth(GAUGE_W);

    if (level) {
        // Level functions (volume, brightness…) get a knob-style scale.
        cr.setSourceRGBA(...palette.track);
        cr.arc(cx, cy, GAUGE_R, GAUGE_START, GAUGE_START + GAUGE_SWEEP);
        cr.stroke();
        const fraction = Math.max(0, Math.min(1, value / 100));
        if (fraction > 0.005) {
            cr.setSourceRGBA(...color);
            cr.arc(cx, cy, GAUGE_R, GAUGE_START, GAUGE_START + fraction * GAUGE_SWEEP);
            cr.stroke();
        }
    } else {
        // Endless functions show detents, like the notches of a wheel.
        cr.setSourceRGBA(...palette.track);
        cr.arc(cx, cy, GAUGE_R, 0, 2 * Math.PI);
        cr.stroke();
        cr.setLineWidth(2);
        for (let index = 0; index < GAUGE_STEPS; index++) {
            const angle = index / GAUGE_STEPS * 2 * Math.PI;
            cr.moveTo(cx + Math.cos(angle) * (GAUGE_R - 3), cy + Math.sin(angle) * (GAUGE_R - 3));
            cr.lineTo(cx + Math.cos(angle) * (GAUGE_R + 3), cy + Math.sin(angle) * (GAUGE_R + 3));
        }
        cr.setSourceRGBA(...palette.detent);
        cr.stroke();
    }

    if (state.valueShowOnlyProgress) {
        // Progress towards the next step of slow functions (Undo…).
        const fraction = Math.max(-1, Math.min(1, state.value / 100));
        if (Math.abs(fraction) >= 0.01) {
            const start = state.valueAngleStart * Math.PI / 180 - Math.PI / 2;
            cr.setLineWidth(GAUGE_W);
            cr.setSourceRGBA(...color);
            if (fraction > 0)
                cr.arc(cx, cy, GAUGE_R, start, start + fraction * 2 * Math.PI);
            else
                cr.arcNegative(cx, cy, GAUGE_R, start, start + fraction * 2 * Math.PI);
            cr.stroke();
        }
    }
    cr.restore();
}

function drawPointer(cr, view, x, y, color) {
    cr.save();
    const glow = new Cairo.RadialGradient(x, y, 2, x, y, POINTER_GLOW_R);
    glow.addColorStopRGBA(0, color[0], color[1], color[2], 0.55);
    glow.addColorStopRGBA(1, color[0], color[1], color[2], 0);
    cr.arc(x, y, POINTER_GLOW_R, 0, 2 * Math.PI);
    cr.setSource(glow);
    cr.fill();
    cr.arc(x, y, 5.5, 0, 2 * Math.PI);
    cr.setSourceRGBA(...view.skin.palette.pointer);
    cr.fill();
    cr.restore();
}

function drawCenterDisc(cr, palette, cx, cy) {
    const halo = new Cairo.RadialGradient(cx, cy + 2, CENTER_R - 4, cx, cy + 2, CENTER_R + 10);
    halo.addColorStopRGBA(0, 0, 0, 0, palette.shadow * 0.75);
    halo.addColorStopRGBA(1, 0, 0, 0, 0);
    cr.arc(cx, cy + 2, CENTER_R + 10, 0, 2 * Math.PI);
    cr.setSource(halo);
    cr.fill();

    const surface = new Cairo.LinearGradient(cx, cy - CENTER_R, cx, cy + CENTER_R);
    surface.addColorStopRGBA(0, ...palette.centerTop);
    surface.addColorStopRGBA(1, ...palette.centerBottom);
    cr.arc(cx, cy, CENTER_R, 0, 2 * Math.PI);
    cr.setSource(surface);
    cr.fill();
}

// The disc is copied from an image made once per skin and pixel density.
function drawCachedCenterDisc(cr, palette, cx, cy, cache) {
    const pixelScale = cr.userToDeviceDistance(1, 0)[0] * cr.getTarget().getDeviceScale()[0];
    const key = JSON.stringify([pixelScale, palette.shadow, palette.centerTop, palette.centerBottom]);
    if (cache.centerKey !== key) {
        const pixels = Math.ceil(2 * CENTER_EXTENT * pixelScale);
        const image = new Cairo.ImageSurface(Cairo.Format.ARGB32, pixels, pixels);
        image.setDeviceScale(pixelScale, pixelScale);
        const imageCr = new Cairo.Context(image);
        drawCenterDisc(imageCr, palette, CENTER_EXTENT, CENTER_EXTENT);
        imageCr.$dispose();
        cache.centerImage?.finish();
        cache.centerImage = image;
        cache.centerKey = key;
    }
    cr.save();
    cr.setSourceSurface(cache.centerImage, cx - CENTER_EXTENT, cy - CENTER_EXTENT);
    cr.rectangle(cx - CENTER_EXTENT, cy - CENTER_EXTENT, 2 * CENTER_EXTENT, 2 * CENTER_EXTENT);
    cr.fill();
    cr.restore();
}

function drawCenter(cr, view, cx, cy, cache) {
    const { state, details } = view;
    const palette = view.skin.palette;
    const selectedMode = isSelectedMode(state);
    const accent = selectedMode ? functionColor(view) : view.accent;
    cr.save();
    if (cache)
        drawCachedCenterDisc(cr, palette, cx, cy, cache);
    else
        drawCenterDisc(cr, palette, cx, cy);

    cr.arc(cx, cy, CENTER_R - 0.5, 0, 2 * Math.PI);
    cr.setLineWidth(state.centerPressed ? 2.5 : 1);
    cr.setSourceRGBA(...(state.centerPressed ? accent : palette.rim));
    cr.stroke();

    const title = state.title;
    const profile = (details.profile || '').toUpperCase();
    if (selectedMode) {
        const value = !state.valueShowOnlyProgress && state.unit
            ? `${state.value}${state.unit}`
            : '';
        drawCenteredText(cr, truncate(title, 14), cx, cy + 2, title.length > 10 ? 13 : 16, palette.text, true);
        if (value)
            drawCenteredText(cr, value, cx, cy + 27, 18, accent, true);
        else if (profile)
            drawCenteredText(cr, truncate(profile, 16), cx, cy + 26, 8.5, palette.muted, false);
    } else if (title && title !== 'Menu') {
        drawCenteredText(cr, truncate(title, 14), cx, cy + 10, title.length > 10 ? 13 : 16, palette.text, true);
        const action = openSubmenu(view) ? 'Tap to choose' : 'Release to select';
        drawCenteredText(cr, action, cx, cy + 32, 8.5, palette.muted, false);
    } else {
        drawCenteredText(cr, truncate(profile || 'DIAL', 14), cx, cy - 8, profile.length > 10 ? 11 : 13, palette.text, true);
        drawCenteredText(cr, 'Choose a function', cx, cy + 14, 9, palette.muted, false);
    }
    cr.restore();
}

function drawHints(cr, view, cx, cy) {
    if (!view.appearance.show_hints || !isSelectedMode(view.state))
        return;
    const palette = view.skin.palette;
    const hints = view.details.hints || {};
    const multi = view.details.mode !== 'single';
    const ccw = truncate(hints.ccw, 20);
    const cw = truncate(hints.cw, 20);
    // A function of a group goes back to the group's list.
    const back = view.details.parent ? 'back' : 'menu';
    let center = '';
    if (hints.center) {
        const action = truncate(hints.center, 26);
        center = multi ? `Tap: ${action}  ·  Hold: ${back}` : `Tap: ${action}`;
    } else if (multi) {
        center = `Tap centre: ${back}`;
    }
    if (!ccw && !cw && !center)
        return;

    const height = center ? 40 : 24;
    const top = cy - HINT_H / 2 + 2;
    cr.save();
    roundedRect(cr, cx - HINT_W / 2, top, HINT_W, height, 12);
    cr.setSourceRGBA(...palette.surfaceBottom);
    cr.fillPreserve();
    cr.setLineWidth(1);
    cr.setSourceRGBA(...palette.rim);
    cr.stroke();
    const arrowColor = functionColor(view);
    if (ccw) {
        drawTurnArrow(cr, cx - HINT_W / 2 + 18, top + 12, false, arrowColor);
        drawAlignedText(cr, ccw, cx - HINT_W / 2 + 30, top + 12, 11, palette.text, 'left');
    }
    if (cw) {
        drawTurnArrow(cr, cx + HINT_W / 2 - 18, top + 12, true, arrowColor);
        drawAlignedText(cr, cw, cx + HINT_W / 2 - 30, top + 12, 11, palette.text, 'right');
    }
    if (center)
        drawCenteredText(cr, center, cx, top + 29, 9, palette.muted, false);
    cr.restore();
}

function drawTurnArrow(cr, x, y, clockwise, color) {
    // Drawn instead of ↺/↻, which the Cairo toy font cannot render.
    const radius = 5.5;
    const start = clockwise ? -Math.PI * 0.85 : -Math.PI * 0.15;
    const end = clockwise ? Math.PI * 0.45 : Math.PI * 0.55;
    cr.save();
    // showText() leaves a current point; start a fresh path.
    cr.newPath();
    cr.setLineWidth(1.6);
    cr.setLineCap(Cairo.LineCap.ROUND);
    cr.setSourceRGBA(...color);
    if (clockwise)
        cr.arc(x, y, radius, start, end);
    else
        cr.arcNegative(x, y, radius, start, end);
    cr.stroke();
    const tipX = x + Math.cos(end) * radius;
    const tipY = y + Math.sin(end) * radius;
    const tangent = end + (clockwise ? Math.PI / 2 : -Math.PI / 2);
    for (const spread of [0.5, -0.5]) {
        const angle = tangent + Math.PI + spread;
        cr.moveTo(tipX, tipY);
        cr.lineTo(tipX + Math.cos(angle) * 4, tipY + Math.sin(angle) * 4);
    }
    cr.stroke();
    cr.restore();
}

function roundedRect(cr, x, y, width, height, radius) {
    cr.newSubPath();
    cr.arc(x + width - radius, y + radius, radius, -Math.PI / 2, 0);
    cr.arc(x + width - radius, y + height - radius, radius, 0, Math.PI / 2);
    cr.arc(x + radius, y + height - radius, radius, Math.PI / 2, Math.PI);
    cr.arc(x + radius, y + radius, radius, Math.PI, 1.5 * Math.PI);
    cr.closePath();
}

function setFont(cr, size, bold) {
    cr.setFontSize(size);
    cr.selectFontFace(FONT, Cairo.FontSlant.NORMAL, bold ? Cairo.FontWeight.BOLD : Cairo.FontWeight.NORMAL);
}

function drawCenteredText(cr, text, x, y, size, color, bold) {
    cr.save();
    cr.setSourceRGBA(...color);
    setFont(cr, size, bold);
    const extents = cr.textExtents(text);
    cr.moveTo(x - extents.width / 2 - extents.xBearing, y + extents.height / 2);
    cr.showText(text);
    cr.restore();
}

function drawAlignedText(cr, text, x, y, size, color, align, bold = false) {
    cr.save();
    cr.setSourceRGBA(...color);
    setFont(cr, size, bold);
    const extents = cr.textExtents(text);
    const left = align === 'right' ? x - extents.width - extents.xBearing : x - extents.xBearing;
    cr.moveTo(left, y + extents.height / 2);
    cr.showText(text);
    cr.restore();
}
