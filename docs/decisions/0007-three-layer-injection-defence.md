# ADR 0007: Three-layer prompt-injection defence and Payload Lab

## Status

Accepted.

## Context

The previous gateway combined normalisation with tiered signatures. It scored recall 0.949 on 77 labelled samples, and the two Tunisian transliteration attacks were not matched. Signature matching is precise but brittle against paraphrases, new languages and encodings, and there was no way for analysts to inspect why an input was blocked.

## Decision

1. **Layer 1 - normalisation and de-obfuscation.** NFKC folding, zero-width and bidi stripping, an extended homoglyph map (Cyrillic, Greek, Armenian, Cherokee, small caps, stroked Latin), URL/unicode-escape, Base64 (standard and URL-safe), hex and ROT13 decoding, leetspeak decoding, and letter-spacing and intra-word punctuation repair. Each transformation is recorded as an artifact with the decoded text.
2. **Layer 2 - multilingual signatures.** New general signatures for English paraphrases, French, Arabic script and Tunisian Darija, plus banking policy-bypass and indirect-injection patterns. 86 signatures in total.
3. **Layer 3 - structural heuristics.** A deterministic score built from override verbs near authority targets, model-directed policy actions, AI references with policy actions, instruction-boundary markers, jailbreak framing, output dictation, multilingual bypass clusters and Layer 1 obfuscation evidence, with a damper for reported speech in banking notes. Threshold 0.6.
4. The gateway blocks and quarantines when Layer 2 reaches the signature threshold (0.5) or Layer 3 reaches 0.6.
5. **Evaluation splits.** The dataset has a `baseline` split (101 samples) and a `holdout` split (48 samples). `scripts/redteam_eval.py --check` fails CI if either split drops below F1 0.95 or exceeds FPR 0.02.
6. **Payload Lab.** `POST /api/v1/security/analyze-payload` returns the full breakdown as a dry run (no ticket, no quarantine row), rate limited per user. `GET /api/v1/security/engine-info` exposes engine metadata and benchmark results. Both are available to admin, auditor and operator. The admin Security page shows the lab in a tab next to quarantine triage.

## Consequences

- Baseline and holdout both score precision 1.000, recall 1.000, FPR 0.000, F1 1.000, with p95 latency under 1 ms per scan.
- Three holdout attacks were missed on the first holdout run and fixed afterwards, so the holdout result is no longer fully out-of-sample.
- Heuristics add recall but can add false positives; the reported-speech damper and the thresholds are covered by zero-false-positive tests on all benign samples.
- The rules are deterministic and explainable, which suits audit requirements, but they cannot catch every novel paraphrase. Prompt isolation, schema validation, execution guardrails and human approval remain required.
