# Proposal diagrams

The eight diagrams in `docs/PROPOSAL.md` and `docs/PROPOSAL_FULL.md`, drawn in the default editorial style of
[diagram-design](https://github.com/cathrynlavery/diagram-design) (MIT License, Copyright (c) 2025 Cathryn Lavery).

| File | Diagram (each proposal numbers them in reading order; the images carry no number) |
|---|---|
| `architecture` | System architecture and privacy boundary |
| `call-states` | Call state flow |
| `privacy-flow` | Zero-leak privacy flow |
| `data-plan` | Test data and quality-check loop |
| `speed-paths` | Response speed: backup page vs live call |
| `demo-vs-production` | Demo setup vs regulated bank setup |
| `improvement-loop` | Voicebot improvement and tuning loop |
| `system-map` | System map: components, connections and data |

The improvement loop and the system map were drawn directly in this style; they have no Mermaid source. Export them with
`python docs/diagrams/export_png.py improvement-loop system-map` (Playwright with Chromium).

Each diagram is a self-contained `.html` file (inline SVG, the source of truth) with a `.png` export embedded in
the proposal. The original Mermaid source stays in `docs/PROPOSAL_FULL.md` in collapsed sections.

## Rebuild

```
python docs/diagrams/build_diagrams.py
```

This rewrites the `.html` files. To check and export, run the skill's helpers from its `skills/diagram-design`
directory: `scripts/self_check.py <file>`, `scripts/verify_geometry.py <file>` and
`scripts/export_png.py <file> <out.png> 2` (needs Playwright with Chromium). The six diagrams converted from Mermaid pass both checks.

## Changes from the Mermaid source

- Call state flow: the four "scam overrides" transitions are drawn as one transition from an "any state" frame, and the
  two confirmation outcomes (yes blocks; no, unsure or timeout keeps the card active) share one arrow, explained
  in the note under the diagram.
- Privacy flow: the OTP and vault branches are an `alt` frame; the note over the coordinator is kept.
- Labels are shortened to the style's 14-character limit; node names keep the original components and links.
