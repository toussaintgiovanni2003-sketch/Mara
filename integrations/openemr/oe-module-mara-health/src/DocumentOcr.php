<?php

declare(strict_types=1);

namespace MaRa\OpenEMR;

use InvalidArgumentException;
use RuntimeException;

final class DocumentOcr
{
    public const MAX_BYTES = 8 * 1024 * 1024;
    private const MAX_PIXELS = 12_000_000;
    private const MAX_DIMENSION = 6000;
    private const MAX_OUTPUT = 65_536;
    private const TIMEOUT_NS = 20_000_000_000;
    private const ENGINES = ['/usr/bin/tesseract', '/usr/local/bin/tesseract'];

    public static function recognize(string $path, string $documentType): string
    {
        $segmentation = match ($documentType) {
            'immunization_card' => '11',
            'clinical_record' => '3',
            default => throw new InvalidArgumentException('Choose a supported document type.'),
        };
        $file = realpath($path);
        $size = ($file !== false && is_file($file)) ? filesize($file) : false;
        if (!$size || $size > self::MAX_BYTES) {
            throw new InvalidArgumentException('Upload a JPEG or PNG image no larger than 8 MB.');
        }
        $image = @getimagesize($file);
        if ($image === false || !in_array($image[2], [IMAGETYPE_JPEG, IMAGETYPE_PNG], true)) {
            throw new InvalidArgumentException('Use a valid JPEG or PNG image.');
        }
        if (max($image[0], $image[1]) > self::MAX_DIMENSION || $image[0] * $image[1] > self::MAX_PIXELS) {
            throw new InvalidArgumentException('Use an image within 12 megapixels and 6,000 pixels per side.');
        }

        foreach (self::ENGINES as $engine) {
            if (is_executable($engine)) {
                return self::run($engine, $file, $segmentation);
            }
        }
        throw new RuntimeException('Local OCR is unavailable. Ask your administrator to install Tesseract with English language data.');
    }

    public static function labelledFields(string $text, string $documentType): array
    {
        $patterns = match ($documentType) {
            'immunization_card' => [
                'Vaccine or product' => 'vaccine(?: name| product)?|product',
                'Vaccination date' => 'date of vaccination|vaccination date|date administered',
                'Dose' => 'dose(?: number)?',
                'Lot or batch' => 'lot(?: number)?|batch(?: number)?',
            ],
            'clinical_record' => [
                'Visit or record date' => 'visit date|record date|encounter date',
                'Diagnosis code' => 'diagnosis code|icd-?10(?:-cm)?(?: code)?',
            ],
            default => throw new InvalidArgumentException('Choose a supported document type.'),
        };
        $draft = [];
        foreach ($patterns as $label => $pattern) {
            $matched = preg_match_all('/^[ \t]*(?:' . $pattern . ')[ \t]*:[ \t]*([^\r\n]{1,160})$/imu',
                $text, $fields);
            if ($matched) {
                $values = array_unique(array_map('trim', $fields[1]));
                if (count($values) === 1 && $values[0] !== '') {
                    $draft[$label] = $values[0];
                }
            }
        }
        return $draft;
    }

    private static function run(string $engine, string $file, string $segmentation): string
    {
        if (!function_exists('proc_open')) {
            throw new RuntimeException('Local OCR cannot start on this host.');
        }

        // Use an argument array and render to stdout. The upload already lives in PHP's request temp area.
        $process = @proc_open([$engine, $file, 'stdout', '-l', 'eng', '--psm', $segmentation], [
            0 => ['file', '/dev/null', 'r'],
            1 => ['pipe', 'w'],
            2 => ['file', '/dev/null', 'w'],
        ], $pipes, null, ['PATH' => '/usr/bin:/usr/local/bin', 'LANG' => 'C.UTF-8', 'OMP_THREAD_LIMIT' => '1']);
        if (!is_resource($process)) {
            throw new RuntimeException('Local OCR could not start.');
        }

        $running = true;
        $exitCode = null;
        $text = '';
        $deadline = hrtime(true) + self::TIMEOUT_NS;
        stream_set_blocking($pipes[1], false);
        try {
            while (true) {
                $chunk = fread($pipes[1], 8192);
                if ($chunk === false) {
                    throw new RuntimeException('Local OCR could not read the image.');
                }
                $text .= $chunk;
                if (strlen($text) > self::MAX_OUTPUT) {
                    throw new RuntimeException('Too much text was detected. Crop the image to the relevant section.');
                }
                if ($running) {
                    $status = proc_get_status($process);
                    $running = $status['running'];
                    $exitCode = $running ? null : $status['exitcode'];
                }
                if (!$running && feof($pipes[1])) {
                    if ($exitCode !== 0) {
                        throw new RuntimeException('Local OCR could not read the image.');
                    }
                    return trim($text);
                }
                if (hrtime(true) >= $deadline) {
                    throw new RuntimeException('Local OCR timed out. Try a smaller image.');
                }
                if ($chunk === '') {
                    usleep(20_000);
                }
            }
        } finally {
            if ($running) {
                proc_terminate($process, 9);
            }
            fclose($pipes[1]);
            proc_close($process);
        }
    }
}
