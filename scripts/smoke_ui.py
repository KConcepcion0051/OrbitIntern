"""Local browser checks with synthetic data; --live also verifies a real scan.

Requires: python -m pip install playwright and an installed Chrome browser.
Starts and stops its own loopback server; screenshots contain no user data.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PORT = 8765
URL = f"http://127.0.0.1:{PORT}"


def check_form_without_script(browser):
    with browser.new_context(java_script_enabled=False) as context:
        page = context.new_page()
        page.goto(URL)
        assert page.locator('#scan-startup').is_visible()
        assert page.locator('#run').is_disabled() and page.locator('#sample').is_disabled()
        page.locator('#skills').fill('Private test skills')
        page.locator('#location').fill('Private test location')
        page.locator('#location').press('Enter')
        assert page.url == URL + '/'

    with browser.new_context() as context:
        page = context.new_page()
        page.route('**/static/app.js', lambda route: route.abort())
        page.goto(URL)
        assert page.locator('#scan-startup').is_visible()
        assert page.locator('#run').is_disabled() and page.locator('#sample').is_disabled()
        page.locator('#skills').fill('Private test skills')
        blocked = page.evaluate('''() => new Promise(resolve => {
            document.addEventListener('securitypolicyviolation', event => {
                if (event.effectiveDirective === 'form-action') resolve(true);
            });
            setTimeout(() => resolve(false), 2000);
            document.querySelector('#scan-form').submit();
        })''')
        assert blocked and page.url == URL + '/'
    print('Browser checks passed: scan form fails safely without JavaScript or when its module fails to load.', flush=True)


def main(live=False):
    process = subprocess.Popen([sys.executable, "-m", "uvicorn", "src.main:app", "--host", "127.0.0.1", "--port", str(PORT), "--no-access-log"], cwd=ROOT,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    try:
        for _ in range(60):
            if process.poll() is not None:
                raise RuntimeError("Preview server exited")
            try:
                if httpx.get(URL + "/api/health").status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(.25)
        else:
            raise RuntimeError("Preview server did not become ready")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            check_form_without_script(browser)
            page = browser.new_page(viewport={"width": 1440, "height": 1100}, device_scale_factor=1)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: errors.append(message.text) if message.type == "error" and "Failed to load resource" not in message.text else None)
            page.goto(URL)
            page.wait_for_selector('#field option[value="aerospace"]', state='attached')
            assert page.locator('#scan-startup').is_hidden()
            page.locator('#run').click()
            assert page.locator('#form-error').is_visible()
            page.locator('#radar-tab').click()
            assert page.locator('#radar-canvas').is_visible()
            page.locator('#force-tab').click()
            page.locator('#sample').click()
            page.wait_for_selector('#digest:not([hidden])')
            assert page.locator('#scan-state').inner_text() == 'Sample scan complete'
            assert page.locator('#stat-sources').inner_text() == '0'
            assert page.locator('.job-card').count() == 4
            assert page.locator('.job-card a').count() == 0
            assert page.locator('.job-card .chip').get_by_text('python', exact=True).count() > 0
            with page.expect_download() as sample_download:
                page.locator('#export-json').click()
            assert sample_download.value.suggested_filename == 'orbitintern-sample.json'
            assert all(role['is_sample'] for role in json.loads(Path(sample_download.value.path()).read_text()))
            page.locator('#clear-session').click()
            page.wait_for_selector('#field option[value="aerospace"]', state='attached')
            assert page.locator('.job-card').count() == 0
            output = ROOT / 'test-results'
            output.mkdir(exist_ok=True)
            page.screenshot(path=str(output / 'desktop.png'), full_page=True)
            roles = [{"event": "role_found", "id": str(i).zfill(20), "title": title, "company": "Example Research", "category": category, "location": location, "work_mode": work, "source_type": "greenhouse", "source_name": "Example", "is_remote": work == "Remote", "url": f"https://example.com/job/{i}", "score": score, "matched_skills": ["python"], "score_basis": "Test fixture", "deadline": None} for i, title, category, location, work, score in [(1, 'Software Intern', 'Enterprise', 'Remote', 'Remote', 85), (2, 'Mechanical Intern', 'Regional', 'Boston, MA', 'Hybrid', 55), (3, '<script>window.INJECTED=true</script> Intern', '.gov', 'Washington, DC', 'Unspecified', 25)]]
            roles[0].update(matched_keywords=['python', 'sql'], missing_skills=['docker'], salary='$25 – $35 per hour', deadline='2099-12-31', match_evidence='title_and_description', application_type='Direct ATS', verified_open=True, terms=['Summer 2099'], fit_notes=[{'tone': 'good', 'text': 'Remote option'}], score_breakdown={'skills': 30, 'relevance': 35, 'location': 8, 'level': 8, 'timing': 4})
            roles[1].update(matched_keywords=[], match_evidence='title_only')
            roles[2].update(source_type='usajobs_public', matched_keywords=['<img src=x onerror=alert(1)>'], match_evidence='title_only', application_type='External')
            digest = {"skills": ["python", "cad"], "fields": ["aerospace"], "leaders": ["Example"], "entities": ["Example"], "total_queried": 1, "successful_sources": 1, "unavailable_sources": 0, "active_openings": 3, "average_score": 55, "tiers": {"strong": 1, "promising": 1, "explore": 1}}
            abroad = {**roles[1], "id": "9".zfill(20), "title": "Overseas Intern", "location": "London, UK", "is_international": True, "score": 60}
            closed = {**roles[1], "id": "8".zfill(20), "title": "Closed Intern"}
            events = [{"event": "profile", "profile": {"skills": ["python"], "fields": ["aerospace"]}, "sources": [{"name": "Example"}]}, {"event": "source_fallback", "source": "USAJobs", "message": "No API key. Trying public search."}, *roles, abroad, closed,
                      {**roles[1], "event": "role_updated", "location": "Boston, MA +2 more"}, {"event": "role_removed", "id": closed["id"]}, {"event": "complete", "total_found": 3, "graphical_abstract": digest}]
            body = ''.join(f"event: {event['event']}\ndata: {json.dumps(event)}\n\n" for event in events)
            page.route('**/api/scan', lambda route: route.fulfill(status=200, content_type='text/event-stream', body=body))
            page.locator('#field').select_option('aerospace')
            page.locator('#skills').fill('Python CAD')
            page.locator('#run').click()
            page.wait_for_selector('#digest:not([hidden])')
            assert page.locator('.job-card').count() == 3
            assert page.evaluate('window.INJECTED') is None
            cards = page.locator('.job-card')
            assert '$25 – $35 per hour' in cards.nth(0).inner_text()
            assert 'Dec 31, 2099' in cards.nth(0).inner_text()
            assert cards.nth(0).locator('.match-reasoning .chip.have').all_text_contents() == ['python', 'sql']
            assert cards.nth(0).locator('.match-reasoning .chip.missing').all_text_contents() == ['docker']
            assert 'Verified open' in cards.nth(0).inner_text() and 'Summer 2099' in cards.nth(0).inner_text()
            assert 'Remote option' in cards.nth(0).locator('.fit-notes').inner_text()
            assert 'Limited evidence' in cards.nth(1).inner_text()
            assert 'Boston, MA +2 more' in cards.nth(1).inner_text(), 'role_updated was not applied'
            assert 'USAJobs' in cards.nth(2).locator('.job-bottom').inner_text()
            assert cards.nth(2).locator('.match-reasoning img').count() == 0
            cards.nth(0).locator('.score-details summary').click()
            assert '30.0 / 40' in cards.nth(0).inner_text()
            page.locator('#us-only').uncheck()
            assert page.locator('.job-card').count() == 4, 'International role should appear when US-only is off'
            page.locator('#clear-filters').click()
            assert 'Trying public search' in page.locator('#activity-log').text_content()
            page.locator('#mode-filter').select_option('Remote')
            assert page.locator('.job-card').count() == 1
            page.locator('#clear-filters').click()
            page.locator('#score-filter').fill('75')
            page.locator('#score-filter').dispatch_event('input')
            assert page.locator('.job-card').count() == 1
            page.locator('#clear-filters').click()
            with page.expect_download() as download:
                page.locator('#export-json').click()
            assert download.value.suggested_filename.endswith('.json')
            assert len(json.loads(Path(download.value.path()).read_text())) == 3
            assert json.loads(Path(download.value.path()).read_text())[0]['matched_keywords'] == ['python', 'sql']
            with page.expect_download() as download:
                page.locator('#export-csv').click()
            assert download.value.suggested_filename.endswith('.csv')
            csv = Path(download.value.path()).read_text(encoding='utf-8-sig')
            assert csv.startswith('Match %,Fit,Role') and 'Skills you have' in csv and 'python, sql' in csv
            with page.expect_download() as download:
                page.locator('#export-xlsx').click()
            assert download.value.suggested_filename == 'orbitintern-results.xlsx'
            assert Path(download.value.path()).read_bytes()[:2] == b'PK'
            page.screenshot(path=str(output / 'results.png'), full_page=True)
            page.locator('#job-feed').screenshot(path=str(output / 'refined-cards.png'))
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.screenshot(path=str(output / 'mobile.png'), full_page=True)
            page.locator('.job-card').first.screenshot(path=str(output / 'refined-card-mobile.png'))
            print('Browser checks passed: validation, visual toggles, SSE rendering, safe text, filters, JSON/CSV exports, mobile layout.', flush=True)
            if live:
                page.unroute('**/api/scan')
                page.set_viewport_size({"width": 1440, "height": 1100})
                page.locator('#field').select_option('computer_science')
                page.locator('#skills').fill('Computer Science Python JavaScript React SQL')
                page.locator('#run').click()
                page.wait_for_selector('#digest:not([hidden])', timeout=150000)
                page.wait_for_function('!document.querySelector("#run").disabled')
                print('Live scan:', page.locator('#digest-note').inner_text(), flush=True)
                print('Live activity:', page.locator('#activity-log').text_content(), flush=True)
                assert int(page.locator('#stat-roles').inner_text()) > 0
                page.locator('#source-filter').select_option('.gov')
                assert page.locator('.job-card').count() > 0, 'No government roles received in live scan'
                assert 'USAJobs' in page.locator('.job-card').first.inner_text()
                page.locator('#job-feed').screenshot(path=str(output / 'government-cards.png'))
                page.locator('#clear-filters').click()
                page.screenshot(path=str(output / 'live-results.png'), full_page=True)
                page.locator('#run').click()
                page.locator('#cancel').click()
                page.wait_for_function('!document.querySelector("#run").disabled')
                assert page.locator('#scan-state').inner_text() == 'Scan stopped'
                # A cancelled stream must release the server's single-scan slot.
                time.sleep(.5)
                with httpx.Client(timeout=10) as client:
                    response = client.post(URL + '/api/scan', data={'field': 'invalid'})
                    assert response.status_code == 422, response.text
                print('Live cancellation released the scan slot.', flush=True)
            assert not errors, errors
            browser.close()
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true')
    main(parser.parse_args().live)
