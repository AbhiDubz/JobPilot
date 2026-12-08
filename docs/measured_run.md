# Measured run

Date: 2026-08-19 · dry-run (submit gated) · step budget 30 · model gemini-2.5-flash · synthetic test profile

**4 of 21 Greenhouse applications completed end-to-end in dry-run** — every required field filled and verified, run gated at the submit click with a full-form screenshot.

| outcome | count |
|---|---|
| handed to a human | 15 |
| completed (gated before submit) | 4 |
| failed | 2 |

Aggregate: 210 agent steps · invalid-action rate 0.0% · verification-failure rate 0.0%

## Failure taxonomy

| board | outcome | steps | reason |
|---|---|---|---|
| airtable | needs_human | 9 | The applicant profile does not specify 'years of people management experience'. |
| amplitude | needs_human | 7 | The form requires 'Gender Identity*' but the applicant profile does not provide this information. |
| brex | needs_human | 11 | The job's specified location for in-office work is not provided, so I cannot determine if the applicant currently lives  |
| datadog | needs_human | 19 | The applicant profile does not specify which languages they speak fluently. |
| discord | needs_human | 8 | The applicant profile does not contain an answer for "Why do you want to work at Discord?" |
| duolingo | needs_human | 7 | The applicant profile does not contain information about undergraduate GPA. |
| figma | needs_human | 8 | The applicant profile does not contain an answer for 'Why do you want to join Figma?' |
| flexport | needs_human | 12 | The applicant profile does not contain information for 'Current / Most Recent Company' or 'Current / Most Recent Title'. |
| gitlab | needs_human | 6 | The applicant profile does not state whether they are located in Bangalore. |
| gusto | needs_human | 7 | The applicant profile does not contain a zip code or postal code. |
| lattice | needs_human | 9 | The applicant profile does not specify 'How many years of formal people management experience' the applicant has. |
| postman | needs_human | 8 | The applicant profile does not specify if Alex Sample is actively enrolled in an undergraduate, master’s, or doctoral de |
| remotecom | needs_human | 16 | The question for field e41 is cut off and cannot be answered from the profile: "At Remote, we are committed to transpare |
| samsara | failed | 0 | could not locate an application form on the page |
| scaleai | needs_human | 10 | The applicant profile does not contain information for 'Who is your current or most recent employer?'. Please provide th |
| vercel | failed | 13 | model call failed: 1 validation error for WireAction
  Invalid JSON: EOF while parsing a string at line 1 column 1035 [t |
| webflow | needs_human | 8 | The applicant profile does not specify consent for personal information retention. |

## Per-run detail

| board | title | status | steps | invalid | vfail | wall |
|---|---|---|---|---|---|---|
| airtable | Engineering Manager, Enterprise Produc | needs_human | 9 | 0 | 0 | 27.4s |
| amplitude | Engineering Manager  | needs_human | 7 | 0 | 0 | 28.5s |
| attentive | GTM Engineer | ready_to_submit | 10 | 0 | 0 | 30.0s |
| brex | AI Engineer, Ecosystem | needs_human | 11 | 0 | 0 | 55.7s |
| carta | Senior Site Reliability Engineer | ready_to_submit | 14 | 0 | 0 | 45.6s |
| cloudflare | AI Security Research & Red Team Engine | ready_to_submit | 14 | 0 | 0 | 37.1s |
| datadog | AI Research Engineer - Datadog AI Rese | needs_human | 19 | 0 | 0 | 92.5s |
| discord | Data Engineer | needs_human | 8 | 0 | 0 | 21.3s |
| duolingo | Senior AI Research Engineer | needs_human | 7 | 0 | 0 | 19.4s |
| figma | Content Support Engineer | needs_human | 8 | 0 | 0 | 20.2s |
| flexport | Automation Engineer I | needs_human | 12 | 0 | 0 | 32.8s |
| gitlab | AI Engineer | needs_human | 6 | 0 | 0 | 17.5s |
| gusto | Enterprise Application AI Engineer | needs_human | 7 | 0 | 0 | 22.9s |
| lattice | Engineering Manager, AI | needs_human | 9 | 0 | 0 | 28.6s |
| mixpanel | Delivery Engineer | ready_to_submit | 14 | 0 | 0 | 44.4s |
| postman | AI Engineer, Internship - Summer 2026  | needs_human | 8 | 0 | 0 | 26.5s |
| remotecom | Senior Forward Deployed Engineer (Remo | needs_human | 16 | 0 | 0 | 47.5s |
| samsara | AI Engineering Manager | failed | 0 | 0 | 0 | 10.4s |
| scaleai | AI Infrastructure Engineer, Model Serv | needs_human | 10 | 0 | 0 | 27.2s |
| vercel | Community Engineer | failed | 13 | 0 | 0 | 46.5s |
| webflow | Associate Infrastructure Engineer | needs_human | 8 | 0 | 0 | 20.1s |

Raw traces: every step of every run is in the run store (`runs` / `run_steps`), replayable with `python -m jobpilot.agent.replay <run_id>`.

## Notes

- The vercel failure (`model call failed: 1 validation error for WireAction`) was a malformed model response killing the run. As of the commit after this measurement, malformed output is fed back and re-prompted like any invalid action (bounded by the same consecutive-invalid limit) and the case is covered by `tests/test_agent_loop.py::test_malformed_model_output_is_retried_not_fatal`.
- The samsara entry is an ingestion-boundary failure: its posting URL leads to a careers-site wrapper, not a hosted Greenhouse form.
- `needs_human` outcomes are the grounding rule working: the synthetic profile deliberately leaves common questions unanswered, and inventing answers is prohibited by design.
