<?php
header('Content-Type: application/json');
header('Access-Control-Allow-Origin: *');
header('Cache-Control: no-store');

$dataFile = __DIR__ . '/data.json';

if (!file_exists($dataFile)) {
    http_response_code(404);
    echo json_encode(['error' => 'Data file not found']);
    exit;
}

$data = json_decode(file_get_contents($dataFile), true);

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    // If incoming POST from an automated Python sync script, update the file
    $payload = file_get_contents('php://input');
    $decoded = json_decode($payload, true);
    if ($decoded && isset($decoded['sites']) && isset($decoded['metrics'])) {
        $decoded['lastUpdated'] = gmdate('c');
        $decoded['syncStatus'] = $decoded['syncStatus'] ?? 'ok';
        file_put_contents($dataFile, json_encode($decoded, JSON_PRETTY_PRINT));
        echo json_encode(['status' => 'success', 'message' => 'Data successfully refreshed', 'lastUpdated' => $decoded['lastUpdated']]);
        exit;
    }
}

// GET: hand back the snapshot exactly as the sync wrote it.
//
// This used to overwrite lastUpdated with the current time on every request,
// so a week-old snapshot reported "Synced: 5m ago" while showing zeros. The
// dashboard's Refresh button and every page load both hit this endpoint, so the
// file was being re-stamped constantly and the data looked live when it was not.
// GA4 data can only be refreshed by sync-ga4.py, so the honest answer here is
// the snapshot's own timestamp plus how old it is.
$lastUpdated = $data['lastUpdated'] ?? null;
$ageSeconds = null;
if ($lastUpdated) {
    $stamp = strtotime($lastUpdated);
    if ($stamp !== false) {
        $ageSeconds = max(0, time() - $stamp);
    }
}

echo json_encode([
    'status' => $data['syncStatus'] ?? 'ok',
    'message' => 'Snapshot as last synced',
    'lastUpdated' => $lastUpdated,
    'ageSeconds' => $ageSeconds,
    'stale' => $ageSeconds === null || $ageSeconds > 7200,
    'data' => $data
]);
