<?php

declare(strict_types=1);

use MaRa\OpenEMR\MaraClient;
use MaRa\OpenEMR\WeeklyReport;
use OpenEMR\Common\Acl\AclMain;
use OpenEMR\Common\Csrf\CsrfUtils;

require_once __DIR__ . '/../../../../globals.php';
require_once __DIR__ . '/../src/WeeklyReport.php';
require_once __DIR__ . '/../src/MaraClient.php';

if (!AclMain::aclCheckCore('patients', 'med')) {
    http_response_code(403);
    exit('Clinical reporting access is required.');
}
header('Cache-Control: no-store');

function escapeReportField(string $value): string
{
    return htmlspecialchars($value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

function downloadReport(array $report, string $name, string $contentType): never
{
    $json = json_encode($report, JSON_PRETTY_PRINT | JSON_THROW_ON_ERROR) . "\n";
    header('Content-Type: ' . $contentType);
    header('Content-Disposition: attachment; filename="' . $name . '"');
    echo $json;
    exit;
}

$utc = new DateTimeZone('UTC');
$now = new DateTimeImmutable('now', $utc);
$profilePath = getenv('MARA_OPENEMR_PROFILE');
$origin = getenv('MARA_OPENEMR_HUB') ?: '';
$source = getenv('MARA_OPENEMR_SOURCE') ?: '';
$token = getenv('MARA_OPENEMR_SOURCE_TOKEN') ?: '';
$canSend = $origin !== '' && $source !== '' && $token !== '';
$profile = null;
$record = null;
$receipt = null;
$error = '';
$values = [
    'period' => $now->modify('-7 days')->format('o-\WW'),
    'issued_at' => $now->format('Y-m-d\TH:i'),
    'state' => 'reported',
    'count' => '',
    'encounters' => '',
    'reporting_sites' => '',
    'expected_sites' => '',
];

if (($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'POST') {
    $csrf = $_POST['csrf_token_form'] ?? null;
    if (!is_string($csrf) || !CsrfUtils::verifyCsrfToken($csrf, 'mara_health_weekly')) {
        http_response_code(403);
        exit('This reporting form expired. Reopen it and try again.');
    }
    foreach ($values as $key => $default) {
        $posted = $_POST[$key] ?? null;
        if (is_string($posted)) {
            $values[$key] = substr($posted, 0, 32);
        }
    }
}

try {
    $profile = WeeklyReport::readProfile($profilePath ?: __DIR__ . '/../config/exercise-profile.json');
    if (($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'POST') {
        $record = WeeklyReport::fromForm($_POST, $profile, $now);
        $action = $_POST['action'] ?? '';
        if ($action === 'mara-json') {
            downloadReport([$record], 'mara-health-' . $record['reporting_period'] . '.json', 'application/json');
        }
        if ($action === 'fhir') {
            $fhir = WeeklyReport::fhir($record, $profile);
            downloadReport($fhir, 'measure-report-' . $record['reporting_period'] . '.json', 'application/fhir+json');
        }
        if ($action === 'send') {
            if (!$canSend) {
                throw new RuntimeException('Configure the MaRa hub and health-source credentials to enable submission.');
            }
            $receipt = MaraClient::submit($record, $origin, $source, $token);
        } elseif ($action !== 'preview') {
            throw new InvalidArgumentException('Choose a reporting action.');
        }
    }
} catch (InvalidArgumentException | RuntimeException $failure) {
    $error = $failure->getMessage();
} catch (JsonException) {
    $error = 'A reporting configuration or response contained invalid JSON.';
}

$measureLabel = [
    'symptom_encounters' => 'Symptom encounters',
    'emergency_visits' => 'Emergency visits',
    'admissions' => 'Admissions',
    'immunizations' => 'Encounters with immunization',
][$profile['measure_type'] ?? 'symptom_encounters'];

$fields = [
    'period' => ['Reporting week (UTC)', 'text', 'YYYY-Www'],
    'issued_at' => ['Release date and time (UTC)', 'datetime-local', ''],
    'count' => [$measureLabel, 'number', 'Blank for missing totals'],
    'encounters' => ['Eligible encounters', 'number', 'Blank for missing totals'],
    'reporting_sites' => ['Reporting sites', 'number', ''],
    'expected_sites' => ['Expected sites', 'number', ''],
];
?>
<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>MaRa Weekly Health Report</title>
    <link rel="stylesheet" href="report.css">
</head>
<body>
<main>
    <header class="header">
        <p class="wordmark">MaRa Health</p>
        <h1>Weekly health report</h1>
        <p>Review and release weekly clinical totals for the configured reporting area.</p>
        <nav class="health-tools" aria-label="Health reporting tools">
            <a href="import.php">Import a facility FHIR report</a>
            <a href="ocr.php">Digitize a clinical document</a>
        </nav>
        <?php if (!$profilePath): ?>
            <p class="exercise">Using the sample profile. Configure a facility profile before submitting operational reports.</p>
        <?php endif; ?>
    </header>

    <?php if ($error): ?><p class="message error" role="alert"><?= escapeReportField($error) ?></p><?php endif; ?>

    <?php if ($profile): ?>
        <dl class="profile">
            <div><dt>Reporting area</dt><dd><?= escapeReportField($profile['area']) ?></dd></div>
            <div><dt>Indicator</dt><dd><?= escapeReportField($profile['indicator']) ?></dd></div>
            <div><dt>Case definition</dt><dd><?= escapeReportField($profile['case_definition']) ?></dd></div>
            <div><dt>Cohort</dt><dd><?= escapeReportField($profile['cohort_version']) ?></dd></div>
            <?php if (!empty($profile['care_setting'])): ?>
                <div><dt>Care setting</dt><dd><?= escapeReportField(ucfirst(str_replace('_', ' ', $profile['care_setting']))) ?></dd></div>
                <div><dt>Measure type</dt><dd><?= escapeReportField($measureLabel) ?></dd></div>
            <?php endif; ?>
        </dl>
        <div class="layout">
            <form method="post" class="panel">
                <h2>Weekly totals</h2>
                <input type="hidden" name="csrf_token_form"
                       value="<?= escapeReportField(CsrfUtils::collectCsrfToken('mara_health_weekly')) ?>">
                <div class="fields">
                    <?php foreach ($fields as $key => [$label, $type, $placeholder]): ?>
                        <label for="<?= escapeReportField($key) ?>"><?= escapeReportField($label) ?>
                            <input id="<?= escapeReportField($key) ?>" name="<?= escapeReportField($key) ?>"
                                   type="<?= escapeReportField($type) ?>" value="<?= escapeReportField($values[$key]) ?>"
                                   placeholder="<?= escapeReportField($placeholder) ?>"
                                   <?= $type === 'number' ? 'min="0" max="999999999" step="1"' : '' ?>
                                   <?= in_array($key, ['count', 'encounters'], true) ? '' : 'required' ?>>
                        </label>
                    <?php endforeach; ?>
                    <label for="state">Totals available
                        <select id="state" name="state">
                            <option value="reported" <?= $values['state'] === 'reported' ? 'selected' : '' ?>>Reported</option>
                            <option value="missing" <?= $values['state'] === 'missing' ? 'selected' : '' ?>>Missing</option>
                        </select>
                    </label>
                </div>
                <?php if (($record['state'] ?? '') === 'suppressed'): ?>
                    <p class="hint">Both encounter totals are withheld from this release.</p>
                <?php endif; ?>
                <div class="actions">
                    <button type="submit" name="action" value="preview">Preview release</button>
                    <button type="submit" name="action" value="mara-json">Download MaRa JSON</button>
                    <?php if (!empty($profile['fhir_measure'])): ?>
                        <button type="submit" name="action" value="fhir">Download FHIR summary</button>
                    <?php endif; ?>
                    <?php if ($canSend): ?>
                        <button type="submit" name="action" value="send">Send to MaRa</button>
                    <?php endif; ?>
                </div>
            </form>
            <section class="panel" aria-labelledby="release">
                <h2 id="release">Release summary</h2>
                <?php if ($record): ?>
                    <p class="status"><?= escapeReportField(ucfirst($record['state'])) ?></p>
                    <p><?= escapeReportField($record['reporting_period']) ?> ·
                        <?= escapeReportField((string) $record['reporting_sites']) ?> of
                        <?= escapeReportField((string) $record['expected_sites']) ?> sites reporting</p>
                    <?php if ($record['state'] === 'reported'): ?>
                        <p><?= escapeReportField((string) $record['count']) ?> <?= escapeReportField(strtolower($measureLabel)) ?> across
                            <?= escapeReportField((string) $record['encounters']) ?> eligible encounters.</p>
                        <p><?= escapeReportField(number_format(1000 * $record['count'] / $record['encounters'], 1)) ?>
                            per 1,000 eligible encounters</p>
                    <?php endif; ?>
                <?php else: ?>
                    <p class="hint">Preview the report to check the release status and site coverage.</p>
                <?php endif; ?>
                <?php if ($receipt): ?>
                    <p class="message" role="status">
                        <?= $receipt['replay'] ? 'MaRa returned the existing record.' : 'MaRa saved the report for review.' ?>
                        Record <?= escapeReportField($receipt['id']) ?>
                    </p>
                <?php endif; ?>
            </section>
        </div>
    <?php endif; ?>
</main>
</body>
</html>
