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

$fhir = WeeklyReport::fhir($record, $profile);
check($fhir['period'] === ['start' => '2026-12-07', 'end' => '2026-12-13'], 'ISO week boundaries');
check(array_column($fhir['group'][0]['population'], 'count') === [18, 120], 'FHIR counts and ordering');
check(!isset($fhir['subject']) && !isset($fhir['reporter']) && !isset($fhir['evaluatedResource']), 'No person references');

$suppressed = WeeklyReport::fromForm(array_replace($input, ['count' => '7']), $profile, $now);
check($suppressed['state'] === 'suppressed' && $suppressed['count'] === null && $suppressed['encounters'] === null,
      'Suppress both encounter totals');
check($suppressed === WeeklyReport::fromForm(array_replace($input, ['count' => '8', 'encounters' => '90']), $profile, $now),
      'Suppressed numbers cannot alter the released record or hash');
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

echo "OpenEMR weekly report checks passed.\n";
