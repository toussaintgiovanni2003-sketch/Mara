<?php

declare(strict_types=1);

namespace MaRa\OpenEMR;

use RuntimeException;

final class MaraClient
{
    public static function submit(array $record, string $origin, string $source, string $token): array
    {
        $parts = parse_url($origin);
        $host = $parts['host'] ?? '';
        $scheme = $parts['scheme'] ?? '';
        $loopback = in_array($host, ['localhost', '127.0.0.1', '[::1]'], true);
        if ($host === '' || ($scheme !== 'https' && !($scheme === 'http' && $loopback))
            || isset($parts['user']) || isset($parts['pass']) || isset($parts['query']) || isset($parts['fragment'])
            || !in_array($parts['path'] ?? '', ['', '/'], true)
            || !preg_match('/\A[A-Za-z0-9_.:-]{1,96}\z/', $source)
            || !preg_match('/\A[!-~]{32,512}\z/', $token)) {
            throw new RuntimeException('The MaRa submission settings are invalid.');
        }
        $context = stream_context_create([
            'http' => [
                'method' => 'POST',
                'header' => [
                    'Authorization: Bearer ' . $token,
                    'Content-Type: application/json',
                    'Accept: application/json',
                ],
                'content' => json_encode($record, JSON_THROW_ON_ERROR),
                'follow_location' => 0,
                'timeout' => 8,
                'ignore_errors' => true,
            ],
            'ssl' => ['verify_peer' => true, 'verify_peer_name' => true],
        ]);
        $url = rtrim($origin, '/') . '/api/ingest/' . rawurlencode($source);
        $response = @file_get_contents($url, false, $context, 0, 4097);
        $status = $http_response_header[0] ?? '';
        if ($response === false || strlen($response) > 4096 || !preg_match('/\AHTTP\/\S+ 20[01]\b/', $status)) {
            throw new RuntimeException('MaRa did not confirm the save. Check the source setup or retry with the same fields.');
        }
        $saved = json_decode($response, true, 8, JSON_THROW_ON_ERROR);
        if (!is_array($saved) || !is_string($saved['id'] ?? null)
            || !preg_match('/\A[0-9a-f]{32}\z/', $saved['id']) || !is_bool($saved['replay'] ?? null)) {
            throw new RuntimeException('MaRa did not return a valid receipt.');
        }
        return ['id' => $saved['id'], 'replay' => $saved['replay']];
    }
}
