import unittest

from overlay.eval.search_latency import benchmark


class SearchLatencyTest(unittest.TestCase):
    def test_paired_workload_and_nearest_rank(self):
        calls = []

        def fetch(params):
            calls.append(params.copy())
            return len(calls), [{"source": "sp_estadual"}]

        result = benchmark(["lei", "saúde"], "sp_estadual", 10, fetch)
        self.assertEqual(len(calls), 40)
        self.assertEqual(result["unscoped"]["p95_ms"], 37)
        self.assertEqual(result["filtered"]["p95_ms"], 38)
        for plain, filtered in zip(calls[::2], calls[1::2]):
            self.assertEqual(filtered, dict(plain, source="sp_estadual"))

    def test_invalid_filtered_results_fail_the_run(self):
        for hits in ([], [{"source": "other"}]):
            with self.subTest(hits=hits), self.assertRaises(ValueError):
                benchmark(["lei"], "sp_estadual", 1, lambda _: (12, hits))
