import assert from "node:assert/strict";
import test from "node:test";
import { analysisStatusLabel, reportDocumentLabel, reportEmailLabel, reportDeliveryInProgress, updateReportDelivery } from "./reportDeliveryState.js";

test("persisted processing state distinguishes delay, worker interruption and terminal outcome", () => {
  assert.equal(analysisStatusLabel({status:"queued",processing_status:"queued"}),"Analysis queued");
  assert.equal(analysisStatusLabel({status:"running",phase:"preprocessing_mri"}),"Analysis processing");
  assert.equal(analysisStatusLabel({status:"queued",processing_status:"delayed"}),"Analysis delayed");
  assert.equal(analysisStatusLabel({status:"running",processing_status:"interrupted"}),"Analysis interrupted");
  assert.equal(analysisStatusLabel({status:"completed",processing_status:"interrupted"}),"Analysis completed");
  assert.equal(analysisStatusLabel({status:"failed",processing_status:"delayed"}),"Analysis failed");
});

test("successful science, document preparation and mail delivery remain independent", () => {
  const job = {status:"completed",document_status:"preparing",email_status:"pending",email_delivery:"pdf_attachment"};
  assert.equal(analysisStatusLabel(job),"Analysis completed");
  assert.equal(reportDocumentLabel(job),"Preparing report documents");
  assert.equal(reportEmailLabel(job),"Report email pending");
  assert.equal(reportDeliveryInProgress(job),true);
  const failedDocuments = {...job,document_status:"unavailable",email_status:"sent",email_delivery:"secure_link",email_attachment_count:0};
  assert.equal(analysisStatusLabel(failedDocuments),"Analysis completed");
  assert.match(reportDocumentLabel(failedDocuments),/temporarily unavailable/);
  assert.match(reportEmailLabel(failedDocuments),/Secure report link/);
  assert.equal(reportDeliveryInProgress(failedDocuments),false);
});

test("copy claims two PDFs only when successful delivery recorded two attachments", () => {
  const base = {email_delivery:"pdf_attachment",email_status:"sent"};
  assert.equal(reportEmailLabel(base),"Report email sent");
  assert.equal(reportEmailLabel({...base,email_attachment_count:1}),"Report email sent");
  assert.match(reportEmailLabel({...base,email_attachment_count:2}),/Both assessment PDFs/);
  assert.match(reportEmailLabel({...base,email_attachment_count:1},"cognitive"),/Cognitive assessment PDF/);
  assert.match(reportEmailLabel({...base,email_attachment_count:2,email_status:"sending"}),/Sending report email/);
  assert.match(reportEmailLabel({...base,email_attachment_count:2,email_status:"delivery_uncertain"}),/could not be confirmed/);
  assert.match(reportEmailLabel({...base,email_status:"disabled"}),/off/);
});

test("a delivery update does not replace an analysis result or infer unset attachment count", () => {
  const prior={job_id:"report",status:"completed",report:{score:.83},email_status:"pending",document_status:"preparing"};
  assert.equal(updateReportDelivery(prior,{status:"failed",email_status:"pending"}),prior);
  const after=updateReportDelivery(prior,{status:"failed",email_status:"sent",document_status:"ready",email_delivery:"pdf_attachment"});
  assert.equal(after.status,"completed");
  assert.equal(after.report,prior.report);
  assert.equal(after.email_attachment_count,undefined);
  assert.equal(reportEmailLabel(after),"Report email sent");
});

test("only owner-gated internal report and analysis job IDs can survive sign-in", async () => {
  const { analysisJobLinkTarget, preserveAssessmentOnSignIn } = await import("./reportLinks.js");
  assert.deepEqual(analysisJobLinkTarget("?analysis-job=job-0123"), {page:"Analysis progress",id:"job-0123"});
  assert.equal(preserveAssessmentOnSignIn("?analysis-job=job-0123"),true);
  assert.equal(preserveAssessmentOnSignIn("?analysis-report=report-1&download=pdf"),true);
  assert.equal(preserveAssessmentOnSignIn("?analysis-job=one&analysis-job=two"),false);
  assert.equal(preserveAssessmentOnSignIn("?analysis-job=https%3A%2F%2Fexample.org"),false);
  assert.equal(preserveAssessmentOnSignIn("?redirect=https%3A%2F%2Fexample.org"),false);
});
