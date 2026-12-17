package com.adavis.iiot.service;

import com.lowagie.text.pdf.PdfReader;
import com.lowagie.text.pdf.parser.PdfTextExtractor;
import org.bson.Document;
import org.junit.jupiter.api.Test;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.data.mongodb.core.query.Query;

import java.time.Instant;
import java.util.Date;
import java.util.List;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class CapsuleFillingBatchPdfTest {

    @Test
    void testCapsuleFillingPdfRendersCfEquipmentRecipeTelemetryAlarmsAndAudit() throws Exception {
        MongoTemplate mongoTemplate = mock(MongoTemplate.class);
        BatchPdfGeneratorService service = new BatchPdfGeneratorService(mongoTemplate);

        Document stage = new Document()
                .append("stageId", "STAGE-4")
                .append("stageName", "Capsule Filling")
                .append("equipmentId", "CF-01")
                .append("equipmentCode", "CF-01")
                .append("durationMinutes", 95.5)
                .append("capsulesProduced", 150000)
                .append("setWeightMg", 450.0)
                .append("approval", new Document("status", "APPROVED"))
                .append("stageStartAt", Date.from(Instant.parse("2026-10-01T08:00:00Z")))
                .append("stageEndAt", Date.from(Instant.parse("2026-10-01T09:35:30Z")));

        Document summary = new Document()
                .append("batchNo", "HUC26088")
                .append("lotNo", "NA")
                .append("productCode", "VENLAFAXINE-150")
                .append("productName", "Venlafaxine ER 150mg")
                .append("recipeName", "VENLAFAXINE-150")
                .append("equipmentId", "CF-01")
                .append("equipmentCode", "CF-01")
                .append("equipmentType", "CAP")
                .append("make", "ZRO90")
                .append("areaId", "AREA-CAP")
                .append("blockId", "PB2")
                .append("totalCapsulesProduced", 150000)
                .append("batchStartAt", Date.from(Instant.parse("2026-10-01T08:00:00Z")))
                .append("batchEndAt", Date.from(Instant.parse("2026-10-01T09:35:30Z")))
                .append("stages", List.of(stage));

        Document recipe = new Document()
                .append("batchNo", "HUC26088")
                .append("equipmentCode", "CF-01")
                .append("sections", List.of(
                        new Document("section", "OPERATIONAL SETPOINTS & DOSING SPECIFICATIONS")
                                .append("parameters", List.of(
                                        new Document("parameter", "MACHINE SPEED SETPOINT").append("value_string", "120 CPM"),
                                        new Document("parameter", "TARGET FILL WEIGHT (DOSE)").append("value_string", "450.0 mg")
                                ))
                ));

        Document telemetryRow = new Document()
                .append("observedAt", Date.from(Instant.parse("2026-10-01T08:15:00Z")))
                .append("batchNo", "HUC26088")
                .append("metrics", new Document()
                        .append("SPEED", 120.0)
                        .append("WEIGHT", 448.5)
                        .append("VACUUM", -0.58)
                        .append("FORCE", 44.2)
                        .append("CAPSULES_PRODUCED", 1500));

        Document alarmRow = new Document()
                .append("alarmName", "VACUUM FAULT")
                .append("occurredTime", "2026-10-01 08:20:00")
                .append("resolvedTime", "2026-10-01 08:21:30")
                .append("durationMinutes", 1.5);

        Document auditRow = new Document()
                .append("timestamp", "2026-10-01 08:00:05")
                .append("userName", "op_cf1")
                .append("actionCode", "BATCH_START")
                .append("comments", "Started CF-01 run");

        Document systemLogoutRow = new Document()
                .append("timestamp", "2026-10-01 08:05:00")
                .append("userName", "SYSTEM")
                .append("action", "User Logout")
                .append("actionCode", "User Logout")
                .append("comments", "Auto logoff");

        Document operatorLoginRow = new Document()
                .append("timestamp", "2026-10-01 08:06:00")
                .append("userName", "sn92466")
                .append("action", "New User Login")
                .append("actionCode", "New User Login")
                .append("comments", "Operator login");

        when(mongoTemplate.collectionExists("iiot_ts_batch_CF-01")).thenReturn(true);
        when(mongoTemplate.collectionExists("iiot_ts_alarm_CF-01")).thenReturn(true);
        when(mongoTemplate.collectionExists("iiot_ts_audit_CF-01")).thenReturn(true);
        when(mongoTemplate.collectionExists("iiot_batch_recipes")).thenReturn(true);

        when(mongoTemplate.findOne(any(Query.class), eq(Document.class), eq("iiot_batch_summary"))).thenReturn(summary);
        when(mongoTemplate.findOne(any(Query.class), eq(Document.class), eq("iiot_batch_recipes"))).thenReturn(recipe);
        when(mongoTemplate.find(any(Query.class), eq(Document.class), eq("iiot_ts_batch_CF-01"))).thenReturn(List.of(telemetryRow));
        when(mongoTemplate.find(any(Query.class), eq(Document.class), eq("iiot_ts_alarm_CF-01"))).thenReturn(List.of(alarmRow));
        when(mongoTemplate.find(any(Query.class), eq(Document.class), eq("iiot_ts_audit_CF-01")))
                .thenReturn(List.of(auditRow, systemLogoutRow, operatorLoginRow));
        when(mongoTemplate.find(any(Query.class), eq(Document.class), eq("iiot_workflow_action_history"))).thenReturn(List.of());
        when(mongoTemplate.find(any(Query.class), eq(Document.class), eq("iiot_workflow_audit_trail"))).thenReturn(List.of());

        BatchPdfGeneratorService.PdfGenerationResult result = service.generateAndStoreBatchPdf(
                "HUC26088", "NA", "CF-01", "TNT-0001", "PLNT-0001", "QA_USER", "FINAL_REVIEWER");

        assertNotNull(result);
        assertNotNull(result.getPdfBytes());
        assertTrue(result.getPdfBytes().length > 500);

        StringBuilder fullText = new StringBuilder();
        try (PdfReader reader = new PdfReader(result.getPdfBytes())) {
            PdfTextExtractor extractor = new PdfTextExtractor(reader);
            for (int p = 1; p <= reader.getNumberOfPages(); p++) {
                fullText.append(extractor.getTextFromPage(p)).append("\n");
            }
        }
        String text = fullText.toString();

        assertTrue(text.contains("BATCH PRODUCTION REPORT - CAPSULE FILLING MACHINE"), "Should show Capsule Filling Machine in FBP report title");
        assertTrue(text.contains("CAPSULE FILLING MACHINE"), "Should show Capsule Filling Machine in header");
        assertTrue(text.contains("CF-01"), "Should show CF-01 equipment ID");
        assertTrue(text.contains("150000 Capsules"), "Should show capsule batch size");
        assertTrue(text.contains("PROCESS REPORT (SET PARAMETERS, OPERATIONAL DATA & MIN/MAX)"), "Should show flat FBP-style process report heading");
        assertFalse(text.contains("STAGE-WISE PROCESS REPORT"), "Non-stage equipment must NOT show stage-wise heading");
        assertFalse(text.contains("Stage Name:"), "Non-stage equipment must NOT show Stage Name banners");
        assertTrue(text.contains("MACHINE SPEED SETPOINT"), "Should show CF recipe parameters");
        assertTrue(text.contains("Machine Speed"), "Should show CF telemetry header");
        assertTrue(text.contains("Filling Weight"), "Should show CF weight header");
        assertTrue(text.contains("450.0"), "Should show target filling weight setpoint");
        assertTrue(text.contains("448.5"), "Should show actual filling weight telemetry");
        assertTrue(text.contains("1500"), "Should show capsules produced telemetry");
        assertTrue(text.contains("EQUIPMENT ALARM REPORT"), "Should show FBP-style alarm section header");
        assertTrue(text.contains("VACUUM FAULT"), "Should show CF alarm");
        assertTrue(text.contains("01:30"), "Should show CF alarm duration formatted as mm:ss");
        assertTrue(text.contains("AUDIT TRAIL LOG"), "Should show FBP-style audit trail section header");
        assertTrue(text.contains("BATCH_START"), "Should show CF audit event");
        assertTrue(text.contains("sn92466"), "Should show operator login in USER LOGIN / LOGOUT AUDIT");
        int loginIdx = text.indexOf("USER LOGIN / LOGOUT AUDIT");
        int paramIdx = text.indexOf("PROCESS REPORT (SET PARAMETERS, OPERATIONAL DATA & MIN/MAX)");
        assertTrue(loginIdx >= 0 && paramIdx > loginIdx);
        String loginSection = text.substring(loginIdx, paramIdx);
        assertFalse(loginSection.contains("SYSTEM"), "USER LOGIN / LOGOUT AUDIT should exclude SYSTEM rows");
        assertTrue(text.contains("BATCH REPORT REVIEW & APPROVAL RECORD"), "Should show FBP-style workflow sign-off header");
        assertTrue(text.contains("PRINT CONTROLLED SUMMARY & TRACEABILITY LOG"), "Should show controlled print summary header");
        assertTrue(text.contains("OFFICIAL REGULATORY RECORD"), "Approved batch should show OFFICIAL REGULATORY RECORD watermark");
        assertFalse(text.contains("UNAPPROVED DRAFT"), "Approved batch should NOT show UNAPPROVED DRAFT watermark");
        assertFalse(text.contains("Impeller Spd"), "Should NOT fall back to RMG telemetry columns");
        assertFalse(text.contains("DRY CYCLE 1 - IMPELLER"), "Should NOT fall back to RMG parameter settings");
    }

    @Test
    void testNonStageEquipmentsUseFbpFormatWithoutStages() throws Exception {
        MongoTemplate mongoTemplate = mock(MongoTemplate.class);
        BatchPdfGeneratorService service = new BatchPdfGeneratorService(mongoTemplate);

        for (String[] pair : new String[][]{
                {"MB003", "RAPID MIXER GRANULATOR"},
                {"MB004", "FLUID BED DRYER"},
                {"MB005", "OCTAGONAL BLENDER"},
                {"MB041", "AUTO COATER"}
        }) {
            String eq = pair[0];
            String expectedName = pair[1];
            Document summary = new Document("batchNo", "TEST-FLAT-01")
                    .append("lotNo", "NA")
                    .append("equipmentId", eq)
                    .append("equipmentCode", eq)
                    .append("productName", "Test Product")
                    .append("overallStatus", "APPROVED")
                    .append("stages", List.of(new Document("equipmentCode", eq)
                            .append("approval", new Document("status", "APPROVED"))));
            when(mongoTemplate.findOne(any(Query.class), eq(Document.class), eq("iiot_batch_summary"))).thenReturn(summary);
            when(mongoTemplate.findOne(any(Query.class), eq(Document.class), eq("iiot_workflow_instances"))).thenReturn(null);

            BatchPdfGeneratorService.PdfGenerationResult res = service.generateAndStoreBatchPdf(
                    "TEST-FLAT-01", "NA", eq, "TNT-0001", "PLNT-0001", "QA_USER", "FINAL_REVIEWER");

            StringBuilder fullText = new StringBuilder();
            try (PdfReader reader = new PdfReader(res.getPdfBytes())) {
                PdfTextExtractor extractor = new PdfTextExtractor(reader);
                for (int p = 1; p <= reader.getNumberOfPages(); p++) {
                    fullText.append(extractor.getTextFromPage(p)).append("\n");
                }
            }
            String text = fullText.toString().replaceAll("\\s+", " ");
            assertTrue(text.contains("BATCH PRODUCTION REPORT - " + expectedName), eq + " should use FBP title for " + expectedName);
            assertTrue(text.contains("PROCESS REPORT (SET PARAMETERS, OPERATIONAL DATA & MIN/MAX)"), eq + " should use flat process report");
            assertFalse(text.contains("STAGE-WISE PROCESS REPORT"), eq + " must not show stage-wise heading");
            assertFalse(text.contains("Stage Name:"), eq + " must not show stage banners");
            assertTrue(text.contains("EQUIPMENT ALARM REPORT"), eq + " should include FBP alarm section");
            assertTrue(text.contains("AUDIT TRAIL LOG"), eq + " should include FBP audit section");
        }
    }
}
