# Data quality and exercise syndromic screening

This feature supports **aggregate symptom reporting**. Counts represent reported symptom encounters under a listed case definition and cohort version. They do not establish a diagnosis, an outbreak or the cause of a change. Authorized data owners configure the cohort, purpose, release policy and source before opening a reporting channel.

## Weather quality

The area view reports future source timestamps, unknown rainfall intervals, values outside broad exercise plausibility bands, conflicting revisions and disagreement between comparable forecasts. Current weather checks use unexpired records. Expired health records can still be consulted for the historical baseline. A comparison requires matching area, metric, forecast/observation type, UTC validity time, and rainfall accumulation interval. It uses the latest issue per registered source. If that issue has conflicting values, the source is flagged and excluded from the cross-feed comparison. The illustrative disagreement tolerances are 3 °C for temperature and 10 mm for hourly rainfall. The planning brief exposes weather quality issues and withholds future, implausible, conflicting-revision or unknown-interval records from its evidence pool. Comparable feeds that disagree remain visible for separate review. Neither agreement nor an absence of flags establishes accuracy. Two sources may reuse the same underlying model.

Before operational verification, record the geospatial meaning of the area, units, issue and valid times, source authority, model/version or station, accumulation interval, and dependence on other providers. Verify accuracy against quality-controlled observations using matching spatial and temporal support. Compare bias and error on held-out periods including severe events. The prototype does not estimate local forecast accuracy or issue weather warnings. [WMO guidance on weather forecast verification](https://community.wmo.int/en/activity-areas/verification)

## Symptom threshold analysis

- Define an approved symptom indicator, case-definition version, eligible-encounter denominator, expected reporting sites and cohort version before running a rule. Use the rate only within the same source, area, definition and cohort. A cohort change requires a new version. The ISO week uses UTC for this exercise.
- Use the latest closed week and the immediately preceding configured weeks. All must have an unambiguous verified report, available count and denominator, and complete enough reporting for the rule. Expired current reports block screening. Reviewers can verify older closed health weeks for the historical baseline after their current-use window ends. The planning assistant still excludes expired evidence.
- A missing, suppressed, pending, expired or ambiguously revised current week does not become a zero or an all-clear. Resolve conflicting submissions by withdrawing the superseded record and verifying the accepted correction. Changes must remain in the audit record.
- Compute cases per 1,000 eligible encounters and compare against the larger of the exercise rate floor or the historical median times the configured multiplier. The fictional example uses a four-week baseline, minimum site coverage of 80%, a floor of 30 per 1,000 and a 1.5× median multiplier. The result is **review signal**, **below exercise threshold**, or **insufficient data**. These figures are demonstrations, not recommended thresholds.
- A reviewer should investigate recording changes, denominator and catchment shifts, school or clinic closures, seasonality, duplicates and reporting delay. Compare exercise signals to analyst-verified outcomes in held-out weeks. Measure missed signals, false review burden, lead time and equity effects before considering broader use. Established outbreak models such as WHO dengue EWARS are separate epidemiological tools with their own data requirements. [WHO dengue EWARS](https://www.who.int/publications/i/item/9789241514354)

The private dashboard area lookup calls `GET /api/surveillance/{area}`. It shows threshold criteria, evidence IDs and the reason screening was withheld. The weather review uses up to 150 current weather records. Calibration uses the latest compatible pre-event forecast and observation when each side has an unambiguous source and verified revision. The displayed difference is forecast minus observation. The separate health history cap fails closed when exceeded. The screening endpoint has no alert sender, patient intake, or automated agent escalation.

## Integration contracts

Both adapters run at the health data custodian or against a custodian-approved **aggregate-only HTTPS** endpoint. Authentication is supplied through an environment variable. This code does not query patient charts or execute arbitrary AQL. Source releases below the profile minimum become a suppressed state before submission. The count and encounter denominator are both omitted. These guards do not replace an approved disclosure-control policy.

- **OpenEMR / FHIR R4:** Use a local, approved summary measure workflow to export a complete, unstratified `MeasureReport`. The exercise adapter requires the registered measure canonical URL, one group with a numerator and denominator, a date, and inclusive Monday and Sunday period boundaries at date precision. Supply reporting and expected site counts separately. The adapter rejects subject references, contained and evaluated resources, reporter references and stratification. OpenEMR FHIR support alone does not mean its instance produces this measure or exposes a specific aggregate endpoint. [OpenEMR FHIR](https://github.com/openemr/openemr/blob/master/FHIR_README.md) · [FHIR R4 MeasureReport](https://hl7.org/fhir/R4/measurereport.html)
- **openEHR:** Use a stored, custodian-approved aggregate AQL query or its released results. Return exactly the named columns `reporting_period`, `issued_at`, `count`, `encounters`, `reporting_sites` and `expected_sites`. The adapter rejects extra columns such as an EHR or patient ID. It does not assume an off-the-shelf AQL exists for a specific template. [openEHR AQL specification](https://specifications.openehr.org/releases/QUERY/latest/AQL.html)

```sh
python -m mara.hub.connectors --hub http://127.0.0.1:3000 \
  --source health-example --token-env MARA_HEALTH_TOKEN \
  health-export report.json --format fhir \
  --profile examples/coordination/health-profile.json --reporting-sites 4 --expected-sites 5

python -m mara.hub.connectors --hub http://127.0.0.1:3000 \
  --source health-example --token-env MARA_HEALTH_TOKEN \
  health-export https://aggregate-endpoint.example.invalid/weekly-export --format openehr \
  --profile examples/coordination/health-profile.json --export-token-env HEALTH_EXPORT_BEARER
```

Use reliable source-specific release profiles and an operator-managed schedule. Health and forecast data may be reviewed together as context in the coordination hub. This feature does not let Qwen invent thresholds, reset missing counts, diagnose illness, or turn a review signal into a public warning.

## OpenEMR reporting module

The [MaRa Weekly Health Report module](integrations/openemr/oe-module-mara-health/README.md) lets authorized OpenEMR reporting staff enter approved weekly totals, apply source-side suppression, and preview or transfer the release. It supports direct Health intake, an offline MaRa JSON file, and FHIR R4 summary export. Each path uses the existing Health reviewer workflow.

## Facility and community reporting

The OpenEMR module can submit authorized hospital and health centre totals for symptoms, emergency visits, admissions, and immunization encounters. Facility profiles can map a clinical encounter measure to a community survey topic. The Health dashboard shows verified facility releases and privacy-screened community responses side by side for the same UTC week, area, and topic. The numbers describe different populations and measures. Source identifiers, case definitions and cohort versions stay visible.

The [health Flows](examples/coordination/flows) are distinct from the exercise flows. Before publishing, substitute locally approved area choice IDs and labels and use the approved purpose wording for your deployment. Enable `health_flows_enabled` in the WhatsApp configuration and list those same IDs under `health_flow_areas` after the health authority approves that channel. The signed webhook accepts responses for the enabled form, area and consent choice. Rules with `"mode": "health"` can select an operational questionnaire for review. Existing exercise rules still use the pilot forms. The app links neither clinical records nor health check-ins by person and sends no outbound invitations from this workflow.
