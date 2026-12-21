import argparse
import json
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from agent_hunt import adoption, auth, cli, codegen, decision, integrations, learning, llm, monitor, replay, report, storage, traces, ui, validation, web
from agent_hunt.detectors import detect_all
from agent_hunt.graph import profile
from agent_hunt.instrument import AgentHuntCallbackHandler, TraceRecorder, trace_llm

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "traces" / "refund_agent.jsonl"


class AgentHuntTest(unittest.TestCase):
    def setUp(self):
        self.spans = traces.load_spans(EXAMPLE)

    def test_profile_counts_calls_and_cost(self):
        result = profile(self.spans)
        self.assertEqual(result["trace_count"], 3)
        self.assertEqual(result["llm_call_count"], 12)
        self.assertGreater(result["cost_usd"], 0)

    def test_detectors_learn_repeated_llm_output_patterns(self):
        findings = detect_all(self.spans)
        detectors = {finding.detector for finding in findings}
        self.assertIn("learned_exact_mapping", detectors)
        self.assertTrue(any("deterministic" in finding.detector for finding in findings))

    def test_generate_validate_report_roundtrip(self):
        finding = next(f for f in detect_all(self.spans) if f.detector == "learned_exact_mapping" and f.class_info["class"] == "A")
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp) / "replacement"
            package = codegen.generate(finding, package_dir)
            self.assertTrue(package["approval"]["required"])
            self.assertFalse(package["approval"]["approved"])
            result = validation.validate(self.spans, package, str(package_dir))
            self.assertEqual(result["observed_cases"], 3)
            self.assertFalse(result["release_allowed"])
            self.assertEqual(result["adoption_status"], "ready_for_user_approval")
            out = Path(tmp) / "report.html"
            report.write_report(result, out)
            self.assertIn("Agent EthanHunt", out.read_text(encoding="utf-8"))

    def test_class_c_never_generates_code(self):
        class_c = next(f for f in detect_all(self.spans) if f.name == "understand_request")
        class_c.class_info["class"] = "C"
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                codegen.generate(class_c, tmp)

    def test_jsonl_normalization(self):
        self.assertEqual(self.spans[0].span_id, "root-1")
        self.assertEqual(self.spans[0].trace_id, "trace-1")

    def test_langgraph_ingestion_and_cli_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            events = [{"node": {"name": "llm_node"}, "thread_id": "t1", "id": "s1", "timestamp": 1, "output": "ok"}]
            result = integrations.ingest_langgraph(Path(tmp) / "traces.jsonl", events=events)
            self.assertEqual(result.spans, 1)
            self.assertEqual(traces.load_spans(Path(tmp) / "traces.jsonl")[0].operation_type, "llm")
            events_path = Path(tmp) / "events.jsonl"
            events_path.write_text("\n".join(json.dumps(e) for e in events), encoding="utf-8")
            self.assertEqual(len(cli._read_events(events_path)), 1)

    def test_llm_config_is_user_selectable_and_typed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "agent-hunt.toml"
            args = argparse.Namespace(provider="openai-compatible", model="local-model", base_url="http://localhost:8000/v1/chat/completions", api_key_env=None, out=str(path))
            cli._configure_llm(args)
            config = llm.LLMConfig.load(path)
            resolved = config.resolved()
            self.assertEqual(resolved["provider"], "openai-compatible")
            self.assertEqual(resolved["model"], "local-model")
            self.assertEqual(config.max_tokens, 2000)

    def test_monitor_flags_mismatch_and_fallback(self):
        finding = next(f for f in detect_all(self.spans) if f.detector == "learned_exact_mapping" and f.class_info["class"] == "A")
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp) / "replacement"
            codegen.generate(finding, package_dir)
            cases = [{"input": {"text": "no id here"}, "expected": "C-999", "reference_output": "C-999"}]
            state = monitor.monitor(package_dir, cases)
            self.assertEqual(state["state"], "degraded")
            self.assertEqual(state["events"][0]["fallback"], "reference_output")

    def test_monitor_metrics_and_dashboard_savings(self):
        finding = next(f for f in detect_all(self.spans) if f.detector == "learned_exact_mapping" and f.class_info["class"] == "A")
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp) / "replacement"
            codegen.generate(finding, package_dir)
            cases = monitor.cases_from_spans(self.spans, finding.evidence)
            state = monitor.monitor(package_dir, cases)
            self.assertEqual(state["state"], "healthy")
            self.assertGreater(state["metrics"]["cost_savings_usd"], 0)
            self.assertGreater(state["metrics"]["latency_reduction_pct"], 0)
            target = ui.dashboard({"span_count": 1, "llm_call_count": 1}, [], state, Path(tmp) / "dash.html")
            text = target.read_text(encoding="utf-8")
            self.assertIn("--bg:#0b0b0b", text)
            self.assertIn("Savings", text)
            self.assertIn("Latency", text)

    def test_instrumentation_saves_evidence_and_hydrates(self):
        with tempfile.TemporaryDirectory() as tmp:
            recorder = TraceRecorder(Path(tmp) / "traces.jsonl", trace_id="t1", evidence_dir=Path(tmp) / "evidence")
            with recorder.span("extract_customer_id", "llm", input={"text": "customer C-1"}) as span:
                span["output"] = "C-1"
            spans = traces.load_spans(Path(tmp) / "traces.jsonl", Path(tmp) / "evidence")
            self.assertEqual(spans[0].input, {"text": "customer C-1"})
            self.assertEqual(spans[0].output, "C-1")
            self.assertTrue(spans[0].input_ref and spans[0].output_ref)

    def test_decorator_and_langchain_callback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "decorator.jsonl"
            recorder = TraceRecorder(path, trace_id="t1", evidence_dir=Path(tmp) / "evidence")

            @trace_llm("extract_customer_id", recorder=recorder)
            def extract(text):
                return "C-1" if "C-1" in text else None

            self.assertEqual(extract("customer C-1"), "C-1")
            self.assertEqual(len(traces.load_spans(path, Path(tmp) / "evidence")), 1)

            callback_path = Path(tmp) / "callback.jsonl"
            handler = AgentHuntCallbackHandler(callback_path, trace_id="t2")
            handler.on_chain_start({"name": "refund_workflow"}, {"x": 1}, run_id="root")
            handler.on_llm_start({"name": "extract_customer_id"}, ["customer C-1"], run_id="llm1", parent_run_id="root")
            response = types.SimpleNamespace(
                generations=[[types.SimpleNamespace(text="C-1")]],
                llm_output={"token_usage": {"completion_tokens": 2}},
            )
            handler.on_llm_end(response, run_id="llm1")
            handler.on_chain_end({"ok": True}, run_id="root")
            callback_spans = traces.load_spans(callback_path)
            self.assertEqual(len(callback_spans), 2)
            self.assertTrue(any(span.operation_type == "llm" for span in callback_spans))

    def test_node_codegen_and_validation(self):
        if not shutil.which("node"):
            self.skipTest("node not installed")
        finding = next(f for f in detect_all(self.spans) if f.detector == "learned_exact_mapping" and f.class_info["class"] == "A")
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp) / "node-replacement"
            package = codegen.generate(finding, package_dir, language="node")
            self.assertTrue((package_dir / "replacement.js").exists())
            result = validation.validate(self.spans, package, str(package_dir))
            self.assertEqual(result["functional_equivalence"], 1.0)
            self.assertEqual(result["language"], "node")

    def test_adoption_modes(self):
        finding = next(f for f in detect_all(self.spans) if f.detector == "learned_exact_mapping" and f.class_info["class"] == "A")
        with tempfile.TemporaryDirectory() as tmp:
            user_dir = Path(tmp) / "user"
            package = codegen.generate(finding, user_dir, adoption_mode="user-approval")
            result = validation.validate(self.spans, package, str(user_dir))
            self.assertFalse(adoption.is_active(package, result))
            approved = adoption.approve_package(user_dir)
            result = validation.validate(self.spans, approved, str(user_dir))
            self.assertTrue(result["release_allowed"])
            self.assertEqual(result["adoption_status"], "approved")
            self.assertTrue(adoption.is_active(approved, result))

            auto_dir = Path(tmp) / "auto"
            auto_package = codegen.generate(finding, auto_dir, adoption_mode="auto")
            auto_result = validation.validate(self.spans, auto_package, str(auto_dir))
            self.assertTrue(auto_result["release_allowed"])
            self.assertEqual(auto_result["adoption_status"], "auto-adopted")
            self.assertTrue(adoption.is_active(auto_package, auto_result))

    def test_web_credentials_and_kpis_without_login(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertTrue(auth.is_configured(root))
            self.assertTrue(auth.verify("ignored", root))
            auth.set_secret("ANTHROPIC_API_KEY", "sk-secret", root=root)
            self.assertEqual(auth.get_secret("ANTHROPIC_API_KEY", root=root), "sk-secret")
            state = web.WebState(root)
            state.profile = {"span_count": 2, "llm_call_count": 1, "traces": [{"nodes": [{"operation_type": "llm", "duration_ms": 10}]}]}
            state.findings = [{"name": "extract_customer_id", "detector": "learned_exact_mapping", "class_info": {"class": "A", "reason": "stable"}}]
            state.validation = {"results": [{"functional_equivalence": 1.0, "release_allowed": True, "original_latency_ms": 100, "replacement_latency_ms": 1, "original_cost_usd": 0.01, "exceptions": 0, "regression_count": 0}]}
            roi = state.roi()
            self.assertEqual(roi["success_rate"], 1.0)
            self.assertEqual(roi["opportunities"], 1)
            self.assertEqual(roi["p95_latency_ms"], 10)
            dashboard_html = web._dashboard(state)
            self.assertIn("Success rate", dashboard_html)
            self.assertIn("Integrated workflow", dashboard_html)
            self.assertIn("LLM replacement map", dashboard_html)
            self.assertIn("Integrate", web._page("test"))

    def test_llm_decision_parses_code_ready(self):
        finding = next(f for f in detect_all(self.spans) if f.detector == "learned_exact_mapping")
        with mock.patch("agent_hunt.decision.ask", return_value='{"decision":"code_ready","confidence":0.91,"rationale":"stable"}') as ask:
            result = decision.decide_code_readiness(finding, self.spans, llm.LLMConfig())
        self.assertEqual(result["decision"], "code_ready")
        self.assertEqual(result["evidence_count"], 3)
        self.assertTrue(ask.called)

    def test_storage_roundtrip_and_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            storage.init_db(root)
            storage.store_spans(root, [{
                "span_id": "s1", "trace_id": "t1", "name": "extract_customer_id",
                "operation_type": "llm", "start": 0, "end": 1,
                "input": {"text": "customer C-1"}, "output": "C-1",
            }])
            self.assertEqual(len(storage.load_spans(root)), 1)
            auth.set_secret("ANTHROPIC_API_KEY", "sk-test", root=root)
            self.assertEqual(auth.get_secret("ANTHROPIC_API_KEY", root=root), "sk-test")
            self.assertEqual(auth.list_secret_names(root), ["ANTHROPIC_API_KEY"])
            self.assertTrue((root / ".agent-hunt" / "agent_hunt.db").exists())

    def test_learning_store_case_and_rule(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            learning.store_case(root, "s1", "t1", "llm", {"text": "C-1"}, "C-1", "C-1", True)
            self.assertTrue((root / ".agent-hunt" / "learning.db").exists())
            rule = learning.learn_rule({"text": "C-1"}, "C-1")
            self.assertIsNotNone(rule)

    def test_adoption_requires_matching_validation(self):
        package = {
            "finding": {"span_id": "s1", "detector": "d1"},
            "approval": {"approved": True},
            "adoption_mode": "user-approval",
        }
        wrong = {"gates": {"human_approval": True}, "release_allowed": True, "finding_id": "s2", "detector": "d1"}
        self.assertFalse(adoption.is_active(package, wrong))

    def test_storage_multi_detector_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            storage.init_db(root)
            for detector in ("learned_exact_mapping", "deterministic_via_llm"):
                storage.store_finding(root, {
                    "span_id": "s1", "trace_id": "t1", "detector": detector,
                    "name": "extract_customer_id", "class_info": {"class": "A"},
                    "confidence": 0.9, "evidence": ["t1:s1"],
                })
            self.assertEqual(len(storage.load_findings(root)), 2)

    def test_parse_time_tolerates_invalid_dates(self):
        self.assertEqual(traces.parse_time("not-a-date"), 0.0)
        self.assertGreater(traces.parse_time("2026-01-01T00:00:00Z"), 0)

    def test_replay_invalid_language_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                replay.replay(tmp, [], language="ruby")

    def test_replay_timeout_returns_error_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "pkg"
            pkg.mkdir()
            (pkg / "replacement.py").write_text(
                "def transform(value):\n    while True:\n        pass\n",
                encoding="utf-8",
            )
            out = replay.replay(pkg, [{"input": {}, "expected": 1}], timeout=0.5, language="python")
            self.assertEqual(len(out), 1)
            self.assertIn("TimeoutExpired", out[0]["error"])

    def test_learned_mapping_unicode_and_float_roundtrip(self):
        lines = [
            {"span_id": f"s{i}", "trace_id": "t1", "name": "lookup", "operation_type": "llm",
             "start": i, "end": i + 1, "input": {"amount": 1.0, "name": "café"}, "output": "ok"}
            for i in range(3)
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "t.jsonl"
            path.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines), encoding="utf-8")
            spans = traces.load_spans(path)
            finding = next(f for f in detect_all(spans) if f.detector == "learned_exact_mapping")
            for language in ("python", "node"):
                if language == "node" and not shutil.which("node"):
                    continue
                pkg_dir = root / language
                package = codegen.generate(finding, pkg_dir, language=language)
                result = validation.validate(spans, package, str(pkg_dir))
                self.assertEqual(result["functional_equivalence"], 1.0)

    def test_storage_monitor_nested_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            storage.init_db(root)
            state = {
                "finding_id": "s1", "state": "healthy", "health": 1.0,
                "metrics": {"observed_cases": 3, "llm_calls_avoided": 3, "cost_savings_usd": 0.015, "tokens_saved": 255},
            }
            storage.store_monitor(root, state)
            row = storage.load_monitors(root)[0]
            self.assertEqual(row["observed_cases"], 3)
            self.assertEqual(row["llm_calls_avoided"], 3)
            self.assertEqual(row["tokens_saved"], 255)

    def test_workflow_visualization_blocks_outside_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = root.parent / "outside-secret.jsonl"
            outside.write_text('{"span_id":"s1","trace_id":"t1","name":"SECRET","operation_type":"llm","start":0,"end":1}', encoding="utf-8")
            try:
                html = web._trace_visualization("../outside-secret.jsonl", root)
                self.assertIn("outside the workspace", html)
                self.assertNotIn("SECRET", html)
            finally:
                outside.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
