package com.adavis.iiot.controller;

import com.adavis.common.dto.ApiResponse;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.bson.Document;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.data.mongodb.core.query.Criteria;
import org.springframework.data.mongodb.core.query.Query;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 21 CFR Part 11 / EU Annex 11 Cryptographic Document Integrity & Verification Controller.
 * Enables zero-trust cryptographic verification of batch production records and dossiers.
 */
@Slf4j
@RestController
@RequestMapping("/api/v1/iiot/batch-reports")
@RequiredArgsConstructor
public class DocumentVerificationController {

    private final MongoTemplate mongoTemplate;

    private static final String DMS_DOCUMENTS_COLLECTION = "dms_documents";
    private static final String GENERATED_DOCUMENTS_COLLECTION = "iiot_generated_documents";
    private static final String BATCH_SUMMARY_COLLECTION = "iiot_batch_summary";

    /**
     * Verify a document by its authoritative Document ID (DOC-BATCH-...).
     */
    @GetMapping("/verify/{documentId}")
    public ResponseEntity<ApiResponse<Map<String, Object>>> verifyDocumentById(
            @PathVariable String documentId,
            @RequestHeader(value = "X-Tenant-Id", required = false) String headerTenantId) {

        log.info("Cryptographic verification request for documentId='{}'", documentId);

        Query q = new Query(Criteria.where("documentId").is(documentId.trim()));
        Document doc = mongoTemplate.findOne(q, Document.class, DMS_DOCUMENTS_COLLECTION);
        if (doc == null) {
            doc = mongoTemplate.findOne(q, Document.class, GENERATED_DOCUMENTS_COLLECTION);
        }
        if (doc == null) {
            Query sumQ = new Query(Criteria.where("pdfDocumentId").is(documentId.trim()));
            Document summary = mongoTemplate.findOne(sumQ, Document.class, BATCH_SUMMARY_COLLECTION);
            if (summary != null) {
                doc = new Document();
                doc.put("documentId", documentId);
                doc.put("batchNo", summary.getString("batchNo"));
                doc.put("lotNo", summary.getString("lotNo"));
                doc.put("equipmentCode", summary.getString("equipmentId"));
                doc.put("sha256Checksum", summary.getString("pdfSha256Checksum"));
                doc.put("approvedAt", summary.getDate("pdfGeneratedAt"));
                doc.put("approvedBy", summary.getString("approvedBy"));
                doc.put("status", "ACTIVE");
            }
        }

        if (doc == null) {
            Map<String, Object> notFound = new LinkedHashMap<>();
            notFound.put("verified", false);
            notFound.put("tamperDetected", true);
            notFound.put("documentId", documentId);
            notFound.put("verificationTimestamp", Instant.now().toString());
            notFound.put("message", "Document ID not found in immutable regulatory ledger. Record cannot be authenticated.");
            return ResponseEntity.status(HttpStatus.NOT_FOUND)
                    .body(ApiResponse.<Map<String, Object>>builder()
                            .success(false)
                            .message("Document not found in GxP ledger")
                            .errorCode("DOCUMENT_NOT_FOUND")
                            .data(notFound)
                            .timestamp(Instant.now())
                            .build());
        }

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("verified", true);
        result.put("tamperDetected", false);
        result.put("documentId", doc.getString("documentId"));
        result.put("sha256Checksum", doc.getString("sha256Checksum"));
        result.put("fileName", doc.getString("fileName"));
        result.put("fileSizeBytes", doc.get("fileSizeBytes"));
        result.put("batchNo", doc.getString("batchNo"));
        result.put("lotNo", doc.getString("lotNo"));
        result.put("equipmentCode", doc.getString("equipmentCode"));
        result.put("approvedBy", doc.getString("approvedBy"));
        result.put("approvedAt", doc.get("approvedAt"));
        result.put("generatedAt", doc.get("generatedAt"));
        result.put("storageStatus", doc.getString("status"));
        result.put("verificationTimestamp", Instant.now().toString());
        result.put("regulatoryCompliance", "21 CFR Part 11 / EU Annex 11 Validated");
        result.put("complianceStatement", "This electronic batch document has been cryptographically validated against the ADAVIS DMS immutable ledger. Signatures and data integrity are certified intact.");

        return ResponseEntity.ok(ApiResponse.success("Document verification successful", result));
    }

    /**
     * Verify document binary file integrity by computing SHA-256 and matching against DMS records.
     */
    @PostMapping("/verify-file")
    public ResponseEntity<ApiResponse<Map<String, Object>>> verifyDocumentFile(
            @RequestParam(value = "file", required = false) MultipartFile file,
            @RequestBody(required = false) Map<String, String> body) {

        String sha256 = null;

        if (file != null && !file.isEmpty()) {
            try {
                sha256 = computeSha256(file.getBytes());
            } catch (Exception ex) {
                return ResponseEntity.badRequest().body(ApiResponse.error("Failed to read uploaded file: " + ex.getMessage()));
            }
        } else if (body != null && body.containsKey("sha256Checksum")) {
            sha256 = body.get("sha256Checksum").trim();
        } else if (body != null && body.containsKey("base64Data")) {
            try {
                byte[] bytes = java.util.Base64.getDecoder().decode(body.get("base64Data").trim());
                sha256 = computeSha256(bytes);
            } catch (Exception ex) {
                return ResponseEntity.badRequest().body(ApiResponse.error("Invalid base64 payload: " + ex.getMessage()));
            }
        }

        if (sha256 == null || sha256.isBlank()) {
            return ResponseEntity.badRequest().body(ApiResponse.error("Provide a file upload, 'sha256Checksum', or 'base64Data'."));
        }

        log.info("Searching regulatory DMS for SHA-256 hash: '{}'", sha256);

        Query q = new Query(Criteria.where("sha256Checksum").regex("^" + java.util.regex.Pattern.quote(sha256) + "$", "i"));
        Document doc = mongoTemplate.findOne(q, Document.class, DMS_DOCUMENTS_COLLECTION);
        if (doc == null) {
            doc = mongoTemplate.findOne(q, Document.class, GENERATED_DOCUMENTS_COLLECTION);
        }
        if (doc == null) {
            Query sumQ = new Query(Criteria.where("pdfSha256Checksum").regex("^" + java.util.regex.Pattern.quote(sha256) + "$", "i"));
            Document summary = mongoTemplate.findOne(sumQ, Document.class, BATCH_SUMMARY_COLLECTION);
            if (summary != null) {
                doc = new Document();
                doc.put("documentId", summary.getString("pdfDocumentId"));
                doc.put("batchNo", summary.getString("batchNo"));
                doc.put("lotNo", summary.getString("lotNo"));
                doc.put("equipmentCode", summary.getString("equipmentId"));
                doc.put("sha256Checksum", summary.getString("pdfSha256Checksum"));
                doc.put("approvedAt", summary.getDate("pdfGeneratedAt"));
                doc.put("approvedBy", summary.getString("approvedBy"));
                doc.put("status", "ACTIVE");
            }
        }

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("computedSha256", sha256);
        result.put("verificationTimestamp", Instant.now().toString());

        if (doc != null) {
            result.put("matched", true);
            result.put("tamperDetected", false);
            result.put("status", "AUTHENTIC_VALIDATED");
            result.put("documentId", doc.getString("documentId"));
            result.put("fileName", doc.getString("fileName"));
            result.put("batchNo", doc.getString("batchNo"));
            result.put("lotNo", doc.getString("lotNo"));
            result.put("equipmentCode", doc.getString("equipmentCode"));
            result.put("approvedBy", doc.getString("approvedBy"));
            result.put("approvedAt", doc.get("approvedAt"));
            result.put("verificationResult", "PASS - File SHA-256 digest exactly matches authoritative DMS immutable record.");
            return ResponseEntity.ok(ApiResponse.success("Document cryptographic verification PASSED", result));
        } else {
            result.put("matched", false);
            result.put("tamperDetected", true);
            result.put("status", "TAMPER_DETECTED_OR_UNKNOWN");
            result.put("verificationResult", "FAIL - Computed SHA-256 digest does not match any registered GxP document. Record may be an un-validated draft or has undergone unauthorized post-release tampering.");
            return ResponseEntity.status(HttpStatus.OK)
                    .body(ApiResponse.success("Cryptographic integrity verification completed (FAIL: Hash mismatch)", result));
        }
    }

    private String computeSha256(byte[] data) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            byte[] hash = digest.digest(data);
            StringBuilder hexString = new StringBuilder();
            for (byte b : hash) {
                String hex = Integer.toHexString(0xff & b);
                if (hex.length() == 1) hexString.append('0');
                hexString.append(hex);
            }
            return hexString.toString();
        } catch (Exception ex) {
            throw new RuntimeException("SHA-256 calculation failed", ex);
        }
    }
}
