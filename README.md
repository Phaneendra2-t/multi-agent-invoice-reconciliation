# Multi-Agent Invoice Reconciliation System

This project implements a multi-agent system for invoice reconciliation.
It extracts structured data from invoices, matches against a PO database,
flags discrepancies with confidence scores, and recommends actions.

## Features
- Document Intelligence Agent (PDF + OCR for scans/rotations)
- Matching Agent (fuzzy matching of suppliers and line items)
- Discrepancy Detection Agent (price, quantity, total checks)
- Resolution Recommendation Agent (auto-approve, review, escalate)
- Optional Human Reviewer Agent (feedback loop for common OCR errors)
- Transparent reasoning trace for every decision

## Project Structure
- main.py
- core/
  - models.py
  - orchestrator.py
  - formatter.py
- agents/
  - base.py
  - document_intelligence.py
  - matching_agent.py
  - discrepancy_agent.py
  - resolution_agent.py
  - human_reviewer.py
- config/
  - rules.json
- data/
  - invoices/
  - po_db.json (your PO database)
- schemas/
  - output_schema_example.json

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### OCR Setup
Install Tesseract OCR and ensure `tesseract` is on your PATH.

## Run

```bash
python main.py \
  --po-db data/po_db.json \
  --invoices-dir data/invoices \
  --rules config/rules.json \
  --output output/results.json
```

## Output JSON
Results are written to the file you pass with `--output`. The output is a list
of per-invoice objects with invoice data, matched PO, discrepancies, confidence
scores, resolution, and trace events.

See `schemas/output_schema_example.json` for a template. If your assessment
provides a different schema, update `core/formatter.py` accordingly.

## Notes
- The system uses a custom agentic orchestrator (graph-like control flow).
- If `enable_human_reviewer` is true in `config/rules.json`, a feedback loop
  can adjust likely OCR errors and re-run discrepancy checks.

