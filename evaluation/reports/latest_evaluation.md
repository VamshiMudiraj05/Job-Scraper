# Evaluation Report: India Fresher & Entry-Level Multi-Platform Benchmark (Sample Fixture)

- **Evaluated At:** 2026-12-03T08:30:56.820308+00:00
- **Dataset Type:** labelled_offline_fixture
- **Sample Size:** 18 labelled listings, 3 duplicate pairs
- **Limitations:** Curated 18-listing offline benchmark across LinkedIn, Naukri, and Indeed covering eligibility edge cases, false positives, and cross-board deduplication. Expand with live verified listings via evaluation/datasets/ for 100/platform scale.

## Overall Metrics

| Metric | Measured Result |
| :--- | ---: |
| Job Title Extraction Accuracy | 100.0% |
| Company Extraction Accuracy | 100.0% |
| Location Extraction Accuracy | 100.0% |
| Experience Extraction Accuracy | 100.0% |
| Fresher Eligibility Accuracy | 94.44% |
| Relevance Precision | 100.0% |
| Relevance Recall | 100.0% |
| Duplicate Detection Precision | 100.0% |
| Duplicate Detection Recall | 100.0% |
| Application URL Validity | 100.0% |

## Platform Breakdown

| Platform | Samples | Title Acc | Eligibility Acc | Precision | Recall | Missing Desc |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Linkedin | 6 | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% |
| Naukri | 6 | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% |
| Indeed | 6 | 100.0% | 83.33% | 100.0% | 100.0% | 0.0% |