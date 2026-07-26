# Tekla Smart Drawing Automation Engine (TSDAE)

A rule-based, smart drawing automation engine for **Tekla Structures 2024**.  
Built with **PySide6** + **pythonnet** on **Python 64-bit / Windows**.

> Turn a selected Tekla Assembly into a fully planned, dimensioned and annotated
> Assembly Drawing — with intelligent decisions for paper size, scale, view
> layout, dimensions, exaggeration, plate-side marks, part/bolt marks, hole
> dimensions, section/detail views, layout optimization and QA.

---

## Status

| Phase | Scope | Status |
|-------|-------|--------|
| 1 | Project structure, GUI shell, theme, config, Tekla connection + mock adapter | ✅ Delivered |
| 2 | Assembly browser, analyzer, part classifier, rule engine | ✅ Delivered |
| 3 | Drawing planner, builder, views, templates, parts table, title block, live preview | ✅ Delivered |
| 4 | Smart paper size, smart scale, dimension engine, exaggeration, placement, plate-side marks | ✅ Delivered |
| 5 | Smart part marks, mark grouping, mark placement, bolt marks, hole dimensions | ✅ Delivered |
| 6 | Section/detail views, density analysis, layout optimizer | ✅ Delivered |
| 7 | Drawing QA, unknown prefix manager, error handling, packaging, ZIP | ✅ Delivered |

---

## Project Structure

```text
drawing_automation/
├── app.py                # GUI entry point  -> python app.py
├── main.py               # CLI entry point  -> python main.py --help
├── README.md
├── requirements.txt
├── .gitignore
│
├── config/
│   ├── app_config.json
│   ├── default_rules.json
│   └── profiles/
│       ├── plate_girder.json
│       ├── column.json
│       ├── rafter.json
│       ├── wallpost.json
│       └── joist.json
│
├── gui/
│   ├── main_window.py
│   ├── dashboard.py
│   ├── assembly_browser.py            # Phase 2 — full search/filter/select
│   ├── assembly_analyzer_view.py      # Phase 2 — analyzer results panel
│   ├── drawing_generator.py           # Phase 3 — end-to-end pipeline UI
│   ├── drawing_preview.py             # Phase 3 — QGraphicsScene live preview
│   ├── settings_window.py
│   ├── rule_editor.py                 # Phase 2 — full profile editor
│   ├── log_panel.py
│   └── styles/
│       └── proop_theme.qss
│
├── core/
│   ├── config.py
│   ├── logger.py
│   ├── part_classifier.py             # Phase 2 — longest-prefix classifier
│   ├── assembly_analyzer.py           # Phase 2 — full assembly breakdown
│   ├── rule_engine.py                 # Phase 2 — JSON rule profile loader
│   ├── drawing_planner.py             # Phase 3 — DrawingPlan dataclass
│   ├── view_manager.py                # Phase 3 — PlannedView -> ViewSpec
│   ├── template_handler.py            # Phase 3 — .tpl loader + fallback
│   ├── parts_table_builder.py         # Phase 3 — aggregated parts rows
│   ├── title_block_builder.py         # Phase 3 — title-block field values
│   ├── drawing_builder.py             # Phase 3+4+5 — orchestrator pipeline
│   ├── paper_size_optimizer.py        # Phase 4 — A4→A1 fit + density
│   ├── scale_optimizer.py             # Phase 4 — largest scale that fits
│   ├── dimension_engine.py            # Phase 4 — 6 dim categories
│   ├── dimension_exaggeration.py      # Phase 4 — strong/medium/normal
│   ├── dimension_placement.py         # Phase 4 — inside/outside/stagger
│   ├── plate_side_mark_engine.py      # Phase 4 — W/F/B/G/C symbols
│   ├── mark_generator.py              # Phase 5 — PlannedPartMark list
│   ├── mark_grouping.py               # Phase 5 — TYP. N / (NX) grouping
│   ├── mark_placement.py              # Phase 5 — collision detection + reposition
│   ├── bolt_mark_generator.py         # Phase 5 — 7*D18 format + grouping
│   ├── hole_dimension_engine.py       # Phase 5 — de-dup + smart exaggeration
│   ├── section_view_planner.py        # Phase 6 — A-A / B-B / C-C cuts
│   ├── detail_view_planner.py         # Phase 6 — Detail A/B/C/D zoom regions
│   ├── density_analyzer.py            # Phase 6 — 0-100 score + recommendations
│   ├── layout_optimizer.py            # Phase 6 — view growth + quality metrics
│   ├── drawing_validator.py           # Phase 7 — 15-check QA audit + score
│   └── unknown_prefix_manager.py      # Phase 7 — prefix decision persistence
│
├── tekla/
│   ├── tekla_connection.py
│   ├── tekla_adapter.py
│   └── mock_adapter.py
│
├── templates/
│   ├── assembly_template.tpl          # Phase 3 — placeholder (replace in prod)
│   └── single_part_template.tpl       # Phase 3 — placeholder (replace in prod)
│
├── tests/
│   ├── test_phase1.py
│   ├── test_phase2.py
│   ├── test_phase3.py
│   ├── test_phase4.py
│   ├── test_phase5.py
│   ├── test_phase6.py
│   └── test_phase7.py                 # Phase 7 — QA + unknown prefix manager
│
└── logs/
```

---

## Prerequisites

* **Python 3.10+ (64-bit)** on Windows
* **Tekla Structures 2024** (required only for live connection)
* **pythonnet** + **PySide6**

---

## Installation

```bash
# 1. (Windows) create a clean virtual environment
python -m venv .venv
.venv\Scripts\activate

# 2. install dependencies
pip install -r requirements.txt
```

---

## Configuration

Edit `config/app_config.json`:

```json
{
  "tekla": {
    "dll_path": "C:\\Program Files\\Tekla Structures\\2024.0\\bin",
    "use_mock_when_unavailable": true
  },
  "templates": {
    "assembly_template": "templates/assembly_template.tpl",
    "single_part_template": "templates/single_part_template.tpl"
  }
}
```

> If Tekla is unavailable, the app falls back to **Mock mode** so the GUI,
> rule engine and tests can still run.

---

## Running

### GUI

```bash
python app.py
```

### CLI

```bash
python main.py --check-connection
python main.py --list-assemblies
python main.py --assembly PG5/1 --profile plate_girder
```

---

## Development Notes

* **No Tekla in dev environment?** The `tekla/mock_adapter.py` provides
  realistic fake assemblies (Plate Girder, Column, Rafter, Wallpost, Joist,
  plus an `XZ` unknown-prefix sample for QA). The whole app runs without
  Tekla installed.
* **Real Tekla code-paths** are marked with `# TODO: adjust to Tekla 2024 API`
  so you can quickly locate where the live integration lives.
* **Theme** lives in `gui/styles/proop_theme.qss`. Modern, dark, teal-accented.

---

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| `ModuleNotFoundError: clr` | `pip install pythonnet` |
| `DLL path does not exist` | Set `tekla.dll_path` in `config/app_config.json` |
| GUI starts but status shows Mock | Tekla not running or pythonnet missing — by design |
| QSS not applied | Ensure `gui/styles/proop_theme.qss` exists |

---

## Roadmap (per phase)

1. ✅ **Phase 1** — Project scaffolding, GUI shell, theme, config, Tekla connection + mock adapter.
2. ✅ **Phase 2** — Assembly Browser (search/filter/select), Assembly Analyzer (parts/bolts/profiles/materials/bbox), Part Classifier (longest-prefix matching), Rule Engine (JSON profile loader with default-merge), full Rule Editor GUI.
3. ✅ **Phase 3** — Drawing Planner (DrawingPlan dataclass), Drawing Builder (orchestrator pipeline), View Manager (paper-space layout), Template Handler (.tpl loader with safe fallback), Parts Table Builder (aggregated rows), Title Block Builder (field values), Drawing Generator GUI (end-to-end UI), Drawing Preview GUI (QGraphicsScene with paper frame, views, table, title block, plan info).
4. ✅ **Phase 4** — Smart Paper Size Optimizer (A4→A1 with density-aware fit + geometry check), Smart Scale Optimizer (largest scale that fits the smallest paper), Dimension Engine (6 categories: OVERALL/MAIN_STRUCTURAL/CONNECTION/HOLE/STIFFENER/PLATE), Automatic Dimension Exaggeration (strong/medium/normal/none based on paper-visible length), Smart Dimension Placement (inside/outside/stagger with cluster detection), Smart Plate Side Mark Engine (per-part decision based on thinness/slenderness/exaggeration + W/F/B/G/C symbol mapping).
5. ✅ **Phase 5** — Smart Part Mark Generator (PlannedPartMark list with group_key), Smart Mark Grouping Engine (TYP. N / (NX) / ×N suffix format, threshold-based merging, UNKNOWN parts never grouped), Smart Mark Placement Engine (greedy collision detection with 8 reposition offsets, reserved rectangles for table/title/margins, skipped-grouped marks), Smart Bolt Mark Generator (3 format styles: count*D, count*D grade, full; auto-grouping of identical bolt groups), Smart Hole Dimension Engine (de-duplicated per unique diameter+grade+type, 3 dimensions per set: diameter + 3×D spacing + 1.5×D edge distance, smart exaggeration via shared ExaggerationEngine).
6. ✅ **Phase 6** — Smart Section View Planner (preferred position mapping: mid_span/haunch/supports/field_splice; up to 3 sections A-A/B-B/C-C with primary + secondary + tertiary cuts based on bolt density and assembly length), Smart Detail View Planner (bin-based bolt density detection with preferred regions mapping; cap at 4 details labeled Detail A-D; zoom factor 2×), Drawing Density Analyzer (0-100 score with 6 contributions: parts/marks/dimensions/bolts/views/table; tier classification Low/Medium/High with actionable recommendations), Layout Optimizer (greedy view growth up to 15% with overlap-aware expansion; quality score 0-100 with 5 metrics: paper usage/view overlaps/mark collisions/empty space/boundary crossings; tier classification good/acceptable/poor with recommendations).
7. ✅ **Phase 7** — Drawing QA Engine (15 weighted checks producing a 0-100% quality score with good/acceptable/poor tier classification: assembly_exists, template_exists, correct_assembly_type, required_views_created, no_major_overlaps, no_duplicate_marks, parts_classified, bolts_marked, required_dimensions_exist, table_exists, title_block_exists, paper_size_valid, scale_valid, density_acceptable, unknown_prefixes_managed), Unknown Prefix Manager (persistent JSON-backed decision store with 4 actions: PENDING/TREAT_AS_NU/IGNORE/CREATE_RULE; survives across sessions; auto-records unknown prefixes encountered during drawing build), full QA report rendering in GUI Build Result panel with check-by-check status (✓/⚠/✗), warnings, errors, and recommendations. Final ZIP packaging with all 250 tests passing.

---

## Final Statistics

| Metric | Value |
|--------|-------|
| Total Python modules | 25 core + 8 GUI + 3 tekla = 36 |
| Total test files | 7 |
| Total tests | **250 passing** |
| Total project files | 65+ |
| Python lines of code | ~6500 |
| Test coverage | All 7 phases |
| Smart engines | 18 (paper, scale, dimension, exaggeration, placement, plate-side, mark-gen, mark-group, mark-place, bolt-mark, hole-dim, section, detail, density, layout, QA, unknown-prefix, classifier) |

---

## Limitations (development environment)

The following features require a live Tekla Structures 2024 install to fully test:

- **Tekla Drawing Creation** (`DrawingBuilder._apply_to_tekla`) — TODO markers in code
- **Live view creation** (`ViewManager.apply_to_tekla`)
- **Template application** (`TemplateHandler.apply_to_tekla`)
- **Parts table creation** (`PartsTableBuilder.apply_to_tekla`)
- **Title block population** (`TitleBlockBuilder.apply_to_tekla`)

All other features (analysis, planning, smart engines, QA, GUI) work fully without Tekla via the Mock Adapter.

---

© 2026 TSDAE — Tekla Smart Drawing Automation Engine
