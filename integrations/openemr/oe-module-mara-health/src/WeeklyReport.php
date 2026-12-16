<?php

declare(strict_types=1);

namespace MaRa\OpenEMR;

use DateTimeImmutable;
use DateTimeZone;
use InvalidArgumentException;
use RuntimeException;

final class WeeklyReport
{
    public const MAX_FHIR_BYTES = 32_768;

    private const CONTEXT_FIELDS = [
        'care_setting' => ['hospital', 'health_center'],
        'measure_type' => ['symptom_encounters', 'emergency_visits', 'admissions', 'immunizations'],
        'survey_context' => ['heat', 'rainfall', 'air_quality'],
    ];

    private const POPULATION_SYSTEM = 'http://terminology.hl7.org/CodeSystem/measure-population';

    public static function readProfile(string $path): array
    {
        $raw = is_readable($path) ? file_get_contents($path) : false;
        if ($raw === false) {
            throw new RuntimeException('The reporting profile is unavailable.');
        }
        $profile = json_decode($raw, true, 16, JSON_THROW_ON_ERROR);
        if (!is_array($profile)) {
            throw new InvalidArgumentException('Use a JSON reporting profile.');
        }
        foreach (['area', 'indicator', 'case_definition', 'cohort_version'] as $key) {
            if (!is_string($profile[$key] ?? null) || !preg_match('/\A[A-Za-z0-9_.:-]{1,96}\z/', $profile[$key])) {
                throw new InvalidArgumentException('The reporting profile has an invalid code.');
            }
        }
        if (!in_array($profile['hazard'] ?? null, ['heat', 'dengue', 'other'], true)) {
            throw new InvalidArgumentException('The reporting profile has an invalid hazard.');
        }
        $profile['minimum_release'] ??= 11;
        $profile['validity_days'] ??= 14;
        if (!is_int($profile['minimum_release']) || $profile['minimum_release'] < 11 || $profile['minimum_release'] > 1000
            || !is_int($profile['validity_days']) || $profile['validity_days'] < 1 || $profile['validity_days'] > 42) {
            throw new InvalidArgumentException('The reporting profile has an invalid release setting.');
        }
        $measure = $profile['fhir_measure'] ?? null;
        if ($measure !== null && (!is_string($measure) || strlen($measure) > 1000
                || !filter_var($measure, FILTER_VALIDATE_URL) || parse_url($measure, PHP_URL_SCHEME) !== 'https')) {
            throw new InvalidArgumentException('The FHIR measure must be an HTTPS canonical URL.');
        }
        foreach (self::CONTEXT_FIELDS as $key => $allowed) {
            if (array_key_exists($key, $profile) && !in_array($profile[$key], $allowed, true)) {
                throw new InvalidArgumentException('The reporting profile has an invalid classification.');
            }
        }
        if (isset($profile['care_setting']) !== isset($profile['measure_type'])) {
            throw new InvalidArgumentException('Configure a care setting and an approved measure type together.');
        }
        if (isset($profile['survey_context'])
            && (!isset($profile['measure_type']) || $profile['measure_type'] === 'immunizations')) {
            throw new InvalidArgumentException('A survey comparison requires a clinical encounter measure.');
        }
        return $profile;
    }

    public static function fromForm(array $input, array $profile, DateTimeImmutable $now): array
    {
        $utc = new DateTimeZone('UTC');
        $issued = self::text($input, 'issued_at');
        $issueTime = DateTimeImmutable::createFromFormat('!Y-m-d\TH:i', $issued, $utc);
        if (!$issueTime || $issueTime->format('Y-m-d\TH:i') !== $issued) {
            throw new InvalidArgumentException('Enter a valid UTC release date and time.');
        }

        $state = self::text($input, 'state');
        if (!in_array($state, ['reported', 'missing'], true)) {
            throw new InvalidArgumentException('Choose reported or missing totals.');
        }
        $count = null;
        $encounters = null;
        if ($state === 'reported') {
            $count = self::count($input, 'count', 'Reported total');
            $encounters = self::count($input, 'encounters', 'Eligible denominator');
        } elseif (self::text($input, 'count') !== '' || self::text($input, 'encounters') !== '') {
            throw new InvalidArgumentException('Leave both encounter fields blank when reporting missing totals.');
        }
        return self::release(
            self::text($input, 'period'), $issueTime, $count, $encounters,
            self::count($input, 'reporting_sites', 'Reporting sites'),
            self::count($input, 'expected_sites', 'Expected sites'),
            $profile, $now,
        );
    }

    public static function fromFhir(string $json, array $coverage, array $profile, DateTimeImmutable $now): array
    {
        if ($json === '' || strlen($json) > self::MAX_FHIR_BYTES) {
            throw new InvalidArgumentException('Choose a FHIR JSON file up to 32 KiB.');
        }
        $report = self::requireFields(json_decode($json, false, 16, JSON_THROW_ON_ERROR), [
            'resourceType', 'status', 'type', 'measure', 'date', 'period', 'group',
        ]);
        if ($report['resourceType'] !== 'MeasureReport' || $report['status'] !== 'complete'
            || $report['type'] !== 'summary' || empty($profile['fhir_measure'])
            || $report['measure'] !== $profile['fhir_measure']) {
            throw new InvalidArgumentException('Use a completed FHIR summary for the configured measure.');
        }

        $utc = new DateTimeZone('UTC');
        $period = self::requireFields($report['period'], ['start', 'end']);
        $monday = is_string($period['start']) && preg_match('/\A[0-9]{4}-[0-9]{2}-[0-9]{2}\z/', $period['start'])
            ? DateTimeImmutable::createFromFormat('!Y-m-d', $period['start'], $utc) : false;
        if (!$monday || $monday->format('Y-m-d') !== $period['start'] || $monday->format('N') !== '1'
            || $monday->modify('+6 days')->format('Y-m-d') !== $period['end']) {
            throw new InvalidArgumentException('Use inclusive Monday and Sunday dates for the reporting week.');
        }

        $issuedAt = $report['date'];
        if (!is_string($issuedAt) || !preg_match(
            '/\A[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](?:\.[0-9]{1,6})?(?:Z|[+-](?:(?:0[0-9]|1[0-3]):[0-5][0-9]|14:00))\z/',
            $issuedAt,
        )) {
            throw new InvalidArgumentException('The FHIR release timestamp needs a date, time and explicit UTC offset.');
        }
        $format = str_contains($issuedAt, '.') ? '!Y-m-d\TH:i:s.uP' : '!Y-m-d\TH:i:sP';
        $issueTime = DateTimeImmutable::createFromFormat($format, $issuedAt, $utc);
        $errors = DateTimeImmutable::getLastErrors();
        if (!$issueTime || ($errors['warning_count'] ?? 0) > 0 || ($errors['error_count'] ?? 0) > 0) {
            throw new InvalidArgumentException('The FHIR release timestamp is invalid.');
        }

        $groups = $report['group'];
        if (!is_array($groups) || !array_is_list($groups) || count($groups) !== 1) {
            throw new InvalidArgumentException('Use exactly one unstratified FHIR group.');
        }
        $group = self::requireFields($groups[0], ['population']);
        $populations = $group['population'];
        if (!is_array($populations) || !array_is_list($populations) || count($populations) !== 2) {
            throw new InvalidArgumentException('Provide one FHIR numerator and one denominator.');
        }
        $totals = [];
        foreach ($populations as $entry) {
            $population = self::requireFields($entry, ['code', 'count']);
            $concept = self::requireFields($population['code'], ['coding']);
            $codings = $concept['coding'];
            if (!is_array($codings) || !array_is_list($codings) || count($codings) !== 1) {
                throw new InvalidArgumentException('Each FHIR population needs one agreed code.');
            }
            $coding = self::requireFields($codings[0], ['code'], ['system']);
            $code = $coding['code'];
            $count = $population['count'];
            if (!in_array($code, ['numerator', 'denominator'], true) || array_key_exists($code, $totals)
                || (array_key_exists('system', $coding) && $coding['system'] !== self::POPULATION_SYSTEM)
                || !is_int($count) || $count < 0 || $count > 999_999_999) {
                throw new InvalidArgumentException('Use distinct FHIR population codes and nonnegative integer counts.');
            }
            $totals[$code] = $count;
        }
        return self::release(
            $monday->format('o-\WW'), $issueTime, $totals['numerator'], $totals['denominator'],
            self::count($coverage, 'reporting_sites', 'Reporting sites'),
            self::count($coverage, 'expected_sites', 'Expected sites'),
            $profile, $now,
        );
    }

    private static function release(
        string $period,
        DateTimeImmutable $issueTime,
        ?int $count,
        ?int $encounters,
        int $reporting,
        int $expected,
        array $profile,
        DateTimeImmutable $now,
    ): array {
        $utc = new DateTimeZone('UTC');
        $now = $now->setTimezone($utc);
        $issueTime = $issueTime->setTimezone($utc);
        if (!preg_match('/\A([0-9]{4})-W([0-9]{2})\z/', $period, $parts)) {
            throw new InvalidArgumentException('Enter an ISO reporting week such as 2026-W49.');
        }
        $start = $now->setISODate((int) $parts[1], (int) $parts[2])->setTime(0, 0);
        $close = $start->modify('+7 days');
        if ($start->format('o-\WW') !== $period || $close > $now) {
            throw new InvalidArgumentException('Choose a completed ISO reporting week.');
        }
        if ($issueTime < $close || $issueTime > $now) {
            throw new InvalidArgumentException('Enter a UTC release date and time after the week closed and at or before now.');
        }
        if ($expected < 1 || $reporting > $expected) {
            throw new InvalidArgumentException('Expected sites must be positive and at least as large as reporting sites.');
        }

        $state = 'missing';
        if ($count !== null) {
            if ($count > $encounters || $reporting === 0) {
                throw new InvalidArgumentException('Counts need at least one reporting site and cannot exceed the eligible denominator.');
            }
            $state = 'reported';
            if ($count < $profile['minimum_release']) {
                $state = 'suppressed';
                $count = null;
                $encounters = null;
            }
        }

        $dateFormat = $issueTime->format('u') === '000000' ? DATE_ATOM : 'Y-m-d\TH:i:s.uP';
        $record = [
            'kind' => 'health',
            'area' => $profile['area'],
            'hazard' => $profile['hazard'],
            'observed_at' => $issueTime->format($dateFormat),
            'expires_at' => $issueTime->modify('+' . $profile['validity_days'] . ' days')->format($dateFormat),
            'indicator' => $profile['indicator'],
            'case_definition' => $profile['case_definition'],
            'cohort_version' => $profile['cohort_version'],
            'reporting_period' => $period,
            'state' => $state,
            'count' => $count,
            'encounters' => $encounters,
            'reporting_sites' => $reporting,
            'expected_sites' => $expected,
            'export_format' => 'normalized',
        ];
        foreach (array_keys(self::CONTEXT_FIELDS) as $key) {
            if (array_key_exists($key, $profile)) {
                $record[$key] = $profile[$key];
            }
        }
        $record['external_id'] = 'openemr-' . hash('sha256', json_encode($record, JSON_THROW_ON_ERROR));

        return $record;
    }

    public static function fhir(array $record, array $profile): array
    {
        if ($record['state'] !== 'reported' || empty($profile['fhir_measure'])) {
            throw new InvalidArgumentException('FHIR download requires releasable totals and a configured measure.');
        }
        [$year, $week] = explode('-W', $record['reporting_period']);
        $start = (new DateTimeImmutable('now', new DateTimeZone('UTC')))->setISODate((int) $year, (int) $week);
        $populations = [];
        foreach (['numerator' => 'count', 'denominator' => 'encounters'] as $code => $key) {
            $populations[] = ['code' => ['coding' => [[
                'system' => self::POPULATION_SYSTEM, 'code' => $code,
            ]]], 'count' => $record[$key]];
        }
        return [
            'resourceType' => 'MeasureReport',
            'status' => 'complete',
            'type' => 'summary',
            'measure' => $profile['fhir_measure'],
            'date' => $record['observed_at'],
            'period' => ['start' => $start->format('Y-m-d'), 'end' => $start->modify('+6 days')->format('Y-m-d')],
            'group' => [['population' => $populations]],
        ];
    }

    private static function requireFields(mixed $value, array $required, array $optional = []): array
    {
        if (!$value instanceof \stdClass) {
            throw new InvalidArgumentException('Use the approved aggregate FHIR object format.');
        }
        $fields = get_object_vars($value);
        if (array_diff($required, array_keys($fields))
            || array_diff(array_keys($fields), array_merge($required, $optional))) {
            throw new InvalidArgumentException('The file contains fields outside the approved aggregate FHIR format.');
        }
        return $fields;
    }

    private static function text(array $input, string $key): string
    {
        $value = $input[$key] ?? '';
        if (!is_string($value)) {
            throw new InvalidArgumentException('Use one value in each reporting field.');
        }
        return trim($value);
    }

    private static function count(array $input, string $key, string $label): int
    {
        $value = self::text($input, $key);
        if (!preg_match('/\A[0-9]{1,9}\z/', $value)) {
            throw new InvalidArgumentException($label . ' must be a nonnegative whole number.');
        }
        return (int) $value;
    }
}
