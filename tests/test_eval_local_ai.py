import unittest

from scripts.eval_local_ai import performance_metrics


class PerformanceMetricsTests(unittest.TestCase):
    def test_converts_ollama_timings_and_token_rate(self):
        result = performance_metrics({
            "total_duration": 3_500_000_000,
            "load_duration": 500_000_000,
            "prompt_eval_count": 100,
            "prompt_eval_duration": 1_000_000_000,
            "eval_count": 40,
            "eval_duration": 2_000_000_000,
        })

        self.assertEqual(result["total_seconds"], 3.5)
        self.assertEqual(result["load_seconds"], 0.5)
        self.assertEqual(result["prompt_tokens"], 100)
        self.assertEqual(result["output_tokens"], 40)
        self.assertEqual(result["output_tokens_per_second"], 20.0)

    def test_missing_timings_do_not_report_a_fake_rate(self):
        self.assertEqual(performance_metrics({}), {})
