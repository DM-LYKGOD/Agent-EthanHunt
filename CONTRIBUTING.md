# Contributing

Contributions are welcome. Keep changes small, local-first, and evidence-based.

## Local workflow

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e .
python -m unittest discover -s tests
```

## Expectations

- Add a test for every detector or codegen template change.
- Never generate deterministic code for Class C operations.
- Do not add production mutation, deployment, or automatic approval features.
- Redact all trace examples. Do not commit customer data.
- Prefer stdlib and deterministic rules over new dependencies.

Open an issue before large changes so scope can be discussed.
