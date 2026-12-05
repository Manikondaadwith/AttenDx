"""Local Chromium assertions for the real History route with isolated HTTP fixtures.

Run with Vite locally, Python Playwright, and Chromium installed. No production data
or HTTP requests are used. Optional screenshot path is selected via EVIDENCE_DIR.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
from playwright.sync_api import sync_playwright, expect

ORIGIN = "http://127.0.0.1:4371"
REPORT = {
    "id": "fixture-report", "report_id": "fixture-report",
    "assessment_id": "TEST-M-01", "participant_id": "TEST-ONLY",
    "created_at": "2026-01-01T00:00:00Z", "status": "completed",
    "analysis_report": True, "pdf_available": True, "cognitive_pdf_available": True,
    "cognitive_pdf_status": "ready",
}
MISSING = {**REPORT, "id": "fixture-incomplete", "report_id": "fixture-incomplete",
           "assessment_id": "TEST-M-02", "cognitive_pdf_available": False}
SESSION = {
    "session_id": "fixture-standalone", "analysis_type": "cognitive", "assets": [],
    "behavioral": {"report_available": True, "completed_at": "2026-01-01T00:00:00Z",
                   "attempt_id": "fixture-attempt"},
}
DOCUMENTS = {
    "/api/reports/fixture-report/pdf": b"%PDF-local-test: multimodal",
    "/api/reports/fixture-report/cognitive-pdf": b"%PDF-local-test: linked-cognitive",
    "/api/assessment-sessions/fixture-standalone/cognitive-pdf?attempt=fixture-attempt":
        b"%PDF-local-test: exact-standalone-attempt",
}

with sync_playwright() as playwright, TemporaryDirectory() as downloads:
    browser = playwright.chromium.launch(headless=True, executable_path=os.environ.get("CHROMIUM", "/usr/bin/chromium"),
                                         args=["--no-sandbox"])
    for width in (1366, 390):
        context = browser.new_context(viewport={"width": width, "height": 820}, accept_downloads=True)
        context.add_init_script("localStorage.setItem('attendx-auth-token','fixture-token')")
        page = context.new_page()
        requested = []
        errors = []
        failing = {"/api/reports/fixture-report/cognitive-pdf"}
        page.on("pageerror", lambda error: errors.append(str(error)))

        def fixture(route):
            path = route.request.url.removeprefix(ORIGIN)
            requested.append((route.request.method, path))
            assert route.request.headers.get("authorization") == "Bearer fixture-token"
            if path in failing:
                failing.remove(path)
                route.fulfill(status=503, json={"detail": "Temporarily unavailable"})
                return
            if path in DOCUMENTS:
                route.fulfill(status=200, content_type="application/pdf", body=DOCUMENTS[path])
                return
            body = {
                "/api/reports": [REPORT, MISSING],
                "/api/assessment-sessions": [SESSION],
                "/api/auth/session": {"userId": "fixture-user", "name": "Test Owner", "token": "fixture-token"},
                "/api/onboarding": {"complete": True, "profile": {"name": "Test Owner"}},
            }.get(path, {})
            route.fulfill(status=200, json=body)

        page.route(ORIGIN + "/api/**", fixture)
        page.route("https://**", lambda route: route.abort())
        page.goto(ORIGIN + "/?workspace=history")
        test_row = page.get_by_role("row", name="TEST-M-01", exact=False)
        expect(test_row.get_by_role("button", name="View report", exact=True)).to_be_visible()
        expect(page.get_by_role("row", name="TEST-M-02", exact=False).get_by_text("Cognitive PDF unavailable")).to_be_visible()
        assert not any(path in DOCUMENTS for _, path in requested)
        evidence = os.environ.get("EVIDENCE_DIR")
        if evidence:
            page.screenshot(path=str(Path(evidence) / f"local-history-{width}.png"), full_page=True)
        test_row.get_by_role("button", name="Cognitive PDF").click()
        expect(page.get_by_role("alert")).to_have_text("Could not download the PDF. Try again.")
        for locator, endpoint in [
            (test_row.get_by_role("button", name="Multimodal PDF"), "/api/reports/fixture-report/pdf"),
            (test_row.get_by_role("button", name="Cognitive PDF"), "/api/reports/fixture-report/cognitive-pdf"),
            (page.locator(".ad-history-cognitive").get_by_role("button", name="Cognitive PDF"),
             "/api/assessment-sessions/fixture-standalone/cognitive-pdf?attempt=fixture-attempt"),
        ]:
            with page.expect_download() as pending:
                locator.click()
            download = pending.value
            filename = Path(downloads) / download.suggested_filename
            download.save_as(filename)
            assert filename.read_bytes() == DOCUMENTS[endpoint]
        expect(page.get_by_role("alert")).to_have_count(0)
        assert requested.count(("GET", "/api/reports/fixture-report/cognitive-pdf")) == 2
        assert all(method == "GET" for method, _ in requested)
        assert not errors, errors
        context.close()
        print(f"PASS: local signed-in History at {width}px; 3 PDF paths use exact IDs, with no writes")
