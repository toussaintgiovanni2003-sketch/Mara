<?php

declare(strict_types=1);

namespace MaRa\OpenEMR;

use DateTimeImmutable;
use DateTimeZone;
use InvalidArgumentException;
use RuntimeException;

final class WeeklyReport
{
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
        return $profile;
    }

    public static function fromForm(array $input, array $profile, DateTimeImmutable $now): array
    {
        $utc = new DateTimeZone('UTC');
        $now = $now->setTimezone($utc);
        $period = self::text($input, 'period');
        if (!preg_match('/\A([0-9]{4})-W([0-9]{2})\z/', $period, $parts)) {
            throw new InvalidArgumentException('Enter an ISO reporting week such as 2026-W49.');
        }
        $start = $now->setISODate((int) $parts[1], (int) $parts[2])->setTime(0, 0);
        if ($start->format('o-\WW') !== $period || $start->modify('+7 days') > $now) {
            throw new InvalidArgumentException('Choose a completed ISO reporting week.');
        }

        $issued = self::text($input, 'issued_at');
        $issueTime = DateTimeImmutable::createFromFormat('!Y-m-d\TH:i', $issued, $utc);
        if (!$issueTime || $issueTime->format('Y-m-d\TH:i') !== $issued
            || $issueTime < $start->modify('+7 days') || $issueTime > $now) {
            throw new InvalidArgumentException('Enter a UTC release date and time after the week closed and at or before now.');
        }

        $state = self::text($input, 'state');
        if (!in_array($state, ['reported', 'missing'], true)) {
            throw new InvalidArgumentException('Choose reported or missing totals.');
        }
        $reporting = self::count($input, 'reporting_sites', 'Reporting sites');
        $expected = self::count($input, 'expected_sites', 'Expected sites');
        if ($expected < 1 || $reporting > $expected) {
            throw new InvalidArgumentException('Expected sites must be positive and at least as large as reporting sites.');
        }

        $count = null;
        $encounters = null;
        if ($state === 'reported') {
            $count = self::count($input, 'count', 'Symptom encounters');
            $encounters = self::count($input, 'encounters', 'Eligible encounters');
            if ($count > $encounters || $reporting === 0) {
                throw new InvalidArgumentException('Counts need at least one reporting site and cannot exceed eligible encounters.');
            }
            if ($count < $profile['minimum_release']) {
                $state = 'suppressed';
                $count = null;
                $encounters = null;
            }
        } elseif (self::text($input, 'count') !== '' || self::text($input, 'encounters') !== '') {
            throw new InvalidArgumentException('Leave both encounter fields blank when reporting missing totals.');
        }

        $record = [
            'kind' => 'health',
            'area' => $profile['area'],
            'hazard' => $profile['hazard'],
            'observed_at' => $issueTime->format(DATE_ATOM),
            'expires_at' => $issueTime->modify('+' . $profile['validity_days'] . ' days')->format(DATE_ATOM),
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
                'system' => 'http://terminology.hl7.org/CodeSystem/measure-population', 'code' => $code,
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
