# 2. Findings from the demo call (recording and Gemini notes)

The new demo UI is "Scheduling control tower demo", EMEA and APAC (regions: Western Europe, India, MENA). It replaces the FLNA US prototype.

## UI flow
Alert, Root cause, AI solution, Simulate, Human review, Workflow.

Agents shown: Order capture, Shipment planning, Trip scheduling, Inventory and yard, Scenario engine, Execution agents.
The simulator has two sliders: factory ready time and the Carrefour accepted delay (2 h).

## Tracking events E1-E16 (read from a video frame)
E1 SAP Order; E2 SAP Deliv.; E3 ONE Load; E4 ONE Tender req.; E5 ONE Tender acc.; E6 SAP Ship. create; E7 SAP Check in; E8 SAP Load start; E9 SAP Load end; E10 SAP Ship. done; E11 SAP Ship. start; E12 ONE In transit; E13 ONE Arrival; E14 ONE POD; E15 ONE Depart; E16 ONE/SAP Ship. end.
The source system for E15 and E16 is uncertain. This list differs from the older prototype's TRACK16.

## Demo KPIs
Carrier acceptance 89.6% (target 93% or higher); tender on-time 92.6% (94% or higher); truck utilization; partial truckload; OTD 94.8% (96% or higher); on-time dispatch 93.6% (95% or higher); loads planned vs executed; dwell time.

## Requirements stated on the call
- Capture every decision, approval or override, and every workflow task in history tables.
- A manager denial logs the override reason and keeps the plan unchanged.
- Add a chatbot on the landing page and the RCA view.
- Nilmadhab will share an updated HTML file.
- The Excel of raw tables he mentioned belongs to a different (resilience) use case and is a detail reference only.
- PepsiCo's approved agentic stack is needed (requests should copy Nilmadhab). Nilmadhab is off the following week; a call with Vira is needed.

## Corrections to the Gemini notes
The video was used to correct the notes (UI details, event strip, requirements above). The recording shows a 16:00 default and +1 h arrival on the Simulate screen, versus 17:00 and +2 h elsewhere; the seed follows 17:00 and +2 h.
