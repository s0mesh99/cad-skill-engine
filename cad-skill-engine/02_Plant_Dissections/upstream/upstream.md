---
title: Upstream Exploration & Production — 5-Lens EPC & 3D CAD Breakdown
date: '2026-12-17'
engine: Engine_B
track: PLANT_DISSECTION
sub_category: UPSTREAM_SERIES
pillar: 5_PLANT_DISSECTION
format_type: full_pack
big_news: false
series: ''
region: GLOBAL
country: ''
relevance_score: 9
status: pending_review
companies: []
tools:
- '[[Octave Forte 3D]]'
- '[[AVEVA E3D]]'
- '[[Aspen HYSYS]]'
- '[[PIPESIM]]'
- '[[SACS]]'
plant_nodes:
- '[[Upstream Exploration & Production]]'
source_url: ''
---

# Upstream Exploration & Production — 5-Lens EPC & 3D CAD Breakdown

> [!info] Pack Summary (Engine_B | `5_PLANT_DISSECTION` | `GLOBAL`)
> A multi-discipline engineering breakdown of upstream exploration and production facilities, integrating flow assurance, safety automation, and modular 3D layout principles.
> **Governing Codes:** API 14C, IEC 61511, ASME B31.3, API RP 500
> **EPC Tools:** Octave Forte 3D, AVEVA E3D, Aspen HYSYS, PIPESIM, SACS

## 1. Knowledge Brief

### Lens 1 — Process Role (Inputs -> Transformation -> Outputs)
Upstream Exploration and Production (E&P) facilities serve as the critical gateway in the hydrocarbon value chain. The primary thermodynamic duty is to receive raw, untreated wellhead fluids—comprising multi-phase mixtures of crude oil, wet natural gas, formation water, dissolved acid gases (H2S, CO2), and entrained solids (sand)—and condition them into stable, transportable phases.

Operating envelopes span extreme spectrums: wellhead shut-in pressures can exceed 10,000 to 15,000 psig (690–1034 barg) in High-Pressure/High-Temperature (HP/HT) reservoirs, requiring staged letdown to primary separation trains operating between 150 and 600 psig, and final stabilization stages near atmospheric pressure (15–50 psig). Temperature regimes range from bottom-hole conditions exceeding 150°C to cryogenic conditions induced by Joule-Thomson (JT) throttling across choke valves. Upstream facilities interface directly with subsurface well completions via subsea flowlines, riser manifolds, or onshore well pads, executing phase separation, gas dehydration/compression, produced water reinjection (PWRI), and sand handling before routing sales-spec oil and gas to midstream pipelines or offshore export terminals.

### Lens 2 — Governing Codes & Safety Hazards
Engineering design in upstream facilities is dictated by strict risk management frameworks:
- **API 14C / ISO 10418:** Establishes the analysis, design, installation, and testing of basic surface safety systems on offshore production platforms, standardizing Safety Analysis Tables (SATs) and Safety Analysis Function Evaluation (SAFE) charts.
- **IEC 61511:** Governs Functional Safety and Safety Instrumented Systems (SIS) across Safety Integrity Levels (SIL 1 to SIL 3) for emergency shutdown (ESD) and depressurizing systems.
- **ASME B31.3:** Governs metallic process and manifold piping, defining design margins, wall thickness, and non-destructive examination (NDE) requirements under corrosive/cyclic fatigue loads.
- **API RP 500 / IEC 60079:** Dictates electrical area classification, establishing Zone 0/1/2 or Class I, Div 1/2 boundaries.

Primary process hazards include high-pressure reservoir blowouts, catastrophic hydrate plugging, rapid multi-phase slugging, lethal toxic exposure from H2S breakout, sand erosion causing loss of primary containment (LOPC), and high thermal radiation flux from flare booms during emergency blowdown.

### Lens 3 — Multi-Discipline Ownership Split
Execution relies on structured deliverable handoffs across engineering disciplines:
- **Process Engineering:** Executes steady-state and dynamic simulations using Aspen HYSYS and PIPESIM; produces Process Flow Diagrams (PFDs), Heat & Material Balances (HMBs), Piping & Instrumentation Diagrams (P&IDs), relief load calculations, and flare network sizing.
- **Piping & Layout:** Translates P&IDs into plot plans, equipment arrangements, and 3D piping networks using AVEVA E3D and Octave Forte 3D; executes formal flexibility and stress analysis on wellhead loops, pig launchers, and tie-ins.
- **Mechanical (Static & Rotating):** Generates datasheets and structural designs for high-pressure 2-phase/3-phase separators, slug catchers, chemical injection skids, gas export reciprocating/centrifugal compressors, and multiphase booster pumps.
- **Civil & Structural:** Utilizes Bentley SACS to deliver offshore topsides module frames, jacket dynamic response models, blast wall envelopes, and lift/loadout calculations (or concrete foundations/drainage sumps onshore).
- **Electrical & Instrumentation (E&I):** Delivers SAFE charts, Cause and Effect (C&E) logic diagrams, instrument index tables, cable tray routings, fire and gas detection layouts, and substations sized for hazardous-rated enclosures.

### Lens 4 — 3D CAD Layout, Spacing & Clash-Check Focus
Layout optimization focuses on risk segregation, modular constructability, and maintenance envelope accessibility. Wellhead manifolds and high-pressure pigging stations represent primary explosion/fire risks and must be segregated from living quarters, switchgear buildings, and temporary safe refuges (TSR) using physical spacing, blast walls, and prevailing wind orientation.

Critical 3D model reviews (30%, 60%, 90%) must scrutinize:
- **Pig Launcher/Receiver Handling:** Axial pull clear zones equivalent to 1.5 times the barrel length, supported by overhead monorails or crane coverage.
- **Compressor & Turbine Maintenance:** Overhead bridge crane hook clearances, rotor extraction zones, and drop zones clear of live hydrocarbon lines.
- **Valve Operability:** High-pressure ESD and shutdown valves must fall within standard reach envelopes (500–1500 mm above finished deck) or provide permanent ladder/platform access without clashing with structural cross-bracing.
- **Clash Hotspots:** Interference between secondary structural gussets (designed in SACS) and small-bore piping (<2"), instrument impulse lines, firewater loops, and electrical cable trays.

### Lens 5 — EPC Software Map + Live Regional Project Context
Upstream engineering workflows integrate specialized software suites: PIPESIM handles multiphase flow assurance from subsurface to topsides; Aspen HYSYS drives phase separation and gas treatment thermo-hydraulics; AVEVA E3D and Octave Forte 3D orchestrate the multi-discipline digital twin; and SACS calculates structural environmental loads (wave, wind, seismic, blast).

Upstream EPC workflows are concentrated across global execution hubs: Southeast Asia (Singapore, South Korea) leads deepwater FPSO topsides and hull fabrication; the Middle East (Abu Dhabi, Saudi Arabia, Qatar) drives mega-scale sour gas and offshore field development programs; and Houston/Aberdeen act as central engineering centers specializing in harsh-environment, deepwater HP/HT developments and automated topsides modularization.

## 2. LinkedIn Carousel (8 Slides)

### Slide 1: Mastering Upstream E&P Plant Layout & Engineering
- Engineering L1 Facility Breakdown
- From reservoir choke to export manifold
- Codes, multi-discipline splits, and 3D CAD clash zones

### Slide 2: Lens 1 — Process Role
- Inputs: Multiphase raw well fluids (oil, gas, water, sand, H2S)
- Operating Pressure: 15,000 psig shut-in down to 15 psig stabilization
- Transformation: Pressure letdown, 3-phase separation, dehydration, PWRI, gas compression
- Outputs: Sales-spec crude, dehydrated export gas, disposal/injection water

### Slide 3: Lens 2 — Critical Codes & Safety Realities
- API 14C: Surface safety systems & SAFE charts
- IEC 61511: SIL ratings and SIS safety loop architecture
- ASME B31.3: High-pressure/erosive piping design
- API RP 500: Hazardous area classification (Zone 0/1/2)
- Major Hazards: Slugging, H2S toxicity, sand erosion, hydrate blockages

### Slide 4: Lens 3 — Discipline Ownership Boundaries
- Process: HYSYS / PIPESIM flow assurance, HMB, P&IDs, blowdown sizing
- Piping: Layout, plot plans, AVEVA E3D / Octave Forte 3D routing, stress
- Mechanical: Slug catchers, separators, compressor trains, chemical skids
- Structural: Bentley SACS offshore framing, blast walls, transport/lift analysis
- E&I: SAFE charts, Cause & Effect, SIL calculations, hazardous area wiring

### Slide 5: Lens 4 — 3D CAD Layout Best Practices
- Hazardous Segregation: Wellheads & pig traps downwind, separated from TSR/Living Quarters
- Maintenance Access: Monorails and laydown zones for compressor bundle extraction
- Pig Launcher Clearance: Dedicated 1.5x barrel length pull envelope
- Platform Ergonomics: Valve handwheels accessible without structural obstruction

### Slide 6: Model Review Milestones (30% / 60% / 90%)
- 30%: Structural grid, main equipment footprints, escape paths, blast walls
- 60%: Piping >2", main cable trays, valve access platforms, monorail paths
- 90%: Small-bore piping, instrument tubing, junction boxes, pipe supports, zero clashes

### Slide 7: Lens 5 — The EPC Digital Twin Stack
- Flow Assurance: PIPESIM
- Thermodynamic Modeling: Aspen HYSYS
- Structural Analysis: SACS
- 3D Plant Design: AVEVA E3D, Octave Forte 3D
- Global Hubs: Houston, Aberdeen, Abu Dhabi, Singapore yards

### Slide 8: The Upstream Engineering Rule
- Process drives the flow.
- Safety writes the rules.
- 3D Layout secures operability.
- Save this reference for your next EPC project review.

## 3. Short Post / X Thread

Upstream E&P facilities operate under the most aggressive conditions in the energy sector: up to 15,000 psig, toxic H2S breakout, multi-phase slugging, and tight offshore module footprints.

Here is how EPC teams dissect an Upstream facility:

1/5 — Process Duty: Multiphase raw well streams undergo staged pressure letdown, sand separation, 3-phase stabilization, gas compression, and water reinjection (PWRI) simulated in Aspen HYSYS & PIPESIM.

2/5 — Codes: API 14C dictates surface safety logic (SAFE charts), IEC 61511 controls SIL/SIS loops, and ASME B31.3 governs severe cyclic/erosive piping systems.

3/5 — Layout & CAD: Modeled in AVEVA E3D & Octave Forte 3D. Hazardous wellheads and pig traps are isolated downwind of living quarters, maintaining 1.5x barrel length clearance for pig pulls.

4/5 — Structural Rigor: Offshore topsides and modular frames are engineered in Bentley SACS to withstand blast pressures, wave action, and crane lift loads.

5/5 — Review Focus: 60% and 90% reviews must rigorously check secondary structural steel vs. small-bore piping, valve platform access, and compressor rotor extraction envelopes.

## 4. 60-Second Video Script

[0:00-0:10 | Visual: 3D CAD model fly-through of an offshore topsides production facility in AVEVA E3D.]
"How do EPC teams engineer an upstream production facility handling 10,000 psi wellhead pressures? Let's break it down in 60 seconds."

[0:10-0:25 | Visual: Cutaway of a 3-phase production separator connected to wellhead manifolds and compressor trains.]
"Upstream duty is all about phase separation and flow assurance. Using PIPESIM and Aspen HYSYS, process engineers stabilize raw oil, strip out formation water, and compress wet gas while managing slugging and hydrate risks."

[0:25-0:40 | Visual: Close-up of API 14C SAFE chart diagram transitioning to an E3D model showing blast walls and pig traps.]
"Safety is dictated by API 14C and IEC 61511. Layout teams isolate the hazardous wellhead and pigging areas downwind, protected by blast walls engineered in Bentley SACS."

[0:40-0:55 | Visual: 3D clash-detection highlighting monorail crane paths over compressors and maintenance envelopes.]
"In AVEVA E3D or Octave Forte 3D, the layout priority is access: ensuring 1.5 times barrel length for pig pulls, unhindered crane laydown zones, and zero clashes between structural gussets and pipe supports."

[0:55-1:00 | Visual: Final wide shot of the digital twin with discipline software callouts.]
"Flow assurance, code compliance, and smart modular layout. That is how upstream facilities are built to last."
