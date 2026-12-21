# Contributing optimizations

## Adding a detector

Add a pure function in `agent_hunt/detectors.py` that takes `list[Span]` and returns `Finding` records.

Every finding must include:

- a stable detector name,
- span and trace IDs,
- confidence,
- rationale,
- class information,
- evidence references.

Add a test proving it fires on the target case and stays quiet on a clean case.

## Adding a code template

Add a reviewed Python template to `agent_hunt/codegen.py` and a name or detector rule in `template_for`.

Rules:

- no automatic approval,
- no Class C replacements,
- no unsafe execution primitives,
- no new dependencies,
- one runnable check in the test suite.

## Learned output patterns

Broader learning lives in `learned_output_patterns`. It uses exact-output evidence and stable output-shape evidence from repeated LLM calls. It proposes candidates only; it never proves equivalence.
