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
| **Download FHIR summary** | Downloads one FHIR R4 summary MeasureReport for releasable totals when the reporting profile names a canonical measure. Pass the two site counts to the existing `health-export --format fhir` connector. Use MaRa JSON to transfer missing or suppressed returns. |

Configure direct submission in the **OpenEMR web server or PHP worker environment**. Set `MARA_OPENEMR_HUB` to the MaRa origin, `MARA_OPENEMR_SOURCE` to the registered Health source name, and `MARA_OPENEMR_SOURCE_TOKEN` in the host secret store. Enable PHP's HTTP stream wrapper (`allow_url_fopen`) for direct submission. The module keeps TLS verification enabled and declines redirects. Without those settings, staff can preview and download reports.

Use an authorized aggregate release profile. The example suppresses counts below 11 at the source and removes both encounter totals. The submitted payload contains no patient identifier, clinical note or individual chart. MaRa's existing Health queue still separates community questionnaire responses from clinic reports.

For a fictional first run, select the previous closed UTC week, enter **18** symptom encounters and **120** eligible encounters with **4** of **5** sites reporting, and preview. Try **7** symptom encounters to verify suppression. [OpenEMR module conventions](https://github.com/openemr/oe-module-custom-skeleton) · [FHIR R4 MeasureReport](https://hl7.org/fhir/R4/measurereport.html)
