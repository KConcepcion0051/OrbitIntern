# OrbitIntern

A local-first internship discovery app with deterministic skill matching, memory-only resume parsing, concurrent public feeds, and live topology and radar visualizations.

## Quick start (Windows)

1. On this repository's GitHub page, click **Code → Download ZIP**, then right-click the downloaded file and choose **Extract All**.
2. Open the extracted folder and double-click **`Start-OrbitIntern.cmd`**. If Windows shows "Windows protected your PC", click **More info → Run anyway**. This appears because the launcher was downloaded from the internet.
3. The first run takes a minute or two to install its dependencies, then OrbitIntern opens in your browser at http://127.0.0.1:8000. If you don't have Python, the launcher offers to install it for you. Afterwards, run the launcher again.
4. Keep the black window open while you use the app; close it to stop.

Everything runs on your computer. There is no account, and your resume never leaves the machine. [TESTING.md](TESTING.md) has a guided walkthrough.

## Run on Windows (details)

Python 3.11 or newer is required. Double-click `Start-OrbitIntern.cmd` to create the local environment, install the pinned runtime dependencies, and launch the app. See [the coworker test guide](TESTING.md) for the offline sample, walkthrough, and startup help.

If you already have the virtual environment set up, start the development server from the project folder.

```powershell
.\.venv\Scripts\python.exe -m uvicorn src.main:app --host 127.0.0.1 --port 8000 --reload
```

Open **http://127.0.0.1:8000**. Stop the server with Ctrl+C. Upload a PDF/DOCX, enter skills, or select a field. Skills improve scoring; a field selection alone does not invent skills. State overrides accept US state names or two-letter abbreviations.

For a fresh installation:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.runtime.txt
```

`requirements.runtime.txt` pins app dependencies. `requirements.lock.txt` also includes the automated test dependencies. With the virtual environment activated, this command also works.

```powershell
uvicorn src.main:app --host 127.0.0.1 --port 8000 --reload
```

## Optional USAJobs access

Public ATS, community, and USAJobs public search work without credentials. For the authenticated [USAJobs API](https://developer.usajobs.gov/guides/authentication), copy `.env.example` to `.env` in the project root and set `USAJOBS_API_KEY` and `USAJOBS_EMAIL`. The email is the API-registered email used as the `User-Agent`, per the official documentation. Restart the server after editing `.env`. Existing process environment variables take precedence. You can also set them in PowerShell before launching:

```powershell
$env:USAJOBS_API_KEY = 'your-key'
$env:USAJOBS_EMAIL = 'your-registered-email'
```

Credentials are never returned to the browser, included in telemetry, or sent to the public fallback. `.env` is ignored by Git. A key-only configuration sends `OrbitIntern` as the user agent, but the registered email is recommended for authentication. Credentialed live USAJobs access has not been verified in this checkout; authentication, pagination, and rejection recovery are covered by mocked tests.

If the key is missing or the API fails, the connector fetches the public USAJobs search page, then uses the same public search request as its JavaScript client. The page's token, when present, and cookies stay in memory for that scan. It queries internships under the student hiring path, paginates results, and excludes expired deadlines. The public search endpoint was verified live on October 13, 2026; a keyless scan returned 45 normalized internship listings. Counts change over time.

The URL proposed as an RSS feed in `UI_refine.md` currently returns HTML, including with `format=rss`. The adapter handles genuine RSS/Atom responses, but the default keyless path uses the verified public website JSON response. Configuration is in `manifests/sources/usajobs.json`. This website endpoint is not a versioned public API and may change. Its postings provide titles and logistics rather than full descriptions, so cards label the limited scoring evidence.

Discovery activity explains the fallback reason, transport used, and specific authentication, HTTP, network, timeout, or parsing failures. Successful keyless searches count as successful feeds. If both paths fail, the source remains unavailable and its portal link appears under **Keep exploring**. Browser requests stay same-origin to FastAPI; the backend contacts government sources, so upstream browser CORS restrictions do not apply. Unrelated browser origins remain rejected rather than enabling wildcard CORS.

NASA OSTEM, DoD STEM, and configured employers without supported public feeds appear under **Keep exploring** as portal links. They are not fabricated listings and are not counted as successfully queried feeds. Employer names in the digest represent correlated employers, not a claim that every employer was queried.

## Privacy and scope

- The POST handler reads a bounded request stream directly into memory. It intentionally bypasses the framework's default multipart spooling. Files become `UploadFile` objects backed by `io.BytesIO`, never temporary files.
- PDF and DOCX readers use in-memory buffers, which are closed on success and failure. Text is discarded after extracting the limited profile. The server keeps only the active scan's profile/listings, cancels workers on disconnect, and releases them at completion. There is no profile cache or durable storage.
- The browser uses page memory only: no local storage, IndexedDB, service worker, or cookies. **Clear this session** aborts the scan and reloads. Exports save only listings when explicitly requested; the current filters apply to exports. **Export Excel** and **Export CSV** send the filtered listings (not the resume) to the local server, which formats them in memory and returns the file. **Export JSON** is built in the browser. Downloaded exports are intentionally user-retained files.
- Raw resumes, names, addresses, and skill text are never sent to employers. Outbound calls request public job boards, the same general USAJobs internship query for every profile, and (unless `ORBITINTERN_ENRICH=0`) public posting pages for your top title-only matches. Selected sources can imply a broad field; clicking Apply opens an external employer website.
- App responses use `Cache-Control: no-store`; there is no request-body logging. This is application-level zero retention, not cryptographic memory erasure or control of operating-system swap, crash dumps, browser internals, proxies, or external sites.
- The supported deployment is one loopback-bound process. Host validation and same-origin POST checks protect this local configuration. One concurrent scan, four outbound requests at once, a five-request/second pace, bounded responses, timeouts, and cancellation limit resource use. Do not turn this into a public multiworker service without a separate deployment review.
- Uploads are limited to 8 MiB, text to 200,000 characters, and PDFs to 100 pages. Image-only/scanned PDFs need manual entry; OCR is not implemented. DOCX expanded size is bounded at 32 MiB.

## Matching and coverage

`manifests/fields.json` defines six disciplines (Computer Science, Data Science / AI / ML, Aerospace / Mechanical, Finance / Quant, Healthcare / Bio, Electrical / Computer Engineering). Each has skills, degree names, résumé terminology, job-title role words, and affinities to related fields. `manifests/taxonomy.json` holds skill synonyms (`Postgres` → `postgresql`, `k8s` → `kubernetes`) and guards for ambiguous names. One-letter languages and English words such as `C`, `R`, `Go`, and `Swift` count only in list context ("Python, C, Go and R"). `Excel` and `Spark` count only when capitalized. All matching is deterministic: there is no language model.

The parser extracts known skills, the field(s), the highest degree named on education lines (so `MS Excel` and "worked with PhD students" are ignored), graduation year, and the earliest US state in the document. Optional overrides change routing without inventing skills.

`manifests/correlator.json` maps fields to supported employer feeds (Greenhouse, Lever, Ashby), national leaders, and region-specific sources. Universal government sources and the community feed are always included. Source configuration is server-owned; users cannot submit arbitrary fetch URLs.

### Feed hygiene

- Postings whose every stated term has already started (for example `Summer 2026` in December 2026), deadline-expired postings, maintainer-closed community rows, and non-internship titles are skipped. Discovery activity reports the count for each reason.
- The same role posted per city or in several feeds is merged into one card by company + normalized title. The card keeps the richest evidence: a direct ATS description, plus community metadata such as terms and degree levels. It also keeps every location ("New York, NY +4 more").
- Community-feed role categories (`Software`, `AI/ML/Data`, `Hardware`, `Quant`) are mapped to fields in `manifests/sources/github_community.json`.
- **Posting check:** after all feeds finish, up to 40 of the best title-only matches whose apply link is a public Greenhouse, Lever, or Ashby posting are read from that employer's public job-board API. The listing is then scored on its real requirements and marked **Verified open**. A 404, or absence from the employer's board, removes it as no longer posted. Set `ORBITINTERN_ENRICH=0` to disable this step. Requests carry only the public posting identifiers from the feed's URL, but which postings are checked depends on your ranking.

### The match score

```text
40  Skill evidence   weighted share of the listing's recognized requirements you have,
                     discounted until ~3-4 specific skills support it (one shared keyword is not 100%)
35  Role relevance   is the role in your field? from the title, feed category, and description,
                     with partial credit for related fields (CS <-> Data/AI 0.7, EE <-> Mech 0.45, ...)
10  Location         in your state > remote (US) > elsewhere in the US > outside the US
10  Degree level     listing's stated levels vs. yours
 5  Timing           term starts within ~15 months; stale community posts (>5 months) lose credit
-15 / -10 / -10      penalties: outside the US, above your degree level, starts after your graduation
```

Title-only feeds (most community rows and keyless USAJobs) get a fixed, labeled neutral skill value, so their score is mostly role relevance and logistics. Tiers: **Strong** 75+, **Promising** 55-74, **Explore** below 55. Scores measure available evidence, not eligibility, hiring probability, or an employer's assessment. The payload includes `matched_keywords`, `missing_skills` (the listing's requirements you did not list, most specific first), `fit_notes` (for example "In CT", "PhD-level role"), `role_fields`, and the points per component in `score_breakdown`, including penalties.

The **Best match** sort lowers each additional card from the same employer slightly, so one company's many postings do not crowd the top. **Newest first** and **Deadline soonest** are also available. **US & remote only** is on by default.

Cards show title, company, location(s), match badge, term, verified-open and sponsorship/citizenship badges, deadline, salary/stipend, degree levels, and posting age. Missing logistics say **Not listed**. Pay uses explicit provider fields or a conservative currency-plus-pay-period/stipend pattern; amounts are not inferred from unrelated numbers. **Why this match** shows fit notes, the skills you have, the skills to brush up on, and a title-only notice where applicable. **How the score adds up** explains the mathematical contributions. Exports: **Excel** (frozen header, filters, column widths, color-coded match, clickable Apply links, plus an About sheet that explains the score), **CSV** (the same readable columns for any spreadsheet app), and **JSON** (every raw field). The renderer lives in `src/static/job_card.js`, imported by the existing `src/static/app.js` (there was no `src/static/js/app.js` in this project).

A remote flag is set only with remote evidence; unspecified work arrangements stay unspecified. Exact canonical application URLs are deduplicated across feeds; some alternate URLs for the same role may remain.

The two canvas modes share the streamed results. In sonar mode 90%+ matches are near the center, 50% is at the outer ring, and lower scores remain at the perimeter. Source categories occupy separate sectors. To keep animation responsive, the topology displays up to 180 discovered roles and radar up to 300; all results remain available in the feed, filters, digest, and exports. The card feed initially renders 40 rows with **Show more**.

Live availability varies. Community listings reflect maintainer-reported active flags and may become stale; application URLs are not independently revalidated. API responses are capped at 64 MiB, paginated sources at ten pages, and source fetches at 65 seconds. Pagination limits are reported as partial coverage. The seasonal community URL should be reviewed each recruiting cycle. The app does not automatically fetch every national employer named in the taxonomy.

## Source documentation

- [Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html): public jobs and descriptions.
- [Lever Postings API](https://github.com/lever/postings-api): public postings, work arrangements, and pagination.
- [Ashby Job Postings API](https://developers.ashbyhq.com/docs/public-job-posting-api): listed postings and employment types.
- [USAJobs Search API](https://developer.usajobs.gov/api-reference/get-api-search): student hiring-path queries and closing dates.
- [Simplify / Pitt CSC community repository](https://github.com/SimplifyJobs/Summer2027-Internships): seasonal JSON feed. Credit the maintainers and review upstream terms before redistributing their dataset.
- [SiFive careers](https://www.sifive.com/careers): configured as a portal after the prior Greenhouse slug returned 404 during verification.

## Verification

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/check_sources.py
```

The first command uses mocked public feeds and synthetic in-memory documents; it does not require network access. The second audits live configured endpoints and prints source status/counts without sending user data. Individual sources can be selected, e.g. `scripts/check_sources.py spacex anduril`.

Optional headless browser checks use an installed Chrome browser:

```powershell
.\.venv\Scripts\python.exe -m pip install playwright
.\.venv\Scripts\python.exe scripts/smoke_ui.py --live
```

The browser script starts and stops its own server on port 8765, verifies both visual modes, validation, streamed rendering, safe text handling, filters, expanded card logistics and suitability, score breakdowns, CSV/JSON downloads, mobile overflow, real government results, and cancellation. Omit `--live` for fixture-only UI checks. Screenshots in ignored `test-results/` contain synthetic inputs and public listings only.

Build a fresh handoff ZIP with `python scripts/package_handoff.py`. It contains the app, launcher, test guide, dependency pins, and test source.

## Project map

```text
manifests/                 Field taxonomy, skill synonyms, employer correlations, public feeds
src/parser/                Memory-only ingestion and deterministic classifier
src/correlator/             Field/state-to-source routing
src/fetcher/                Bounded concurrent requests, normalization, scoring, merging, posting checks
src/taxonomy.py, src/geo.py  Compiled keyword matching; state and work-location parsing
src/main.py                FastAPI routes and POST SSE stream
src/static/                Responsive UI, canvases, digest, filtering, exports
tests/                     Parser, correlator, fetcher, scoring, API tests
scripts/                   Repeatable live source audit and browser smoke test
```
