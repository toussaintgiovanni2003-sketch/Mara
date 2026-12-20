# Stage 1 development log

## Completed

- Inspected the initial `main` commit (`05944a0`) and implemented the Python 3.11, FastAPI and SQLite prototype on a review branch.
- Built a responsive interface for Safe, Need Help and SOS with persistent messages and recent report history.
- Added data validation, cursor pagination, a GitHub Actions test workflow and contributor documentation.

## Technical decisions

- The server stores data in SQLite and serves the UI from the same origin. The UI confirms a successful database write and explicitly describes practice mode.
- The API keeps data validation and SQLite persistence in separate modules. Future offline, transport and analysis work has documented integration points.
- The repository had no license. This change proposes MIT for maintainer review and records third-party licenses.

## Verification

- Python 3.11.18, fresh dependency installation, and `python -m pytest -q` passed all 15 tests.
- Headless Chromium checked widths of 320, 390, 768 and 1440 pixels without horizontal overflow. A synthetic SOS submission appeared in history after reload and markup in the message displayed as plain text.
- The private Cloud preview responded on port 3000 with the check-in interface.
- An isolated phone-sized browser session saved a synthetic Safe report and saw it after reload. An isolated desktop session saw that report after refresh, saved a synthetic Need Help report, and the phone-sized session saw the second report after refresh. Both sessions used the same MaRa server. Physical devices and offline synchronization still need separate validation.
- The Stage 1 pull request opened successfully and its initial GitHub Actions test run passed.

## Outstanding and next steps

- Review the license proposal and Stage 1 pull request.
- Review Stage 1 before starting the next stage. Prioritize household access and offline deduplication before wider trials.

# Stage 2 development log

## Completed

- Added a browser outbox and cached app shell. A queued report stays in the originating browser until SQLite confirms it or the user discards it.
- Added transactional migration and UUID-based retry deduplication while retaining support for existing reports and API callers.
- Added an advisory Naive Bayes text classifier with five categories, abstention for weak matches, a model version and a server-side disable switch. Training examples are synthetic.

## Verification

- All 19 API and model tests passed on Python 3.11, including concurrent replay, conflict rejection and migration from Stage 1.
- Headless Chromium reopened the app offline, saved a fictional check-in, and retained it across reload. Reconnection synced one record. A replay returned the original ID and a second session saw the same report with its Supplies suggestion.
- The browser test surfaced a premature sync attempt under simulated offline mode. The outbox now waits when the browser reports it is offline and retries on reconnection.

## Outstanding

- Test on physical devices and additional browsers. Browser storage retention and private preview sign-in affect demo access.
- Review Stage 1 and Stage 2 pull requests. Add household isolation before wider testing.
- Classification has regression checks but no measured accuracy on an independent evaluation dataset. Meshtastic and incident clustering remain future work.

# Transport Phase 1 development log

- Split transport, membership, bench validation, physical-device testing and AI evaluation into five phases with explicit exit conditions in TRANSPORT_PLAN.md.
- Implemented a synthetic two-peer simulator with separate SQLite databases, serialized envelopes, idempotent inbox writes and recoverable device and human receipts.
- All 24 Python tests passed. The simulator showed local save, unchanged sender evidence after receipt loss, recipient storage following replay, and human acknowledgement following restart.
- The simulated endpoint identity is trusted input from the harness. Household authentication, cryptographic receipt verification and independent radio delivery are pending. The browser demo continues to use Stage 2 server sync.

# Transport Phase 2 and Android practice build

- Implemented a simulator-only household trust boundary using manually verified Ed25519 public-key fingerprints, a persistent device allowlist, signed packets and local revocation. Packets bind the household ID to the signature.
- Added an Android 8.0+ native practice app with local SQLite, Safe / Need Help / SOS, and on-device advisory inference using exported counts from the Python model. The package requests no network, location or radio permissions.
- Added a reproducible APK build procedure and an Android UI design prompt centered on the household roster and confirmed evidence.
- All 28 Python tests passed, including signature tampering, cross-household rejection, and persistent revocation. Built the debug APK with Android SDK tools 35.0.0 and verified APK signing, alignment, manifest, and the packaged model asset.
- Physical installation, browser/API household isolation, automatic roster distribution, payload confidentiality, and radio integration remain pending. The APK demo is local to one phone.

# Transport Phase 3 bench preparation

- Added an optional Meshtastic serial adapter with a 200-byte directed, signed frame, explicit receipt replay, and an operator-run drill CLI. The web and Android practice apps remain independent of the GPL-3.0 Meshtastic SDK.
- All 31 Python tests passed. A fake radio link verified storage, duplicate handling, separate human evidence, expiry, signature failure, route filtering and the UTF-8 size boundary.
- Installed the pinned SDK 2.7.11 locally and checked its serial/send signatures, application port, payload constant and decoded packet fields with a synthetic protobuf.
- No USB Meshtastic radios were attached. Physical airtime, firmware behavior, and phone integration remain unverified. RADIO_BENCH.md documents the two-radio drill.

# Community handoff beta

- Reviewed the supplied June 2017 consultation draft and checked current public evidence on ODPM, TEMA, the CDEMA RRM, HF training, the Beryl response and Puerto Rico LoRa research.
- Added a local CLI that combines the existing synthetic classifier and explicit reporting rules with a versioned exercise playbook. It preserves source entries, flags a stale observation and an unclear SOS for review, and generates draft checklists without publishing or sending messages.
- The three-site scenario processed seven entries into six drafts. Automated coverage includes duplicate and conflicting IDs, stale and future timestamps, invalid live mode, and provenance.
- Prepared a synthetic competition video. Agency SOP validation, an independent AI benchmark, a physical-radio trial and partner adoption remain pending.

# RESILIENT-TT submission refinement

- Compared community flood handoffs with distinct drought and water, coastal adaptation and environmental-health opportunities using public Caribbean sources. Framed new workflow gaps as hypotheses.
- Added a self-contained exercise dashboard for recent, stale, unverified and missing site updates. Review cards retain source reports, classification provenance and playbook version.
- The competition fixture now distinguishes an expected site where no report arrived from another site with an old report. The full drill remains synthetic.
- All 37 tests passed. Chromium verified responsive layout at 320, 390 and 1440 pixels, expandable evidence on a replay, separate missing and stale roster states, and no external requests from the HTML screen.

# Coordination hub infrastructure

- Added an independent receiver API and dashboard for registered weather, aggregate health and community sources, with authenticated source and reviewer roles, idempotency, and SQLite audit history.
- Added Open-Meteo normalization, generic normalized JSON and HTTPS ingestion, and a USB receiver adapter for signed MaRa check-ins.
- Added effective-date and jurisdiction-filtered procedure retrieval, rules fallback, optional local model drafts with reference validation, deterministic resource feasibility checks, and separate evidence and planning reviews.
- Checked Open-Meteo's public response schema without storing live inputs. The examples and verification inputs remain fictional. No managed model, provider gateway, health integration, warning sender, or real radio traffic was used.
- Final verification passed 47 Python tests and the JavaScript syntax check. Chromium verified reviewer access, the three-source briefing and planning approval, and responsive layouts at 320, 390 and 1440 pixels.

# Private community intake and source watches

- Added one-way projection of CHIA community prose and allowed-area enforcement before SQLite writes. Scoped HMAC aliases and replay fingerprints preserve idempotency without retaining source identifiers or arbitrary prose.
- The signed Meshtastic receive path now verifies the frame before minimizing and persisting it. A legacy receiver inbox needs a new dedicated database. Pre-filter hub snapshots are excluded from the operator and inference paths.
- Added deterministic source freshness watches and documented one optional local Qwen3-4B runtime for constrained planning and explicitly enabled privacy-risk flags. No raw-text model inspection is enabled in the sample.
- All 52 tests passed. Browser and SQLite checks verified synthetic identifier removal, source watches and responsive presentation. Actual Qwen inference, physical radios and live provider integrations remain pending. No paid usage or purchases incurred.

# Local Qwen3-4B runtime

- Started the verified Ollama 0.40.21 runtime on Cloud localhost with cloud features disabled and tested the official Qwen3-4B Q4_K_M model artifacts.
- Added authenticated installed/unavailable status and bounded evidence and procedure aliases. Each draft task identifies whether Qwen or rules produced it. Rules-based cross-source checks remain visible when the model drafts only one task.
- The first live pass produced a valid cited planning suggestion. It misclassified a fictional email as a general identifier; deterministic contact handling continued to cover it. Clarified the model label definitions and reran both opt-in tests.
- Final live smoke passed. On this CPU host the fictional planning case took 52.0 seconds, produced three cited tasks across rules and Qwen, and recorded a separate human approval. The privacy model returned the expected controlled contact-risk flag. Chromium verified the authenticated model status. The test did not estimate production accuracy, latency percentiles, or privacy recall.

# Weather quality and aggregate syndromic surveillance

- Added weather plausibility, validity, accumulation-window and cross-source disagreement checks. The planning brief excludes blocked weather inputs and reports unresolved flags.
- Added episode-independent exercise screening of verified closed-week aggregate symptom rates, with fixed cohort and definition versions, reporting coverage, denominator checks and evidence-linked thresholds.
- Added source-side adapters for an approved FHIR summary MeasureReport and an aggregate openEHR AQL result. Patient-level input is outside the contract. Small released counts are suppressed at the source and never enter the hub through these adapters.
- Corrected verification of expired health aggregates for the historical baseline while continuing to exclude them from current planning evidence.
- The default suite passed 67 tests. Chromium verified a fictional health review signal and disagreements between matched weather feeds. No health reporters, clinical feeds, or operational thresholds were connected.

# Reviewer dashboard

- Separated the dashboard into Overview, Evidence, Surveillance and Planning briefs. Added stream and review counts, source receipt status, filters, and linked evidence behind surveillance findings and planning recommendations.
- Added authenticated access to individual evidence records with the existing community privacy filter applied to the detail endpoint.
- The default suite passed 68 tests with two opt-in Ollama tests skipped. The JavaScript syntax and diff checks passed. Chromium verified navigation, filtering, review updates, evidence dialogs, and layouts at 320, 390 and 1300 pixels with fictional data.
- The dashboard records review inside the hub. Live feeds, physical radio acceptance, and agency approval of thresholds and procedures remain open.

# Climate resilience workspace

- Reworked the shared blue and green interface around a Trinidad and Tobago coverage map, climate and ground intake, an independent health inbox, data quality, and preparedness plans and warning drafts. The local Natural Earth coastline requires no tile service. Map pins use configured area centroids; no report coordinates or symptom counts appear on the map.
- Connected the existing OpenEMR-compatible FHIR aggregate and openEHR adapters to an independent health review queue. Source scopes can constrain permitted areas. Added evidence-linked calibration comparisons over compatible, verified forecast and observation pairs.
- Added compact text preparation after planning approval with a second check for expired or withdrawn evidence and conflicting weather in the brief. The draft requires separate agency authorization and manual handoff. No live OpenEMR installation, actual agency authority, or outbound mesh warning delivery was verified.
- All 70 default tests passed with two opt-in Ollama tests skipped. Headless Chromium verified all five views, the health layer, review signals, calibration, and draft generation and checked 320 px and 390 px layouts with fictional inputs.
- Next validate local thresholds and source procedures, evaluate Qwen's evidence-linked gap explanations against the rules baseline, and test outbound warnings with a separately authorized gateway.

# Reviewer accounts and WhatsApp community intake

- Added named climate, health and community reviewer accounts and retained the existing reviewer credential as admin. Access scopes are enforced for evidence, reviews, source status, map, data quality and planning. Cross-stream and legacy plans remain admin-visible. Weather warnings are available to climate and admin accounts.
- Separated community reports from local weather and added controlled drainage, road blockage and flooding topics. Added an optional Meta Cloud API text webhook with challenge and signature verification, a reporting-number and coarse-area allowlist, and replay-safe storage. Incoming messages supply an area code and an observation. Sender details and message bodies are excluded from storage, and incoming reports require human review.
- The default suite passed 72 tests and skipped two opt-in Ollama tests. Chromium verified the four sign-ins, visible review sections and sign-out at phone width. The tests used fictional webhook payloads. Activation still needs an authorized Meta number, app credentials and registered HTTPS callback.

# Local vision model for community hazards

- Added an optional single-image CLI and reusable local inference function. It decodes bounded still images, strips source metadata before inference, and validates a closed set of advisory hazard topics. It records no reports and writes no image files. Location and observation time remain separate inputs for a future resident confirmation flow.
- Ollama's generic Qwen3-VL 2B tag selected the thinking variant and used the entire short output budget without returning valid content. Switched to the explicit Qwen3-VL 2B Instruct tag and capped the input at 448 pixels on its longest edge for CPU testing.
- The standard suite passed 74 tests with two opt-in tests skipped. The new tests verify metadata removal, output schema enforcement and rejection of invalid inputs.
- Live CPU smoke with Ollama 0.40.21 and Qwen3-VL 2B Instruct returned valid structured output for all four synthetic illustrations in 53–64 seconds each. It matched flooding and road blockage. It returned road blockage for both the clogged-drain illustration and the scene with no clear hazard. Keep suggestions advisory and evaluate false positives and drainage recall on a larger fictional photo set before connecting resident uploads.

- Documented the next agent feature on the roadmap: combine photo and text evidence, confirm a public place match, and collect explicitly opted-in, reviewed training examples for versioned batch updates. Added personal-computer installation instructions. This documentation change does not add an upload endpoint, external map lookup, or training pipeline.

# Role-based dashboard redesign

- Applied the approved MaRa layouts to the combined admin, Climate, Community and Health dashboards. The combined view links the three streams with an AI coordinator diagram and shows a cited action from a pending cross-stream brief. Climate shows verified matched rainfall pairs and the warning-review entry point. Health shows comparable verified clinic aggregates and coverage. Community shows configured reporting areas and an incident queue with one selected report.
- The new coordination endpoint is admin-only. Existing source, evidence, map, quality and brief scopes remain in force. Community and admin reviewers can save a team assignment on a current community record. Assignment is audited, retry-safe and separate from verification or delivery. There is no external notification in this workflow.
- The dashboard reflects available sources. Live agency advisories are linked to the Met Service directly. Community corroboration, symptom check-ins, and assignment acknowledgement and clearance have no live feeds or workflow in this change.
- Verified 75 tests with two opt-in model tests skipped. Chromium checked the four dashboards, unauthorized bookmarked overview navigation and follow-up assignment at phone width using fictional data.

# OpenStreetMap dashboards and private weather configuration

- Replaced the static coastline with interactive OpenStreetMap tiles and vendored Leaflet 1.9.4. Preserved authorized area markers, links and attribution. The reporting list remains usable if tile requests fail.
- Verified real tiles, zoom, area popups, blocked-tile fallback, and scoped sign-ins with Chromium. The test used certificate-verified curl to fetch the live tiles because the Cloud Chromium session did not trust its network proxy certificate. No runtime trust changes were made. The standard suite passed 75 tests with two optional tests skipped.
- Documented external host secrets for provider keys and private device mappings. No provider keys or MAC addresses were collected or stored.

# CHIA WhatsApp Flow intake and questionnaire selection

- Added four versioned exercise Flow JSON examples for heat, rainfall/flood, air quality and community hazards. The symptom flows use radio buttons and a multiple-selection checklist. The hazard flow uses a coarse reporting area and public location type with a PhotoPicker.
- Added opt-in signed Flow reply ingestion. Hazard reports stay pending with a minimized photo reference available for optional, scoped retrieval. Symptom answers remain in a dedicated pilot table and release closed-day aggregates with small-cell suppression to health and admin reviewers.
- Configured source, metric, time window and threshold rules select questionnaires for review from verified temperature, rainfall and PM2.5 observations or forecasts. The pilot has no outbound message sender.
- Verified all four Flow payloads against the MaRa models, including navigation data. The signed webhook regression tested both symptom and hazard intake, replay, role checks, suppressed cells, and all three threshold selections. All 76 automated tests passed with two optional model tests skipped. Chromium passed the four dashboard and account checks. Meta editor validation, live message delivery and live media retrieval are pending.

# Trinidad and Tobago starter datasets

- Added Open-Meteo CAMS Global PM2.5 normalization with complete rolling 24-hour windows and explicit forecast provenance. Checked a live response at a public Trinidad sample point and produced three forecast records.
- Added operator-run CHIRPS v2.0 daily raster sampling with GDAL. Verified a public archived raster at the same sample point. Stored historical estimates in a distinct Climate archive and excluded them from current planning and questionnaire activation. No provider data files were committed.
- Documented provider terms and attribution, official-source limits, the national baseline assessment monitoring and information-sharing objective, and the next population and facility integrations.

## Starter dataset verification

- Ran the normal connector commands against an isolated hub and separate source credentials. Open-Meteo loaded six temperature/rainfall records, CAMS loaded three complete PM2.5 windows, and CHIRPS loaded one archived day. Immediate retries returned the same ten evidence IDs. Compared stored values with the provider forecast, independent decimal means, and the public CHIRPS 2024-07-01 raster. The Trinidad sample matched 21.2291107177734 mm. An independent Tobago sample matched 27.9711894989014 mm and a CHIRPS ocean no-data pixel was rejected.
- Fixed the weather history limit so expired or unrelated records cannot block a configured activation. Current quality checks exclude expired weather before the limit. Activation also rejects implausible readings and stale issue times. The CAMS example now matches the connector's forecast type and source.
- Kept PM2.5 averages at full precision before threshold comparisons and rejected malformed Open-Meteo timestamps, duplicate hours and boolean observations. Calibration uses the latest compatible pre-event forecast and verified gauge record from unambiguous sources in the same area.
- All 82 default tests passed with two optional model tests skipped. Headless Chromium confirmed live OpenStreetMap tiles, Climate archive and attribution, questionnaire review, and Health role isolation at phone width. Upstream data was checked in the isolated test environment. Live provider scheduling and outbound questionnaire delivery remain deployment work.

## OpenEMR weekly health reporting module

- Added an OpenEMR custom module for staff-entered weekly aggregate totals. The report uses the OpenEMR clinical-reporting ACL and CSRF check. It supports release preview, normalized JSON download, a FHIR R4 summary for releasable totals, and optional authenticated transfer to the MaRa Health source.
- Validates closed UTC ISO weeks, release dates, coverage and integer denominators. Suppressed releases omit both encounter totals and remain stable across retries. The module uses an operator-selected reporting profile and does not query patient charts.
- Verified the module's PHP 8.4 syntax and boundary checks. Chromium tested the real reporting page with an OpenEMR ACL and CSRF stand-in, sending fictional totals into the real MaRa API and checking role isolation, reuse of the receipt on retry, file download and mobile layout. The downloaded FHIR resource passed MaRa's existing normalizer.
- Matched the module conventions to OpenEMR 7.0.3 upstream source. A full OpenEMR installation and clinical data agreement remain pending.

## Facility reporting, community symptom context and local OCR

- Extended OpenEMR reporting profiles for hospital and health centre summaries covering symptom encounters, emergency visits, admissions, and immunization encounters. Added a bounded FHIR MeasureReport upload page with the clinical ACL, CSRF, source-side suppression and MaRa submission. File imports and form releases use the same normalized record builder.
- Added operational CHIA heat, rainfall and air-quality Flows with a consent field and a dedicated mode for approved reporting areas. MaRa aligns releasable WhatsApp totals and verified clinical measures by coarse area, topic and closed UTC week. The former exercise flows remain separate. The comparison keeps each clinical release and the community denominator distinct.
- Added local OpenEMR OCR for immunization cards and scanned clinical records. The authorized review page surfaces draft text and unambiguous labeled fields. The scan and draft are not sent to MaRa. Staff check the source and file information through their clinical process.
- All 83 Python tests passed with two optional skips, and the PHP reporting and OCR field assertions passed. Verified actual Tesseract extraction from synthetic PNG and JPEG images, hospital FHIR multipart intake to a real isolated MaRa API with access-control stubs, and CHIA signed survey intake with a verified facility release. Full OpenEMR installation, live facility reporting access and Meta publication remain deployment checks.

## Resident portal, vulnerability review and facility releases

- Added a mobile resident portal for voluntary WhatsApp symptom and hazard reporting, optional web reporting and official weather links. Resident health profiles use browser-local encryption with password-based locking, password changes and deletion. Profiles stay in the browser and are independent of reporting.
- Separated Weather, Health and Vulnerability in the reviewer UI. Added water interruption, wildfire, landslide, extreme heat impact and coastal erosion alongside blocked drains, flooding and road blockages. Web and signed WhatsApp intake use controlled topics. Agency links suggest WASA, the Fire Service or the relevant Disaster Management Unit, with area-specific overrides for agencies such as TEMA. Reviewers handle referrals manually.
- Added role-scoped facility upload through approved unstratified FHIR profiles. Closed-week validation, coverage and suppression run before an upload enters the Health review queue. Identical retries reuse the original receipt and uploader provenance.
- All 112 Python tests passed with two optional model tests skipped. Chromium verified the resident portal at phone width, WhatsApp report prefills, WASA and TEMA referrals, web intake, vulnerability filtering, facility upload and the pending Health record. Profile lock, unlock, edit, password change and deletion were checked with synthetic data.
- Deployment still requires the approved WhatsApp callback and published Flows, authorized reporting profiles for live facility data, and agreement with agencies on how to handle referrals.

## ATLAS interface and community reporting channels

- Applied the ATLAS navy, teal and white palette to the resident portal, private hub and OpenEMR facility screens. Shortened labels and surfaced the facility upload directly in Health.
- Restricted WhatsApp report links to configured reporting areas. Signed text and authorized hazard Flow replies appear in the Vulnerability queue by channel. Personal health profiles stay encrypted in the resident's browser. WhatsApp has no profile access or account linking.
- Added the Meshtastic text report gateway with a dedicated secondary channel, enrolled nodes, approved reporting areas, keyed replay detection and a local queue for hub outages. It forwards coarse reports for human review. The portal can prepare the same report text for Meshtastic and WhatsApp.
- Verified the actual OpenEMR PHP module's FHIR R4 export through the Health upload using the bundled matching profile. Verified 136 Python tests and both OpenEMR PHP checks with two optional model tests skipped. Chromium checked the phone layout, channel filters, OpenStreetMap tiles, official referrals and pending facility intake with synthetic data.
- Live deployment requires a Meta reporting callback and published Flows for structured submissions. The Meshtastic gateway needs a two-radio field check and any relays, backup power and authorized radio settings required for the coverage area.

## WhatsApp resident handoff

- Added optional replies to signed inbound `MENU`, `PROFILE`, `HAZARD`, `HEAT`, `RAIN` and `AIR` commands. Profile and hazard links open the intended mobile website sections. Published Flow IDs can be assigned through configuration once their intake modes are enabled.
- Replies use the signed event's recipient only in memory. A short-lived keyed claim prevents duplicate sends across retries and restarts, and provider failures do not roll back saved reports. Replies are disabled by default.
- Verified 139 Python tests with two optional model tests skipped. Synthetic webhook tests checked both recipient formats, links, Flow launch payloads, duplicate delivery and provider failure. Chromium checked direct links at phone width. Live Meta activation still requires the published Flow IDs, public resident URL, staffed contact and host secrets. See [WhatsApp handoff](WHATSAPP_HANDOFF.md).

## Public climate map, reviewer sign-in and photo-assisted analysis

- Added a public OpenStreetMap landing page with coarse, explicitly configured vulnerability assessments and synthetic exercise labels. The public API excludes reviewed reports and private source locations. Username and password sign-in issues an eight-hour session and routes each reviewer to their existing role. Existing service and reviewer API clients keep bearer access.
- Added opt-in reporting-area suggestions from photo GPS or a map pin, with manual confirmation and an optional local visible-hazard classifier. The lookup returns a coarse area and discards exact coordinates and image bytes. Authorized WhatsApp photo review can optionally show a GPS suggestion. Missing or ambiguous location metadata stays unknown.
- Added role-scoped terrain measurements and cited flood susceptibility context. The optional GDAL sampler measured synthetic elevation and slope and rejected no-data. Area context is attached to relevant new planning briefs.
- Added an optional OpenAI Responses provider for structured planning. It receives allowlisted evidence and falls back to rules on failure. OpenAI requests were mocked. Live activation requires an approved model and server-side API key.
- Verified 176 Python tests with two optional model tests skipped. Chromium checked the public map, mobile layout, invalid sign-in, all four role routes, terrain detail and a synthetic photo GPS lookup. Public ratings and terrain examples require approved replacements before a live pilot.

## Community checks and full demo runner

- Added three map-linked resident checks for rain and drainage, extreme heat, and waste pollution. Residents can answer a preparedness question, mark the activity complete and optionally prefill a report. Progress stays in the browser and does not depend on report submission.
- Added the controlled waste dumping topic for web, WhatsApp text and Flows, and Meshtastic. The Vulnerability queue shows the Environmental Management Authority referral and keeps reports pending for review. Updated WhatsApp forms require publication in Meta before the choice appears in live chat.
- Added a localhost demo runner with a fresh synthetic database, example reporting areas, temporary reviewer accounts and a rules-based planning brief. Added the hosted demo readiness checklist and the two-phone walkthrough.
- Verified 183 Python tests with two optional model tests skipped. Chromium checked the public map handoff, wrong and right answers, browser-local completion, and an explicit fictional waste report entering pending review. Hosted phone testing and live WhatsApp, OpenAI and Meshtastic verification remain deployment tasks.
