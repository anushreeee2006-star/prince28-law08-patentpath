## D04 - Compose Health and Recovery Evidence

### Migration
- First run: records=20 inserted=20 updated=0 unchanged=0
- Second run: records=20 inserted=0 updated=0 unchanged=20

### API Health Checks
- DB running: /health -> {"status":"ok"}
- DB running: /ready -> {"status":"ready","checks":{"database":true}}

### Database Failure and Recovery
- DB stopped successfully.
- /health while DB stopped: {"status":"ok"}
- /ready while DB stopped: {"status":"not_ready","checks":{"database":false}}
- DB restarted successfully.
- /ready after restart: {"status":"ready","checks":{"database":true}}

## D04 - Task runner, Docker and test evidence

### Docker image
- Image: patentpath:dev
- Disk usage: 300 MB (target: under 400 MB)
- Content size: 70 MB
- Runtime user: uid=999(app) gid=999(app) groups=999(app)
- First build time: 41.6 seconds (previously recorded)
- Incremental build after a one-line change: not measured in this run.
- Build cache: Docker reused unchanged cached layers, avoiding rebuilding those steps.

### Compose stack and migration
- API: Up and healthy
- PostgreSQL: Up and healthy
- Redis: Up and healthy
- Migration: Exited (0)
- First seed: records=20 inserted=20 updated=0 unchanged=0
- Subsequent seed: records=20 inserted=0 updated=0 unchanged=20

### Tests and coverage
- Unit tests: 16 passed
- Integration tests: 7 passed
- Combined: 23 passed
- Unit-only coverage TOTAL: 80%
- Unit + integration coverage TOTAL: 92%

### Uncovered code review
- middleware.py lines 25-34: exception logging path; not reached by normal successful requests, but important for logging unexpected request failures.
- repository.py lines 33, 36-37 and 67: boolean/decimal filter conversion and invalid-filter handling; edge cases that remain useful for robust filter validation.

### Windows test execution note
- The Windows Application Control policy blocked the Poe executable.
- Tests and coverage were therefore run successfully through isolated uv environments using pytest directly.

## D05 - CI/CD and going live

- Live URL: https://patentpath.onrender.com
- CI PR #4: https://github.com/anushreeee2006-star/prince28-law08-patentpath/pull/4
- Automatic CD run: https://github.com/anushreeee2006-star/prince28-law08-patentpath/actions/runs/44716472392

### Rollback drill
- Rolled back to SHA: 3442b86d0b302dbe702b4f52b3ef0696991fe44e
- Rollback smoke test: Passed
- /health: HTTP 200
- /ready: HTTP 200, database ready
- /v1/documents?limit=1: HTTP 200

### Roll-forward
- Restored SHA: 719bf45c8684796e9a2283b9e792f1af8dbaa0cb
- Final smoke test: Passed
- /health: HTTP 200
- /ready: HTTP 200, database ready
- /v1/documents?limit=1: HTTP 200

### Monitoring
- UptimeRobot monitors /health every 5 minutes.
- Email alerts enabled.
- HEAD requests supported by /health.
- Monitor status verified Up.

### Secrets
- DATABASE_URL stored in GitHub Actions Secrets and Render environment.
- RENDER_DEPLOY_HOOK stored in GitHub Actions Secrets.
- No secrets committed to Git.

### Stretch Tasks

#### Human approval gate
- A human approval gate is worth the delay for high-risk production deployments that need manual review.
- For routine low-risk changes, automated checks help maintain faster delivery.

#### Lead time measurement

Lead time was measured from pull request merge to successful production smoke test on 2026-11-20.

| CD Run | Pull Request | Merge Time (UTC) | Smoke Test Passed (UTC) | Lead Time |
|---|---|---|---|---|
| #5 | #7 | 14:08:45 | 14:10:55 | 2 min 10 sec |
| #6 | #8 | 14:36:24 | 14:38:34 | 2 min 10 sec |
| #7 | #9 | 14:42:30 | 14:44:24 | 1 min 54 sec |

- Average change lead time: 2 min 5 sec (124.67 seconds).
- Slowest step: Smoke test live deployment (26–27 seconds).
- All three measured CD runs completed successfully.

## D03 - PostgreSQL EXPLAIN ANALYZE and GIN Index Evidence

### Test setup
- PostgreSQL: pgvector/pgvector:pg17
- Database: app
- Table: documents
- Total documents: 20
- JSONB field tested: form
- Filter value: Form 1
- GIN index: ix_documents_metadata_gin

### 1. Normal query plan
- Planner selected: Sequential Scan (Seq Scan)
- Matching rows: 1
- Rows removed by filter: 19
- Planning time: 8.804 ms
- Execution time: 0.596 ms

PostgreSQL selected a sequential scan because the table is small (20 records), making a full table scan reasonable.

### 2. GIN index usage verification
- Planner selected: Bitmap Heap Scan
- Index scan: Bitmap Index Scan
- Index used: ix_documents_metadata_gin
- Matching rows: 1
- Index searches: 1
- Planning time: 0.076 ms
- Execution time: 0.871 ms

The GIN index was successfully used for the JSONB containment query after sequential scans were disabled in the test session.

### Conclusion
EXPLAIN ANALYZE confirmed the normal planner behavior and verified that the GIN index on the JSONB metadata column can be used successfully.

## D06 - Collecting the corpus

### Source inventory
- `data/sources.csv` contains 10 official IP India document URLs.
- Source types: 9 PDF documents and 1 HTML page.
- All 10 URLs returned HTTP 200 during the source check.
- Form 2 and Form 3 direct GET checks also confirmed valid PDF responses.
- Downloaded all 10 IP India source documents successfully (9 PDFs and 1 HTML page).

### Copyright and reuse
- Checked the IP India Copyright Policy.
- Reproduction is permitted free of charge subject to accurate reproduction and prominent source attribution.
- Third-party material is excluded unless permission is obtained from its copyright holder.
- IP India logos and the National Emblem must not be used without authorisation.
- Gazette publications remain authoritative for Acts, Rules and other official legal texts.

### Robots.txt and access checks
- Checked `https://ipindia.gov.in/robots.txt`.
- The listed disallowed paths are `/admin`, `/api/`, `/search` and `/site-guide/`.
- The 10 document URLs checked do not use those listed paths.
- IPRSearch robots.txt could not be retrieved because the connection was reset. Its crawling and reuse conditions remain unverified; no automated crawling will be attempted until verified.


### IPRSearch access limitation
- Retried both the IPRSearch robots.txt URL and the main website.
- Both attempts returned `ERR_CONNECTION_RESET`.
- Terms, copyright and robots rules could not be verified.
- IPRSearch is excluded from automated downloading until its permissions and access rules can be confirmed.

### Kill, resume and recovery checks

- Initial run: downloaded=10, skipped=0, blocked=0, failed=0.
- Active-download Ctrl+C interruption: verified; Python raised KeyboardInterrupt after task cancellation.
- Post-interruption recovery: downloaded=1, skipped=9, blocked=0, failed=0.
- Final verification: 10 IP India files present and 0 `.part` files.
- Recovery test: temporarily deleted the Form 3 PDF; rerun restored it.
- Existing FastAPI corpus was preserved.

## D06 · Collecting the corpus

- Start target: Act + Rules + Office Manual
- Collected today: 16 files, 451 PDF pages, 7.48 MB (IP India corpus; 7 HTML files also collected)
- Doors used: URL list / Git repository / sitemap / by hand

### Licence check

| Source | Licence or terms, in my words | May I show full text in answers? |
|---|---|---|
| | | |

### robots.txt

- Site: ________. Its robots.txt says (2 lines): ________
- Was anything blocked for my bot? What did I do about it?

### Kill and resume

- Run 1: I pressed Ctrl+C after ___ files
- Run 2: downloaded=___ skipped=___
- Run 3: downloaded=0 skipped=___

### Capacity (from docs/CAPACITY.md)

- Tokens per page, estimated: 396 (estimated from extracted words)
- Full corpus estimate: 1.98 M tokens, 3,960 chunks, embedding about Rs 37.62, vectors 15.47 MiB (5,000-page target)
- The number that surprised me most, and why (2 lines):

### One thing that went wrong today, and how I fixed it

## Stretch 4 - Your crawl, in numbers

- **Files and size by source:** Historical manifest totals: IP India (CGPDTM): 20 downloaded files, 10.561 MB; FastAPI: 1,696 extracted files, 12.806 MB. Total: 1,716 files and 23.367 MB.

- **Collection windows:** IP India: 67 minutes 46 seconds (14:19:24-15:27:10 UTC); FastAPI: 54 seconds (14:06:41-14:07:35 UTC). These are collection windows calculated from manifest timestamps, not individual request durations.

- **Request timings:** In a separate fresh verification run, all 16 IP India source URLs downloaded successfully. Average request duration: 0.923 seconds; median: 0.255 seconds; slowest document request: 4.014 seconds. For FastAPI, the GitHub commit API request took 0.659 seconds and the single ZIP archive download took 8.396 seconds (19.465 MB). The ZIP measurement is archive-level, not 1,696 individual request timings.

- **Retries:** None of the 16 IP India requests in the verification run needed more than one attempt. In the historical manifest, 0 of the 20 IP India records with an attempts field required more than one attempt. FastAPI files were extracted from one repository ZIP archive, so per-file retry counts are unavailable.

## D07 - Parsing the corpus

### Parser implementation
- Added PDF parsing using PyMuPDF and pypdf.
- Added HTML, Markdown, text and structured-data parsing.
- Extracted page numbers, heading paths and Markdown content.
- Added ParseFailure table to track parsing errors.
- Added idempotent parsing to avoid duplicate documents.
- Added Tesseract OCR fallback for scanned PDFs.

### Full corpus results
- Total downloaded files: 1,716
- Initially parsed: 1,687
- Initially failed: 7
- Initially skipped: 22
- Initial pages created: 4,499

### OCR recovery
- Installed Tesseract OCR 5.4.0.
- Successfully recovered 5 scanned PDFs using OCR.
- Additional pages created: 137
- Remaining parse failures: 0

### Idempotency verification
- Second full run: parsed=0, failed=0, skipped=1,716, pages=0.
- Confirmed that existing parsed documents were not duplicated.

### Quality checks
- Unit tests: 70 passed.
- Ruff lint: Passed.
- Ruff format: 54 files already formatted.

### Known limitation
- OCR extraction may not perfectly preserve complex tables, layouts or scanned text.

### Parser comparison
- Added the official EPO Guidelines 2026 PDF to the corpus; total comparison sample is now 10 PDFs.
- Compared PyMuPDF and pypdf on all 10 PDFs.
- PyMuPDF: 5 successful, 5 failed; 1,406 pages; 3,504,144 characters; 141.927 seconds.
- pypdf: 9 successful, 1 failed; 1,491 pages; 3,595,096 characters; 187.443 seconds.
- pypdf succeeded on more files in this sample, while PyMuPDF was faster overall.
- EPO PDF: both parsers extracted 1,092 pages. PyMuPDF took 13.863 seconds; pypdf took 150.438 seconds.
- Disabled table detection only for the EPO PDF during comparison to avoid excessive processing time. Default parser table extraction remains enabled.
- Detailed results are saved in data/parser_comparison.csv.

### Retry and progress features
- Added --retry-failed to process only files currently listed in parse_failures.
- Successful retries remove their previous failure records.
- Failed retries increment the attempts count.
- Added progress summaries every 50 processed files and at the end.
- Verified --retry-failed with zero remaining failures: 0 files processed.
- Ruff lint and formatting passed.
- Tests: 70 passed.

### Final failure verification
- Total documents in database: 1,732.
- Remaining parse failures: 0.
- Missing source URLs: 0.
- 0 failures out of 1,716 downloaded corpus files; 20 Schedule_2 entries share one source PDF and have distinct external IDs and hashes.

<!-- parsers:start -->
<!-- STEP 5 PARSER COMPARISON START -->
### Step 5 - Ten hard files parser comparison

Compared 10 files. Default selection uses the 10 largest unique downloaded PDF/HTML files from the manifest.
PDF parsers: PyMuPDF and pypdf. HTML parsers: Trafilatura and strip-tags. Text/data files use the plain parser.

| File | Parsers (A / B) | Pages | A found | B found | Time (A / B) | Better, why |
|---|---|---:|---|---|---|---|
| 7fdd559b-1ff8-4a87-8c36-033e7356b39b-9c1fa2de.pdf | pymupdf / pypdf | 67 / 67 | 148,067 chars; 191 headings; 13 tables | 146,715 chars; 0 headings; 0 tables | 5.508s / 2.69s | Needs review: Compare extracted content with the original PDF before choosing. |
| e1adfe40-7af3-4180-ba04-2e0099c6dca5-825601cc.pdf | pymupdf / pypdf | 174 / 174 | 351,343 chars; 493 headings; 180 tables | 318,569 chars; 0 headings; 0 tables | 21.177s / 5.309s | Needs review: Compare extracted content with the original PDF before choosing. |
| 2748c8f6-ca59-4bb9-b5e9-690a7a934136-e149111f.pdf | pymupdf / pypdf | 0 / 0 | FAILED: no_text_layer: Insufficient text across 52 pages | FAILED: no_text_layer: Insufficient text across 52 pages | 2.828s / 0.034s | Neither: Both comparison parsers failed; separate Tesseract OCR test successfully recovered 52 pages and 74,682 characters. |
| 73b5bf10-b04e-4f45-abef-87ff117315dc-dccb9293.pdf | pymupdf / pypdf | 69 / 69 | 242,921 chars; 177 headings; 0 tables | 241,650 chars; 0 headings; 0 tables | 7.479s / 4.018s | Needs review: Compare extracted content with the original PDF before choosing. |
| 8a163997-d0d1-45ed-a657-725b31c44f3f-d3b56477.pdf | pymupdf / pypdf | 73 / 73 | 549,038 chars; 0 headings; 0 tables | 127,818 chars; 0 headings; 0 tables | 9.93s / 1.607s | Needs review: Compare extracted content with the original PDF before choosing. |
| 86c74a8b-b029-4b79-812a-d260b2f90368-3f1f5ca8.pdf | pymupdf / pypdf | 4 / 4 | 39,452 chars; 0 headings; 35 tables | 8,068 chars; 0 headings; 0 tables | 0.916s / 0.336s | pymupdf: Extracted 35 tables and 39,452 characters, compared with pypdf's 0 tables and 8,068 characters; verify table layout against the source. |
| d7bed07b-5c56-404b-a0c8-152b4bd18f0f-c9215741.pdf | pymupdf / pypdf | 8 / 8 | 15,489 chars; 0 headings; 8 tables | 12,788 chars; 0 headings; 0 tables | 2.652s / 0.529s | Needs review: Compare extracted content with the original PDF before choosing. |
| forms-and-official-fees-78ff0e5f.html | trafilatura / strip-tags | 1 / 1 | 948 chars; 0 headings; 3 tables | 18,437 chars; 8 headings; 1 tables | 0.473s / 0.023s | trafilatura: Manual inspection confirmed the fees table in Markdown; strip-tags retained extensive unrelated navigation. |
| basics-of-patents-593130e6.html | trafilatura / strip-tags | 1 / 1 | 2,079 chars; 0 headings; 0 tables | 19,546 chars; 9 headings; 0 tables | 0.224s / 0.023s | trafilatura: Manual inspection confirmed useful patent sections and bullet content; strip-tags retained navigation noise. |
| faqs-d3efbe1e.html | trafilatura / strip-tags | 1 / 1 | 211 chars; 0 headings; 0 tables | 17,474 chars; 7 headings; 0 tables | 0.294s / 0.023s | Neither: Trafilatura extracted only a PDF-unavailable message; strip-tags mainly retained navigation, not FAQ answers. |

**Inspection note:** Compare extracted pages with original sources. Check tables, headings, repeated headers/footers and unwanted characters; higher character counts alone do not mean better extraction.

**PDF note:** PyMuPDF table extraction was disabled only for the EPO Guidelines comparison to avoid excessive processing time.

Detailed per-parser results: `data/parser_comparison.csv`.
<!-- STEP 5 PARSER COMPARISON END -->

### SQL inspection - three parsed documents

Inspected parsed pages from three documents in Neon PostgreSQL.

| Document ID | Document title | Inspection result | Issues found |
|---|---|---|---|
| 1718 | Patent Cooperation Treaty | Pages 1-5 contain readable Patents Act, 1970 table-of-contents text. | Title does not match extracted content; headings array is empty on all five pages. Verify source-to-document metadata mapping. |
| 1729 | CRI Guidelines Annexure I | Pages 1-5 contain readable technical examples and explanations. | Headings array is empty on all five pages despite visible section labels. Check formula formatting on page 5 against the original PDF. |
| 1717 | The Patents Rules, 2003 | Page 1 contains the title, table of contents heading and disclaimer text. | Headings array is empty even though Markdown heading markers are present in the extracted text. Only one page was returned in this query. |

**Observed parsing issues and possible fixes:**
- Heading extraction: investigate why headings are not being populated even when headings are visible in extracted text. Improve heading detection for PDF and HTML documents.
- Metadata mapping: verify why document ID 1718 is titled Patent Cooperation Treaty while its extracted text begins with The Patents Act, 1970.
- Formula preservation: compare mathematical expressions in the CRI document with the original PDF to check whether symbols and formatting are preserved.
- HTML structure: verify that Markdown-style heading markers are also represented in the structured headings field.

**Inspection limitation:** These observations are based on the SQL output returned for the selected pages. They do not establish that every page of these documents has the same issues.

### Plain-text parser heading verification

Tested the Markdown parser using `data/raw/fastapi-fastapi/docs/de/llm-prompt.md`.

- Parsing completed successfully and returned 4 pages.
- Heading extraction detected `Target language`, `Grammar to use when talking to the reader`, `Headings`, and other section headings.
- Text content was readable and Markdown heading markers were preserved in the extracted text.
- Some headings repeat across pages because the document is split into multiple pages.
- Result: plain-text parser heading extraction works on this Markdown sample.

## Day 8 - Final LLM latency verification

### Initial Gemini measurement

- Provider: Gemini
- Model: gemini-3.6-flash
- First-word latency: 21.726 seconds
- Target: less than 1.5 seconds
- Result: NOT PASS
- Total response time: 27.032 seconds

### Optimized Groq measurement

- Primary provider: Groq
- Model: openai/gpt-oss-20b
- Fallback provider: Gemini
- First-word latency across 5 consecutive tests: 0.693-0.915 seconds
- Average first-word latency: approximately 0.802 seconds
- First-word target: less than 1.5 seconds
- Result: PASS in all 5 measured runs
- Additional streaming verification: 0.706 seconds first-word latency
- Streaming total response time: 1.136 seconds
- Non-streaming JSON latency: 1.405 seconds
- JSON output: successful
- Fallback used in verification: No
- Request ID log matching: PASS
- Unit tests: 99 passed
- Ruff lint and format checks: PASS
- Local CLI uses 127.0.0.1 to avoid Windows localhost resolution delay
- Patent documents are not connected to the LLM yet; responses use general model knowledge

### Step 5.1 - English vs Tamil tokens
- Hi baseline: 219 tokens
- English refund question: 227 tokens; message tokens = 8
- Tamil refund question: 241 tokens; message tokens = 22
- Tamil/English ratio: 2.75x

### Step 5.2 - Questions the model cannot know
- Patent grant question: PASS. The model said it was not sure and explained that grant depends on novelty, inventive step, industrial applicability, and compliance with the Indian Patents Act. It did not guarantee grant.
- Off-topic cricket question: PASS. The model declined in one sentence: 'This question is unrelated to patents.'
- Known-answer test 1 (Section 3(k)): MISS. The response text was empty; usage reported tokens_out=2048. Correctness could not be verified.
- Known-answer test 2 (Form 1): Mostly correct. It correctly described Form 1 as the Indian patent application form and listed applicant/invention/inventor/signature/fee details. Caveat: saying submission automatically triggers the official filing date is simplified; filing date depends on applicable filing requirements.
### Step 5.3 - Fallback and circuit breaker
- Invalid Gemini model: PASS. First three calls tried Gemini, failed with 404, and fell back to Groq.
- Fourth call: PASS. Circuit was open; Gemini was skipped and Groq answered.
- Half-open retry after 30 seconds: PASS. Gemini was tried again, failed, and Groq answered.
- Restored model: Gemini request returned an error during the verification call; normal Gemini success is not yet confirmed.
- Restored Gemini model verification: PASS. Gemini answered successfully with fallback=False, 159 input tokens, 120 output tokens, and estimated cost ₹0.033031.
- Restored Gemini model verification: PASS. Gemini answered successfully with fallback=False, 159 input tokens, 120 output tokens, and estimated cost ₹0.033031.
### Step 5.4 - Usage and database verification
- Neon SQL verification: PASS. Successful Gemini call, failed Gemini attempts, Groq fallback records, token counts, latency, estimated cost, and fallback flags are stored in llm_calls.
- Recovery verified: restored Gemini model completed successfully with fallback=False.

### Step 6 - Render deployment and live LLM verification

#### Docker and deployment
- Docker prompt fix: PASS.
- Added `COPY --chown=app:app prompts ./prompts` to the Dockerfile.
- Local Docker image build: PASS.
- Render deployment health: PASS.
- Live health endpoint: `/health`.
- Health status: `ok`.
- Deployed Git SHA: `f5ff95b100251928f6ed18787dd57a77e73fc022`.

#### First live chat request
- Endpoint: `https://patentpath.onrender.com`
- Question: What is a provisional patent specification?
- Result: PASS. A response was returned.
- Provider: Groq (fallback).
- Model: `openai/gpt-oss-20b`.
- Input tokens: 225.
- Output tokens: 802.
- Estimated request cost: INR 0.02446.
- Attempts: 1.
- Fallback used: Yes.
- First-word latency: 3.951 seconds.
- Total response time: 5.112 seconds.

#### Live usage endpoint
- Endpoint: `/v1/usage`.
- Date: 2026-11-25.
- Total API calls: 72.
- Errors: 18.
- Fallbacks: 16.
- Input tokens: 14,367.
- Output tokens: 18,358.
- Estimated total cost: INR 0.6574.

#### Second live chat request
- Result: PASS. A response was returned.
- Provider: Groq (fallback).
- Model: openai/gpt-oss-20b.
- Input tokens: 225.
- Output tokens: 300.
- Estimated request cost: INR 0.010153.
- Attempts: 1.
- Fallback used: Yes.
- First-word latency: 4.037 seconds.
- Total response time: 5.261 seconds.

#### Deployment issue and fix
- Initial Render deployment failed because `prompts/chat_system_v1.md` was missing from the Docker runtime image.
- Fixed by copying the prompts directory into the Docker image.
- Local Docker build and subsequent Render health check passed.

### Latency baseline

Measured from the Neon `llm_calls` table:

- p50 latency: 875 ms (0.875 seconds)
- p95 latency: 21,724.6 ms (21.72 seconds)
- Day 1 target: p95 under 6 seconds
- Status: Target not met; investigate slow calls and fallback latency.

## Stretch 2 - Circuit breaker status API

- Added GET /v1/llm/status to report provider name, model, and breaker state.
- Added two FakeLLM tests for closed and open breaker states.
- Live experiment: invalid Gemini model caused primary failures; Groq fallback succeeded; the Gemini breaker reached half-open after the cooldown.
- Restored the original Gemini model after the experiment.

Day 9 Step 2: Classmate reviewed all 20 question labels. No unclear labels remained.

Day 9 Step 2: Classmate reviewed all 20 question labels and agreed. No label changes needed.

Day 9: Classmate reviewed the revised test-set question 'What objections has the examiner recorded against my application?' and confirmed the personal label.

## D09 - Prompt versions compared

<!-- prompts:start -->

| Prompt version | Correct | Accuracy | Invalid replies | Avg tokens in |
|---|---|---|---|---|
| classify_v1 | 17/20 | 85% | 0 | 44 |
| classify_v2 | 20/20 | 100% | 0 | 273 |
| classify_v3 | 20/20 | 100% | 0 | 421 |
| classify_v4 | 20/20 | 100% | 0 | 325 |

<!-- prompts:end -->

## D09 - Metadata extraction trial

- Extraction prompt: `extract_v1`
- Parsed documents available before trial: 1,712
- Documents selected: 5
- Successful extractions: 5
- Failed extractions: 0
- Success rate: 100%
- Input tokens: 10,054
- Output tokens: 592
- Total estimated cost: INR 0.4271
- Model: `gemini-3.5-flash-lite`
- Attempts: 1 per document
- Database verification: all 5 extraction records confirmed saved
- Sample observation: selected documents were general FastAPI/OpenAPI technical documentation in multiple languages, not patent-specific documents.

### Manual review of extraction trial

- Reviewed 2 of the 5 extracted documents against their source text.
- "Editor Support": extracted kind, year, and topics were reasonable; patent-specific fields were empty.
- "Python Types (sample document)": language, year, and topics were reasonable, but `doc_kind` was extracted as `other` even though the source explicitly calls itself a tutorial/refresher. Expected kind: `tutorial`.
- Observation: the prompt may need to emphasize that explicit document-type descriptions such as "tutorial" should be preferred over `other`.


### D09 prompt decisions and contract

- Best router prompt: `classify_v4`, 20/20 (100%).
- v2, v3 and v4 tied at 20/20; v4 used the fewest input tokens among them (325).
- v4 removed v3's six examples and replaced them with a decision rule: general patent rules, forms and fees remain `docs` even when the question says "my application"; `personal` is only for private case records, live status or unavailable information.
- No incorrect question or changed label remained in the 20-question test set.
- v1 used 44 input tokens per question; v4 used 325 for the same accuracy improvement of 15 percentage points over v1.
- DocMeta keeps `section` and `rule` for patentability/Section 3 issues, `form` for filing requirements, and `fee_category` for applicant fee categories.
- Applicant-specific filing details and computed fees belong to a filing scenario, not a source document.
- Constraints: summary max 300 characters; topics 1-6 items; section, rule, form, fee_category and topic lists max 8 values; each short value max 80 characters.

### D09 extraction batch

- Prompt: `extract_v1`; 55 successful, 0 repaired, 0 failed.
- Parsed corpus available: 1,712; 1,657 remain without this extraction batch.
- Valid but incorrect result: `Python Types` was classified as `other`; expected `tutorial`.
- Total cost: INR 4.3276; average INR 0.0787 per document.
- Combined usage: 97,796 input tokens and 6,486 output tokens (5-document trial plus 50-document batch).
- SQL query initially used `kind`; corrected to `doc_kind` and verified the distribution.

### Live Render verification

- `/v1/documents?doc_kind=guideline&limit=3`: endpoint responded; 0 matching records.
- `/v1/documents?doc_kind=tutorial&limit=3`: endpoint responded; 14 matching records, 3 returned.
- `/v1/usage`: 140 total calls; total cost INR 5.0777.
- Usage on 2026-11-26: 55 calls, 0 errors, 0 fallbacks; 97,796 input tokens, 6,486 output tokens; INR 4.3276.
- Some non-English titles and summaries displayed with encoding issues in the live response.


### Manual verification of 5 extracted records

Compared 5 extracted FastAPI tutorial records against their source documents.

- All 5 summaries and topics were semantically consistent with the source.
- French database testing and async testing records had accurate titles.
- Ukrainian and Traditional Chinese records had garbled title/summary text in the API output.
- Japanese dataclasses record had a garbled title in the API output.
- Language metadata was `other` for all 5 non-English records; expected language codes include `uk`, `fr`, `zh-Hant`, and `ja`.

Conclusion: content summaries/topics were accurate in this sample, but language classification and multilingual text encoding/display need improvement. This was a manual sample check, not a full-dataset audit.

### D09 stretch - Provider-enforced extraction schema

- Added `extract_v2` with explicit schema-compliance instructions.
- Ran `uv run python scripts/extract_metadata.py --limit 20 --schema`.
- Result: 20 selected, 20 successful, 0 failed (100% success).
- Usage: 37,877 input tokens, 2,489 output tokens; cost INR 1.6706.
- Database recorded 20 successful `extract_v2` LLM calls, 0 errors and 0 provider fallbacks. No extra repair/retry LLM calls were observed in this run.
- Compared with the earlier `extract_v1` batch: 55 successful documents, 0 repaired, 0 failed; that batch was a different size, so this is not a direct accuracy comparison.
- Added unit coverage for provider HTTP 400 schema rejection and fallback to a request without schema enforcement.
- Validation: `tests/unit/test_extract.py` passed (11 tests); full test suite passed (134 tests); Ruff lint and format checks passed.
- Limitation: the extraction run reports success/failure and usage, but does not persist per-document repair counts or compare schema output against manually verified labels. Schema acceptance and extraction success do not by themselves prove metadata accuracy.

- Follow-up paired comparison: ran `extract_v1` in default mode on the same 20 documents used for the `extract_v2` schema run.
- `extract_v1`: 20 success, 0 repaired, 0 failed; every document succeeded on attempt 1.
- `extract_v2` schema run: 20 success, 0 failed; database recorded 20 successful calls for 20 documents, with no repair/retry calls observed (repaired=0).
- Paired comparison: repaired 0 vs 0; failed 0 vs 0. Both modes achieved 100% success on this 20-document sample.

## D10 - Worker reliability, ingestion report and capacity

### Docker Compose worker

- Added the `worker` service using `arq patentpath.workers.main.WorkerSettings`.
- Worker shares the application environment and `.env` configuration with the API.
- Mounted `./data/raw` as read-only at `/app/data/raw`.
- Worker depends on healthy PostgreSQL and Redis, and completed migrations.
- `docker compose config --quiet` passed.
- `docker compose up --build -d` succeeded; API and worker services started.

### Worker-kill reliability test

- Test job: `74fbf9dc5d1344688c2c888ad04d457d`.
- Requested 20 items; completed 20, failed 0.
- Processed 425 pages in approximately 5.7 minutes.
- 7 items needed a second attempt.
- Database retry history showed that unfinished work could be retried after the worker was stopped and restarted.
- The exact queued/running freeze snapshot from the PDF was not captured.

### Ingestion report

- Generated `docs/INGEST_REPORT.md` from the database using `scripts/ingest_report.py`.
- Documents counted by the report: 1,835 (excluding `doc_type='record'`).
- Pages: 7,655.
- Approximate text tokens: 11,413,883 (characters divided by 4; not a tokenizer measurement).
- Parser failures: 0.
- Documents with extracted records: 215; extraction failures: 0.
- Items needing more than one try: 41.
- Dead-letter items: 11, each gave up after 3 attempts.
- Extraction usage: 236 model calls, 585,393 input tokens, 25,688 output tokens, estimated list-price cost INR 22.78.
- Added worker recovery, retry and dead-letter observations under "What I learnt".

### Capacity comparison

- `docs/CAPACITY.md` estimates capacity from a measured 16-file sample: 946 page equivalents and 451 PDF pages.
- Its 5,000-page target and estimated 1.98 million tokens use a different corpus scope and token-estimation method.
- The ingestion report's 7,655 database pages are greater than the 5,000-page capacity target, but these figures are not a direct apples-to-apples comparison because the capacity report is based on the smaller measured file sample.
- Report tokens are characters divided by 4; capacity tokens use estimated words multiplied by 1.3. Treat both as rough estimates, not exact model-token counts.
- Follow-up: expand the capacity measurement to the same corpus represented in the database and use a consistent tokenizer before making a precise capacity or cost claim.

### Incident notes

- 11 items remain in the dead-letter list after 3 attempts.
- Next investigation: inspect each item's stored error and source record, distinguish transient from permanent failures, and retry only items that are safe to retry.
- Do not report the ingestion corpus as fully clean while dead-letter items remain.

### D10 live Render verification

- Filtered endpoint `/v1/documents?doc_kind=tutorial&limit=3` returned 3 records and reported 26 matching tutorials.
- The response confirmed the `tutorial` filter was applied.
- Multilingual records still showed `language: other`; language classification remains a known limitation.
- `/v1/usage` reported 321 total calls and total cost INR 23.5346.
- 2026-11-27: 161 calls, 0 errors, 0 fallbacks; INR 16.7863.
- 2026-11-26: 75 calls, 0 errors, 0 fallbacks; INR 5.9982.
- 2026-11-25: 85 calls, 22 errors and 22 fallbacks; INR 0.7501.

### D10 PDF checklist - remaining records

#### First run
- First run: 20 documents queued. Exact duration and final done/skipped/failed counts were not separately recorded.
- Pace: exact seconds per document not recorded. INGEST_RPM = 12; INGEST_CONCURRENCY = 2.

#### Kill test
- Queued: 20. Exact queued/running/done/failed snapshot at the kill was not captured.
- After worker restart: 20 completed, 0 failed.
- Pages processed: 425; total duration approximately 5.7 minutes.
- 7 items needed a second attempt.
- Exact recovery time after interruption was not separately recorded.
- No duplicate documents were created: the database uses document identifiers and existing records are reused during retry.

#### Live Render ingestion
- Status: pending. Render OpenAPI currently does not expose `/v1/ingest`.
- Live ingestion of 5 documents: not yet verified.
- Request without admin token: not yet verified; check after the ingest route is deployed.
- Next action: commit and push the staged ingest implementation, deploy the latest commit on Render, verify the route, then ingest 5 documents and record done/failed counts and failure reasons.


### D10 final capacity figures and recovery evidence

- Monday's capacity target: 5,000 pages and 1.98 million estimated tokens.
- Actual ingestion report: 7,655 pages and approximately 11,413,883 characters/4 tokens.
- Difference: 2,655 pages (53.1% above target) and approximately 9.43 million tokens (actual estimate about 5.76 times the projected estimate).
- Important: the two token estimates use different methods (words × 1.3 versus characters ÷ 4), so this is an indicative comparison, not an exact tokenizer comparison.
- Recovery incident: 40 documents and 61 pages restored from the historical Neon branch.
- Recovery verification: SHA-256 matched for all 40/40 source files; database restoration was verified.

## Answer key

### 1. What are the basic requirements for an invention to be patentable in India?
- **Answer:** It must be a new invention, involve an inventive step, and be capable of industrial application. It must also not be excluded by Sections 3 or 4.
- **Source:** The Patents Act, 1970, as amended till 01-08-2024
- **Reference:** Sections 2(1)(j), 2(1)(ja), 2(1)(ac), 3 and 4.
- **Document / page:** Official IP India Patents Act PDF, printed page 8; Section 3 on pages 9-10.
- **URL:** https://ipindia.gov.in/frontend/pdf/patents/1_113_1_The_Patents_Act__1970___incorporating_all_amendments_till_1-08-2024.pdf

### 2. What does Section 3(k) of the Patents Act exclude?
- **Answer:** Mathematical or business methods, computer programs per se, and algorithms are excluded from patentability under Section 3(k).
- **Source:** The Patents Act, 1970
- **Reference:** Section 3(k).
- **Document / page:** Official IP India Patents Act PDF, printed page 10.
- **URL:** https://ipindia.gov.in/frontend/pdf/patents/1_113_1_The_Patents_Act__1970___incorporating_all_amendments_till_1-08-2024.pdf

### 3. What is the filing fee for a student applying for a patent in their own name?
- **Answer:** A student applying as an individual is generally in the natural-person applicant category. The basic e-filing fee is ₹1,600 for an application with up to 30 pages and 10 claims. Additional pages or claims may attract extra fees. Confirm the applicant category and current fee before filing.
- **Source:** IP India, First Schedule Fees
- **Reference:** Entry 1, Form 1, application for a patent.
- **Document / page:** Official IP India Schedule 1 PDF, PDF page 1.
- **URL:** https://ipindia.gov.in/frontend/pdf/forms_and_official_fees/Schedule_1.pdf

### 4. For a soil-moisture sensor, low-cost circuit and mobile app that schedules irrigation, what may be patentable and what are the risks?
- **Answer:** A new sensor or circuit arrangement with a genuine technical improvement may be worth assessing. Risks include a mere aggregation of known devices under Section 3(f), a method of agriculture under Section 3(h), and a computer program per se or algorithm under Section 3(k). A prior-art search and claim-focused review are needed; this is only a preliminary screen.
- **Source:** The Patents Act, 1970
- **Reference:** Sections 2(1)(j), 2(1)(ja), 3(f), 3(h) and 3(k).
- **Document / page:** Official IP India Patents Act PDF, printed pages 8 and 10.
- **URL:** https://ipindia.gov.in/frontend/pdf/patents/1_113_1_The_Patents_Act__1970___incorporating_all_amendments_till_1-08-2024.pdf

### 5. What is the difference between a provisional and complete specification?
- **Answer:** A provisional specification is filed at an early stage to describe the invention. A complete specification must fully describe the invention and its operation or use, disclose the best method known to the applicant, and include claims defining the protection sought. The complete specification must be filed within 12 months after the provisional application, or the application is deemed abandoned.
- **Source:** The Patents Act, 1970
- **Reference:** Sections 9(1) and 10(1), 10(4).
- **Document / page:** Official IP India Patents Act PDF, printed pages 11-12.
- **URL:** https://ipindia.gov.in/frontend/pdf/patents/1_113_1_The_Patents_Act__1970___incorporating_all_amendments_till_1-08-2024.pdf

### 6. Will my patent definitely be granted?
- **Answer:** No. Grant cannot be guaranteed. The application is examined and may face objections, including objections about novelty, inventive step, industrial applicability, excluded subject matter, or the specification and claims. The outcome depends on the application and examination.
- **Source:** The Patents Act, 1970
- **Reference:** Sections 2(1)(j), 3 and 12-15.
- **Document / page:** Official IP India Patents Act PDF, printed pages 8-10; see also the examination provisions in Chapter IV.
- **URL:** https://ipindia.gov.in/frontend/pdf/patents/1_113_1_The_Patents_Act__1970___incorporating_all_amendments_till_1-08-2024.pdf

### 7. Is a method of agriculture patentable in India?
- **Answer:** A method of agriculture or horticulture is excluded under Section 3(h). However, a separately claimed technical product or device used in agriculture must be assessed on its own facts and against all patentability requirements.
- **Source:** The Patents Act, 1970
- **Reference:** Section 3(h).
- **Document / page:** Official IP India Patents Act PDF, printed page 10.
- **URL:** https://ipindia.gov.in/frontend/pdf/patents/1_113_1_The_Patents_Act__1970___incorporating_all_amendments_till_1-08-2024.pdf

### 8. If I file a provisional application, when must I file the complete specification?
- **Answer:** Within 12 months from the provisional application’s filing date. If it is not filed within that period, the application is deemed abandoned under Section 9(1).
- **Source:** The Patents Act, 1970
- **Reference:** Section 9(1).
- **Document / page:** Official IP India Patents Act PDF, printed page 11.
- **URL:** https://ipindia.gov.in/frontend/pdf/patents/1_113_1_The_Patents_Act__1970___incorporating_all_amendments_till_1-08-2024.pdf

### 9. How long does a patent last in India?
- **Answer:** The term of a patent is generally 20 years from the filing date, subject to the Act and payment of renewal fees.
- **Source:** The Patents Act, 1970
- **Reference:** Section 53(1) and 53(2).
- **Document / page:** Official IP India Patents Act PDF, printed page 30.
- **URL:** https://ipindia.gov.in/frontend/pdf/patents/1_113_1_The_Patents_Act__1970___incorporating_all_amendments_till_1-08-2024.pdf

### 10. Which forms are commonly used to apply for a patent and submit the specification?
- **Answer:** Form 1 is the application for grant of a patent. Form 2 is used for the provisional or complete specification. The correct forms and supporting documents depend on the application and applicant’s circumstances.
- **Source:** IP India, Forms and Official Fees; The Patents Act, 1970
- **Reference:** Section 7; Form 1 and Form 2.
- **Document / page:** Official IP India Schedule 1 PDF, PDF page 1; Patents Act PDF, printed page 10.
- **URLs:**
  - https://ipindia.gov.in/frontend/pdf/forms_and_official_fees/Schedule_1.pdf
  - https://ipindia.gov.in/frontend/pdf/patents/1_113_1_The_Patents_Act__1970___incorporating_all_amendments_till_1-08-2024.pdf

## D11 · Chunking: two strategies

<!-- chunks:start -->
| | fixed | structure |
|---|---|---|
| Documents | 1,835 | 1,837 |
| Chunks | 152,455 | 31,495 |
| Parents (bigger context) | 0 | 10,947 |
| Tokens in all chunks | 16,859,247 | 11,284,844 |
| Smallest | 1 | 3 |
| 10% are below | 7 | 246 |
| Median | 39 | 395 |
| 90% are below | 397 | 400 |
| Largest | 400 | 462 |
| Tiny (under 20 tokens) | 38,652 | 26 |
| Over the limit | 0 | 2,517 |
| Exact duplicates | 131,120 | 22,371 |
| Document with most chunks | sql-databases-6eaa8677 (0.6%) | Release Notes (1.8%) |
| of kind `code` | 0 | 353 |
| of kind `list` | 0 | 1,072 |
| of kind `table` | 0 | 26 |
| of kind `text` | 152,455 | 30,044 |

Chunk limit: 400 tokens. Histogram (tokens: chunks):

```
fixed
       0-49 ############################## 97357
      50-99 ######                         20490
    100-199                                548
    200-299                                1004
    300-399 ##########                     31419
    400-599 #                              1637
    600-999                                0
      1000+                                0
structure
       0-49                                125
      50-99 #                              597
    100-199 ##                             1773
    200-299 ###                            2455
    300-399 ############################## 22409
    400-599 ######                         4136
    600-999                                0
      1000+                                0
```
<!-- chunks:end -->

## D11 · Personal chunking decision

### 10 spot checks

| Strategy | Document | Page | Tokens | Stands alone? | Problem / observation |
|---|---|---:|---:|---|---|
| structure | index-c1741f3a | 15 | 400 | No | JSON document listing; no useful standalone explanation |
| structure | testing-1fb9c010 | 15 | 390 | No | Mixed Chinese Markdown and GitHub page content |
| structure | testing-1fb9c010 | 10 | 397 | No | GitHub navigation HTML |
| structure | index-285d6be0 | 10 | 399 | No | GitHub navbar HTML |
| structure | response-model-e1088876 | 15 | 398 | No | HTML and multilingual scraped content |
| fixed | server-sent-events-c29f895b | 15 | 30 | No | Tooltip JSON fragment |
| fixed | server-sent-events-c29f895b | 15 | 397 | No | SVG/navigation markup |
| fixed | static-files-e8f24060 | 15 | 31 | No | Small JSON fragment |
| fixed | stream-json-lines-004df319 | 4 | 3 | No | MIME-type fragment |
| fixed | response-model-e1088876 | 15 | 15 | No | Encoded code-tag fragment |

### Question 1 · "What is a provisional patent specification?"

- **Structure chunk:** Not found in the inspected sample or current ingested-page search.
- **Fixed chunk:** Not found in the inspected sample or current ingested-page search.
- Searches for "provisional patent specification", "provisional patent", and "provisional" across ingested pages returned 0 matches.
- IP India Patents Rules 2003 was successfully ingested (Document ID 21; 1 page), but its page text contains no "provisional" match.
- No answer-key chunk ID or page number could be verified. Do not invent one or treat the GitHub HTML page 12 chunk as an answer-key chunk.

### My decision

- **Chosen strategy:** structure.
- **Statistics:** structure median is 395 tokens, compared with fixed median 39; fixed has 38,652 tiny chunks and 131,120 exact duplicates, while structure has 26 tiny chunks and 22,172 duplicates.
- **Spot-check finding:** fixed samples were mostly tiny JSON/MIME fragments or SVG/navigation markup. Structure samples were also noisy scraped HTML/JSON, but structure gives much more usable chunk size and preserves more meaningful document units.
- **Chunk size:** 400 tokens. This is the configured limit and gives chunks near the measured structure median. Some structure chunks exceed the limit (2,511), so I will review those later if needed.
- **What went wrong and how I fixed it:** Windows console CP1252 could not print multilingual chunk text and raised `UnicodeEncodeError`. Setting `$env:PYTHONIOENCODING='utf-8'` allowed the spot-check output to print.

## D11 · Step 5 — Worker chunk storage and metadata refresh

- Worker chunks parsed document pages using the configured chunk strategy, token limit, and overlap.
- Existing chunks for the same strategy are not duplicated.
- If extraction fails, chunks are committed before the extraction error is retried or marked failed.
- When extraction later succeeds, metadata on existing chunks is refreshed.
- Chunk store integration tests: 4 passed (persistence, parent-child links, replacement, strategy existence, and metadata refresh).
- Worker extraction-failure/retry integration test: passed.
- Full integration suite: 22 passed.
- Unit suite: 156 passed.
- Total tests: 178 passed.
- Ruff lint: passed.
- Ruff format: 107 files already formatted.
- Result: all executed tests and code-quality checks passed. Optional urllib3 SOCKS/PySocks dependency warning remains.

## Day 12 — Milestone 4: Embed the Corpus

- Created `scripts/embed_corpus.py` to embed missing chunk texts and resume safely using `embedding_cache`.
- Model: `gemini-embedding-001`
- Dimensions: 768
- Chunking strategy: `structure`
- Batch size: 16
- First test: 32 chunks embedded, 10,945 tokens, 2 API requests, 13 seconds.
- Full run: remaining 147 chunks embedded, 52,971 tokens, 10 API requests, 126 seconds.
- PostgreSQL cache verification: 179 vectors saved.
- Cache-hit verification: 179 texts cached, 0 missing, 0 embedded, 0 API requests.
- Issue encountered: Gemini response did not include an `index` field. Updated the response parser to sort only when every response item contains an index.
- Verification: Ruff passed; 8 embedding unit tests passed; Python compilation passed.
- Created `scripts/check_embedding_cache.py` for read-only cache verification.

**Result: Milestone 4 completed and verified.**

## D12 · Embedding models compared

<!-- embeddings:start -->
| Model @ size | Hit@5 | MRR | Vectors | MB | ms per question | Best score: answerable (median) | unanswerable (max) |
|---|---|---|---|---|---|---|---|
| gemini-embedding-001 @ 768 | 100% | 0.89 | 179 | 0.5 | 213 | 0.70 | 0.65 |
| gemini-embedding-2 @ 768 | 89% | 0.85 | 179 | 0.5 | 185 | 0.73 | 0.69 |
| gemini-embedding-001 @ 256 | 100% | 0.72 | 179 | 0.2 | 170 | 0.78 | 0.73 |

Rank of the first right chunk for every question (- = not in the top 20):

| # | Question | gemini-embedding-001 @ 768 | gemini-embedding-2 @ 768 | gemini-embedding-001 @ 256 |
|---|---|---|---|---|
| 1 | What are the basic requirements for an invention to be patentable in I | 2 | 1 | 2 |
| 2 | What does Section 3(k) of the Patents Act exclude? | 1 | 1 | 1 |
| 3 | What is the filing fee for a student applying for a patent in their ow | 1 | 1 | 4 |
| 4 | For a soil-moisture sensor, low-cost circuit and mobile app that sched | 1 | 6 | 5 |
| 5 | What is the difference between a provisional and complete specificatio | 1 | 2 | 1 |
| 6 | Is a method of agriculture patentable in India? | 1 | 1 | 1 |
| 7 | If I file a provisional application, when must I file the complete spe | 2 | 1 | 2 |
| 8 | How long does a patent last in India? | 1 | 1 | 1 |
| 9 | Which forms are commonly used to apply for a patent and submit the spe | 1 | 1 | 1 |
<!-- embeddings:end -->

### Day 12 — Milestone 5: Embedding Model Decision

- First full corpus embedding run: 179 chunk texts, 12 API requests, approximately 2.3 minutes (combined run times).
- Second run (cache verification): embedded=0, requests=0.
- Selected model: `gemini-embedding-001` at 768 dimensions.
- Reason: 100% Hit@5 and the best MRR (0.89). The 256-dimensional version also achieved 100% Hit@5 but had a lower MRR (0.72).
- Lowest best score among answerable questions:
  - `gemini-embedding-001 @ 768`: 0.587
  - `gemini-embedding-2 @ 768`: 0.634
  - `gemini-embedding-001 @ 256`: 0.681
- Shared incorrect answer: None. The only top-5 miss was Q4 for `gemini-embedding-2 @ 768` (correct result ranked 6th).
- Selected model's maximum score for the unanswerable question: 0.65.

### One thing that went wrong today, and how I fixed it

- Problem: Gemini's embedding response did not include an `index` field.
- Cause: The response parser assumed every embedding item contained an index.
- Fix: Updated the parser to sort only when all response items have an index; otherwise, it preserves the response order.
- Verification: Ruff checks and embedding tests passed. The full corpus embedding completed successfully.
