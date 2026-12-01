# 0006 — Rubric-based confidence instead of LLM percentages
- Status: Accepted
- Date: 2026-11-30

## Context
LLM-stated percentages ("82% confident") are not calibrated probabilities; they look
precise and mislead operators. Yet users need to know how much to trust a diagnosis.

## Decision
- Each hypothesis must cite evidence IDs. Code validates the IDs exist in the run's evidence set.
- Confidence is a **categorical level** (HIGH / MEDIUM / LOW / INSUFFICIENT) computed in code
  from explicit criteria (equipment identified, observed data consistent, documented failure
  mode, historical precedent, no contradiction). The UI shows *which criteria* were met.
- Criteria that rely on model judgment rather than a deterministic rule are labeled as such.
- **Measured performance** (accuracy per confidence level on the eval suite) is shown
  separately and only after it has been measured.

## Alternatives considered
- **LLM self-reported confidence**: trivial, uncalibrated, not explainable.
- **Token log-probabilities**: not available uniformly across providers, and measure token
  likelihood, not diagnostic correctness.
- **Self-consistency sampling** (agreement across N samples): informative but N× cost;
  a possible additional signal later, measured before adoption.

## Consequences
- + Explainable and testable (unit tests on the rubric); interview-defensible.
- − Coarser than a number; the rubric itself must be validated by the calibration metric.
