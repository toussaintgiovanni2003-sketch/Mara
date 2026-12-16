<?php

declare(strict_types=1);

use MaRa\OpenEMR\WeeklyReport;

$module = __DIR__ . '/../integrations/openemr/oe-module-mara-health';
require $module . '/src/WeeklyReport.php';

function check(bool $condition, string $label): void
{
    if (!$condition) {
        throw new RuntimeException($label);
    }
}

function rejects(callable $operation, string $label): void
{
    try {
        $operation();
    } catch (InvalidArgumentException) {
        return;
    }
    throw new RuntimeException($label);
}

$profile = WeeklyReport::readProfile($module . '/config/exercise-profile.json');
$now = new DateTimeImmutable('2026-12-14T13:30:45Z');
$input = [
    'period' => '2026-W50', 'issued_at' => '2026-12-14T13:00', 'state' => 'reported',
    'count' => '18', 'encounters' => '120', 'reporting_sites' => '4', 'expected_sites' => '5',
];
$record = WeeklyReport::fromForm($input, $profile, $now);
check($record['state'] === 'reported' && $record['count'] === 18 && $record['encounters'] === 120, 'Report totals');
check($record === WeeklyReport::fromForm($input, $profile, $now), 'Retry ID and payload');
check($record['expires_at'] === '2026-12-28T13:00:00+00:00', 'UTC expiry');
check($record['care_setting'] === 'health_center' && $record['measure_type'] === 'symptom_encounters',
      'Configured facility and measure retained');
check(!array_key_exists('survey_context', $record), 'Omit an unconfigured survey context');
$legacyProfile = array_diff_key($profile, array_flip(['care_setting', 'measure_type', 'survey_context']));
check(!array_key_exists('care_setting', WeeklyReport::fromForm($input, $legacyProfile, $now)),
      'Existing profiles omit all unconfigured classifications');
$classified = WeeklyReport::fromForm($input, array_replace($profile, [
    'care_setting' => 'hospital', 'measure_type' => 'admissions', 'survey_context' => 'heat',
]), $now);
check($classified['care_setting'] === 'hospital' && $classified['measure_type'] === 'admissions'
      && $classified['survey_context'] === 'heat', 'Configured classifications survive normalization');

$fhir = WeeklyReport::fhir($record, $profile);
check($fhir['period'] === ['start' => '2026-12-07', 'end' => '2026-12-13'], 'ISO week boundaries');
check(array_column($fhir['group'][0]['population'], 'count') === [18, 120], 'FHIR counts and ordering');
check(!isset($fhir['subject']) && !isset($fhir['reporter']) && !isset($fhir['evaluatedResource']), 'No person references');
$coverage = ['reporting_sites' => '4', 'expected_sites' => '5'];
$import = fn (array $summary) => WeeklyReport::fromFhir(
    json_encode($summary, JSON_THROW_ON_ERROR | JSON_PRESERVE_ZERO_FRACTION), $coverage, $profile, $now,
);
check($import($fhir) === $record, 'FHIR import and manual release share an ID');
check($import(array_replace($fhir, ['date' => '2026-12-14T09:00:00-04:00'])) === $record,
      'FHIR timestamp normalizes equivalent offsets');
$fractional = $import(array_replace($fhir, ['date' => '2026-12-14T13:00:00.215Z']));
check($fractional['observed_at'] === '2026-12-14T13:00:00.215000+00:00', 'FHIR fractions are retained');
$reversed = $fhir;
$reversed['group'][0]['population'] = array_reverse($reversed['group'][0]['population']);
check($import($reversed) === $record, 'Population ordering does not change the ID');

$suppressed = WeeklyReport::fromForm(array_replace($input, ['count' => '7']), $profile, $now);
check($suppressed['state'] === 'suppressed' && $suppressed['count'] === null && $suppressed['encounters'] === null,
      'Suppress both encounter totals');
check($suppressed === WeeklyReport::fromForm(array_replace($input, ['count' => '8', 'encounters' => '90']), $profile, $now),
      'Suppressed numbers cannot alter the released record or hash');
$smallFhir = $fhir;
$smallFhir['group'][0]['population'][0]['count'] = 7;
check($import($smallFhir) === $suppressed, 'Protect small imported counts before release');
rejects(fn () => WeeklyReport::fhir($suppressed, $profile), 'Suppress FHIR export');
$missing = WeeklyReport::fromForm(array_replace($input, ['state' => 'missing', 'count' => '', 'encounters' => '']), $profile, $now);
check($missing['state'] === 'missing' && $missing['count'] === null && $missing['encounters'] === null, 'Missing report');

foreach ([
    ['period' => '2026-W51'],
    ['period' => '2025-W53'],
    ['issued_at' => '2026-12-13T23:59'],
    ['issued_at' => '2026-12-14T13:31'],
    ['reporting_sites' => '6'],
    ['reporting_sites' => '0'],
    ['expected_sites' => '0'],
    ['count' => '121'],
    ['count' => ['18']],
    ['state' => 'missing'],
] as $invalid) {
    rejects(fn () => WeeklyReport::fromForm(array_replace($input, $invalid), $profile, $now),
            'Rejected invalid form: ' . json_encode($invalid));
}

foreach ([
    ['resourceType' => 'Bundle'],
    ['type' => 'individual'],
    ['status' => 'pending'],
    ['measure' => 'https://example.invalid/Measure/unapproved'],
    ['subject' => ['reference' => 'Patient/exercise']],
    ['evaluatedResource' => [['reference' => 'Patient/exercise']]],
    ['period' => ['start' => '2026-12-07', 'end' => '2026-12-14']],
    ['date' => '2026-12-14T13:00:00'],
    ['date' => '2026-12-14T25:00:00Z'],
    ['date' => '2026-02-30T13:00:00Z'],
    ['group' => [$fhir['group'][0] + ['stratifier' => []]]],
] as $invalid) {
    rejects(fn () => $import(array_replace($fhir, $invalid)), 'Rejected FHIR fixture: ' . array_key_first($invalid));
}
foreach ([18.0, '18', -1, true] as $invalidCount) {
    $invalid = $fhir;
    $invalid['group'][0]['population'][0]['count'] = $invalidCount;
    rejects(fn () => $import($invalid), 'Reject a noninteger or negative count');
}
$invalid = $fhir;
$invalid['group'][0]['population'][0]['code']['coding'][0]['extension'] = [['valueString' => 'exercise']];
rejects(fn () => $import($invalid), 'Reject nested extensions');
rejects(fn () => WeeklyReport::fromFhir(str_repeat(' ', WeeklyReport::MAX_FHIR_BYTES + 1), $coverage, $profile, $now),
        'Reject oversized uploads before parsing');

echo "OpenEMR weekly report checks passed.\n";
