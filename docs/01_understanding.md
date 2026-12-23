# 1. Understanding of the source materials

## Source files (kept outside this repo, confidential)
- Demo storyline (Word): the hero scenario, the agentic solve steps and the 5 KPIs to improve.
- KPI catalogue (Word, MandalaAI): 39 KPIs with definitions, formulas and source systems.
- TCT summary (Word): systems (SAP, ONE Network, Geotab and others), the 16 tracking events, data types.
- FLNA Transportation Control Tower (HTML): the older US prototype. Reference only (exception types, guardrail tiers T0-T3, playbooks, KPI series).
- Meeting recording and Gemini notes: the new demo UI and the requirements (see 02_meeting_findings.md).

## Hero storyline
A promo order for Carrefour Warsaw (Doritos Nacho Promo Pac, 380 cases) is delayed at the factory. The agents detect it, find the root cause, propose scenarios, a human approves, and a workflow executes.

The storyline is European (Rotterdam / Amsterdam / Warsaw) while the FLNA prototype is US. The decision was to build the **European network**.

## How the KPIs are built
- The catalogue defines each KPI by formula and source system.
- In the prototype the values are seeded random walks (3PL vs own fleet, 70/30 blend), not computed.
- In Databricks each KPI is computed from shipment-level facts in `core`, stored as numerator, denominator and value in `gold.kpi_daily`, so the UI can drill down.
- Catalogue observations: #19 and #34 are the same formula; #3, #4 and #8 overlap; #5, #6, #7 and #26 are simple averages.
- The demo UI shows three KPIs not in the catalogue (OTD, on-time dispatch, dwell time). They are added as #40-42, to be confirmed.
