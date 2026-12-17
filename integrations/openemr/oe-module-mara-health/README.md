# MaRa Weekly Health Report for OpenEMR

This custom module gives OpenEMR reporting staff a form for preparing a **weekly aggregate symptom report**. It uses totals that staff have already compiled under an approved measure and cohort. The form covers reporting period, release time, symptom encounters, eligible encounters, and reporting-site coverage. It sends a summary to MaRa for Health review or exports a file for later import. No patient database access is required.

## Install in OpenEMR

The custom module structure and entry points follow OpenEMR 7.0.3. Use PHP 8.1 or later. Test the module on your staging installation before opening it to reporting staff.

1. Copy the complete `oe-module-mara-health` directory into `interface/modules/custom_modules/` in OpenEMR. Keep the directory name.
2. In OpenEMR, open **Modules → Manage Modules**, register **MaRa Weekly Health Report**, and install and enable it.
3. Reload the menu and open **Reports → MaRa Weekly Health Report**. The menu and page use OpenEMR's clinical reporting ACL, `patients/med`. Report actions also check the OpenEMR session's CSRF token.
4. Leave `MARA_OPENEMR_PROFILE` unset to use the supplied fictional exercise profile. For an approved integration, set it to the absolute path of a custodian-approved JSON profile, kept outside the web root. The area, measure, definition, cohort, minimum release size and validity period come from this file.

## Transfer a report

Use one transfer path for each weekly release. Keep the release timestamp and answers the same when retrying a direct or normalized submission. A correction with changed data yields a separate MaRa record for a reviewer to resolve.

| Action | What it does |
| --- | --- |
| **Preview release** | Checks the closed ISO week in UTC, the release timestamp, totals and reporting coverage. The preview shows the release status and includes encounter totals only when releasable. |
| **Send to MaRa** | Sends one normalized Health record over HTTPS or to a same-host loopback HTTP address. MaRa returns an evidence ID and queues a new report for Health review. |
| **Download MaRa JSON** | Downloads a normalized JSON array for the existing `json` connector. This path supports reported, suppressed and missing releases. |
| **Download FHIR summary** | Downloads one FHIR R4 summary MeasureReport when the reporting profile names a canonical measure. In MaRa's Health dashboard, select the matching approved profile, upload this file and enter the same site counts. The `health-export --format fhir` connector also accepts this file and site counts. Use MaRa JSON to transfer missing or suppressed returns. |

Configure direct submission in the **OpenEMR web server or PHP worker environment**. Set `MARA_OPENEMR_HUB` to the MaRa origin, `MARA_OPENEMR_SOURCE` to the registered Health source name, and `MARA_OPENEMR_SOURCE_TOKEN` in the host secret store. Enable PHP's HTTP stream wrapper (`allow_url_fopen`) for direct submission. The module keeps TLS verification enabled and declines redirects. Without those settings, staff can preview and download reports.

Use an authorized aggregate release profile. The example suppresses counts below 11 at the source and removes both encounter totals. The submitted payload contains no patient identifier, clinical note or individual chart. MaRa's existing Health queue still separates community questionnaire responses from clinic reports.

For a fictional first run, select the previous closed UTC week, enter **18** symptom encounters and **120** eligible encounters with **4** of **5** sites reporting, and preview. Try **7** symptom encounters to verify suppression. [OpenEMR module conventions](https://github.com/openemr/oe-module-custom-skeleton) · [FHIR R4 MeasureReport](https://hl7.org/fhir/R4/measurereport.html)

## Hospital and health centre reporting

Set `care_setting` to `hospital` or `health_center` in each facility profile. Choose `measure_type` from `symptom_encounters`, `emergency_visits`, `admissions`, and `immunizations`. For immunizations, use encounters with at least one administered dose as the numerator and eligible encounters as the denominator. A dose inventory needs a different measure. Use distinct source tokens and cohort codes for facility releases.

Open **Import a facility FHIR report** to load a completed, unstratified MeasureReport from a hospital, health centre or authorized reporting service. The upload accepts one compact aggregate summary for the configured canonical measure, up to 32 KiB. Provide site coverage, preview the release, and select the file again to send it. Reports should contain the approved measure, inclusive Monday and Sunday dates, date of release, and one integer numerator and denominator. An authorized aggregate endpoint can also be imported on a schedule with MaRa's existing `health-export` connector.

Set `survey_context` to `heat`, `rainfall`, or `air_quality` for an approved clinical encounter measure relevant to a community questionnaire. MaRa Health reviewers can then compare verified facility releases and releasable WhatsApp responses for the same area and UTC reporting week. Each facility, measure and denominator stays visible. The dashboard keeps survey responses and clinical totals separate.

## Local document OCR

On a Linux OpenEMR host, install Tesseract and its English language data so `tesseract` is available under `/usr/bin` or `/usr/local/bin`. Ensure the PHP worker permits `proc_open` and configure its upload limits for JPEG and PNG images up to 8 MB and 12 megapixels.

Open **Digitize a clinical document** for an immunization card or a scanned record. The module shows extracted draft text and suggests fields when it reads explicit labels. For an immunization card these may include vaccine, date, dose and lot. For a clinical scan they may include a visit date and diagnosis code. Compare the draft against the original before using the approved chart workflow. OCR runs on the OpenEMR host. The page neither writes chart entries nor transfers the image or draft into MaRa, WhatsApp, or an external model.
