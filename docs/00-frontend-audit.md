# Phase 0 — Audit of the Existing Frontend

**Source inspected:** `SFD_Football_Data_Academy.html` (single file, 38,117 bytes, 133 lines, no build step, no dependencies).
**Date:** 2026-12-22
**Status:** Complete. The original file is preserved untouched at the repository root and continues to work as a standalone, offline fallback.

## 1. What exists today

The application is a single-page, zero-dependency HTML file with an inline `<style>` block, inline `<script>` block and hard-coded curriculum content. It is a working *learning dashboard* but has no backend, no accounts, no server persistence and no execution environment.

### 1.1 Views and navigation

| View (`data-view`) | Purpose | Behaviour today |
|---|---|---|
| `overview` | Programme overview | Renders 4 "week" cards. Each week card lists the modules belonging to that week. |
| `curriculum` | Curriculum browser | Renders all 16 module cards with week tag, completion badge and a progress bar (0% or 100%). |
| `lesson` | Lesson room | Shows one lesson: objective, 5 numbered sections (core lecture, football application, worked example code, exercise, expected deliverable), a teaching-rule callout, Previous / Mark complete / Next buttons. |
| `assessment` | Knowledge checks | 10-question multiple-choice quiz, one question at a time. Immediate right/wrong colouring and a per-question explanation. Final percentage with three feedback bands (≥80 / ≥60 / below 60) and a retry button. |
| `projects` | Practical project studio | 4 weekly project cards, each with a 5-item checklist persisted to `localStorage`. |
| `notebook` | Learning notebook | A free-text notes textarea persisted to `localStorage`, with a "Saved locally." confirmation. |

### 1.2 Content inventory (hard-coded in JS)

| Object | Count | Shape |
|---|---|---|
| `modules` | 16 across 4 weeks | `{week, title, topic, goal, learn, football, code, exercise, deliverable}` |
| `questions` | 10 | `{q, o: string[4], a: correctIndex, e: explanation}` |
| `projects` | 4 | `{title, desc, checks: string[5]}` |

Week themes: Week 1 *Data foundations & JSON* (4 modules), Week 2 *Python & data engineering* (4 modules), Week 3 *Football analytics & recruitment* (4 modules), Week 4 *Visualisation, ML & capstone* (4 modules).

Topics covered: data literacy, JSON, nested JSON/events, schemas & validation, Python essentials, Python data structures, functions/files/debugging, Pandas/NumPy cleaning, APIs/SQL/relational DBs, statistics for football, per-90 performance metrics, tactical/team analytics, recruitment profiling, match reporting, visualisation, ML foundations, capstone pipeline.
