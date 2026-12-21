import unittest

from speech.routing import choose, dispatch, routing_map, select_edges


class RoutingTests(unittest.TestCase):
    def test_routing_and_abstention(self):
        routes = routing_map(["he=ivrit-turbo", "ar=large-v3"])
        result = ("he", .92, [("he", .92), ("ar", .06)])
        pick = choose("small", routes, result, 45000)
        self.assertEqual((pick.model, pick.requested), ("ivrit-turbo", "he"))
        for decision in (choose("small", routes, result, 15000),
                         choose("small", routes, result, 50000, .93),
                         choose("small", routes, ("ar", .56, [("en", .43)]), 55000, .5),
                         choose("small", routes, ("en", .93, []), 50000)):
            self.assertEqual(decision.model, "small")
            self.assertIsNone(decision.requested)

    def test_map_parsing_and_constraints(self):
        for pairs in (["en=ivrit-turbo"], ["he=base", "he=small"], ["he=unknown"],
                      ["helo=tiny"], ["ar"], ["ar=../../model"], ["AR=base"]):
            with self.assertRaises(ValueError):
                routing_map(pairs)

    def test_largest_compatible_pause_set(self):
        edges = select_edges(100000, [(2400, 33000), (5000, 40000), (6000, 90000)])
        self.assertEqual(edges, [(0, 40000), (40000, 100000)])
        self.assertEqual(select_edges(100, []), [(0, 100)])

    def test_whole_dispatch_falls_back_without_changing_text_language(self):
        class Detector:
            def detect_language(self, **_):
                return ("de", .94, [("de", .94), ("en", .01)])
        segments = list(dispatch(bytes(30000), Detector(), "small", {"en": "tiny"}, "whole"))
        decision = segments[0][2]
        self.assertEqual(decision.model, "small")
        self.assertEqual(decision.language, "de")
        self.assertIsNone(decision.requested)

    def test_cross_language_forcing_is_penalized_in_time(self):
        from speech.route_bench import count_coverage
        ref = [(0, 300, "he"), (400, 600, "ar")]
        self.assertEqual(count_coverage(ref, 100, 510, "he"),
                         {"speech": 310, "forced": 310, "wrong": 110})
        self.assertEqual(count_coverage(ref, 0, 600, None), {"speech": 500})

    def test_conflicting_modes_fail_before_loading_audio(self):
        from speech.__main__ import parser, run
        for flags in (["--mode", "diarization-only", "--route", "he=ivrit-turbo"],
                      ["--language", "ar", "--route", "en=tiny"],
                      ["--mode", "asr-only", "--short-voice-guard"],
                      ["--language-mode", "rapid"]):
            with self.assertRaises(ValueError):
                run(parser().parse_args(["transcribe", "unused.wav"] + flags))

    def test_merged_routes_keep_weakest_score_and_keep_abstentions(self):
        from speech.transitions import merge
        from speech.transition_bench import boundaries
        def route(code, score):
            return choose("small", {"he": "ivrit-turbo", "ar": "turbo"}, (code, score, []), 40000)
        parts = list(merge([(0, 100, route("he", .91)), (100, 200, route("he", .78)),
                            (200, 300, route("he", .58)), (300, 400, route("ar", .83))]))
        self.assertEqual([(a, b) for a, b, _ in parts], [(0, 200), (200, 300), (300, 400)])
        self.assertEqual(parts[0][2].language_probability, .78)
        self.assertEqual(boundaries([(0, 200, "he"), (300, 400, "ar")], parts, 80),
                         {"changes": 1, "cuts": 2, "matched": 1})
