package com.adavis.iiot.service;

import com.lowagie.text.pdf.PdfReader;
import com.lowagie.text.pdf.parser.PdfTextExtractor;
import org.bson.Document;
import org.junit.jupiter.api.Test;

import java.util.Collections;
import java.util.List;

import static org.junit.jupiter.api.Assertions.*;

class FbdBatchPdfRendererTest {

    @Test
    void testFbdEquipmentCodeRecognition() {
        assertTrue(BatchPdfGeneratorService.isFbpCode("CN015179"));
        assertTrue(BatchPdfGeneratorService.isFbpCode("GFB PRO 300"));
        assertTrue(BatchPdfGeneratorService.isFbpCode("FBP-2"));
        assertTrue(BatchPdfGeneratorService.isFbpCode("FBP-02"));
        assertFalse(BatchPdfGeneratorService.isFbpCode("MB004"));
        assertFalse(BatchPdfGeneratorService.isFbpCode("G5FBD"));

        assertTrue(BatchPdfGeneratorService.isFbdCode("MB004"));
        assertTrue(BatchPdfGeneratorService.isFbdCode("G5FBD"));
        assertTrue(BatchPdfGeneratorService.isFbdCode("FBDC0220"));
        assertFalse(BatchPdfGeneratorService.isFbdCode("CN015179"));
        assertFalse(BatchPdfGeneratorService.isFbdCode("FBP-02"));

        assertFalse(BatchPdfGeneratorService.isFbdCode("MC081"));
        assertFalse(BatchPdfGeneratorService.isFbdCode("MB003"));
        assertFalse(BatchPdfGeneratorService.isFbdCode("G5RMG"));
    }

    @Test
    void testRenderModernFbdBatchPdfDossier() throws Exception {
        FbdBatchPdfRenderer renderer = new FbdBatchPdfRenderer();

        Document summary = new Document("batchNo", "HV0026034-DRUG")
                .append("lotNo", "01 of 01")
                .append("equipmentId", "FBP-02")
                .append("equipmentName", "FLUID BED PROCESSOR")
                .append("productName", "Venlafaxine Hydrochloride Extended Release")
                .append("productCode", "PRD-DRUG-001")
                .append("recipeName", "DRUG-Venlafaxine Hydrochloride Extended")
                .append("recipeVersion", "1.00")
                .append("batchStartAt", "30-10-2026 19:40:02")
                .append("batchEndAt", "31-10-2026 13:09:04")
                .append("printCount", 1)
                .append("lastPrintedBy", "91525 (QA Reviewer)")
                .append("lastPrintedAt", "2026-10-31T14:30:00Z")
                .append("lastPrintReason", "Official BMR QA Record")
                .append("printHistory", List.of(
                        new Document("copyNo", 1)
                                .append("printedBy", "91525 (QA Reviewer)")
                                .append("userRole", "QA Reviewer")
                                .append("printedAt", "2026-10-31T14:30:00Z")
                                .append("reason", "Official BMR QA Record")
                ));

        byte[] pdfBytes = renderer.render(
                summary,
                new Document("instanceId", "WF-FBD-001").append("status", "QA_APPROVED"),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                "FBP-02",
                "Tusarkanta Dhal",
                "QA_EXECUTIVE",
                null
        );

        assertNotNull(pdfBytes);
        assertTrue(pdfBytes.length > 2000, "PDF byte array should be non-trivial size");

        // Verify with PdfReader
        PdfReader reader = new PdfReader(pdfBytes);
        assertTrue(reader.getNumberOfPages() >= 2, "PDF should have at least 2 pages");

        // Verify A4 dimensions
        com.lowagie.text.Rectangle pageSize = reader.getPageSizeWithRotation(1);
        assertTrue(pageSize.getHeight() > pageSize.getWidth(), "Page 1 should be standard A4 Portrait, was: " + pageSize);

        // Extract full text across all pages
        PdfTextExtractor extractor = new PdfTextExtractor(reader);
        StringBuilder fullText = new StringBuilder();
        for (int p = 1; p <= reader.getNumberOfPages(); p++) {
            fullText.append(extractor.getTextFromPage(p)).append("\n");
        }
        String text = fullText.toString();

        // 1. Corporate Identity & Header Banner
        assertTrue(text.contains("AUROBINDO PHARMA LIMITED"), "Header must include company name");
        assertTrue(text.contains("BATCH PRODUCTION DOSSIER - FLUID BED PROCESSOR"), "Header must include report title");
        assertTrue(text.contains("STATUS: QA APPROVED"), "Must include status badge");
        assertTrue(text.contains("HV0026034-DRUG"), "Header must include batch number");
        assertTrue(text.contains("FBP-02"), "Must include equipment ID");

        // 2. Equipment & Batch Metadata
        assertTrue(text.contains("FLUID BED PROCESSOR"), "Must include equipment name");
        assertTrue(text.contains("Venlafaxine Hydrochloride Extended"), "Must include product name");

        // 3. User Login/Logout Records
        assertTrue(text.contains("USER LOGIN / LOGOUT AUDIT"), "Must include User Login/Logout section");

        // 4. Parameter Settings (S88 Specifications)
        assertTrue(text.contains("PARAMETER SETTINGS"), "Must include Parameter Settings section");
        assertTrue(text.contains("INLET AIR TEMPERATURE"), "Must include inlet temp spec");
        assertTrue(text.contains("EXHAUST AIR TEMPERATURE"), "Must include exhaust temp spec");

        // 5. Operational Detail Values (CPP Telemetry)
        assertTrue(text.contains("OPERATIONAL DETAIL VALUES"), "Must include Operational Detail Values section");

        // 6. Alarms & Deviations
        assertTrue(text.contains("EQUIPMENT ALARMS & DEVIATIONS"), "Must include Alarms section");

        // 7. Audit Trail (21 CFR Part 11)
        assertTrue(text.contains("AUDIT TRAIL"), "Must include AUDIT TRAIL section header");

        // 8. Workflow Actions & Electronic Signatures Record
        assertTrue(text.contains("WORKFLOW ACTIONS & ELECTRONIC SIGNATURE RECORD"), "Must include WORKFLOW ACTIONS section");

        // 9. Controlled Print Summary & Traceability Log
        assertTrue(text.contains("PRINT CONTROLLED SUMMARY & TRACEABILITY LOG"), "Must include PRINT CONTROLLED SUMMARY section");
        assertTrue(text.contains("CONTROLLED COPIES TRACEABILITY LOG"), "Must include CONTROLLED COPIES TRACEABILITY LOG subheader");
        assertTrue(text.contains("Controlled Print Count:"), "Must include print count card");
        assertTrue(text.contains("Copy #1"), "Must include Copy #1 in traceability log");

        // 10. Footer
        assertTrue(text.contains("AUROBINDO PHARMA LTD • Confidential • Batch Print"), "Footer must include compliance watermark");

        // Write sample PDF to disk for manual inspection and verification
        try {
            java.nio.file.Files.write(java.nio.file.Path.of("/home/shan/Development/ADAVIS/backend/data/dms/local/TNT-0001/PLNT-0001/sample_fbp_modern_dossier.pdf"), pdfBytes);
            java.nio.file.Files.write(java.nio.file.Path.of("/home/shan/.gemini/antigravity/brain/5533f967-e8b3-4444-b605-25c16b49da5f/sample_fbp_modern_dossier.pdf"), pdfBytes);
        } catch (Exception ignored) {}

        reader.close();
    }

    @Test
    void testRenderAnyFbpBatchWithAll13ParametersStepsAlarmsAndRecipeOps() throws Exception {
        FbdBatchPdfRenderer renderer = new FbdBatchPdfRenderer();

        Document recipeOp = new Document("operationName", "Drying")
                .append("parameters", List.of(
                        new Document("name", "Inlet Air Flow (Tower)").append("unit", "CFM").append("setpoint", "3000").append("safety", "1300").append("loAlarm", "1263").append("hiAlarm", "3805").append("settlingTime", "-"),
                        new Document("name", "Inlet Air Temperature").append("unit", "°C").append("setpoint", "58").append("safety", "55").append("loAlarm", "55").append("hiAlarm", "60").append("settlingTime", "-")
                ))
                .append("tripParameters", List.of(
                        new Document("name", "Operation Time").append("unit", "hh:mm:ss").append("tripPoint", "> 00:05:00").append("delay", "-").append("type", "-").append("jumpToName", "-")
                ));

        Document summary = new Document("batchNo", "HV0026099-TEST")
                .append("lotNo", "NA")
                .append("equipmentId", "FBP-02")
                .append("equipmentCode", "FBP-02")
                .append("equipmentName", "GLATT FLUID BED PROCESSOR GFB PRO 300")
                .append("productName", "Test FBP Product")
                .append("productCode", "PRD-FBP-099")
                .append("recipeName", "RCP-FBP-GENERIC")
                .append("recipeVersion", "2.00")
                .append("batchStartAt", "01-11-2026 08:00:00")
                .append("batchEndAt", "01-11-2026 12:30:00")
                .append("batchStartUser", "Operator A")
                .append("batchEndUser", "Supervisor B")
                .append("recipeOperations", List.of(recipeOp))
                .append("loginSessions", List.of(
                        new Document("userId", "op101").append("userName", "Operator A").append("scadaNode", "FBP-HMI-01").append("loginAt", "01-11-2026 07:55:00").append("logoutAt", "01-11-2026 12:35:00")
                ));

        List<Document> samples = List.of(
                new Document("observedAt", "01-11-2026 08:10:00").append("stepNumber", 1).append("stepName", "Charging")
                        .append("metrics", new Document("Inlet Air Temperature (Set Point)", 32.0)
                                .append("Inlet Air Temperature", 25.0).append("Product Temperature", 24.0)
                                .append("Exhaust Air Temperature", 26.0).append("Inlet Air Flow (Tower) (Set Point)", 0.0)
                                .append("Inlet Air Flow (Tower)", 3.0).append("Spray Pump Speed", 0.0)
                                .append("Spray Rate", 0.0).append("Atomising Air Pressure", 0.0)
                                .append("Dehumidification Temperature", 40.0).append("Inlet Air Humidity RH.", 35.0)
                                .append("Inlet Air Dewpoint Temp.", 0.0).append("Spray Quantity Total", 0.0)),
                new Document("observedAt", "01-11-2026 09:00:00").append("stepNumber", 2).append("stepName", "Spraying")
                        .append("metrics", new Document("Inlet Air Temperature (Set Point)", 40.0)
                                .append("Inlet Air Temperature", 40.5).append("Product Temperature", 31.0)
                                .append("Exhaust Air Temperature", 31.5).append("Inlet Air Flow (Tower) (Set Point)", 2800.0)
                                .append("Inlet Air Flow (Tower)", 2810.0).append("Spray Pump Speed", 12.0)
                                .append("Spray Rate", 550.0).append("Atomising Air Pressure", 2.0)
                                .append("Dehumidification Temperature", 28.0).append("Inlet Air Humidity RH.", 30.0)
                                .append("Inlet Air Dewpoint Temp.", 0.0).append("Spray Quantity Total", 125.5))
        );

        List<Document> alarms = List.of(
                new Document("occurredTime", "01-11-2026 08:15:00").append("stepName", "Charging")
                        .append("alarmName", "INLET AIR TEMPERATURE (T104050) - ACTUAL VALUE < MIN")
                        .append("resolvedTime", "01-11-2026 08:20:00").append("durationMinutes", 5.0).append("severity", "WARNING")
        );

        List<Document> plcEvents = List.of(
                new Document("timestamp", "01-11-2026 08:55:00").append("stepName", "Spraying").append("userName", "Operator A")
                        .append("description", "Inlet Air Temperature Setpoint Changed").append("oldValue", "38").append("newValue", "40").append("reason", "Process Tuning")
        );

        byte[] pdfBytes = renderer.render(
                summary,
                new Document("instanceId", "WF-FBD-099").append("status", "QA_APPROVED"),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                samples,
                alarms,
                plcEvents,
                "FBP-02",
                "Supervisor B",
                "QA_EXECUTIVE",
                null
        );

        PdfReader reader = new PdfReader(pdfBytes);
        PdfTextExtractor extractor = new PdfTextExtractor(reader);
        StringBuilder fullText = new StringBuilder();
        for (int p = 1; p <= reader.getNumberOfPages(); p++) {
            fullText.append(extractor.getTextFromPage(p)).append("\n");
        }
        String text = fullText.toString();
        String normText = text.replaceAll("\\s+", " ");

        assertTrue(normText.contains("HV0026099-TEST"));
        assertTrue(normText.contains("FBP-02"));
        assertTrue(normText.contains("Operation: Drying"));
        assertTrue(normText.contains("Operation Time"));
        assertTrue(normText.contains("Step 1: Charging"));
        assertTrue(normText.contains("Step 2: Spraying"));
        assertTrue(normText.contains("BATCH STATISTICS"));
        assertTrue(normText.contains("125.5"));
        assertTrue(normText.contains("INLET AIR TEMPERATURE (T104050) - ACTUAL VALUE < MIN"));
        assertTrue(normText.contains("Inlet Air Temperature Setpoint Changed"));
        assertTrue(normText.contains("op101 (Operator A)"));
        reader.close();
    }
}
