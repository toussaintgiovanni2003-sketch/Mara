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

function importText(string $value): string
{
    return htmlspecialchars($value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

function readUploadedReport(mixed $file): string
{
    if (!is_array($file) || ($file['error'] ?? null) !== UPLOAD_ERR_OK || !is_string($file['tmp_name'] ?? null)
        || !is_int($file['size'] ?? null) || $file['size'] < 1 || $file['size'] > WeeklyReport::MAX_FHIR_BYTES
        || !is_uploaded_file($file['tmp_name'])) {
        throw new InvalidArgumentException('Choose one FHIR JSON file up to 32 KiB.');
    }
    $json = @file_get_contents($file['tmp_name'], false, null, 0, WeeklyReport::MAX_FHIR_BYTES + 1);
    if ($json === false || strlen($json) !== $file['size']) {
        throw new RuntimeException('The uploaded report could not be read.');
    }
    return $json;
}

$method = $_SERVER['REQUEST_METHOD'] ?? 'GET';
if (!in_array($method, ['GET', 'POST'], true)) {
    http_response_code(405);
    header('Allow: GET, POST');
    exit;
}
if ($method === 'POST') {
    $csrf = $_POST['csrf_token_form'] ?? null;
    if (!is_string($csrf) || !CsrfUtils::verifyCsrfToken($csrf, 'mara_health_import')) {
        http_response_code(403);
        exit('This import form expired. Reopen it and try again.');
    }
}

$profilePath = getenv('MARA_OPENEMR_PROFILE');
$origin = getenv('MARA_OPENEMR_HUB') ?: '';
$source = getenv('MARA_OPENEMR_SOURCE') ?: '';
$token = getenv('MARA_OPENEMR_SOURCE_TOKEN') ?: '';
$canSend = $origin !== '' && $source !== '' && $token !== '';
$profile = null;
$record = null;
$receipt = null;
$error = '';
$coverage = ['reporting_sites' => '', 'expected_sites' => ''];

try {
    $profile = WeeklyReport::readProfile($profilePath ?: __DIR__ . '/../config/exercise-profile.json');
    if ($method === 'POST') {
        $action = $_POST['action'] ?? null;
        if (!in_array($action, ['preview', 'send'], true)) {
            throw new InvalidArgumentException('Choose an import action.');
        }
        foreach (array_keys($coverage) as $key) {
            $input = $_POST[$key] ?? '';
            $coverage[$key] = is_string($input) ? substr($input, 0, 9) : '';
        }
        $record = WeeklyReport::fromFhir(
            readUploadedReport($_FILES['report'] ?? []),
            $_POST,
            $profile,
            new DateTimeImmutable('now', new DateTimeZone('UTC')),
        );
        if ($action === 'send') {
            if (!$canSend) {
                throw new RuntimeException('Configure the MaRa hub and health-source credentials to enable submission.');
            }
            $receipt = MaraClient::submit($record, $origin, $source, $token);
        }
    }
} catch (InvalidArgumentException | RuntimeException $failure) {
    $error = $failure->getMessage();
} catch (JsonException) {
    $error = 'The reporting profile, uploaded file, or hub response contains invalid JSON.';
}
?>
<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Import FHIR Summary · MaRa Health</title>
    <link rel="stylesheet" href="report.css">
</head>
<body>
<main>
    <header class="header">
        <p class="wordmark">MaRa Health</p>
        <h1>Import a FHIR summary</h1>
        <p>Review a completed aggregate MeasureReport before sending the release to MaRa.</p>
        <?php if (!$profilePath): ?>
            <p class="exercise">Exercise profile. Choose a file with fictional totals.</p>
        <?php endif; ?>
        <p><a href="index.php">Weekly health report</a></p>
    </header>
    <?php if ($error): ?><p class="message error" role="alert"><?= importText($error) ?></p><?php endif; ?>

    <?php if ($profile && !empty($profile['fhir_measure'])): ?>
        <dl class="profile">
            <div><dt>Reporting area</dt><dd><?= importText($profile['area']) ?></dd></div>
            <div><dt>Indicator</dt><dd><?= importText($profile['indicator']) ?></dd></div>
            <div><dt>Case definition</dt><dd><?= importText($profile['case_definition']) ?></dd></div>
            <div><dt>Cohort</dt><dd><?= importText($profile['cohort_version']) ?></dd></div>
        </dl>
        <div class="layout">
            <form method="post" enctype="multipart/form-data" class="panel">
                <h2>FHIR summary and coverage</h2>
                <input type="hidden" name="csrf_token_form"
                       value="<?= importText(CsrfUtils::collectCsrfToken('mara_health_import')) ?>">
                <label for="report">Approved aggregate JSON
                    <input id="report" name="report" type="file" accept=".json,application/json,application/fhir+json"
                           aria-describedby="report-hint" required>
                </label>
                <p class="hint" id="report-hint">One unstratified MeasureReport for the configured measure, up to 32 KiB.</p>
                <div class="fields">
                    <?php foreach (['reporting_sites' => 'Reporting sites', 'expected_sites' => 'Expected sites'] as $key => $label): ?>
                        <label for="<?= importText($key) ?>"><?= importText($label) ?>
                            <input id="<?= importText($key) ?>" name="<?= importText($key) ?>" type="number"
                                   min="<?= $key === 'expected_sites' ? '1' : '0' ?>" max="999999999" step="1"
                                   value="<?= importText($coverage[$key]) ?>" required>
                        </label>
                    <?php endforeach; ?>
                </div>
                <div class="actions">
                    <button type="submit" name="action" value="preview">Preview release</button>
                    <?php if ($canSend): ?><button type="submit" name="action" value="send">Send to MaRa</button><?php endif; ?>
                </div>
                <?php if (!$canSend): ?><p class="hint">MaRa submission becomes available when a health source is configured.</p><?php endif; ?>
            </form>
            <section class="panel" aria-labelledby="release">
                <h2 id="release">Release summary</h2>
                <?php if ($record): ?>
                    <p class="status"><?= importText(ucfirst($record['state'])) ?></p>
                    <p><?= importText($record['reporting_period']) ?> ·
                        <?= importText((string) $record['reporting_sites']) ?> of
                        <?= importText((string) $record['expected_sites']) ?> sites reporting</p>
                    <?php if ($record['state'] === 'reported'): ?>
                        <p><?= importText((string) $record['count']) ?> reported across
                            <?= importText((string) $record['encounters']) ?> eligible encounters.</p>
                    <?php else: ?>
                        <p>Both totals are withheld from this release.</p>
                    <?php endif; ?>
                    <?php if (!$receipt && $canSend): ?><p class="hint">Choose the same file again to send this release.</p><?php endif; ?>
                <?php else: ?>
                    <p class="hint">Preview the report to check the release status and site coverage.</p>
                <?php endif; ?>
                <?php if ($receipt): ?>
                    <p class="message" role="status">
                        <?= $receipt['replay'] ? 'MaRa returned the existing record.' : 'MaRa saved the report for review.' ?>
                        Record <?= importText($receipt['id']) ?>
                    </p>
                <?php endif; ?>
            </section>
        </div>
    <?php elseif ($profile): ?>
        <p class="hint">Configure the profile’s FHIR measure to import a summary.</p>
    <?php endif; ?>
</main>
</body>
</html>
