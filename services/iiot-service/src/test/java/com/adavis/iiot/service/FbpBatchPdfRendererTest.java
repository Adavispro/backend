package com.adavis.iiot.service;

import com.lowagie.text.pdf.PdfReader;
import com.lowagie.text.pdf.parser.PdfTextExtractor;
import org.bson.Document;
import org.junit.jupiter.api.Test;

import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

class FbpBatchPdfRendererTest {

    private static Document baseSummary() {
        return new Document("batchNo", "HV0026034-DRUG")
                .append("lotNo", "01 of 01")
                .append("equipmentId", "FBP-02")
                .append("equipmentName", "FLUID BED PROCESSOR")
                .append("productName", "Venlafaxine ER")
                .append("productCode", "PRD-001")
                .append("recipeName", "DRUG-RECIPE")
                .append("recipeVersion", "1.00")
                .append("batchStartAt", "30-10-2026 19:00:00")
                .append("batchEndAt", "30-10-2026 21:00:00");
    }

    private static String extractAllText(byte[] pdfBytes) throws Exception {
        PdfReader reader = new PdfReader(pdfBytes);
        PdfTextExtractor extractor = new PdfTextExtractor(reader);
        StringBuilder sb = new StringBuilder();
        for (int p = 1; p <= reader.getNumberOfPages(); p++) {
            sb.append(extractor.getTextFromPage(p)).append("\n");
        }
        return sb.toString();
    }

    private static String sliceAlarmReportSection(String fullText) {
        int start = fullText.indexOf("EQUIPMENT ALARM REPORT");
        assertTrue(start >= 0, "Expected EQUIPMENT ALARM REPORT section in PDF");
        int end = fullText.indexOf("AUDIT TRAIL LOG", start);
        return end > start ? fullText.substring(start, end) : fullText.substring(start);
    }

    private static int countOccurrences(String haystack, String needle) {
        int count = 0;
        int idx = 0;
        while ((idx = haystack.indexOf(needle, idx)) >= 0) {
            count++;
            idx += needle.length();
        }
        return count;
    }

    @Test
    void testParentChildAlarmShowsDurationOnlyOnceOnParent() throws Exception {
        // Deliberately pass child 45-1 before parent 45 to also verify deterministic sorting
        List<Document> alarms = List.of(
                new Document("alarmCode", "ALM-45")
                        .append("alarmSubNo", "1")
                        .append("alarmName", "INLET AIR TEMPERATURE (T104050) - ACTUAL VALUE < MIN")
                        .append("stepName", "Charging")
                        .append("occurredTime", "30/10/2026 19:43:14")
                        .append("resolvedTime", "30/10/2026 19:55:30"),
                new Document("alarmCode", "ALM-45")
                        .append("alarmSubNo", "0")
                        .append("alarmName", "INLET AIR TEMPERATURE (T104050)")
                        .append("stepName", "Charging")
                        .append("occurredTime", "30/10/2026 19:43:14")
                        .append("resolvedTime", "30/10/2026 19:55:30")
        );

        byte[] pdfBytes = new FbpBatchPdfRenderer().render(
                baseSummary(),
                new Document("instanceId", "WF-1").append("status", "QA_APPROVED"),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                alarms,
                Collections.emptyList(),
                "FBP-02",
                "QA Reviewer",
                "QA_EXECUTIVE",
                null
        );

        String alarmSection = sliceAlarmReportSection(extractAllText(pdfBytes));
        assertEquals(1, countOccurrences(alarmSection, "12:16"),
                "Duration 12:16 must appear only once for parent/child pair 45 and 45-1:\n" + alarmSection);

        String normalized = alarmSection.replaceAll("\\s+", " ");
        int outgoing45Idx = normalized.indexOf("30/10/2026 19:55:30Alarm OutgoingCharging[ 45 ] INLET AIR TEMPERATURE (T104050)");
        int outgoing45SubIdx = normalized.indexOf("30/10/2026 19:55:30Alarm OutgoingCharging [ 45-1 ]");
        assertTrue(outgoing45Idx >= 0, "Expected parent Alarm Outgoing row:\n" + alarmSection);
        assertTrue(outgoing45SubIdx > outgoing45Idx, "Parent [ 45 ] must sort directly above child [ 45-1 ]:\n" + alarmSection);

        String parentRowSlice = normalized.substring(outgoing45Idx, outgoing45SubIdx);
        assertTrue(parentRowSlice.contains("12:16"), "Parent row must carry 12:16 duration:\n" + parentRowSlice);
    }

    @Test
    void testMultiChildUnderOneParentShowsDurationOnlyOnParent() throws Exception {
        List<Document> alarms = List.of(
                new Document("alarmCode", "ALM-143")
                        .append("alarmSubNo", "0")
                        .append("alarmName", "FILTER LIFTING DEVICE SEAL (X204930/X204940)")
                        .append("stepName", "Charging")
                        .append("occurredTime", "30/10/2026 19:26:15")
                        .append("resolvedTime", "30/10/2026 19:32:56"), // 06:41
                new Document("alarmCode", "ALM-143")
                        .append("alarmSubNo", "1")
                        .append("alarmName", "FILTER LIFTING DEVICE SEAL (X204930/X204940) - FEEDBACK SIGNAL FAULT: INFLATED")
                        .append("stepName", "Charging")
                        .append("occurredTime", "30/10/2026 19:26:15")
                        .append("resolvedTime", "30/10/2026 19:32:56"), // 06:41
                new Document("alarmCode", "ALM-143")
                        .append("alarmSubNo", "3")
                        .append("alarmName", "FILTER LIFTING DEVICE SEAL (X204930/X204940) - LEAK")
                        .append("stepName", "Charging")
                        .append("occurredTime", "30/10/2026 19:31:29")
                        .append("resolvedTime", "30/10/2026 19:32:56")  // 01:27
        );

        byte[] pdfBytes = new FbpBatchPdfRenderer().render(
                baseSummary(),
                new Document("instanceId", "WF-2").append("status", "QA_APPROVED"),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                alarms,
                Collections.emptyList(),
                "FBP-02",
                "QA Reviewer",
                "QA_EXECUTIVE",
                null
        );

        String alarmSection = sliceAlarmReportSection(extractAllText(pdfBytes));
        assertEquals(1, countOccurrences(alarmSection, "06:41"),
                "Parent episode duration 06:41 should appear only once:\n" + alarmSection);
        assertEquals(0, countOccurrences(alarmSection, "01:27"),
                "Covered child 143-3 duration 01:27 should be suppressed in favor of parent:\n" + alarmSection);
    }

    @Test
    void testOrphanChildOrParentAfterBatchEndPreservesChildDuration() throws Exception {
        List<Document> alarms = List.of(
                // Orphan child (no parent 78)
                new Document("alarmCode", "ALM-78")
                        .append("alarmSubNo", "1")
                        .append("alarmName", "INLET AIR FLOW FB(F100010) - IS NOT ESTABLISHED")
                        .append("stepName", "Pre-warming")
                        .append("occurredTime", "30/10/2026 19:10:00")
                        .append("resolvedTime", "30/10/2026 19:12:24"), // 02:24
                // Parent resolves after batchEndAt (21:00:00), child resolves before batchEndAt
                new Document("alarmCode", "ALM-101")
                        .append("alarmSubNo", "0")
                        .append("alarmName", "PRODUCT TEMPERATURE FB (T202010)")
                        .append("stepName", "Heating")
                        .append("occurredTime", "30/10/2026 20:40:00")
                        .append("resolvedTime", "30/10/2026 21:15:00"),
                new Document("alarmCode", "ALM-101")
                        .append("alarmSubNo", "1")
                        .append("alarmName", "PRODUCT TEMPERATURE FB (T202010) - ACTUAL VALUE < MIN")
                        .append("stepName", "Heating")
                        .append("occurredTime", "30/10/2026 20:40:00")
                        .append("resolvedTime", "30/10/2026 20:45:00")  // 05:00
        );

        byte[] pdfBytes = new FbpBatchPdfRenderer().render(
                baseSummary(),
                new Document("instanceId", "WF-3").append("status", "QA_APPROVED"),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                alarms,
                Collections.emptyList(),
                "FBP-02",
                "QA Reviewer",
                "QA_EXECUTIVE",
                null
        );

        String alarmSection = sliceAlarmReportSection(extractAllText(pdfBytes));
        assertEquals(1, countOccurrences(alarmSection, "02:24"),
                "Orphan child 78-1 must retain its duration 02:24:\n" + alarmSection);
        assertEquals(1, countOccurrences(alarmSection, "05:00"),
                "Child 101-1 must retain its duration 05:00 when parent clears after batchEndAt:\n" + alarmSection);
    }

    @Test
    void testFbp02MakeModelAlwaysRendersGlattGfbPro300() throws Exception {
        Document summary = baseSummary()
                .append("equipmentName", "Fluid Bed Processor (FBP-02)")
                .append("make", "ACG PHARMA")
                .append("processType", "CUSTOM_PROCESS_TYPE_VAL")
                .append("printCount", 5)
                .append("lastPrintedBy", "super_admin")
                .append("lastPrintedAt", "2026-12-15T11:08:51Z")
                .append("lastPrintReason", "test")
                .append("printHistory", List.of(
                        new Document("copyNo", 5)
                                .append("printedBy", "super_admin")
                                .append("userRole", "Platform Super Administrator")
                                .append("printedAt", "2026-12-15T11:08:51Z")
                                .append("reason", "test")
                ));

        byte[] pdfBytes = new FbpBatchPdfRenderer().render(
                summary,
                new Document("instanceId", "WF-4").append("status", "QA_APPROVED"),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                "FBP-02",
                "QA Reviewer",
                "QA_EXECUTIVE",
                null
        );

        String text = extractAllText(pdfBytes);
        assertTrue(text.contains("GLATT GFB PRO 300"), "FBP-02 header must display GLATT GFB PRO 300:\n" + text);
        assertFalse(text.contains("ACG PHARMA"), "FBP-02 header must not display stale ACG PHARMA make:\n" + text);
        assertFalse(text.contains("Printed On:"), "Header must not include Printed On timestamp:\n" + text);
        assertFalse(text.contains("Process Type:"), "Batch overview must not include Process Type label:\n" + text);
        assertFalse(text.contains("CUSTOM_PROCESS_TYPE_VAL"), "Batch overview must not include Process Type value:\n" + text);
        assertFalse(text.contains("Status Transition"), "Workflow table must not include Status Transition column:\n" + text);
        assertFalse(text.contains("PENDING -> UNDER REVIEW"), "Workflow table must not include transition values:\n" + text);
        assertFalse(text.contains("CONTROLLED COPIES TRACEABILITY LOG"), "Controlled copies traceability log must be removed:\n" + text);
        assertFalse(text.contains("Copy #5"), "Copy rows must not be rendered:\n" + text);
        assertFalse(text.contains("Controlled Print Count:"), "Old Controlled Print Count label must be replaced:\n" + text);
        assertFalse(text.contains("5 Copies"), "Old Copies wording must be replaced:\n" + text);
        assertTrue(text.contains("Print Copy No.:"), "Print Copy No. label must be rendered:\n" + text);
        assertTrue(text.contains("#5"), "Last printed copy number #5 must be rendered:\n" + text);
    }

    @Test
    void testWorkflowActionLabelsMappedToReportRoles() throws Exception {
        List<Document> historyList = List.of(
                new Document("actionCode", "SUBMIT_FOR_REVIEW")
                        .append("performedBy", "op_user")
                        .append("performerRole", "Production Operator")
                        .append("timestamp", "30/10/2026 21:05:00")
                        .append("esignatureReason", "Workflow Stage Transition Sign-off")
                        .append("comments", "op_remark"),
                new Document("actionCode", "SUBMIT_FOR_APPROVAL")
                        .append("performedBy", "rev_user")
                        .append("performerRole", "Production Reviewer")
                        .append("timestamp", "30/10/2026 21:10:00")
                        .append("esignatureReason", "Workflow Stage Transition Sign-off")
                        .append("comments", "rev_remark"),
                new Document("actionCode", "APPROVE")
                        .append("performedBy", "qa_user")
                        .append("performerRole", "Final Reviewer")
                        .append("timestamp", "30/10/2026 21:15:00")
                        .append("esignatureReason", "Batch Stage Release Approval")
                        .append("comments", "qa_remark")
        );

        byte[] fromHistory = new FbpBatchPdfRenderer().render(
                baseSummary(),
                new Document("instanceId", "WF-5").append("status", "QA_APPROVED"),
                historyList,
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                "FBP-02",
                "QA Reviewer",
                "QA_EXECUTIVE",
                null
        );

        String histText = extractAllText(fromHistory);
        int histStart = histText.indexOf("BATCH REPORT REVIEW & APPROVAL RECORD");
        int histEnd = histText.indexOf("PRINT CONTROLLED SUMMARY", histStart);
        String histWf = histText.substring(histStart, histEnd);
        assertTrue(histWf.contains("Remarks"), "Workflow table header must be Remarks:\n" + histWf);
        assertFalse(histWf.contains("E-Signature & Details"), "Old E-Signature & Details header must not appear:\n" + histWf);
        assertTrue(histWf.contains("op_remark") && histWf.contains("rev_remark") && histWf.contains("qa_remark"),
                "Remarks column must show comment values:\n" + histWf);
        assertFalse(histWf.contains("Reason:"), "Remarks column must not include Reason prefix:\n" + histWf);
        assertFalse(histWf.contains("Comments:"), "Remarks column must not include Comments prefix:\n" + histWf);
        assertFalse(histWf.contains("Workflow Stage Transition Sign-off"), "Remarks column must not show esignatureReason:\n" + histWf);
        assertTrue(histWf.contains("Report Generated By"), "Expected Report Generated By in workflow table:\n" + histWf);
        assertTrue(histWf.contains("Report Reviewed By"), "Expected Report Reviewed By in workflow table:\n" + histWf);
        assertTrue(histWf.contains("Report Approved By"), "Expected Report Approved By in workflow table:\n" + histWf);
        assertFalse(histWf.contains("SUBMIT FOR REVIEW"), "Old SUBMIT FOR REVIEW label must not appear:\n" + histWf);
        assertFalse(histWf.contains("SUBMIT FOR APPROVAL"), "Old SUBMIT FOR APPROVAL label must not appear:\n" + histWf);

        Document stageApprovalSummary = baseSummary().append("stages", List.of(
                new Document("equipmentCode", "FBP-02").append("approval", new Document()
                        .append("requestedBy", "op_user")
                        .append("requestedAt", "30/10/2026 21:05:00")
                        .append("reviewedBy", "rev_user")
                        .append("reviewedAt", "30/10/2026 21:10:00")
                        .append("approvedBy", "qa_user")
                        .append("approvedAt", "30/10/2026 21:15:00")
                        .append("comments", "stage_approved_remark"))
        ));

        byte[] fromStage = new FbpBatchPdfRenderer().render(
                stageApprovalSummary,
                new Document("instanceId", "WF-6").append("status", "QA_APPROVED"),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                "FBP-02",
                "QA Reviewer",
                "QA_EXECUTIVE",
                null
        );

        String stageText = extractAllText(fromStage);
        int stageStart = stageText.indexOf("BATCH REPORT REVIEW & APPROVAL RECORD");
        int stageEnd = stageText.indexOf("PRINT CONTROLLED SUMMARY", stageStart);
        String stageWf = stageText.substring(stageStart, stageEnd);
        assertTrue(stageWf.contains("Remarks"), "Stage fallback table header must be Remarks:\n" + stageWf);
        assertTrue(stageWf.contains("stage_approved_remark"), "Stage fallback must show approval comment value:\n" + stageWf);
        assertFalse(stageWf.contains("Reason:"), "Stage fallback must not include Reason prefix:\n" + stageWf);
        assertFalse(stageWf.contains("Comments:"), "Stage fallback must not include Comments prefix:\n" + stageWf);
        assertTrue(stageWf.contains("Report Generated By"), "Stage fallback must render Report Generated By:\n" + stageWf);
        assertTrue(stageWf.contains("Report Reviewed By"), "Stage fallback must render Report Reviewed By:\n" + stageWf);
        assertTrue(stageWf.contains("Report Approved By"), "Stage fallback must render Report Approved By:\n" + stageWf);
        assertFalse(stageWf.contains("SUBMIT FOR REVIEW"), "Stage fallback must not render SUBMIT FOR REVIEW:\n" + stageWf);
        assertFalse(stageWf.contains("SUBMIT FOR APPROVAL"), "Stage fallback must not render SUBMIT FOR APPROVAL:\n" + stageWf);
    }

    @Test
    void testDryingAndCoolingSetParametersExcludeSpecificTempsButKeepOperationalData() throws Exception {
        List<Document> samples = List.of(
                new Document("observedAt", "30-10-2026 19:10:00")
                        .append("stepNumber", 4)
                        .append("stepName", "Drying")
                        .append("metrics", new Document("Inlet Air Temperature (Set Point)", 40.0)
                                .append("Inlet Air Temperature", 40.2)
                                .append("Product Temperature", 34.5)
                                .append("Exhaust Air Temperature", 35.0)
                                .append("Inlet Air Flow (Tower) (Set Point)", 2900.0)
                                .append("Inlet Air Flow (Tower)", 2895.0)
                                .append("Inlet Air Humidity RH.", 20.0)
                                .append("Dehumidification Temperature", 28.0)),
                new Document("observedAt", "30-10-2026 19:30:00")
                        .append("stepNumber", 5)
                        .append("stepName", "Cooling")
                        .append("metrics", new Document("Inlet Air Temperature (Set Point)", 25.0)
                                .append("Inlet Air Temperature", 26.1)
                                .append("Product Temperature", 30.2)
                                .append("Exhaust Air Temperature", 31.0)
                                .append("Inlet Air Flow (Tower) (Set Point)", 2050.0)
                                .append("Inlet Air Flow (Tower)", 2048.0)
                                .append("Inlet Air Humidity RH.", 25.0)
                                .append("Dehumidification Temperature", 28.0))
        );

        byte[] pdfBytes = new FbpBatchPdfRenderer().render(
                baseSummary(),
                new Document("instanceId", "WF-7").append("status", "QA_APPROVED"),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                samples,
                Collections.emptyList(),
                Collections.emptyList(),
                "FBP-02",
                "QA Reviewer",
                "QA_EXECUTIVE",
                null
        );

        String text = extractAllText(pdfBytes);

        // Drying Set Parameter vs Operational Data vs Separate Min/Max rows (no repeated header)
        int dryStart = text.indexOf("Stage Name: Drying");
        int dryOpStart = text.indexOf("Operational Data (Set Value / Actual Value)", dryStart);
        int dryMinStart = text.indexOf("\n Min ", dryOpStart);
        int coolStart = text.indexOf("Stage Name: Cooling", dryMinStart);
        assertTrue(dryMinStart > dryOpStart, "Drying must have Min/Max rows after Operational Data");
        String drySetSection = text.substring(dryStart, dryOpStart);
        String dryOpSection = text.substring(dryOpStart, coolStart);

        assertTrue(drySetSection.contains("Inlet Air Temperature"), "Drying Set Parameter must keep Inlet Air Temperature:\n" + drySetSection);
        assertFalse(drySetSection.contains("Product Temperature"), "Drying Set Parameter must exclude Product Temperature:\n" + drySetSection);
        assertTrue(dryOpSection.contains("Prod Temp"), "Drying Operational Data must still include Prod Temp:\n" + dryOpSection);
        assertFalse(dryOpSection.contains("Stage Min / Max Summary"), "Min/Max table must not repeat Stage Min / Max Summary header:\n" + dryOpSection);
        assertTrue(dryOpSection.contains("Min") && dryOpSection.contains("Max"),
                "Separate Min/Max table must include Min and Max rows:\n" + dryOpSection);

        // Cooling Set Parameter vs Operational Data vs Separate Min/Max rows
        int coolOpStart = text.indexOf("Operational Data (Set Value / Actual Value)", coolStart);
        int rbeStart = text.indexOf("REVIEW BY EXCEPTIONS", coolOpStart);
        String coolSetSection = text.substring(coolStart, coolOpStart);
        String coolOpSection = text.substring(coolOpStart, rbeStart);

        assertTrue(coolSetSection.contains("Product Temperature"), "Cooling Set Parameter must keep Product Temperature:\n" + coolSetSection);
        assertFalse(coolSetSection.contains("Inlet Air Temperature"), "Cooling Set Parameter must exclude Inlet Air Temperature:\n" + coolSetSection);
        assertTrue(coolOpSection.contains("Inlet Temp"), "Cooling Operational Data must still include Inlet Temp:\n" + coolOpSection);
        assertFalse(coolOpSection.contains("Stage Min / Max Summary"), "Min/Max table must not repeat Stage Min / Max Summary header:\n" + coolOpSection);
        assertTrue(coolOpSection.contains("Min") && coolOpSection.contains("Max"),
                "Separate Cooling Min/Max table must include Min and Max rows:\n" + coolOpSection);
    }

    @Test
    void testSampleByIntervalAlwaysCapturesStartAndEndAcrossAnyIntervalWithoutDuplicates() {
        FbpBatchPdfRenderer renderer = new FbpBatchPdfRenderer();
        Instant base = Instant.parse("2026-10-30T13:30:00Z"); // 19:00:00 IST

        // 1. 14-minute operation with 15-min interval (30s samples -> 29 rows): must capture exactly 2 records (start + end)
        List<Document> fourteenMinRows = new ArrayList<>();
        for (int sec = 0; sec <= 14 * 60; sec += 30) {
            fourteenMinRows.add(new Document("observedAt", base.plusSeconds(sec)));
        }
        List<Document> fourteenSampled = renderer.sampleByInterval(fourteenMinRows, Duration.ofMinutes(15));
        assertEquals(2, fourteenSampled.size(), "14-min operation at 15-min interval must capture start and completion");
        assertSame(fourteenMinRows.get(0), fourteenSampled.get(0));
        assertSame(fourteenMinRows.get(fourteenMinRows.size() - 1), fourteenSampled.get(1));

        // 2. 30-minute operation aligning on exact 15-min ticks: [0m, 15m, 30m] with NO duplicate at 30m
        List<Document> thirtyMinRows = new ArrayList<>();
        for (int sec = 0; sec <= 30 * 60; sec += 30) {
            thirtyMinRows.add(new Document("observedAt", base.plusSeconds(sec)));
        }
        List<Document> thirtySampled = renderer.sampleByInterval(thirtyMinRows, Duration.ofMinutes(15));
        assertEquals(3, thirtySampled.size(), "30-min exact-boundary run must capture 0m, 15m, 30m without duplicates");
        assertEquals(base, thirtySampled.get(0).get("observedAt"));
        assertEquals(base.plusSeconds(15 * 60), thirtySampled.get(1).get("observedAt"));
        assertEquals(base.plusSeconds(30 * 60), thirtySampled.get(2).get("observedAt"));

        // 3. 15m 10s operation: captures 0m, 15m tick, and 15m10s completion (even though <30s after tick)
        List<Document> slightlyOverRows = new ArrayList<>();
        for (int sec = 0; sec <= 15 * 60; sec += 30) {
            slightlyOverRows.add(new Document("observedAt", base.plusSeconds(sec)));
        }
        slightlyOverRows.add(new Document("observedAt", base.plusSeconds(15 * 60 + 10)));
        List<Document> slightlyOverSampled = renderer.sampleByInterval(slightlyOverRows, Duration.ofMinutes(15));
        assertEquals(3, slightlyOverSampled.size());
        assertEquals(base.plusSeconds(15 * 60 + 10), slightlyOverSampled.get(2).get("observedAt"));

        // 4. Arbitrary 10-second interval over a 24-second operation: captures t=0, t=10s, t=20s, t=24s
        List<Document> shortIntervalRows = new ArrayList<>();
        for (int sec = 0; sec <= 24; sec += 2) {
            shortIntervalRows.add(new Document("observedAt", base.plusSeconds(sec)));
        }
        List<Document> shortIntervalSampled = renderer.sampleByInterval(shortIntervalRows, Duration.ofSeconds(10));
        assertEquals(List.of(base, base.plusSeconds(10), base.plusSeconds(20), base.plusSeconds(24)),
                shortIntervalSampled.stream().map(d -> d.get("observedAt")).toList());

        // 5. Single-record operation: returns 1 record without duplication
        List<Document> single = renderer.sampleByInterval(List.of(fourteenMinRows.get(0)), Duration.ofMinutes(15));
        assertEquals(1, single.size());
    }

    @Test
    void testStageWiseAndFlatOperationalPdfIncludeStartAndCompletionForShortAndAlignedStages() throws Exception {
        List<Document> samples = new ArrayList<>();
        Instant start = Instant.parse("2026-10-30T13:30:00Z"); // 30/10 19:00:00 IST

        // Drying stage: 14 minutes (19:00:00 to 19:14:00, every 30s)
        for (int sec = 0; sec <= 14 * 60; sec += 30) {
            samples.add(new Document("observedAt", start.plusSeconds(sec))
                    .append("stepNumber", 4)
                    .append("stepName", "Drying")
                    .append("metrics", new Document("Inlet Air Temperature", 40.0).append("Product Temperature", 35.0)));
        }
        // Cooling stage: 30 minutes (19:15:00 to 19:45:00, every 30s) -> exact 15m tick at 19:30:00 and completion at 19:45:00
        Instant coolBase = start.plusSeconds(15 * 60);
        for (int sec = 0; sec <= 30 * 60; sec += 30) {
            samples.add(new Document("observedAt", coolBase.plusSeconds(sec))
                    .append("stepNumber", 5)
                    .append("stepName", "Cooling")
                    .append("metrics", new Document("Inlet Air Temperature", 25.0).append("Product Temperature", 30.0)));
        }

        byte[] stagePdf = new FbpBatchPdfRenderer().render(
                baseSummary(),
                new Document("instanceId", "WF-8").append("status", "QA_APPROVED"),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                samples,
                Collections.emptyList(),
                Collections.emptyList(),
                "FBP-02",
                "QA Reviewer",
                "QA_EXECUTIVE",
                null
        );

        String stageText = extractAllText(stagePdf);
        int dryOp = stageText.indexOf("Operational Data (Set Value / Actual Value) - 15 Min Intervals", stageText.indexOf("Stage Name: Drying"));
        int dryEnd = stageText.indexOf("Stage Name: Cooling", dryOp);
        String dryOpSection = stageText.substring(dryOp, dryEnd);
        assertEquals(1, countOccurrences(dryOpSection, "30/10 19:00:00"), "Drying must include start record:\n" + dryOpSection);
        assertEquals(1, countOccurrences(dryOpSection, "30/10 19:14:00"), "Drying must include 14-min completion record:\n" + dryOpSection);

        int coolOp = stageText.indexOf("Operational Data (Set Value / Actual Value) - 15 Min Intervals", stageText.indexOf("Stage Name: Cooling"));
        int coolEnd = stageText.indexOf("REVIEW BY EXCEPTIONS", coolOp);
        String coolOpSection = stageText.substring(coolOp, coolEnd);
        assertEquals(1, countOccurrences(coolOpSection, "30/10 19:15:00"), "Cooling must include start record:\n" + coolOpSection);
        assertEquals(1, countOccurrences(coolOpSection, "30/10 19:30:00"), "Cooling must include 15-min intermediate tick:\n" + coolOpSection);
        assertEquals(1, countOccurrences(coolOpSection, "30/10 19:45:00"), "Cooling completion on 30-min tick must appear once without duplicate:\n" + coolOpSection);

        // Flat layout (non-FBP equipment) must show all recorded data without interval filtering
        List<Document> flatSamples = samples.subList(0, 29);
        Document flatSummary = baseSummary().append("operationalIntervalMinutes", 5);
        byte[] flatPdf = new FbpBatchPdfRenderer().renderFlat(
                flatSummary,
                new Document("instanceId", "WF-9").append("status", "QA_APPROVED"),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                flatSamples,
                Collections.emptyList(),
                Collections.emptyList(),
                "MB004",
                "QA Reviewer",
                "QA_EXECUTIVE",
                null
        );
        String flatText = extractAllText(flatPdf);
        int flatOp = flatText.indexOf("Operational Data (Set Value / Actual Value)");
        int flatEnd = flatText.indexOf("REVIEW BY EXCEPTIONS", flatOp);
        String flatOpSection = flatText.substring(flatOp, flatEnd);
        assertFalse(flatOpSection.contains("Min Intervals"), "Flat report header must not display interval filtering:\n" + flatOpSection);
        assertFalse(flatOpSection.contains("Batch Min / Max Summary"), "Flat Min/Max table must not repeat Batch Min / Max Summary header:\n" + flatOpSection);
        assertEquals(1, countOccurrences(flatOpSection, "30/10 19:00:00"), "Flat report must include start record:\n" + flatOpSection);
        assertEquals(1, countOccurrences(flatOpSection, "30/10 19:00:30"), "Flat report must include intermediate 30s record:\n" + flatOpSection);
        assertEquals(1, countOccurrences(flatOpSection, "30/10 19:05:00"), "Flat report must include 5-min tick:\n" + flatOpSection);
        assertEquals(1, countOccurrences(flatOpSection, "30/10 19:10:00"), "Flat report must include 10-min tick:\n" + flatOpSection);
        assertEquals(1, countOccurrences(flatOpSection, "30/10 19:14:00"), "Flat report must include 14-min completion record:\n" + flatOpSection);
    }

    @Test
    void testReviewByExceptionsEvaluatesAllOperationalDataAcrossStagesAndHandlesEdgeCases() throws Exception {
        Instant start = Instant.parse("2026-10-30T13:30:00Z"); // 30/10 19:00:00 IST
        List<Document> samples = List.of(
                new Document("observedAt", start)
                        .append("stepNumber", 4)
                        .append("stepName", "Drying")
                        .append("metrics", new Document("Inlet Air Temperature", 40.0)
                                .append("Inlet Air Flow (Tower)", 2900.0)
                                .append("Product Temperature", 32.0)),
                new Document("observedAt", start.plusSeconds(60))
                        .append("stepNumber", 4)
                        .append("stepName", "Drying")
                        .append("metrics", new Document("Inlet Air Temperature", 55.5) // > 50.0 -> Out of Limit
                                .append("Inlet Air Flow (Tower)", 1100.0)            // < 1263 -> Out of Limit
                                .append("Product Temperature", "NON_NUMERIC_ERR")),  // non-numeric handled cleanly
                new Document("observedAt", start.plusSeconds(120))
                        .append("stepNumber", 5)
                        .append("stepName", "Cooling")
                        .append("metrics", new Document("Inlet Air Temperature", 25.0)
                                .append("Inlet Air Flow (Tower)", 2050.0)
                                .append("Product Temperature", 20.0))                // < 25.0 -> Out of Limit
        );

        byte[] stagePdf = new FbpBatchPdfRenderer().render(
                baseSummary(),
                new Document("instanceId", "WF-10").append("status", "QA_APPROVED"),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                samples,
                Collections.emptyList(),
                Collections.emptyList(),
                "FBP-02",
                "QA Reviewer",
                "QA_EXECUTIVE",
                null
        );

        String text = extractAllText(stagePdf);
        int rbeStart = text.indexOf("REVIEW BY EXCEPTIONS");
        int rbeEnd = text.indexOf("EQUIPMENT ALARM REPORT", rbeStart);
        assertTrue(rbeStart >= 0 && rbeEnd > rbeStart, "Expected REVIEW BY EXCEPTIONS section before Alarms:\n" + text);
        String rbe = text.substring(rbeStart, rbeEnd);

        assertTrue(rbe.contains("Stage") && rbe.contains("Operational Data / Parameter")
                && rbe.contains("Actual Value") && rbe.contains("Configured Limit (Range)")
                && rbe.contains("Timestamp / Reference"),
                "Review By Exceptions must include all required columns:\n" + rbe);
        assertFalse(rbe.contains("Field Name"), "Field Name column must be removed from Review By Exceptions:\n" + rbe);
        assertFalse(rbe.contains("Status"), "Status column must be removed from Review By Exceptions:\n" + rbe);
        assertFalse(rbe.contains("Out of Limit"), "Out of Limit status text must be removed from Review By Exceptions:\n" + rbe);
        assertTrue(rbe.contains("Drying (Step 1)") && rbe.contains("Cooling (Step 2)"),
                "Review By Exceptions must evaluate across all stages:\n" + rbe);
        assertTrue(rbe.contains("55.50 °C") && rbe.contains("1100 CFM") && rbe.contains("20.00 °C"),
                "Out-of-limit actual values must be flagged:\n" + rbe);
        assertFalse(rbe.contains("In Limit"), "In Limit rows are not required in Review By Exceptions:\n" + rbe);

        // Flat layout (CF-01) with out-of-limit Machine Speed (160.0 > 150.0)
        List<Document> cfSamples = List.of(
                new Document("observedAt", start)
                        .append("metrics", new Document("SPEED", 160.0).append("WEIGHT", 448.5))
        );
        byte[] cfPdf = new FbpBatchPdfRenderer().renderFlat(
                baseSummary(),
                new Document("instanceId", "WF-11").append("status", "QA_APPROVED"),
                Collections.emptyList(),
                Collections.emptyList(),
                Collections.emptyList(),
                cfSamples,
                Collections.emptyList(),
                Collections.emptyList(),
                "CF-01",
                "QA Reviewer",
                "QA_EXECUTIVE",
                null
        );
        String cfText = extractAllText(cfPdf);
        int cfRbeStart = cfText.indexOf("REVIEW BY EXCEPTIONS");
        int cfRbeEnd = cfText.indexOf("EQUIPMENT ALARM REPORT", cfRbeStart);
        String cfRbe = cfText.substring(cfRbeStart, cfRbeEnd);
        assertTrue(cfRbe.contains("160.0 cpm"),
                "Flat layout must also flag out-of-limit values in Review By Exceptions:\n" + cfRbe);
        assertFalse(cfRbe.contains("Out of Limit"),
                "Flat layout Review By Exceptions must not include Status values:\n" + cfRbe);
        assertFalse(cfRbe.contains("In Limit"),
                "Flat layout Review By Exceptions must not include In Limit rows:\n" + cfRbe);
        assertFalse(cfRbe.contains("448.5 mg"),
                "Flat layout In Limit value 448.5 mg must not appear in Review By Exceptions:\n" + cfRbe);
    }

    @Test
    @SuppressWarnings("unchecked")
    void testBuildProcessedDataMatchesFbpStageAndExceptionRules() {
        List<Document> samples = List.of(
                new Document("observedAt", "30-10-2026 19:00:00")
                        .append("stepNumber", 1)
                        .append("stepName", "Charging")
                        .append("metrics", new Document()),
                new Document("observedAt", "30-10-2026 19:10:00")
                        .append("stepNumber", 2)
                        .append("stepName", "Pre Heating")
                        .append("metrics", new Document("Inlet Air Temperature (Set Point)", 32.0)
                                .append("Inlet Air Temperature", 32.4)
                                .append("Product Temperature", 28.0)
                                .append("Exhaust Air Temperature", 26.5)
                                .append("Dehumidification Temperature", 22.0))
        );

        Map<String, Object> processed = new FbpBatchPdfRenderer().buildProcessedData(
                baseSummary(),
                Collections.emptyList(),
                Collections.emptyList(),
                samples,
                Collections.emptyList(),
                Collections.emptyList(),
                "FBP-02",
                false
        );

        assertEquals("FBP-02", processed.get("equipmentCode"));
        List<Map<String, Object>> stages = (List<Map<String, Object>>) processed.get("stages");
        assertEquals(2, stages.size());

        Map<String, Object> charging = stages.get(0);
        assertEquals("Charging", charging.get("stepName"));
        assertEquals(Boolean.TRUE, charging.get("isCharging"));
        assertTrue(((List<?>) charging.get("operationalRows")).isEmpty());

        Map<String, Object> preHeat = stages.get(1);
        assertEquals("Pre Heating", preHeat.get("stepName"));
        assertEquals(Boolean.FALSE, preHeat.get("isCharging"));
        assertFalse(((List<?>) preHeat.get("setParams")).isEmpty());
        assertFalse(((List<?>) preHeat.get("columns")).isEmpty());
        assertEquals(1, ((List<?>) preHeat.get("operationalRows")).size());
    }
}
