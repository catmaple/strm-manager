import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import playback_resolver


class PlaybackResolverTests(unittest.TestCase):
    def test_candidate_urls_match_movie_title_and_year(self):
        records = [
            ({"name": "Source"}, {
                "vod_name": "示例电影",
                "vod_year": "2023",
                "type_name": "电影",
                "vod_play_url": "正片$https://source.example/movie.m3u8",
            }),
            ({"name": "Source"}, {
                "vod_name": "示例电影",
                "vod_year": "2024",
                "type_name": "电影",
                "vod_play_url": "正片$https://source.example/movie-2024.m3u8",
            }),
        ]

        urls = playback_resolver.candidate_urls(
            records, "示例电影", "2024", "movie", 1, 1
        )

        self.assertEqual(urls, ["https://source.example/movie-2024.m3u8"])

    def test_candidate_urls_select_exact_episode_and_explicit_season(self):
        records = [
            ({"name": "Source"}, {
                "vod_name": "示例剧 第1季",
                "vod_year": "2024",
                "type_name": "电视剧",
                "vod_play_url": "第1集$https://source.example/s1e1.m3u8",
            }),
            ({"name": "Source"}, {
                "vod_name": "示例剧 第2季",
                "vod_year": "2024",
                "type_name": "电视剧",
                "vod_play_url": (
                    "第1集$https://source.example/s2e1.m3u8#"
                    "第2集$https://source.example/s2e2.m3u8"
                ),
            }),
        ]

        urls = playback_resolver.candidate_urls(
            records, "示例剧", "2024", "tv", 2, 2
        )

        self.assertEqual(urls, ["https://source.example/s2e2.m3u8"])

    def test_resolve_tries_next_candidate_after_probe_failure(self):
        config = {"decotv": {"admin_username": "admin", "admin_password": "secret"}}
        records = [
            ({"name": "One"}, {
                "vod_name": "示例电影",
                "vod_year": "2024",
                "type_name": "电影",
                "vod_play_url": "正片$https://one.example/movie.m3u8",
            }),
            ({"name": "Two"}, {
                "vod_name": "示例电影",
                "vod_year": "2024",
                "type_name": "电影",
                "vod_play_url": "正片$https://two.example/movie.m3u8",
            }),
        ]
        with (
            patch.object(playback_resolver.decotv_search, "get_cookie", return_value="cookie"),
            patch.object(playback_resolver.decotv_search, "get_sources", return_value=[]),
            patch.object(playback_resolver.decotv_search, "search_all", return_value=records),
            patch.object(playback_resolver.probe, "available", side_effect=[False, True]) as available,
        ):
            result = playback_resolver.resolve(
                config, "示例电影", "2024", "movie", 1, 1, lambda *_: {},
                lambda *_: None,
            )

        self.assertEqual(result, "https://two.example/movie.m3u8")
        self.assertEqual(available.call_count, 2)


if __name__ == "__main__":
    unittest.main()
