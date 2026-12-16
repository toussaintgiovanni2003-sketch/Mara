<?php

declare(strict_types=1);

use MaRa\OpenEMR\DocumentOcr;

require __DIR__ . '/../integrations/openemr/oe-module-mara-health/src/DocumentOcr.php';

$card = "Vaccine: Sample vaccine\nDate administered: 2026-12-02\nDose: 2\nLot: A12\nLot: B25";
$cardFields = DocumentOcr::labelledFields($card, 'immunization_card');
if ($cardFields !== ['Vaccine or product' => 'Sample vaccine', 'Vaccination date' => '2026-12-02', 'Dose' => '2']) {
    throw new RuntimeException('Expected explicit card fields and withheld conflict.');
}
$record = "Visit date: 2026-12-08\nDiagnosis code: Z00.0";
if (DocumentOcr::labelledFields($record, 'clinical_record') !== [
    'Visit or record date' => '2026-12-08', 'Diagnosis code' => 'Z00.0',
]) {
    throw new RuntimeException('Expected explicit clinical labels.');
}
echo "OpenEMR document field checks passed.\n";
