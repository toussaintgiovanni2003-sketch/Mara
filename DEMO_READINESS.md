# MaRa full demo checklist

## Community checks

MaRa uses three mechanics common to location-based games: pick an area, choose a short activity and see what you have completed. Residents can take the rainfall and drainage, extreme heat, or waste pollution checks from the public map or resident portal. A correct answer leads to a private completion marker and an optional report with the issue preselected. A resident can finish every check from home, with no GPS or reviewer account.

Progress stays on the device. An answer never files a report. Preparing a report opens the resident form, which still requires deliberate submission. Browser completion, saving a report for review and reviewer verification are separate events. MaRa gives the same completion credit when the resident has nothing to report. It offers no points for repeat submissions, visits to incident locations or speed.

In a pilot, measure how often residents finish a check, how many submitted reports are usable for review, how many are duplicates, and whether coverage improves in areas with fewer reports. Check those measures before introducing any shared progress. A later community milestone could reflect improved reporting coverage using coarse, authorized aggregates.

## Run the synthetic demo

Install the development dependencies in a Python 3.11 environment, then run this from the repository root in a local terminal.

```sh
python -m pip install -r requirements-dev.txt
python scripts/run_coordination_demo.py --port 3000
```

Open `http://127.0.0.1:3000/`. The runner prints temporary reviewer credentials to the interactive terminal. It uses a fresh exercise database with example areas. The default run uses local rules for drafting. It can demonstrate the map, resident reporting, role-based review, photo lookup and terrain without contacting a messaging or AI service. The OpenStreetMap background loads in the browser when the tile service is reachable.

### Demo walkthrough

1. From the map, open the checks for an exercise area. Complete one from home and refresh to confirm that progress stays on that browser.
2. Start the waste or drainage report and confirm the area. Submit one fictional observation. Check that the receipt says it was saved for review.
3. Sign in as Vulnerability reviewer. Find the report, check the source and review state, and record a fictional follow-up. Sign in as Climate reviewer to see how the separate weather and terrain views provide context.
4. Sign in as Health reviewer to demonstrate an aggregate facility release. Use synthetic counts or a fictional OpenEMR FHIR R4 export. Lastly, use Admin to show the combined overview and a planning draft with cited evidence.

## Requirements for a hosted and connected demo

For a hosted run, deploy the normal coordination hub with a persistent database, separate reviewer accounts and synthetic demo configuration. The local runner binds to loopback and resets its database on exit. [Hub setup](COORDINATION_HUB.md)

| Requirement | Ready to demonstrate | What still needs verification |
| --- | --- | --- |
| **Hosting and two phones** | Local synthetic runner and separate reviewer accounts | Choose a stable HTTPS URL and decide who can open the resident page. Keep reviewer data behind login. Test both phones over mobile data, plus restart, report persistence and account recovery. |
| **WhatsApp** | Signature verification, hazard intake, menu and website handoff | Connect the live reporting number and HTTPS callback, store Meta credentials on the host, publish approved Flows, and test a fictional phone submission through to the pending queue. [Handoff guide](WHATSAPP_HANDOFF.md) |
| **AI planning** | Rules fallback and mocked OpenAI Responses requests | Choose local Ollama or an approved OpenAI model. For OpenAI, store `MARA_OPENAI_API_KEY` on the host and run a live fictional brief. Compare it with the rules output and check failure fallback and human approval. [Hub setup](COORDINATION_HUB.md) |
| **Climate map and terrain** | Clearly labelled exercise ratings, approved-input schema and GDAL sampler | For a public-facing pilot, get published ratings and a licensed local DEM, verify the layers for the chosen area, and cite separately sourced flood susceptibility. [Data sources](DATA_SOURCES.md) |
| **Meshtastic** | Tested message parsing, outage queue and retry to MaRa | Use two radios, a supported USB gateway and approved local channel settings. Field-test delivery, hub backhaul loss and reconnection. [Radio setup](RADIO_BENCH.md) |
| **Health and agency workflows** | Synthetic FHIR import, reviewer access and official referral links | Obtain permission for each live aggregate or agency feed. Confirm the review owner, retention and rules for sharing before using real data. |

The first competition demo can be hosted with synthetic data and two phones. Live WhatsApp, OpenAI and Meshtastic demonstrations should be identified individually after each path has been verified. A wider operational pilot also needs agency ownership, approved data and a support process.
