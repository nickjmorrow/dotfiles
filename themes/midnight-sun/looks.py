"""The plate icons in any look: today's plates redrawn by rule from one look file (no plate is redrawn by hand).

A look file is SharedUI's resolved look (shared-ui Sources/SharedUI/Resources/Looks/<id>.json, made by shared-ui's
scripts/reskin, which is the command to run): its "plate" holds each element's ground and colour, the line and text
inks (per element where one differs), the warm accent and how the signs are drawn; its "icons" says how the plates
are drawn (sparkles, line weights).

  plates.py look LOOK.json build      everything below, into looks/<id>/ (git-ignored); nothing outside it
  plates.py look LOOK.json steps      the device steps still needed to put this look on the phone and the Mac
  plates.py look LOOK.json prove      the standard look must give today's plates, Mac icons, bookmark images and
                                      app icon files exactly (byte for byte)
  plates.py look LOOK.json sheet OUT  today beside the look at 60 px (home-screen size), by element
  plates.py look LOOK.json check16 OUT  the same at 16 px

looks/<id>/ holds: plates/<name>.svg, iphone/<App>.png (the bookmark images, as icons.py draws them), mac/<name>.png
(for every mac/<name>.png), apps/<path under ~/Projects> (each of his apps' icon files in elements.json "apps", in the
layout plates.py export writes). Nothing is copied to iCloud, an app repo or an installed app.

The rules:
  - colours: each element's tile and second colour to the look's pair; brass and cream to the element's line and
    text; vermilion to the accent. With "fire_strokes_take_ink", a vermilion stroke on a fire plate (fire's own line
    work) takes fire's colour; a vermilion fill stays the warm spark.
  - with signs "winter", the top marker (<g id="marker">) becomes the element's winter sign: ember, evergreen sprig,
    snowflake, ice crystal (the shapes of SharedUI's WinterSign). Plates without a marker keep none (named in build).
  - "sparkle" > 0: the outermost fine stipple ring (a dasharray of short round dots, stroke no wider than
    "stipple_max_width") carries six sparkles at 30 + 60k degrees. Bold dotted rings are left alone.
  - "finer" (stroke widths of brass line work) and "sparser" (share of a dotted ring's dots kept) default to 1 (off):
    finer, sparser line work read emptier at 60 px and was the first to go at 16 px.
"""
import sys, json
import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import plates

HERE = Path(__file__).resolve().parent
STAGE = HERE / "looks"
HEX = re.compile(r"#[0-9a-fA-F]{6}\b")
ELEMENTS = ("fire", "earth", "air", "water")
DEFAULT_ICONS = {"finer": 1, "sparser": 1, "sparkle": 0, "stipple_max_width": 1.6, "fire_strokes_take_ink": False,
                 "min_width": 0.45}


def read(path):
    look = json.loads(Path(path).read_text())
    look["icons"] = {**DEFAULT_ICONS, **look.get("icons", {})}
    return look


def element_inks(look, element):
    p = look["plate"]
    own = p["elements"][element]
    return {"tile": own["ground"].lower(), "ink": own["ink"].lower(), "line": (own.get("line") or p["line"]).lower(),
            "text": (own.get("text") or p["text"]).lower()}


# ---- the signs (a 12-unit box at x 54, y 2.5: where every plate's top marker sits) ---------------------------------

def _pt(x, y):
    return f"{54 + 12 * x:.2f} {2.5 + 12 * y:.2f}"


def _polar(r, deg):
    a = math.radians(deg)
    return 0.5 + r * math.cos(a), 0.5 - r * math.sin(a)


def sign_svg(element, inks):
    """The winter sign in the marker's box; the same unit geometry as SharedUI's WinterSign."""
    if element == "fire":
        d = (f"M{_pt(.5, .03)} C{_pt(.62, .22)} {_pt(.84, .36)} {_pt(.84, .63)} C{_pt(.84, .85)} {_pt(.68, .97)} "
             f"{_pt(.5, .97)} C{_pt(.32, .97)} {_pt(.16, .85)} {_pt(.16, .63)} C{_pt(.16, .5)} {_pt(.24, .42)} "
             f"{_pt(.3, .36)} C{_pt(.32, .5)} {_pt(.38, .56)} {_pt(.44, .56)} C{_pt(.42, .38)} {_pt(.44, .2)} {_pt(.5, .03)} Z")
        return f'<path d="{d}" fill="{inks["ink"]}"/>'
    parts = []
    if element == "earth":
        parts.append(f"M{_pt(.5, .04)} L{_pt(.5, .97)}")
        for y, w in ((.3, .24), (.52, .32), (.74, .4)):
            parts.append(f"M{_pt(.5 - w, y - .14)} L{_pt(.5, y)} L{_pt(.5 + w, y - .14)}")
        colour = inks["line"]
    elif element == "air":
        for k in range(6):
            a = 90 + 60 * k
            parts.append(f"M{_pt(.5, .5)} L{_pt(*_polar(.46, a))}")
            bx, by = _polar(.27, a)
            for turn in (50, -50):
                b = math.radians(a + turn)
                parts.append(f"M{_pt(bx, by)} L{_pt(bx + .14 * math.cos(b), by - .14 * math.sin(b))}")
        colour = inks["text"]
    else:  # water
        for r in (.46, .2):
            pts = [_polar(r, 90 + 60 * k) for k in range(6)]
            parts.append("M" + " L".join(_pt(*p) for p in pts) + " Z")
        for k in range(6):
            a = 90 + 60 * k
            parts.append(f"M{_pt(*_polar(.2, a))} L{_pt(*_polar(.46, a))}")
        colour = inks["text"]
    return (f'<path d="{" ".join(parts)}" fill="none" stroke="{colour}" stroke-width="1" '
            'stroke-linecap="round" stroke-linejoin="round"/>')


def sparkle(cx, cy, size, colour):
    """A small four-point star: the six-fold ornament's points."""
    s, t = size / 2, size / 7
    return (f'<path d="M{cx:.2f} {cy - s:.2f} L{cx + t:.2f} {cy - t:.2f} L{cx + s:.2f} {cy:.2f} L{cx + t:.2f} '
            f'{cy + t:.2f} L{cx:.2f} {cy + s:.2f} L{cx - t:.2f} {cy + t:.2f} L{cx - s:.2f} {cy:.2f} '
            f'L{cx - t:.2f} {cy - t:.2f} Z" fill="{colour}"/>')


# ---- the transform -------------------------------------------------------------------------------------------------

def look_svg(name, m, look):
    """Plate `name` in `look`. The standard look gives the plate's own text back, byte for byte."""
    ic = look["icons"]
    element = m["plates"][name]
    svg = (plates.PLATES / f"{name}.svg").read_text()
    today, to = m["elements"][element], element_inks(look, element)
    brass, cream, verm = m["ink"]["brass"], m["ink"]["cream"], m["ink"]["vermilion"]

    # 1. Finer line work: every stroke width drawn in brass, set on the element or inherited from its <g>.
    if ic["finer"] != 1:
        stack, out, at = [None], [], 0
        for tag in re.finditer(r"<(/?)([a-z]+)\b([^>]*?)(/?)>", svg):
            closing, kind, attrs, selfclose = tag.groups()
            out.append(svg[at:tag.start()]); at = tag.end()
            if closing:
                if kind == "g" and len(stack) > 1:
                    stack.pop()
                out.append(tag.group(0)); continue
            own = re.search(r'stroke="(#[0-9a-fA-F]{6})"', attrs)
            stroke = own.group(1).lower() if own else stack[-1]
            t = tag.group(0)
            if stroke == brass:
                t = re.sub(r'stroke-width="([\d.]+)"',
                           lambda w: f'stroke-width="{max(ic["min_width"], float(w.group(1)) * ic["finer"]):.2f}"', t)
            if kind == "g" and not selfclose:
                stack.append(stroke)
            out.append(t)
        svg = "".join(out) + svg[at:]

    # 2. Dotted rings: sparser if asked; the fine stipples found for the sparkles.
    rings = []

    def ring(tag):
        t = tag.group(0)
        dash = re.search(r'stroke-dasharray="([\d.]+)[ ,]+([\d.]+)"', t)
        r = re.search(r'\br="([\d.]+)"', t)
        if not (dash and r and float(dash.group(1)) <= 1.0):
            return t
        radius, on = float(r.group(1)), float(dash.group(1))
        cx = float(re.search(r'cx="([\d.]+)"', t).group(1)) if 'cx="' in t else 60
        cy = float(re.search(r'cy="([\d.]+)"', t).group(1)) if 'cy="' in t else 60
        width = re.search(r'stroke-width="([\d.]+)"', t)
        if width and float(width.group(1)) <= ic["stipple_max_width"]:
            rings.append((radius, cx, cy))
        if ic["sparser"] == 1:
            return t
        n = 2 * math.pi * radius / (on + float(dash.group(2)))
        fewer = max(12, int(round(n * ic["sparser"] / 6)) * 6)
        return t.replace(dash.group(0), f'stroke-dasharray="{on} {2 * math.pi * radius / fewer - on:.3f}"')
    svg = re.sub(r"<circle\b[^>]*>", ring, svg)

    # 3. Colours. An unchanged colour keeps its own spelling, so the standard look changes no byte.
    if element == "fire" and ic["fire_strokes_take_ink"] and to["ink"] != verm:
        svg = re.sub(f'stroke="{verm}"', f'stroke="{to["ink"]}"', svg, flags=re.I)
    swap = {today["tile"]: to["tile"], brass: to["line"], cream: to["text"], verm: look["plate"]["accent"].lower()}
    if today["second"]:
        swap[today["second"]] = to["ink"]

    def recolour(h):
        old = h.group(0)
        new = swap.get(old.lower())
        return old if new is None or new == old.lower() else new
    svg = HEX.sub(recolour, svg)

    # 4. The look's signs, and the sparkles last so they sit on top.
    if look["plate"].get("signs") == "winter":
        svg = re.sub(r'<g id="marker">.*?</g>', lambda _: f'<g id="marker">{sign_svg(element, to)}</g>', svg, flags=re.S)
    if rings and ic["sparkle"]:
        radius, cx, cy = max(rings)
        stars = "".join(sparkle(cx + radius * math.sin(math.radians(a)), cy - radius * math.cos(math.radians(a)),
                                ic["sparkle"], to["text"]) for a in range(30, 360, 60))
        svg = svg.replace("</svg>", f'<g id="look-sparkles">{stars}</g>\n</svg>')
    return svg


# ---- outputs -------------------------------------------------------------------------------------------------------

def _inner(svg):
    return re.sub(r"^.*?<svg[^>]*>|</svg>\s*$", "", svg, flags=re.S)


def bookmarks():
    """(App name, plate) for every plate bookmark image: icons.json and the private local list, as icons.py reads them."""
    import icons
    config = json.loads((HERE / "icons.json").read_text())
    items = config["apps"] + config.get("menus", [])
    if icons.LOCAL.exists():
        local = json.loads(icons.LOCAL.read_text())
        items += local.get("apps", []) + local.get("menus", [])
    out = []
    for item in items:
        kind, _, name = item.get("glyph", "").partition(":")
        if kind == "plate":
            out.append((item["name"], name))
    return out


def build(look, m, stage):
    """Every output of `look` into `stage`, from plates redrawn into stage/plates (the exporters read plates.PLATES)."""
    import icons
    if stage.exists():
        shutil.rmtree(stage)
    (stage / "plates").mkdir(parents=True)
    no_marker = []
    for n in sorted(m["plates"]):
        svg = look_svg(n, m, look)
        if look["plate"].get("signs") == "winter" and '<g id="marker">' not in svg:
            no_marker.append(n)
        (stage / "plates" / f"{n}.svg").write_text(svg)
    source, plates.PLATES = plates.PLATES, stage / "plates"
    try:
        for app, n in bookmarks():
            out = stage / "iphone" / f"{app}.png"
            out.parent.mkdir(parents=True, exist_ok=True)
            plates.render((plates.PLATES / f"{n}.svg").read_text(), out, icons.SIZE)  # as icons.render draws it
        for png in sorted(plates.MAC.glob("*.png")):
            if png.stem in m["plates"]:
                (stage / "mac").mkdir(exist_ok=True)
                plates.render(plates.mac_svg(png.stem), stage / "mac" / png.name, 1024)
        apps(m, stage / "apps")
    finally:
        plates.PLATES = source
    if no_marker:
        print(f"no top marker, so no sign: {', '.join(no_marker)}")
    return stage


def apps(m, out):
    """plates.py export's files, written under out/<path> instead of ~/Projects/<path>."""
    root = Path.home() / "Projects"
    for n in sorted(m.get("apps", {})):
        for rel in m["apps"][n]:
            src, t = root / rel, out / rel
            if not src.exists():
                continue
            if src.suffix == ".appiconset":
                t.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src / "Contents.json", t / "Contents.json")
                done = set()
                for im in json.loads((src / "Contents.json").read_text())["images"]:
                    name = im.get("filename")
                    if not name or name in done:
                        continue
                    done.add(name)
                    px = round(float(im["size"].split("x")[0]) * int(im.get("scale", "1x").rstrip("x")))
                    if im.get("idiom") == "mac":
                        plates.render(plates.mac_svg(n), t / name, px)
                    else:
                        plates.render((plates.PLATES / f"{n}.svg").read_text(), t / name, px, flat=True)
                continue
            t.parent.mkdir(parents=True, exist_ok=True)
            if src.suffix == ".svg":
                t.write_text(plates.round_svg(n) if "clipPath" in src.read_text() else (plates.PLATES / f"{n}.svg").read_text())
            elif src.suffix == ".png":
                px, alpha = plates.png_info(src)
                if "mac" in src.name:
                    plates.render(plates.mac_svg(n), t, px)
                elif alpha:
                    plates.render(plates.round_svg(n), t, px)
                else:
                    plates.render((plates.PLATES / f"{n}.svg").read_text(), t, px, flat=True)
            elif src.suffix == ".ico":
                plates.ico(n, t)


def prove(look, m, stage, others=()):
    """The standard look must give back what is there today, byte for byte. His apps' icon files may be in another
    look (others: its resolved look files): a file that isn't the standard one must be that look's, byte for byte."""
    build(look, m, stage)
    root = Path.home() / "Projects"
    checks = [("plates", stage / "plates", plates.PLATES, "*.svg"), ("Mac icons", stage / "mac", plates.MAC, "*.png"),
              ("iPhone bookmark images", stage / "iphone", HERE / "ios" / "png", "*.png")]
    for label, made, today, pattern in checks:
        if not today.exists():
            print(f"skipped: {label} ({today} is not here)")
            continue
        files = sorted(made.glob(pattern))
        differ = [f.name for f in files if not (today / f.name).exists() or (today / f.name).read_bytes() != f.read_bytes()]
        print(f"{'same' if not differ else 'DIFFERENT'}: {label}, {len(files) - len(differ)} of {len(files)} equal"
              + (f" ({', '.join(differ[:8])})" if differ else ""))
    made = [p for p in sorted((stage / "apps").rglob("*")) if p.is_file()]
    differ = [str(p.relative_to(stage / "apps")) for p in made
              if (root / p.relative_to(stage / "apps")).read_bytes() != p.read_bytes()]
    shipped = {"standard": len(made) - len(differ)}
    for path in others if differ else ():
        other = read(path)
        other_stage = STAGE / f"{other['id']}-proof"
        build(other, m, other_stage)
        theirs = [d for d in differ if (other_stage / "apps" / d).exists()
                  and (other_stage / "apps" / d).read_bytes() == (root / d).read_bytes()]
        shutil.rmtree(other_stage)
        if theirs:
            shipped[other["id"]] = len(theirs)
            differ = [d for d in differ if d not in theirs]
    looks = ", ".join(f"{n} {k}" for k, n in shipped.items() if n)
    print(f"{'same' if not differ else 'DIFFERENT'}: his apps' icon files, {len(made) - len(differ)} of {len(made)} "
          f"equal to a look's ({looks})" + ("".join(f"\n  {d}" for d in differ[:20]) if differ else ""))


def steps(look, m, stage, with_bookmarks=False):
    """What applying this look takes, per kind, with nothing done. The iPhone bookmarks are their own group, left
    out unless asked for: a seasonal look covers widgets, his own apps' icons and the Mac icons."""
    lid = look["id"]
    have = stage.exists()
    n_iphone = len(list((stage / "iphone").glob("*.png"))) if have else len(bookmarks())
    n_mac = len(list((stage / "mac").glob("*.png"))) if have else 0
    sets = sorted({str(p.relative_to(stage / "apps")).split(".appiconset")[0] + ".appiconset"
                   for p in (stage / "apps").rglob("*") if ".appiconset" in str(p)}) if have else []
    print(f"Device steps for the {look['name']} look ({lid}). Nothing here has been done.\n")
    if not have:
        print(f"First: scripts/reskin {lid} (builds looks/{lid}/).\n")
    print("1. Widgets and app screens (no rebuild once an app reads the look):")
    print("   - each app on SharedUI 0.12.0 or later sets SharedLook.current = SharedLook(appGroup:) in its app and widget")
    print(f"     init(); then SharedLook.save(\"{lid}\", appGroup:) and a timeline reload switch it. Needs his yes per app.")
    print(f"2. His own apps' icons ({len(sets)} icon sets in looks/{lid}/apps): copy each over the app's AppIcon set and deploy, or")
    print("   ship them as alternate icons once and switch in the app (iOS shows one system alert). Each app is its chat's.")
    print(f"3. Mac app icons ({n_mac} in looks/{lid}/mac): write '{lid}' to ~/.config/midnight-sun/look; the hourly apply-icons")
    print("   job then applies them (or run mac/apply-icons.sh once). Needs his yes; nothing else changes on the Mac.")
    if with_bookmarks:
        print(f"\nOptional, on request only: iPhone bookmark icons ({n_iphone} images in looks/{lid}/iphone). Copy them to iCloud")
        print("   'Midnight Sun icons' (reaches the phone: needs his yes), then re-add each home-screen bookmark through iPhone")
        print("   Mirroring (Shortcuts > Add to Home Screen > the image), delete the old one and put the new one in its slot.")
        print("   Only bookmarks on the home screen need re-adding (the iPhone Layout says which); the rest only need the image.")
        print("   A profile of web clips can't replace this on an unsupervised iPhone (its target-app key needs MDM; every")
        print("   launch would show a blank page first).")
    else:
        print(f"\nLeft out: the iPhone bookmark icons ({n_iphone} images, made in looks/{lid}/iphone). They take re-adding each")
        print("bookmark by hand, so they are only on request: --steps --bookmarks lists them.")
    print("\nSwitching back: the same steps with the standard look (scripts/reskin standard; the look file says standard; for")
    print("the Mac, delete ~/.config/midnight-sun/look).")


def sheet_svg(look, m, picked, px=60, gap=14, cols=6, label=True):
    """Today beside the look for each plate, grouped by element, at px (60 = the home-screen icon)."""
    pair_w, row_h = 2 * px + 6, px + (18 if label else 0) + gap
    by = {e: [n for n in picked if m["plates"][n] == e] for e in ELEMENTS}
    rows = sum(math.ceil(len(v) / cols) for v in by.values() if v)
    width = 24 + cols * (pair_w + 24)
    height = 24 + rows * row_h + 34 * sum(1 for v in by.values() if v) + 24
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
           f'<rect width="{width}" height="{height}" fill="#0b1120"/>',
           '<defs><clipPath id="t"><rect width="120" height="120" rx="27"/></clipPath></defs>']
    y = 24
    for element, items in by.items():
        if not items:
            continue
        out.append(f'<text x="24" y="{y + 18}" font-family="Helvetica" font-size="15" fill="#e3e8f2">'
                   f'{element}: today, then {look["name"].lower()}</text>')
        y += 34
        for i, n in enumerate(items):
            x, yy = 24 + (i % cols) * (pair_w + 24), y + (i // cols) * row_h
            for k, svg in enumerate(((plates.PLATES / f"{n}.svg").read_text(), look_svg(n, m, look))):
                out.append(f'<svg x="{x + k * (px + 6)}" y="{yy}" width="{px}" height="{px}" viewBox="0 0 120 120">'
                           f'<g clip-path="url(#t)">{_inner(svg)}</g></svg>')
            if label:
                out.append(f'<text x="{x}" y="{yy + px + 13}" font-family="Helvetica" font-size="10" fill="#9aa8c2">{n}</text>')
        y += math.ceil(len(items) / cols) * row_h
    out.append("</svg>")
    return "\n".join(out)


def lint(look, m):
    """The plate icons' own colours (elements.json) must be the standard look's: one source, not two."""
    if look["id"] != "standard":
        return []
    out = []
    for e in ELEMENTS:
        own, to = m["elements"][e], element_inks(look, e)
        if own["tile"].lower() != to["tile"]:
            out.append(f"{e} tile {own['tile']} is not the look's ground {to['tile']}")
        if own["second"] and own["second"].lower() != to["ink"]:
            out.append(f"{e} colour {own['second']} is not the look's {to['ink']}")
    for key, role in (("brass", "line"), ("cream", "text")):
        if m["ink"][key].lower() != look["plate"][role].lower():
            out.append(f"{key} {m['ink'][key]} is not the look's {role} {look['plate'][role]}")
    if m["ink"]["vermilion"].lower() != look["plate"]["accent"].lower():
        out.append(f"vermilion {m['ink']['vermilion']} is not the look's accent {look['plate']['accent']}")
    return out


def cmd(args):
    look, m = read(args.file), plates.manifest()
    if not re.fullmatch(r"[a-z][a-z0-9-]*", str(look.get("id", ""))):
        sys.exit(f"plates.py look: the look's id must be lower-case letters, digits and hyphens (not {look.get('id')!r})")
    stage = STAGE / look["id"]
    problems = lint(look, m)
    for p in problems:
        print(f"elements.json: {p}")
    if args.do == "build":
        build(look, m, stage)
        print(f"looks/{look['id']}: {sum(1 for p in stage.rglob('*') if p.is_file())} files")
    elif args.do == "prove":
        others = [p for p in sorted(Path(args.file).parent.glob("*.json")) if p.resolve() != Path(args.file).resolve()]
        prove(look, m, STAGE / "standard-proof", others)
        shutil.rmtree(STAGE / "standard-proof")
        if problems:
            print("DIFFERENT: elements.json and the standard look")
    elif args.do == "steps":
        steps(look, m, stage, getattr(args, "bookmarks", False))
    elif args.do in ("sheet", "check16"):
        picked = sorted(m["plates"])
        svg = sheet_svg(look, m, picked) if args.do == "sheet" else sheet_svg(look, m, picked, px=16, gap=8, cols=10, label=False)
        with tempfile.NamedTemporaryFile("w", suffix=".svg") as f:
            f.write(svg); f.flush()
            # check16 is drawn at its real size (16 px per icon), not scaled up.
            subprocess.run(["resvg", "-z", "2" if args.do == "sheet" else "1", f.name, args.out], check=True)
        print(args.out)
    return 1 if problems and args.do == "prove" else 0
