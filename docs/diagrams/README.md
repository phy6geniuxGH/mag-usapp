# Proposal diagrams

The eight diagrams in `docs/PROPOSAL.md` and `docs/PROPOSAL_FULL.md`, drawn in the default editorial style of
[diagram-design](https://github.com/cathrynlavery/diagram-design) (MIT License, Copyright (c) 2025 Cathryn Lavery).

| File | Diagram |
|---|---|
| `architecture` | 1. System architecture and privacy boundary |
| `call-states` | 2. Call state flow |
| `privacy-flow` | 3. Zero-leak privacy flow |
| `data-plan` | 4. Test data and quality-check loop |
| `speed-paths` | 5. Response speed: backup page vs live call |
| `demo-vs-production` | 6. Demo setup vs regulated bank setup |
| `improvement-loop` | 7. Voicebot improvement and tuning loop |
| `system-map` | 8. System map: components, connections and data |

Diagrams 7 and 8 were drawn directly in this style; they have no Mermaid source. Export them with
`python docs/diagrams/export_png.py improvement-loop system-map` (Playwright with Chromium).

Each diagram is a self-contained `.html` file (inline SVG, the source of truth) with a `.png` export embedded in
the proposal. The original Mermaid source stays in `docs/PROPOSAL_FULL.md` in collapsed sections.

## Rebuild

```
python docs/diagrams/build_diagrams.py
```

This rewrites the `.html` files. To check and export, run the skill's helpers from its `skills/diagram-design`
directory: `scripts/self_check.py <file>`, `scripts/verify_geometry.py <file>` and
`scripts/export_png.py <file> <out.png> 2` (needs Playwright with Chromium). Diagrams 1 to 6 pass both checks.

## Changes from the Mermaid source

- Diagram 2: the four "scam overrides" transitions are drawn as one transition from an "any state" frame, and the
  two confirmation outcomes (yes blocks; no, unsure or timeout keeps the card active) share one arrow, explained
  in the note under the diagram.
- Diagram 3: the OTP and vault branches are an `alt` frame; the note over the coordinator is kept.
- Labels are shortened to the style's 14-character limit; node names keep the original components and links.
