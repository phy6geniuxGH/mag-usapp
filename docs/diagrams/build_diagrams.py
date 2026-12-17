"""Build the six proposal diagrams as self-contained HTML files with inline SVG.

Style: the default editorial skin of the diagram-design skill (MIT,
github.com/cathrynlavery/diagram-design): warm paper, ink, one accent on at most
two focal elements, orthogonal connectors, labels on paper masks, 4px grid.

Usage: python docs/diagrams/build_diagrams.py   (writes docs/diagrams/*.html)
PNG export uses the skill's scripts/export_png.py (Playwright).
"""

from __future__ import annotations

import html
from pathlib import Path

OUT = Path(__file__).resolve().parent

PAPER, INK, MUTED, ACCENT, LINK = "#f5f5f5", "#2d3142", "#4f5d75", "#bf4520", "#2e5aa8"
MONO, SANS = "'Geist Mono', monospace", "'Geist', sans-serif"
STROKE = {"muted": MUTED, "accent": ACCENT, "link": LINK}
MARKER = {"muted": "arrow", "accent": "arrow-accent", "link": "arrow-link"}

# Node treatments: (fill, stroke, tag stroke, tag text)
KINDS = {
    "focal": ("rgba(191,69,32,0.08)", ACCENT, "rgba(191,69,32,0.50)", ACCENT),
    "backend": ("#ffffff", INK, "rgba(45,49,66,0.40)", INK),
    "store": ("rgba(45,49,66,0.05)", MUTED, "rgba(79,93,117,0.50)", MUTED),
    "cloud": ("rgba(45,49,66,0.03)", "rgba(45,49,66,0.30)", "rgba(45,49,66,0.22)", "#5a6580"),
    "external": ("rgba(79,93,117,0.10)", "#5a6580", "rgba(90,101,128,0.40)", "#5a6580"),
}
LEGEND_TEXT = {
    "focal": "Focal", "backend": "Step / service", "store": "Store / data", "cloud": "Network / cloud",
    "external": "Caller / outside",
}


def esc(s: str) -> str:
    return html.escape(s, quote=True)


class Diagram:
    def __init__(self, slug: str, eyebrow: str, title: str, desc: str, w: int, h: int):
        self.slug, self.eyebrow, self.title, self.desc, self.w, self.h = slug, eyebrow, title, desc, w, h
        self.zones: list[str] = []
        self.arrows: list[str] = []
        self.labels: list[str] = []
        self.nodes: list[str] = []
        self.top: list[str] = []
        self.box: dict[str, tuple[int, int, int, int]] = {}

    # Geometry -----------------------------------------------------------------
    def at(self, nid: str, side: str, off: float = 0.5) -> tuple[float, float]:
        """Point on a node edge. `off` is a fraction (<=1) or an absolute offset in px."""
        x, y, w, h = self.box[nid]
        span = w if side in "tb" else h
        d = off * span if off <= 1 else off
        return {"t": (x + d, y), "b": (x + d, y + h), "l": (x, y + d), "r": (x + w, y + d)}[side]

    # Primitives ---------------------------------------------------------------
    def zone(self, x: int, y: int, w: int, h: int, label: str, dashed: bool = False) -> None:
        dash = ' stroke-dasharray="4,3"' if dashed else ""
        tw = len(label) * 6.9 + 14
        self.zones.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="rgba(45,49,66,0.02)" '
            f'stroke="rgba(45,49,66,0.22)" stroke-width="0.8"{dash}/>'
            f'<rect x="{x + 12}" y="{y - 8}" width="{tw:.0f}" height="16" rx="2" fill="{PAPER}"/>'
            f'<text x="{x + 19}" y="{y + 3.5}" fill="{MUTED}" font-size="9.5" font-weight="600" '
            f'font-family="{MONO}" letter-spacing="0.12em">{esc(label)}</text>')

    def node(self, nid: str, x: int, y: int, w: int, h: int, name: str, sub: str = "", kind: str = "backend",
             tag: str = "", rx: int = 6) -> None:
        self.box[nid] = (x, y, w, h)
        fill, stroke, tstroke, ttext = KINDS[kind]
        cx = x + w / 2
        ny = y + h / 2 + (0 if sub else 4) + (4 if tag else 0)
        parts = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{PAPER}"/>',
                 (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" '
                  f'stroke-width="1"/>')]
        if tag:
            tw = len(tag) * 5 + 10
            parts.append(f'<rect x="{x + 8}" y="{y + 8}" width="{tw}" height="12" rx="2" fill="transparent" '
                         f'stroke="{tstroke}" stroke-width="0.8"/>'
                         f'<text x="{x + 8 + tw / 2}" y="{y + 17}" fill="{ttext}" font-size="7" font-family="{MONO}" '
                         f'text-anchor="middle" letter-spacing="0.08em">{esc(tag)}</text>')
        parts.append(f'<text x="{cx}" y="{ny}" fill="{INK}" font-size="12" font-weight="600" font-family="{SANS}" '
                     f'text-anchor="middle">{esc(name)}</text>')
        if sub:
            parts.append(f'<text x="{cx}" y="{ny + 15}" fill="{MUTED}" font-size="9" font-family="{MONO}" '
                         f'text-anchor="middle">{esc(sub)}</text>')
        self.nodes.append("".join(parts))

    def arrow(self, pts: list[tuple[float, float]], kind: str = "muted", dashed: bool = False,
              label: str = "", seg: int = 0, at: tuple[float, float] | None = None, head: bool = True) -> None:
        """Orthogonal connector through `pts` with rounded r=8 elbows and an optional masked label."""
        d = [f"M {pts[0][0]},{pts[0][1]}"]
        for i in range(1, len(pts) - 1):
            (x0, y0), (x1, y1), (x2, y2) = pts[i - 1], pts[i], pts[i + 1]
            r = min(8, abs(x1 - x0 + y1 - y0) / 2, abs(x2 - x1 + y2 - y1) / 2)
            ax = x1 - r * ((x1 > x0) - (x1 < x0)); ay = y1 - r * ((y1 > y0) - (y1 < y0))
            bx = x1 + r * ((x2 > x1) - (x2 < x1)); by = y1 + r * ((y2 > y1) - (y2 < y1))
            d.append(f"L {ax},{ay} Q {x1},{y1} {bx},{by}")
        d.append(f"L {pts[-1][0]},{pts[-1][1]}")
        color = STROKE[kind]
        dash = ' stroke-dasharray="5,4"' if dashed else ""
        mk = f' marker-end="url(#{MARKER[kind]})"' if head else ""
        sw = "2" if kind == "accent" else "1.7"
        self.arrows.append(f'<path d="{" ".join(d)}" fill="none" stroke="{color}" stroke-width="{sw}"{dash}{mk}/>')
        if label:
            (x0, y0), (x1, y1) = pts[seg], pts[seg + 1]
            tw = len(label) * 5.6 + 10
            if at:
                lx, ly = at
            elif y0 == y1:  # horizontal: centred above the stroke with an 8px gap
                lx, ly = (x0 + x1) / 2 - tw / 2, y0 - 20
            else:  # vertical: beside the stroke with an 8px gap
                lx, ly = x0 + 8, (y0 + y1) / 2 - 6
            self.labels.append(
                f'<rect x="{lx:.0f}" y="{ly:.0f}" width="{tw:.0f}" height="12" rx="2" fill="{PAPER}"/>'
                f'<text x="{lx + tw / 2:.0f}" y="{ly + 9:.0f}" fill="{color}" font-size="8" font-family="{MONO}" '
                f'text-anchor="middle" letter-spacing="0.08em">{esc(label)}</text>')

    def text(self, x: float, y: float, s: str, size: int = 8, color: str = MUTED, anchor: str = "start",
             mono: bool = True, italic: bool = False) -> None:
        fam = MONO if mono else "'Instrument Serif', serif"
        st = ' font-style="italic"' if italic else ""
        self.top.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-family="{fam}"{st} '
                        f'text-anchor="{anchor}">{esc(s)}</text>')

    def raw(self, layer: str, svg: str) -> None:
        getattr(self, layer).append(svg)

    def legend(self, y: int, items: list[tuple[str, str]]) -> None:
        out = [f'<line x1="40" y1="{y}" x2="{self.w - 40}" y2="{y}" stroke="rgba(45,49,66,0.10)" stroke-width="0.8"/>',
               (f'<text x="40" y="{y + 16}" fill="{MUTED}" font-size="8" font-family="{MONO}" '
                'letter-spacing="0.18em">LEGEND</text>')]
        x = 40
        for kind, text in items:
            if kind in KINDS:
                fill, stroke, _, _ = KINDS[kind]
                out.append(f'<rect x="{x}" y="{y + 32}" width="14" height="10" rx="2" fill="{fill}" '
                           f'stroke="{stroke}" stroke-width="1"/>')
            else:
                k, dashed = kind.split(":") if ":" in kind else (kind, "")
                dash = ' stroke-dasharray="4,3"' if dashed else ""
                out.append(f'<line x1="{x}" y1="{y + 37}" x2="{x + 24}" y2="{y + 37}" stroke="{STROKE[k]}" '
                           f'stroke-width="1.7"{dash} marker-end="url(#{MARKER[k]})"/>')
            tx = x + (20 if kind in KINDS else 32)
            out.append(f'<text x="{tx}" y="{y + 40}" fill="{MUTED}" font-size="8.5" font-family="{SANS}">'
                       f'{esc(text)}</text>')
            x = tx + len(text) * 5.2 + 28
        self.top.append("".join(out))

    # Output -------------------------------------------------------------------
    def render(self) -> str:
        defs = (
            '<pattern id="dots" width="22" height="22" patternUnits="userSpaceOnUse">'
            '<circle cx="1" cy="1" r="0.9" fill="rgba(45,49,66,0.10)"/></pattern>'
            + "".join(f'<marker id="{MARKER[k]}" markerWidth="10" markerHeight="8" refX="9" refY="4" '
                      f'orient="auto" markerUnits="userSpaceOnUse">'
                      f'<polygon points="0 0, 10 4, 0 8" fill="{c}"/></marker>' for k, c in STROKE.items()))
        body = "\n".join(self.zones + self.arrows + self.labels + self.nodes + self.top)
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{esc(self.title)}</title>
  <link href="https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=Geist:wght@400;500;600&family=Geist+Mono:wght@400;500;600&display=swap" rel="stylesheet">
  <style>
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{ font-family: 'Geist', system-ui, sans-serif; background: {PAPER}; color: {INK}; padding: 3rem 2rem; }}
    .frame {{ max-width: {self.w + 40}px; margin: 0 auto; }}
    .eyebrow {{ font-family: 'Geist Mono', monospace; font-size: 0.66rem; font-weight: 500; letter-spacing: 0.18em;
      text-transform: uppercase; color: {MUTED}; margin-bottom: 0.5rem; }}
    h1 {{ font-family: 'Instrument Serif', serif; font-size: clamp(1.5rem, 2.4vw + 0.75rem, 2rem); font-weight: 400;
      letter-spacing: -0.02em; line-height: 1.15; margin-bottom: 1.5rem; }}
    .scroll {{ overflow-x: auto; }}
    svg {{ width: 100%; min-width: {self.w}px; display: block; }}
  </style>
</head>
<body>
  <div class="frame">
    <p class="eyebrow">{esc(self.eyebrow)}</p>
    <h1>{esc(self.title)}</h1>
    <div class="scroll">
    <svg viewBox="0 0 {self.w} {self.h}" xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="{self.slug}-title {self.slug}-desc">
      <title id="{self.slug}-title">{esc(self.title)}</title>
      <desc id="{self.slug}-desc">{esc(self.desc)}</desc>
      <defs>{defs}</defs>
      <rect width="100%" height="100%" fill="{PAPER}"/>
      <rect width="100%" height="100%" fill="url(#dots)" opacity="0.55"/>
{body}
    </svg>
    </div>
  </div>
</body>
</html>
"""

    def save(self) -> Path:
        p = OUT / f"{self.slug}.html"
        p.write_text(self.render(), encoding="utf-8", newline="\n")
        return p


# 1. Architecture and privacy boundary -------------------------------------------------
def d1() -> Diagram:
    g = Diagram("architecture", "Diagram 1 · Architecture", "System architecture and privacy boundary",
                "Caller audio is transcribed and stripped of personal data in a private zone; only placeholders "
                "reach routing, the local model, the voice guard and the logs.", 1256, 760)
    g.zone(24, 80, 160, 560, "CALLER")
    g.zone(208, 80, 352, 560, "PRIVATE ZONE · RAW DATA")
    g.zone(584, 80, 648, 560, "SAFE ZONE · PLACEHOLDERS ONLY")
    g.node("A", 40, 268, 128, 56, "Caller", "browser or phone", "external", "EXT")
    g.node("B", 232, 104, 136, 56, "Speech Detector", "VAD · barge-in")
    g.node("C", 232, 192, 136, 56, "Speech-to-Text", "Taglish STT")
    g.node("D", 232, 280, 136, 56, "Number Cleaner", "digits · terms")
    g.node("E", 232, 368, 136, 56, "Masker + Vault", "temporary vault", "focal", "PII")
    g.node("J", 400, 456, 136, 56, "Account Tools", "raw value in vault", "store")
    g.node("O", 608, 192, 128, 56, "Redacted Logs", "test records", "store")
    g.node("F", 608, 368, 128, 56, "Intent Router", "multi-question split")
    g.node("G", 768, 368, 128, 56, "Scam Signal?", "checked first", tag="IF")
    g.node("H", 928, 280, 128, 56, "Fraud Path", "open case first", "focal")
    g.node("N", 1088, 280, 128, 56, "Text-to-Speech", "Filipino voice", "cloud")
    g.node("I", 768, 456, 128, 56, "Coordinator", "confirm · follow-up")
    g.node("K", 928, 456, 128, 56, "Policy Lookup", "EN + TL guides", "store")
    g.node("M", 1088, 456, 128, 56, "Voice Guard", "short · safe")
    g.node("L", 928, 544, 128, 56, "Local AI Writer", "grounded answer")
    # Input path
    g.arrow([g.at("A", "r", 16), (196, 284), (196, 132), g.at("B", "l")])
    g.arrow([g.at("B", "b"), g.at("C", "t")])
    g.arrow([g.at("C", "b"), g.at("D", "t")])
    g.arrow([g.at("D", "b"), g.at("E", "t")])
    g.arrow([g.at("E", "r", 40), g.at("F", "l", 40)], "accent", label="MASKED TEXT", at=(420, 416))
    g.arrow([g.at("E", "r", 16), (572, 384), (572, 220), g.at("O", "l")], dashed=True, label="PLACEHOLDERS",
            seg=1, at=(487, 296))
    g.arrow([g.at("F", "r"), g.at("G", "l")])
    g.arrow([g.at("G", "t"), (832, 308), g.at("H", "l")], "accent", label="YES · OVERRIDE", seg=1, at=(840, 288))
    g.arrow([g.at("G", "b"), g.at("I", "t")], label="NO", at=(840, 426))
    g.arrow([g.at("I", "l"), g.at("J", "r")], label="TOOL CALL", at=(616, 464))
    g.arrow([g.at("J", "l"), (320, 484), g.at("E", "b", 88)], dashed=True, label="RAW VALUE", seg=1, at=(328, 436))
    g.arrow([g.at("I", "r"), g.at("K", "l")])
    g.arrow([g.at("K", "b"), g.at("L", "t")])
    g.arrow([g.at("L", "r"), (1136, 572), g.at("M", "b", 48)])
    g.arrow([g.at("J", "b"), (468, 616), (1184, 616), g.at("M", "b", 96)], label="TOOL RESULT", seg=1,
            at=(780, 596))
    g.arrow([g.at("H", "b"), (992, 392), (1136, 392), g.at("M", "t", 48)])
    g.arrow([g.at("M", "t", 96), g.at("N", "b", 96)])
    g.arrow([g.at("N", "t"), (1152, 52), (104, 52), g.at("A", "t", 64)], label="SPOKEN REPLY", seg=1,
            at=(560, 32))
    g.legend(668, [("focal", "Private data or scam focus"), ("backend", "Processing step"), ("store", "Data or tools"),
                   ("external", "Caller"), ("cloud", "Voice service"), ("muted:dashed", "Placeholder / raw lookup")])
    return g


# 2. Call state flow -----------------------------------------------------------------------
def d2() -> Diagram:
    g = Diagram("call-states", "Diagram 2 · State machine", "Call state flow",
                "Call states for missing card digits, missing references and card-block confirmation; a scam signal "
                "in any state opens a fraud case first.", 1160, 680)
    g.zone(120, 72, 792, 432, "ANY STATE", dashed=True)
    g.node("R", 160, 260, 144, 80, "Ready", "listening", rx=8)
    g.node("AC", 448, 128, 144, 64, "Ask Card", "need card digits", rx=8)
    g.node("CB", 736, 128, 144, 64, "Confirm Block", "clean yes needed", rx=8)
    g.node("AR", 448, 392, 144, 64, "Ask Reference", "need transfer ref", rx=8)
    g.node("FP", 976, 256, 152, 80, "Fraud Path", "case first", "focal", rx=8)
    g.raw("nodes", f'<circle cx="80" cy="280" r="6" fill="{INK}"/>')
    g.arrow([(86, 280), g.at("R", "l", 20)], label="CALL STARTS", at=(92, 244))
    g.arrow([g.at("R", "t", 48), (208, 160), g.at("AC", "l", 32)], label="NO CARD DIGITS", seg=1, at=(292, 140))
    g.arrow([g.at("R", "t", 96), (256, 104), (784, 104), g.at("CB", "t", 48)], label="OWNED CARD", seg=1,
            at=(560, 84))
    g.arrow([g.at("R", "b", 72), (232, 424), g.at("AR", "l", 32)], label="NO REFERENCE", seg=1, at=(300, 404))
    g.arrow([g.at("R", "b", 24), (184, 372), (136, 372), (136, 316), g.at("R", "l", 56)],
            label="ANSWER", seg=1, at=(120, 380))
    g.arrow([g.at("AC", "r", 32), g.at("CB", "l", 32)], label="DIGITS OK", at=(636, 140))
    g.arrow([g.at("AC", "b", 40), (488, 280), g.at("R", "r", 20)], label="CANCEL · 2 FAILS", seg=0, at=(496, 228))
    g.arrow([g.at("CB", "b", 32), (768, 300), g.at("R", "r", 40)], label="YES · NO · TIMEOUT", seg=0,
            at=(776, 236))
    g.arrow([g.at("AR", "t", 56), (504, 320), g.at("R", "r", 60)], label="STATUS · CANCEL", seg=0, at=(512, 352))
    g.arrow([g.at("CB", "t", 112), (848, 96), (904, 96), (904, 172), g.at("CB", "r", 44)],
            label="SIDE QUESTION", seg=1, at=(818, 76))
    g.arrow([(912, 296), g.at("FP", "l", 40)], "accent", label="SCAM HEARD", at=(904, 268))
    g.arrow([g.at("FP", "b"), (1052, 548), (200, 548), g.at("R", "b", 40)], "accent", label="CASE · CLEAR TASKS",
            seg=1, at=(560, 528))
    g.text(160, 600, "Yes blocks the card; no, unsure or timeout keeps it active. A side question is answered, "
           "then the confirmation is asked again.", 9, MUTED)
    g.legend(616, [("backend", "Call state"), ("focal", "Scam priority"), ("muted", "Transition"),
                   ("accent", "Scam override")])
    return g


# 3. Privacy vault flow (sequence) -----------------------------------------------------
def d3() -> Diagram:
    g = Diagram("privacy-flow", "Diagram 3 · Sequence", "Privacy vault flow",
                "Sequence showing personal data kept in a temporary vault while the coordinator, model and logs "
                "see only placeholders, and spoken replies carry masked labels.", 1080, 860)
    cols = [("Caller", "external", 96), ("Listen + Clean", "backend", 268), ("Masker + Vault", "focal", 440),
            ("Coordinator + AI", "backend", 612), ("Account Tools", "store", 784), ("Voice Guard", "backend", 956)]
    x = {}
    for name, kind, cx in cols:
        nid = name.split()[0]
        x[nid] = cx
        g.node(nid, cx - 72, 72, 144, 48, name, "", kind)
        g.raw("zones", f'<line x1="{cx}" y1="120" x2="{cx}" y2="780" stroke="rgba(45,49,66,0.30)" '
                       f'stroke-width="1" stroke-dasharray="4,4"/>')

    def msg(a: str, b: str, y: int, label: str, kind: str = "muted", dashed: bool = False) -> None:
        x0, x1 = x[a], x[b]
        s = 1 if x1 > x0 else -1
        g.arrow([(x0 + 4 * s, y), (x1 - 4 * s, y)], kind, dashed, label)

    def self_msg(a: str, y: int, label: str) -> None:
        cx = x[a]
        g.arrow([(cx + 4, y), (cx + 36, y), (cx + 36, y + 20), (cx + 8, y + 20)])
        g.text(cx + 44, y + 14, label, 8, MUTED)

    msg("Caller", "Listen", 172, "SPEAKS DIGITS")
    msg("Listen", "Masker", 216, "CLEAN TEXT")
    # alt frame around the vault decision
    g.raw("zones", f'<rect x="352" y="240" width="320" height="132" rx="4" fill="rgba(45,49,66,0.02)" '
                   f'stroke="rgba(45,49,66,0.22)" stroke-width="0.8"/>'
                   f'<rect x="352" y="240" width="36" height="16" rx="2" fill="{PAPER}" stroke="rgba(45,49,66,0.30)" '
                   f'stroke-width="0.8"/><text x="370" y="251.5" fill="{MUTED}" font-size="9" font-weight="600" '
                   f'font-family="{MONO}" '
                   f'text-anchor="middle" letter-spacing="0.12em">ALT</text>'
                   f'<line x1="352" y1="306" x2="672" y2="306" stroke="rgba(45,49,66,0.22)" stroke-width="0.8" '
                   f'stroke-dasharray="4,3"/>')
    g.text(392, 251, "[OTP, PIN or MPIN]", 8, MUTED)
    self_msg("Masker", 264, "DELETE NOW, NEVER STORED")
    g.text(360, 320, "[card, phone, email or name]", 8, MUTED)
    self_msg("Masker", 332, "SAVE IN SESSION VAULT")
    msg("Masker", "Coordinator", 404, "PLACEHOLDERS", "accent")
    g.raw("zones", '<rect x="532" y="420" width="160" height="40" rx="4" fill="#ffffff" stroke="rgba(45,49,66,0.30)" '
                   'stroke-width="0.8"/>')
    g.text(612, 437, "AI and logs never see", 8, INK, "middle")
    g.text(612, 450, "real personal data", 8, INK, "middle")
    msg("Coordinator", "Account", 496, "BLOCK [CARD_1]")
    msg("Account", "Masker", 540, "LOOK UP CARD")
    msg("Masker", "Account", 584, "REAL NUMBER", dashed=True)
    msg("Account", "Coordinator", 628, "ENDING 1111", dashed=True)
    msg("Coordinator", "Voice", 672, "DRAFT REPLY")
    self_msg("Voice", 692, "SPEECH CHECK")
    msg("Voice", "Caller", 752, "SPOKEN REPLY", dashed=True)
    g.text(96, 800, "Audio and the vault are cleared when the call ends.", 9, MUTED)
    g.legend(812, [("focal", "Holds raw values"), ("muted", "Request"), ("muted:dashed", "Response"),
                   ("accent", "Placeholders only")])
    return g


# 4. Test data and quality-check loop ------------------------------------------------------
def d4() -> Diagram:
    g = Diagram("data-plan", "Diagram 4 · Data flow", "Test data and quality-check loop",
                "Synthetic data feeds development checks; consented recordings and held-out sets are used for "
                "scoring only and never for tuning.", 1040, 600)
    g.zone(24, 72, 720, 120, "SYNTHETIC · DEVELOPMENT")
    g.zone(200, 232, 184, 216, "HELD-OUT · GRADING ONLY", dashed=True)
    g.zone(768, 72, 184, 416, "AUTOMATED CHECKS")
    g.node("S1", 40, 104, 152, 56, "Banking Scenarios", "fake PH data")
    g.node("S2", 216, 104, 152, 56, "Taglish Paraphraser", "local AI")
    g.node("S3", 392, 104, 152, 56, "3-Step Check", "privacy · labels · variety")
    g.node("S4", 568, 104, 152, 56, "Voice Simulator", "phone noise · 8 kHz")
    g.node("E2", 784, 104, 152, 56, "Speech Tests", "accuracy · speed")
    g.node("E1", 784, 248, 152, 56, "Text Tests", "privacy · multi-turn")
    g.node("E3", 784, 400, 152, 56, "Evaluation Log", "synthetic vs real", "focal")
    g.node("R2", 216, 256, 152, 56, "Held-Out Text", "text · multi-turn", "store")
    g.node("R1", 216, 368, 152, 56, "Consented Voices", "recordings", "store")
    g.arrow([g.at("S1", "r"), g.at("S2", "l")])
    g.arrow([g.at("S2", "r"), g.at("S3", "l")])
    g.arrow([g.at("S3", "r"), g.at("S4", "l")])
    g.arrow([g.at("S4", "r"), g.at("E2", "l")])
    g.arrow([g.at("S3", "b"), (468, 264), g.at("E1", "l", 16)])
    g.arrow([g.at("R2", "r", 32), g.at("E1", "l", 40)], dashed=True, label="NEVER TUNED", at=(540, 300))
    g.arrow([g.at("R1", "b"), (292, 508), (1000, 508), (1000, 128), g.at("E2", "r", 24)], dashed=True,
            label="NEVER TUNED", seg=1, at=(600, 488))
    g.arrow([g.at("E1", "b"), g.at("E3", "t")])
    g.arrow([g.at("E2", "r", 40), (968, 144), (968, 428), g.at("E3", "r")])
    g.legend(540, [("backend", "Step"), ("store", "Held-out data"), ("focal", "Evaluation log"),
                   ("muted:dashed", "Scoring only, never tuning")])
    return g


# 5. Response speed: backup page vs live call ---------------------------------------------
def d5() -> Diagram:
    g = Diagram("speed-paths", "Diagram 5 · Swimlane", "Response speed: backup page vs live call",
                "Two lanes compare the push-to-talk page, which waits for each full step, with the live call, which "
                "streams and allows barge-in; stage times are measured P50 values.", 1120, 440)
    g.zone(24, 72, 1072, 112, "BACKUP PUSH-TO-TALK PAGE · WAITS FOR EACH STEP")
    g.zone(24, 232, 1072, 112, "LIVE VOICE CALL · STREAMING AND BARGE-IN")
    a = [("Recording done", "caller releases"), ("Transcription", "0.49-0.53 s P50"), ("Text logic", "0.0003 s P50"),
         ("AI policy reply", "2.94 s P50 if needed"), ("Full voice audio", "whole reply first"),
         ("Playback", "no interruption")]
    b = [("Turn detected", "pause or finish"), ("Transcription", "0.49-0.53 s P50"), ("Text logic", "0.0003 s P50"),
         ("Account or AI", "instant · 2.94 s"), ("Voice first audio", "~2.0 s measured"),
         ("Live playback", "barge-in < 0.3 s")]
    for row, steps, y in (("a", a, 104), ("b", b, 264)):
        for i, (name, sub) in enumerate(steps):
            kind = "focal" if (row, i) in (("b", 3), ("b", 4)) else "backend"
            g.node(f"{row}{i}", 40 + i * 176, y, 152, 56, name, sub, kind, f"{i + 1:02d}")
            if i:
                g.arrow([g.at(f"{row}{i - 1}", "r"), g.at(f"{row}{i}", "l")])
    g.text(40, 372, "Focal: the two largest measured stages of a live policy turn (model 2.94 s, voice first audio "
           "~2.0 s).", 9, MUTED)
    g.legend(388, [("backend", "Stage"), ("focal", "Largest measured stage"), ("muted", "Next stage")])
    return g


# 6. Demo setup vs regulated bank setup ----------------------------------------------------
def d6() -> Diagram:
    g = Diagram("demo-vs-production", "Diagram 6 · Architecture", "Demo setup vs regulated bank setup",
                "The Dec 18 demo runs on one GPU desktop behind a tunnel; a vendor-neutral bank production setup "
                "adds a private gateway, clusters, an encrypted vault and warm agent transfer.", 1288, 624)
    g.zone(24, 72, 712, 120, "DEC 18 DEMO · ONE GPU DESKTOP")
    g.zone(24, 232, 1240, 288, "REGULATED BANK PRODUCTION · PRIVATE CLOUD")
    g.node("D1", 40, 104, 152, 56, "Tester Browser", "phone or laptop", "external", "EXT")
    g.node("D2", 216, 104, 152, 56, "Demo Tunnel", "mag-usapp.stream", "cloud")
    g.node("D3", 392, 104, 152, 56, "GPU Desktop", "call · speech · AI", "focal")
    g.node("D5", 568, 104, 152, 56, "Demo Voice", "Filipino TTS", "cloud")
    g.arrow([g.at("D1", "r"), g.at("D2", "l")], "link")
    g.arrow([g.at("D2", "r"), g.at("D3", "l")], "link")
    g.arrow([g.at("D3", "r"), g.at("D5", "l")])
    g.node("P1", 40, 264, 152, 56, "App + Hotline", "mobile and phone", "external", "EXT")
    g.node("P2", 216, 264, 152, 56, "Call Gateway", "turns · verification", "cloud")
    g.node("P3", 392, 264, 152, 56, "Speech Cluster", "streaming Taglish")
    g.node("P4", 568, 264, 152, 56, "Masker + Vault", "encrypted", "focal")
    g.node("P5", 744, 264, 152, 56, "Coordinator", "core banking tools")
    g.node("P8", 1096, 264, 152, 56, "Live Agent", "warm transfer · summary", "external")
    g.node("P6", 744, 376, 152, 56, "Private AI Cluster", "approved guides", "store")
    g.node("P7", 920, 376, 152, 56, "Voice Guard", "commercial voice")
    g.arrow([g.at("P1", "r"), g.at("P2", "l")], "link")
    g.arrow([g.at("P2", "r"), g.at("P3", "l")])
    g.arrow([g.at("P3", "r"), g.at("P4", "l")])
    g.arrow([g.at("P4", "r"), g.at("P5", "l")])
    g.arrow([g.at("P4", "b"), (644, 404), g.at("P6", "l")])
    g.arrow([g.at("P5", "r", 16), g.at("P8", "l", 16)], label="HAND-OFF", at=(980, 260))
    g.arrow([g.at("P5", "r", 40), (960, 304), g.at("P7", "t", 40)])
    g.arrow([g.at("P6", "r"), g.at("P7", "l")])
    g.arrow([g.at("P7", "b"), (996, 480), (292, 480), g.at("P2", "b")], label="SPOKEN REPLY", seg=1, at=(600, 460))
    g.legend(552, [("focal", "Core or private data"), ("backend", "Service"), ("cloud", "Network edge"),
                   ("external", "People / channels"), ("store", "AI and guides"), ("link", "Network call")])
    return g


# 7. Improvement and tuning loop ------------------------------------------------------------
def d7() -> Diagram:
    g = Diagram("improvement-loop", "Diagram 7 · Process", "Voicebot improvement and tuning loop",
                "Live tests and redacted logs become findings and synthetic tuning data; each fix ships only after "
                "tests, evals, an independent review and the owner's approval. Held-out sets only score.", 1032, 600)
    g.zone(24, 80, 984, 120, "LEARN · LIVE TESTS AND SYNTHETIC DATA")
    g.zone(24, 240, 984, 120, "CHANGE · ONE FIX BRANCH AT A TIME")
    g.zone(616, 400, 392, 96, "QUARANTINED · NEVER USED FOR TUNING", dashed=True)
    top = [("L1", "Live Test Calls", "demo + owner checklist", "external", "01"),
           ("L2", "Redacted Logs", "placeholders only", "store", "02"),
           ("L3", "Findings", "what went wrong", "backend", "03"),
           ("L4", "Tuning Data", "refine_v2 · noisy ASR", "store", "04"),
           ("L5", "Fix Branch", "rules · KB · prompts", "focal", "05")]
    low = [("C9", "Demo Restart", "new version live", "cloud", "09"),
           ("C8", "Owner Approval", "ship · tag · main", "external", "08"),
           ("C7", "Independent Review", "max 3 rounds", "backend", "07"),
           ("C6", "Tests + Evals", "pytest · dialog · UAT", "focal", "06")]
    for i, (nid, name, sub, kind, tag) in enumerate(top):
        g.node(nid, 40 + i * 192, 112, 160, 56, name, sub, kind, tag)
        if i:
            g.arrow([g.at(top[i - 1][0], "r"), g.at(nid, "l")])
    for i, (nid, name, sub, kind, tag) in enumerate(low):
        g.node(nid, 232 + i * 192, 272, 160, 56, name, sub, kind, tag)
        if i:
            g.arrow([g.at(nid, "l"), g.at(low[i - 1][0], "r")])
    g.arrow([g.at("L5", "b"), g.at("C6", "t")], "accent")
    g.arrow([g.at("C9", "l"), (120, 300), g.at("L1", "b")], label="NEXT ROUND", seg=1, at=(128, 206))
    g.node("H", 808, 424, 160, 56, "Held-out Sets", "v1 · v2 · T7 A/B", "store", "SCORE")
    g.arrow([g.at("H", "t"), g.at("C6", "b")], "accent", dashed=True, label="SCORE ONLY", at=(896, 368))
    g.arrow([g.at("C7", "t", 24), (640, 232), (520, 232), g.at("L3", "b", 96)], dashed=True,
            label="CHANGES ASKED", seg=1, at=(520, 216))
    g.legend(520, [("focal", "Fix and its gate"), ("store", "Data"), ("backend", "Step"), ("external", "People"),
                   ("accent:dashed", "Scoring only"), ("muted:dashed", "Back for changes")])
    return g


# 8. System map: components, connections and data ------------------------------------------
def d8() -> Diagram:
    g = Diagram("system-map", "Diagram 8 · Architecture", "System map: components, connections and data",
                "Callers reach the desktop through a tunnel; speech is transcribed and masked before the orchestrator, "
                "which uses the mock bank, the bilingual knowledge base and a model gateway over two local model hosts. "
                "Synthetic and held-out data sit outside the call path.", 1392, 760)
    g.zone(24, 120, 192, 288, "CALLERS")
    g.zone(224, 120, 184, 288, "EDGE")
    g.zone(416, 64, 760, 392, "RTX 4060 DESKTOP · APP")
    g.zone(1184, 28, 192, 180, "MODEL HOSTS · OLLAMA")
    g.zone(1184, 220, 192, 92, "INTERNET")
    g.zone(24, 528, 1352, 112, "OFFLINE DATA · NOT IN THE CALL PATH", dashed=True)
    g.node("P1", 40, 176, 160, 56, "Live Call Page", "voice · barge-in", "external", "WEB")
    g.node("P2", 40, 288, 160, 56, "Push-to-talk Page", "hold to talk · typed", "external", "WEB")
    g.node("T", 232, 232, 160, 56, "Tunnel", "mag-usapp.stream", "cloud")
    g.node("S", 432, 232, 160, 56, "Web + Call Server", "FastAPI · Pipecat", tag="CSP")
    g.node("R", 624, 232, 160, 56, "Speech-to-Text", "Whisper · GPU")
    g.node("M", 816, 232, 160, 56, "Masker + Vault", "card · ref · OTP", "focal", "PII")
    g.node("O", 1000, 232, 160, 56, "Orchestrator", "rules · router · guard")
    g.node("G", 1000, 96, 160, 56, "Model Gateway", "failover · deadline")
    g.node("LG", 816, 96, 160, 56, "Redacted Logs", "placeholders only", "store")
    g.node("B", 816, 360, 160, 56, "Mock Bank", "balance · cards · cases", "store")
    g.node("K", 1000, 360, 160, 56, "Knowledge Base", "EN + TL guides", "store")
    g.node("X1", 1200, 56, 160, 56, "MacBook Model", "SEA-LION · first", "backend")
    g.node("X2", 1200, 140, 160, 56, "Desktop Model", "backup", "backend")
    g.node("V", 1200, 240, 160, 40, "Voice (TTS)", "Filipino voice", "cloud")
    g.arrow([g.at("P1", "r"), (216, 204), (216, 252), g.at("T", "l", 20)], "link")
    g.arrow([g.at("P2", "r"), (216, 316), (216, 268), g.at("T", "l", 36)], "link")
    g.arrow([g.at("T", "r"), g.at("S", "l")], "link", label="HTTPS · WSS", at=(372, 212))
    g.arrow([g.at("S", "r"), g.at("R", "l")], label="AUDIO", at=(584, 212))
    g.arrow([g.at("R", "r"), g.at("M", "l")], label="TEXT", at=(782, 212))
    g.arrow([g.at("M", "r"), g.at("O", "l")], "accent")
    g.arrow([g.at("M", "t"), g.at("LG", "b")], dashed=True)
    g.arrow([g.at("O", "t"), g.at("G", "b")], label="POLICY ONLY", at=(1088, 188))
    g.arrow([g.at("G", "r", 12), (1180, 108), (1180, 84), g.at("X1", "l")], "link")
    g.arrow([g.at("G", "r", 44), (1180, 140), (1180, 168), g.at("X2", "l")], "link", dashed=True)
    g.arrow([g.at("O", "b", 24), (1024, 328), (896, 328), g.at("B", "t")], label="TOOL CALL", seg=1, at=(924, 316))
    g.arrow([g.at("O", "b", 120), g.at("K", "t", 120)])
    g.arrow([g.at("O", "r"), g.at("V", "l")], "link")
    g.arrow([g.at("V", "b"), (1280, 488), (512, 488), g.at("S", "b")], label="SPOKEN REPLY", seg=1, at=(840, 468))
    g.node("D1", 40, 560, 200, 56, "Synthetic Sets", "templates · refine_v2 · noisy", "store", "TUNE")
    g.node("D2", 272, 560, 200, 56, "Tests + Evals", "pytest · dialog · UAT", "backend")
    g.node("D3", 504, 560, 200, 56, "Held-out Sets", "v1 · v2 · T7 A/B", "focal", "SCORE")
    g.node("D4", 736, 560, 200, 56, "Public Speech Sets", "dataset cards only", "external")
    g.node("D5", 968, 560, 200, 56, "Live Test Calls", "owner · redacted logs", "external")
    g.arrow([g.at("D1", "r"), g.at("D2", "l")])
    g.arrow([g.at("D3", "l"), g.at("D2", "r")], "accent", dashed=True, label="SCORE ONLY", at=(470, 540))
    g.text(1200, 592, "Real data stays out of the repo.", 9, MUTED)
    g.legend(668, [("focal", "Private data or scoring-only data"), ("backend", "Service"), ("store", "Data store"),
                   ("cloud", "Network or voice"), ("external", "People or pages"), ("link", "Network call"),
                   ("muted:dashed", "Placeholders / backup")])
    return g


if __name__ == "__main__":
    for build in (d1, d2, d3, d4, d5, d6, d7, d8):
        print(build().save().name)
