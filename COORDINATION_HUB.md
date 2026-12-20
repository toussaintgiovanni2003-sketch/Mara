# CHIP / CHIA / MaRa coordination hub

See [the full demo checklist](DEMO_READINESS.md) for a local synthetic run, community checks and hosted integration requirements.

The hub is a private climate resilience workspace for hazard monitoring, preparedness and response review. Source adapters submit records to a common, versioned-by-deployment API contract. Human reviewers verify or reject source evidence. The agent uses a scoped snapshot of current, verified records and applicable procedure excerpts to draft review tasks. Reviewers can compare equipment staging options and approve a brief for planning. It can prepare a compact warning draft for separate agency authorization and manual handoff.

| Input | Supported now | Boundary |
| --- | --- | --- |
| CHIP weather | Open-Meteo hourly temperature and precipitation connector; normalized JSON push or HTTPS pull for other providers | Open-Meteo records are model data, not official Trinidad and Tobago warnings. Meteorological service adapters need an authorized feed and a mapping to the normalized schema. |
| CHIP health | Normalized JSON feeds, FHIR summary MeasureReport uploads, OpenEMR module and openEHR aggregate connectors | The source custodian owns case definitions, reporting periods, suppression and the approval to release facility totals. |
| CHIA disaster vulnerability | Registered apps, resident web reports, WhatsApp text and hazard Flows, and MaRa receiver reports | The reviewer verifies each report. Shared reporting areas are coarse, and records start pending. |
| CHIA symptom check-ins | WhatsApp Flows for symptoms related to heat, rainfall and air quality | Voluntary responses contribute to suppressed aggregates and remain separate from clinic data. |
| MaRa receiver | Optional USB gateway for Meshtastic text hazard reports and a separate receiver for signed MaRa bench frames | Text reports enter pending review. Shared-channel and node checks provide limited identity assurance. Physical radios, coverage and permitted radio settings require field verification. |

## Start a private hub

From the repository root with dependencies installed, generate distinct reviewer and source secrets in the current shell. The example policy pack is fictional.

```sh
export MARA_HUB_CONFIG=examples/coordination/config.json
export MARA_DEIDENT_KEY="$(openssl rand -hex 32)"
export MARA_REVIEWER_TOKEN="$(openssl rand -hex 32)"
export MARA_CLIMATE_REVIEWER_TOKEN="$(openssl rand -hex 32)"
export MARA_HEALTH_REVIEWER_TOKEN="$(openssl rand -hex 32)"
export MARA_COMMUNITY_REVIEWER_TOKEN="$(openssl rand -hex 32)"
export MARA_WEATHER_TOKEN="$(openssl rand -hex 32)"
export MARA_HEALTH_TOKEN="$(openssl rand -hex 32)"
export MARA_COMMUNITY_TOKEN="$(openssl rand -hex 32)"
export MARA_MESH_TOKEN="$(openssl rand -hex 32)"
python -m uvicorn mara.hub.api:app --host 127.0.0.1 --port 3000
```

Open the hub origin to see the public climate vulnerability map and reviewer sign-in. The example usernames are `exercise-coordinator`, `climate-reviewer`, `health-reviewer` and `community-reviewer`. Use each reviewer's assigned server secret as the password. The browser keeps the eight-hour session in memory. Signing out clears that browser's session. Rotating an account secret invalidates its existing sessions. The previous reviewer bearer tokens still work for API clients. Use separate source tokens in adapters. For deployment, configure TLS and login rate limits, and plan organization identity integration, area assignments and access review. See [privacy, watch tasks and deployment budget](WATCH_AGENTS.md).

| Role | Workspace and responsibilities |
| --- | --- |
| Climate reviewer | Reviews weather data and quality, checks terrain context, and prepares warning drafts for authorization. |
| Health reviewer | Reviews symptom summaries and aggregate facility reports. Can upload and verify approved facility releases in the prototype. |
| Vulnerability reviewer | Reviews local hazard reports and supported photos, checks terrain context, and assigns follow-up. |
| Admin coordinator | Reviews across streams, sees the combined overview and can prepare warning drafts. |

Residents use the public map and reporting portal. Registered data connectors use source credentials and have no reviewer access. A separate facility submitter role is appropriate when a partner requires upload and review duties to be held by different people.

See `/docs` for the normalized evidence schema. One token is bound to one configured source and evidence kind. Sources never set their own verification status. Use a stable upstream ID. Replays with identical content return the same stored ID. A different payload with the same source and ID returns HTTP 409, so the adapter should provide a separately identified correction and a reviewer should account for both records.

## Review workspace

- **Overview** shows source freshness and a Trinidad and Tobago map with switchable climate, ground and health layers. Configure area labels and representative coordinates under `map_areas`. The count beside a marker is the number of retained records. No reported conditions are inferred from the lack of a marker or record. The map loads the OpenStreetMap basemap in the browser. The coverage list remains usable when tiles are unavailable. The tile service receives tile requests for the map viewport. Report records, reviewer tokens and marker data remain in MaRa.
- **Weather** shows forecasts, instrument observations and source quality. **Vulnerability** shows water interruptions, blocked drains and roads, flooding, wildfire, landslides, coastal erosion and extreme heat impacts from approved sources. **Health** shows facility aggregates, WhatsApp symptom totals and reporting coverage.
- **Data quality** checks reporting coverage, comparable feeds, exercise symptom thresholds and verified forecast-to-observation pairs. Pairs must have the same area, metric, validity time and rainfall interval. The display reports the difference without automatically adjusting the source forecast.
- **Plans & warnings** shows cited planning tasks and allows preparation of a short draft from an approved climate brief. Evidence is checked again for validity and withdrawal. The displayed length is UTF-8 text size before any radio framing; actual fit, transmission and receipt are separate validation tasks.

## Connect sources

Pull Open-Meteo values at coordinates chosen by the authorized operator:

```sh
python -m mara.hub.connectors --hub http://127.0.0.1:3000 \
  --source weather-example --token-env MARA_WEATHER_TOKEN weather \
  --area example-district --latitude 10.65 --longitude -61.50
```

For a health or certified reporting API, configure a provider adapter or controlled HTTPS endpoint returning an array of records in the relevant evidence shape. Use `feed https://...` with `--feed-token-env` for provider credentials. Use `json path/to/normalized.json` for local import. These are one-shot jobs suitable for a scheduler. Feed URLs come from the operator rather than server requests. Start with an approved source inventory, stable area codes and case definitions. Counts marked suppressed or missing use a null count and remain distinct from observations.

For OpenEMR, have a source-side process produce the agreed, unstratified FHIR R4 summary `MeasureReport`. Configure the authorized area, measure URL, case definition and cohort version in the aggregation profile. The installation needs an approved export or reporting adapter. The hub does not query the patient API.

```sh
python -m mara.hub.connectors --hub http://127.0.0.1:3000 \
  --source health-example --token-env MARA_HEALTH_TOKEN health-export \
  /path/to/approved-summary.json --format fhir \
  --profile examples/coordination/health-profile.json --reporting-sites 4 --expected-sites 5
```

For a receiver beside the radio, install `requirements-bench.txt` and use `python -m mara.hub.receiver --help`. Supply the verified peer fingerprint, dedicated secondary channel, local and remote radio configuration, and a separate receiver database. Use the setup guidance in [RADIO_BENCH.md](RADIO_BENCH.md). The receiver verifies the signed bench check-in, then minimizes its name and prose before local storage and forwarding. A separate forwarding loop retries stored unexpired check-ins if the hub is temporarily unavailable. On restart it replays any unexpired records and relies on hub deduplication. An application acknowledgement and dissemination adapter are later work. Configure only approved frequencies, equipment and channels after local verification.

## Configure the resident portal

Open `/resident` for local weather links, voluntary reporting and a private health profile. The profile is encrypted in the browser and requires a password to reopen. It stays in that browser profile. Clearing site storage or forgetting the password makes it inaccessible. Use HTTPS or localhost for the browser cryptography. The WhatsApp Health chat is a separate voluntary reporting path.

In the hub configuration, set `resident.areas` to a map of coarse area codes and display names. Set `resident.whatsapp_number` to the public reporting number, including country code, using digits only. To receive signed replies, also configure the Meta webhook for the same reporting service. To enable web reports, set `resident.report_source` to a dedicated registered `community` source and allow all listed areas in that source. The public form submits only the selected area and issue with a retry ID. Add deployment-level traffic limits before routing it over public HTTPS.

Set `resident.meshtastic_source` to a separate registered `community` source to show the Meshtastic message option in that source's allowed areas. The gateway accepts the same `AREA | ISSUE` text as WhatsApp. Once the gateway forwards a saved report, reviewers can filter by Meshtastic in Vulnerability. Use the [Meshtastic setup guide](RADIO_BENCH.md#community-reporting-gateway).

The portal and reviewer queue suggest WASA for water interruptions, the Fire Service for wildfire, and local Disaster Management Units for other community impacts. Configure a `resident.local_agencies` entry for any area that has a different lead, with `team`, `agency` and an official HTTPS `agency_url`. For a Tobago area, use the Tobago Emergency Management Agency where appropriate. A reviewer handles any referral through the agency's authorized channel.

To enable photo or pin suggestions, set `resident.photo_location_enabled` to true, with shared area IDs in `resident.areas` and the explicitly public `public_climate.areas`. Install `requirements-vision.txt` for photo decoding. Embedded GPS or a map pin can suggest a nearby approved area. The resident checks the choice before filing. Missing GPS or ambiguous coordinates leave manual area selection available. MaRa discards photos and exact location values submitted to the lookup route. An optional `resident.photo_model` runs the existing local Ollama image classifier to suggest visible flooding, debris or drainage issues. For WhatsApp Flow photos viewed by an authorized reviewer, enable `whatsapp.photo_location_enabled` only after providing appropriate notice and obtaining permission. Photos received through WhatsApp often lack GPS metadata.

## Enable facility uploads in the Health dashboard

Add an entry under `facility_upload_profiles` for each approved reporting measure. Each entry requires a `source` pointing to a registered Health source, and a `profile` using the [aggregate profile fields](examples/coordination/health-profile.json) plus `care_setting` and `measure_type`. The approved Health source must allow the profile's `area`.

In OpenEMR's weekly report, preview the aggregate and select **Download FHIR summary**. Health and Admin reviewers can choose the matching profile under **Facility report** in MaRa, select the downloaded FHIR R4 summary `MeasureReport`, and enter the same reporting and expected site counts. The sample MaRa and OpenEMR profiles match. The file must use the approved measure URL, a completed Monday–Sunday UTC week and a release timestamp. The hub suppresses small counts before persistence, records the uploading reviewer and returns the existing receipt for an identical retry. Reviewers verify the release through the Health queue. Use one transfer path per facility release. Use OpenEMR for clinical records and OCR.

## Enable WhatsApp community intake

Configure a Meta WhatsApp Cloud API app and a reporting number. In a local copy of the hub configuration, add a dedicated community source with its own `token_env` and approved coarse `allowed_areas`. Add the following top-level block, substituting that source name and the Meta **phone number ID** from the dashboard.

```json
"whatsapp": {
  "source": "whatsapp-community",
  "phone_number_id": "123456",
  "app_secret_env": "MARA_META_APP_SECRET",
  "verify_token_env": "MARA_META_VERIFY_TOKEN"
}
```

Set the app secret, a generated verification token and the source token through the host's secret configuration. Route only `/api/webhooks/whatsapp` over public HTTPS to the hub and keep the review workspace private. Omit query strings and bodies from webhook logs, including reverse-proxy access logs, because Meta sends the verification token in the handshake query. The Uvicorn webhook listener can use `--no-access-log`. In the Meta dashboard, register that callback URL, enter the matching verification token, subscribe to `messages`, and send a fictional report with the test number.

The `/resident` reporting form opens a WhatsApp draft for areas allowed by the configured webhook source. Residents can also save the reporting number in WhatsApp and send `example-district | clogged drain` or `example-district | wildfire` directly. Send one observation per message and use a published reporting area code. The Vulnerability queue shows incoming records as pending and labels the channel. MaRa retains the controlled topic, coarse area, rounded time and a deduplication alias. Sender numbers and raw message text stay outside the hub database. Personal health profiles open only through `/resident` in the resident's browser. The WhatsApp webhook has no profile access or account linking.

For a structured hazard report, import [the hazard Flow example](examples/coordination/flows/chia-hazard-report.flow.json) into WhatsApp Manager, replace its sample area options with your approved codes and display names, and set `whatsapp.hazard_flows_enabled` to true. Use a Meta test number to preview the Flow and verify the signed reply in the Vulnerability queue before publishing it. Deliver the published Flow through an interactive Flow message or approved template. The click-to-chat report works with text as soon as the callback and reporting number are configured. [Meta WhatsApp Cloud API documentation](https://developers.facebook.com/docs/whatsapp/cloud-api/)

For the optional inbound `MENU`, `PROFILE` and published Flow launch commands, configure the [WhatsApp handoff](WHATSAPP_HANDOFF.md). The handoff is disabled by default.

## Agent and human review

1. Verify or reject each source record and record why. A valid API token, signature, or template does not validate the underlying fact.
2. Create an area and hazard brief. The snapshot includes matching verified evidence, plus verified local health and communications context. Expired evidence and pending observations remain visible to reviewers and outside the draft snapshot.
3. Retrieval limits procedure excerpts to the configured jurisdiction, hazard and time of use. Include an authoritative issuer, source reference, version and effective period in any authorized policy pack. The sample pack does not claim compliance with an agency SOP. For standards planning, consult [ODPM's public response framework](https://odpm.gov.tt/about-us/), the [CDEMA Regional Response Mechanism](https://www.cdema.org/rrm/) and the [OASIS Common Alerting Protocol](https://docs.oasis-open.org/emergency/cap/v1.2/CAP-v1.2-os.html) with local owners.
4. Optionally compare resources by entering site access, power, backhaul, staffing and compatibility conditions with evidence references. The feasibility check is deterministic. Explicit blockers and unknowns are reported. Operators decide priorities and allocations.
5. Approve or reject the brief and retain a note. The immutable draft snapshot records evidence, procedures and the drafting method. A brief with expired or withdrawn evidence cannot be approved for current planning.

The example configuration uses Qwen3-4B through an optional local runtime and falls back to rules. Configure the `model` field for a suitable model already installed on a local Ollama server at `127.0.0.1:11434`. Check that model’s license before distribution. Set the model to null for rules only. The adapter uses a constrained response with allowed actions and evidence/procedure IDs, rejects unknown references, and falls back to rules on model failure. Free-text inputs and model rationales still need review. The model has no tools, credentials, approval access, or network publisher. [Ollama structured output API](https://docs.ollama.com/capabilities/structured-outputs)

Review decisions and correction notes are recorded for evaluation. There is no automatic retraining or fine-tuning. Start with versioned policy retrieval, prompts and independently written synthetic evaluations. A later fine-tuning project needs an approved dataset, redaction, explicit permissions and comparisons against the rules baseline. Do not reuse provider or health data to train a model by default.

For local model installation and an opt-in runtime test, see [LOCAL_QWEN.md](LOCAL_QWEN.md).

To use the OpenAI API for planning drafts, set `model_provider` to `openai`, set `model` to an available model supporting Structured Outputs, and provide `MARA_OPENAI_API_KEY` via the hub host's secret store. Keep `privacy_model_enabled` off for this provider. Cloud planning sends temporary evidence aliases, controlled observations, weather values, released aggregate health context and evaluated resource constraints. Photos, exact coordinates, free text, reviewer identifiers and internal procedures stay outside that request. Select authorized inputs and account settings before activating the provider. An unavailable model or rejected response falls back to rules. OpenAI may bill API usage separately. [OpenAI Structured Outputs](https://platform.openai.com/docs/guides/structured-outputs)

See [SYNDROMIC_SURVEILLANCE.md](SYNDROMIC_SURVEILLANCE.md) for the data-quality checks, exercise-only threshold logic and health export contracts.

## Verification scope

Run `python -m pytest -q`. Unit and integration tests cover source roles, deduplication, small counts, separate verification and planning approval, forecast normalization, radio ID and time semantics, scoped procedure retrieval, resource blockers, and rejecting fabricated model references. The deployed model, live health and WhatsApp feeds, operational authorization, and hardware remain separate validation tasks.

The combined overview is admin-only. Scoped sign-ins open their Climate, Community, or Health dashboard. Climate compares verified rainfall pairs and links to the Met Service for official alerts. Health charts a single comparable clinic aggregate series and shows reporting coverage. Community reviewers and admins can record a responsible team for a current report. This assignment records ownership for follow-up and does not verify the report or notify the team.


## Weather station credentials

Keep provider credentials in the weather connector's host secret store or service environment. For a personal installation that needs a credentials file, keep it outside the checkout in a directory accessible only to the service owner. Use owner-only permissions on Unix and an equivalent restricted file ACL on Windows. Store station IDs or MAC addresses in a separate private connector configuration and map them to reporting area codes. Use the area codes and public display names in the hub.

The weather connector uses the provider credential server-side and submits only approved normalized readings using its own MaRa source token. The browser loads reviewed data through the MaRa API. Before connecting a live feed, agree which measurements, update intervals, station labels and approximate locations may be visible to each reviewer role. Log errors without provider URLs containing tokens or other identifying information. Revoke and replace any credential accidentally committed to Git.

## CHIA WhatsApp Flow pilot

Import each JSON in [the Flow examples](examples/coordination/flows) into its own draft in WhatsApp Manager. The three symptom check-ins combine single-choice questions with a symptom checklist. Select **No symptoms** or **Prefer not to answer** alone, then select **Does not apply** or **Prefer not to answer** for onset and impact. The hazard form collects a pilot area, public location type, observation time band and optional PhotoPicker submission. The selected reporting area identifies a coarse location. A GPS pin is outside these Flow forms.

Set the existing WhatsApp configuration field `flows_pilot_enabled` to true for a fictional-data pilot. The registered WhatsApp source must allow the area codes used in the forms. Subscribe the app to `messages`. The existing signed callback accepts interactive `nfm_reply` in addition to text. MaRa retains the coded answers, drops the sender and Flow token and deduplicates the Meta message ID with a keyed alias. Health and admin accounts see aggregates for completed local days after a delivery buffer. Totals below 11 and symptom cells where either side is below 11 are withheld. These counts are voluntary reports. They remain separate from clinical encounter data.

Set `media_token_env` to the name of a host secret containing a fresh Meta access token authorized to read media for this WhatsApp number if you want Community reviewers to open photos. MaRa retains the opaque Meta media ID. It fetches JPEG or PNG content on demand through Meta for authorized Community and admin reviewers. The photo stays outside the database and the classifier. An unavailable or expired attachment leaves the coded hazard report available.

Copy and adapt [the example activation rules](examples/coordination/flows/activation-rules.example.json) under the hub configuration key `chia_activation_rules`. These illustrative values are for exercises. Each rule chooses a registered source, area, forecast or observation, exact reporting window where applicable, and review threshold. The default look-back and forecast horizon are three hours. The rule evaluates only fresh records from the selected feed and withholds results for implausible values or a newer unverified revision. Ingest verified air temperature in °C, interval rainfall in mm, or PM2.5 in µg/m³ with its averaging interval. A configured rule marks the matching questionnaire ready for Climate review. Meta Flow IDs, approved invitation templates and recipient enrollment are deployment inputs for a future sender. Threshold evaluations do not send messages.

Preview each Flow in Meta before publishing. Verify an end-to-end fictional submission with a Meta test number once the HTTPS callback is registered. The questionnaire reports symptoms and exposure context. The responses cannot establish a diagnosis or attribute a symptom to weather.

See [starter datasets and connector commands](DATA_SOURCES.md) for Open-Meteo CAMS PM2.5 and CHIRPS historical rainfall. The Climate dashboard shows the CHIRPS archive separately from current forecast evidence.
