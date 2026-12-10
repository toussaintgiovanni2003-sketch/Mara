# MaRa community communications beta

## The proposed job

A staffed school, church, community centre or approved shelter needs to pass a brief operational update to a local coordinator when its normal communications degrade. MaRa can help the coordinator distinguish shelter capacity, supply requests, access constraints, communications failures and reports needing human verification. It should retain the original words and route a draft through an agency-owned process. It should also help a facilitator find problems after an exercise and verify a corrective action on the next drill.

## Trinidad and Tobago and Caribbean evidence

The supplied *Consultative Document on the National Emergency Communications Plan*, June 2017, is the first draft v0.1. Sections 2 and 3 describe public networks, land mobile radio, HF and contingency paths. The document records that responders using separate private radio systems had restricted cross-agency communication and that geographic coverage was limited. Sections 4 and 6 distinguish public warnings from reporting local emergencies. Section 7 calls for SOP development and joint review of failures. The draft is historical evidence. Current SOPs, inventory and permissions require confirmation by the relevant agencies.

| Evidence | Implication for MaRa |
| --- | --- |
| ODPM describes local response through municipal mechanisms or TEMA, with NEOC escalation when local or national capacity is overwhelmed. Its Mayaro/Rio Claro tsunami exercise gives a documented example of a local drill. [ODPM framework](https://odpm.gov.tt/about-us/) · [Mayaro exercise](https://odpm.gov.tt/2024/01/28/odpm-partnered-with-the-mayaro-rio-claro-regional-corporation-mrcrc-disaster-management-unit-dmu-for-their-coordination-of-a-tsunami-evacuation-exercise/) | Start at a single site-to-coordinator handoff. Ask who can accept a report, who issues instructions and what template the next level uses. |
| ODPM, TEMA, WASA and CDEMA had Barrett HF training in 2024. CDEMA documented mobile and satellite communications and power equipment used by response teams after Hurricane Beryl in Grenada and St. Vincent and the Grenadines. [HF training](https://odpm.gov.tt/2024/11/29/training-in-barrett-hf-communication/) · [Beryl account](https://www.cdema.org/rrm/publications/news/the-targeted-support-to-cdema-project-supports-st-vincent-and-the-grenadines-and-grenada-after-hurricane-beryl) | Voice radio and backhaul remain part of the plan. Test whether a compact data channel reduces re-entry or lost detail when it is available. |
| CDEMA's RRM coordinates regional assistance and GeoCRIS provides risk and mapping information. [RRM](https://www.cdema.org/rrm/) · [GeoCRIS](https://cdema.org/cris/index.php) | Start with human-approved export to a local workflow. A national or regional ingest interface has not been confirmed. |
| A Puerto Rico team published an ESP32/LoRa disaster prototype and reported local field tests. [2025 conference paper](https://doi.org/10.1109/C366505.2025.11340124) | LoRa for disaster messaging has Caribbean prior art. This research did not confirm a production ODPM/TEMA Meshtastic deployment. Treat inventories and planned pilots as open discovery questions. |
| ODPM has run multi-agency operational readiness reviews with UWI and partners. [Readiness review](https://odpm.gov.tt/2024/01/26/odpm-reviews-national-readiness-and-response/) | An exercise can evaluate report handling and improvement planning without running a live dispatch pilot. |

## Framework

**Community node.** Start at an existing staffed venue. Give the site lead a simple paper log, an accessible posted notice option, an approved voice path, and optional LoRa for compact events. Plan for charging, backup power, mounting and weather, and an operator rotation before depending on a site. Select sites by measured service gaps, accessibility, flood exposure, and who's able to staff them. School, church, or community-centre use and official shelter designation need separate permission.

**Two directions.** Inbound observations can enter via paper transcription, authorized voice check-ins, nearby phones or an approved LoRa link. Outbound information should preserve the issuing authority, source, issue time, expiry and exact approved content. Treat a staffed information point, a listen-only broadcast receiver, and a licensed two-way radio station as different things. Approved outlets may include notice boards, PA and an existing broadcaster, depending on local procedures. A CAP import could preserve an authenticated warning's metadata. Any local language or accessibility adaptation needs review. The beta accepts no live alerts and has no publishing endpoint. [OASIS CAP](https://docs.oasis-open.org/emergency/cap/v1.2/CAP-v1.2-os.html)

**Agency playbook.** Keep agency decision rules in a versioned configuration owned and reviewed by that agency. Each procedure should declare its authority and source, effective date, location, conditions, evidence requirements, responsible role, escalation conditions and fallback. Agent inference suggests a report type. The selected playbook supplies the draft checklist. Operators confirm ambiguous reports, acknowledge receipt, assign work, authorize warnings and close tasks. Never infer a mandate or activation level from an old draft. Separate receipt by a gateway, storage at the receiving site, operator review, and action completed.

**Open-source boundaries.** This beta adds a local CLI using the existing synthetic Naive Bayes classifier and explicit phrase rules. It does not add a model dependency. The input and rule files are inspectable JSON. Existing Stage 2 outbox and SQLite deduplication are reusable for a later connected intake. The Android APK remains a standalone practice app. The signed peer and Meshtastic bench adapter can later carry tested compact events. That adapter has fake-radio coverage and no physical acceptance test. Meshtastic remains an optional GPL-3.0 SDK dependency, and the repository's MIT proposal still needs maintainer approval. [MaRa PRs](https://github.com/toussaintgiovanni2003-sketch/Mara/pulls)

## Run the beta

From the MaRa checkout with Python dependencies installed:

```sh
python -m mara.community --reports examples/community-exercise.json --playbook examples/community-playbook.json
python -m pytest -q
```

The fixture simulates a fictional storm, three community sites, and seven incoming entries. A replay on a second channel should yield one draft for the original report and retain both inputs. The water request should use the local model and the exercise logistics playbook. The sheltered site, route blockage and radio issue exercise explicit rules. The stale check-in and unclear SOS go to review. All outputs require a person to review them. The exercise playbook is fictional. It does not represent current ODPM, TEMA, or municipal SOPs.

## Test design before pilot

1. **Repeatable software beta.** Compare outputs to expected issue types, stale and conflicting evidence handling, deduplication, and preservation of the original report. Test missing procedures, negation, multilingual or code-switched text, and uncertain categories on an independent synthetic set before evaluating accuracy.
2. **Tabletop with two baselines.** Compare a structured worksheet to the same worksheet with AI assistance while holding the input constant. Measure time to a verified action register, coverage of important issues, unsupported suggestions, and correction effort. Require no degradation in material findings. Then compare voice/paper with and without LoRa separately to isolate transport value.
3. **On-site drill.** Confirm equipment and transmission authority with TATT or the relevant territorial regulator before any transmission. Verify the official current SOP with the agency. Use one approved community location, one coordinator, clearly fictional reports, a failed power or gateway exercise and a recorded fallback. Record delays, missing or duplicate reports, operator effort, and whether an authorized bulletin reached intended participants. Ask who is excluded when a device or distribution path fails. Radio range claims and agency adoption require independent evidence.
