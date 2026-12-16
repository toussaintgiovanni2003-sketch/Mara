<?php

declare(strict_types=1);

use MaRa\OpenEMR\DocumentOcr;
use OpenEMR\Common\Acl\AclMain;
use OpenEMR\Common\Csrf\CsrfUtils;

require_once __DIR__ . '/../../../../globals.php';
require_once __DIR__ . '/../src/DocumentOcr.php';

if (!AclMain::aclCheckCore('patients', 'med')) {
    http_response_code(403);
    exit('Clinical reporting access is required.');
}

header('Cache-Control: no-store, private');
header('Referrer-Policy: no-referrer');
header('X-Content-Type-Options: nosniff');

function escapeOcr(string $value): string
{
    return htmlspecialchars($value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

$error = '';
$draft = null;
$fields = [];
$documentType = 'immunization_card';
if (($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'POST') {
    $csrf = $_POST['csrf_token_form'] ?? null;
    if (!is_string($csrf) || !CsrfUtils::verifyCsrfToken($csrf, 'mara_health_ocr')) {
        http_response_code(403);
        exit('This OCR form expired. Reopen it and try again.');
    }

    try {
        $documentType = $_POST['document_type'] ?? '';
        if (!is_string($documentType)) {
            throw new InvalidArgumentException('Choose a supported document type.');
        }
        $upload = $_FILES['document'] ?? [];
        $path = $upload['tmp_name'] ?? null;
        if (!is_string($path) || ($upload['error'] ?? null) !== UPLOAD_ERR_OK || !is_uploaded_file($path)) {
            throw new InvalidArgumentException('Upload one JPEG or PNG image no larger than 8 MB.');
        }
        $draft = DocumentOcr::recognize($path, $documentType);
        $fields = DocumentOcr::labelledFields($draft, $documentType);
    } catch (InvalidArgumentException | RuntimeException $failure) {
        $error = $failure->getMessage();
    }
}
?>
<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>MaRa Clinical Document OCR</title>
    <link rel="stylesheet" href="report.css">
</head>
<body>
<main>
    <header class="header">
        <p class="wordmark">MaRa Health</p>
        <h1>Clinical document OCR</h1>
        <p>Prepare a text draft from an immunization card or a scanned clinical record. Extraction runs on this OpenEMR host.</p>
        <a href="index.php">Weekly health report</a>
    </header>

    <?php if ($error !== ''): ?><p class="message error" role="alert"><?= escapeOcr($error) ?></p><?php endif; ?>

    <div class="layout">
        <form method="post" enctype="multipart/form-data" class="panel">
            <h2>Document image</h2>
            <input type="hidden" name="csrf_token_form"
                   value="<?= escapeOcr((string) CsrfUtils::collectCsrfToken('mara_health_ocr')) ?>">
            <label for="document_type">Document type
                <select id="document_type" name="document_type">
                    <option value="immunization_card" <?= $documentType === 'immunization_card' ? 'selected' : '' ?>>Immunization card</option>
                    <option value="clinical_record" <?= $documentType === 'clinical_record' ? 'selected' : '' ?>>Scanned clinical record</option>
                </select>
            </label>
            <label for="document">JPEG or PNG image
                <input id="document" name="document" type="file" accept="image/jpeg,image/png" required>
            </label>
            <p class="hint">Maximum 8 MB. Use a well-lit, readable image.</p>
            <div class="actions"><button type="submit">Extract draft text</button></div>
        </form>

        <section class="panel" aria-labelledby="draft">
            <h2 id="draft">Draft for human review</h2>
            <?php if ($draft === null): ?>
                <p class="hint">The text will appear here for comparison with the original document.</p>
            <?php elseif ($draft === ''): ?>
                <p class="message" role="status">No readable text was detected. Try a clearer image or review the original manually.</p>
            <?php else: ?>
                <p>Check all names, dates, vaccine details and other clinical entries against the original before copying them into a record.</p>
                <?php if ($fields !== []): ?>
                    <h3>Possible fields</h3>
                    <dl>
                        <?php foreach ($fields as $label => $value): ?>
                            <dt><?= escapeOcr($label) ?></dt>
                            <dd><?= escapeOcr($value) ?></dd>
                        <?php endforeach; ?>
                    </dl>
                <?php endif; ?>
                <label for="draft_text">Extracted text</label>
                <textarea id="draft_text" rows="14" cols="30" readonly><?= escapeOcr($draft) ?></textarea>
            <?php endif; ?>
        </section>
    </div>
</main>
</body>
</html>
