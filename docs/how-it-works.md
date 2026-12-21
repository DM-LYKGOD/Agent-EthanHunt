# How Agent EthanHunt works

Agent EthanHunt sits beside your existing agent. It does not replace the agent framework; it observes LLM calls, learns which ones behave deterministically, proposes code replacements, validates them against history, and then monitors the replacements.

```mermaid
flowchart LR
    A[Your agent\nLangChain / LangGraph / any framework] --> B[One-line integration\ntrace_llm / callback handler]
    B --> C[Trace + evidence store\ninputs, outputs, latency, tokens, cost]
    C --> D[Profiler + detectors\nfind repeated/stable LLM behavior]
    D --> E[Your selected LLM decides\nis there enough common structure?]
    E -->|keep_llm| F[Leave LLM call unchanged]
    E -->|needs_more_data| C
    E -->|code_ready| G[Generate deterministic code\nPython or Node.js]
    G --> H[Historical replay\ncompare output, latency, cost]
    H -->|fail| I[Block replacement\nrequest more evidence]
    H -->|pass| J{Adoption mode}
    J -->|user approval| K[Human approves]
    J -->|auto adoption| L[Activate after validation]
    K --> L
    L --> M[Continuous monitor\ncompare code vs reference output]
    M -->|degraded| N[Fallback to LLM\ncreate repair suggestion]
    M -->|healthy| O[UI shows ROI\ncost, latency, success rate, KPIs]
```

## Short version

1. **Integrate** — add a decorator, callback handler, or import traces from Langfuse/LangSmith.
2. **Capture** — spans plus exact inputs/outputs are stored as evidence for learning and replay.
3. **Detect** — the backend finds repeated or stable LLM operations.
4. **Decide** — your chosen LLM decides whether the evidence is strong enough to generate code.
5. **Generate** — Agent EthanHunt produces Python or Node.js deterministic replacements.
6. **Validate** — historical inputs are replayed; output equivalence, cost, and latency are measured.
7. **Adopt** — replacements activate only through auto-adoption or explicit user approval.
8. **Monitor** — degraded replacements fall back to the LLM and receive repair suggestions.
9. **View** — the UI shows workflow, LLM replacement map, ROI, success rate, and KPIs.

## Start

```bash
python start.py
```

Then open <http://127.0.0.1:8765>. No login is required; use the **Integrate** page to connect your agent.
