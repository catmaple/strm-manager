import json
import subprocess
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import bot as telegram_bot


class TelegramSearchTests(unittest.TestCase):
    def setUp(self):
        self.original_config = telegram_bot.cfg
        telegram_bot.cfg = {
            "decotv": {"url": "http://decotv:3000"},
            "cms_apis": ["https://cms.example/api.php/provide/vod"],
        }

    def tearDown(self):
        telegram_bot.cfg = self.original_config

    def source_config(self, sources=None):
        return {
            "Config": {
                "SourceConfig": sources or [{
                    "name": "Example CMS",
                    "api": "https://cms.example/api.php/provide/vod",
                }]
            }
        }

    def set_search_responses(self, mock_http_json, *responses):
        mock_http_json.side_effect = responses

    @patch.object(telegram_bot, "get_decotv_cookie", return_value="auth=session-cookie")
    @patch.object(telegram_bot, "http_json")
    def test_search_uses_decotv_proxy_and_admin_session(self, mock_http_json, _cookie):
        self.set_search_responses(mock_http_json, {
            "list": [{
                "vod_name": "Example Movie",
                "vod_year": "2024",
                "vod_play_url": "线路一$https://media.example/movie.m3u8",
                "vod_play_from": "线路一",
            }],
        })

        results = telegram_bot.candidates("Example Movie")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["full"], "Example Movie")
        request_url, cookie = mock_http_json.call_args.args
        self.assertEqual(cookie, "auth=session-cookie")
        parsed_proxy_url = urllib.parse.urlsplit(request_url)
        self.assertEqual(parsed_proxy_url.path, "/api/proxy/cms")
        target_url = urllib.parse.parse_qs(parsed_proxy_url.query)["url"][0]
        target_query = urllib.parse.parse_qs(urllib.parse.urlsplit(target_url).query)
        self.assertEqual(target_query["ac"], ["detail"])
        self.assertEqual(target_query["wd"], ["Example Movie"])

    @patch.object(telegram_bot, "get_decotv_cookie", return_value="auth=session-cookie")
    @patch.object(telegram_bot, "http_json")
    def test_search_removes_episode_suffix_from_query(
        self, mock_http_json, _cookie
    ):
        self.set_search_responses(mock_http_json, {"list": []})

        telegram_bot.candidates("Example Series 第2季 第3集")

        request_url = mock_http_json.call_args.args[0]
        target_url = urllib.parse.parse_qs(
            urllib.parse.urlsplit(request_url).query
        )["url"][0]
        target_query = urllib.parse.parse_qs(urllib.parse.urlsplit(target_url).query)
        self.assertEqual(target_query["wd"], ["Example Series"])

    @patch.object(telegram_bot, "get_decotv_cookie", return_value="auth=session-cookie")
    @patch.object(telegram_bot, "http_json")
    def test_search_uses_all_enabled_non_adult_decotv_sources(
        self, mock_http_json, _cookie
    ):
        telegram_bot.cfg["decotv"].update({
            "admin_username": "admin",
            "admin_password": "admin-secret",
        })
        mock_http_json.return_value = {"results": [
            {
                "id": "movie-1",
                "source": "source-one",
                "source_name": "Source One",
                "title": "Example Movie",
                "year": "2024",
                "type_name": "电影",
                "episodes": ["https://one.example/movie.m3u8"],
                "episodes_titles": ["播放"],
            },
            {
                "id": "movie-1",
                "source": "source-one",
                "source_name": "Source One",
                "title": "Example Movie",
                "year": "2024",
                "type_name": "电影",
                "episodes": ["https://one.example/movie.m3u8"],
                "episodes_titles": ["播放"],
            },
            {
                "id": "movie-2",
                "source": "source-two",
                "source_name": "Source Two",
                "title": "Example Movie",
                "year": "2024",
                "type_name": "电影",
                "episodes": ["https://two.example/movie.m3u8"],
                "episodes_titles": ["播放"],
            },
        ]}

        results = telegram_bot.candidates("Example Movie")

        self.assertEqual(len(results), 2)
        self.assertEqual(
            [result["lines"][0]["label"] for result in results],
            ["Source One", "Source Two"],
        )
        request_url, cookie = mock_http_json.call_args.args
        self.assertEqual(cookie, "auth=session-cookie")
        parsed_url = urllib.parse.urlsplit(request_url)
        self.assertEqual(parsed_url.path, "/api/search")
        self.assertEqual(
            urllib.parse.parse_qs(parsed_url.query),
            {"q": ["Example Movie"], "adfilter": ["direct"]},
        )

    @patch.object(telegram_bot, "get_decotv_cookie", return_value="auth=session-cookie")
    @patch.object(telegram_bot, "http_json")
    def test_search_uses_source_name_instead_of_raw_url_label(
        self, mock_http_json, _cookie
    ):
        telegram_bot.cfg["decotv"].update({
            "admin_username": "admin",
            "admin_password": "admin-secret",
        })
        mock_http_json.return_value = {"results": [{
            "id": "movie-1",
            "source": "source-one",
            "source_name": "百度资源",
            "title": "Example Movie",
            "year": "2024",
            "type_name": "电影",
            "episodes": ["https://media.example/movie.m3u8"],
            "episodes_titles": ["播放"],
        }]}

        results = telegram_bot.candidates("Example Movie")

        self.assertEqual(results[0]["lines"][0]["label"], "百度资源")
        self.assertEqual(results[0]["eps"][0], ("播放", "https://media.example/movie.m3u8"))

    @patch.object(telegram_bot, "get_decotv_cookie", return_value="auth=session-cookie")
    @patch.object(telegram_bot, "http_json")
    def test_decotv_search_results_keep_page_order_and_filter_non_hls(
        self, mock_http_json, _cookie
    ):
        telegram_bot.cfg["decotv"].update({
            "admin_username": "admin",
            "admin_password": "admin-secret",
        })
        mock_http_json.return_value = {"results": [
            {
                "id": "first",
                "source": "source-one",
                "source_name": "Source One",
                "title": "Example Series 第2季",
                "year": "2024",
                "type_name": "剧集",
                "episodes": [
                    "https://one.example/ep1.m3u8",
                    "https://one.example/ep2.mp4",
                ],
                "episodes_titles": ["第1集", "第2集"],
            },
            {
                "id": "second",
                "source": "source-two",
                "source_name": "Source Two",
                "title": "Example Series 第2季",
                "year": "2024",
                "type_name": "剧集",
                "episodes": ["https://two.example/ep1.m3u8"],
                "episodes_titles": ["第1集"],
            },
        ]}

        results = telegram_bot.candidates("Example Series 第2季")

        self.assertEqual(
            [result["lines"][0]["label"] for result in results],
            ["Source One", "Source Two"],
        )
        self.assertEqual(
            results[0]["eps"],
            [("第1集", "https://one.example/ep1.m3u8")],
        )
        self.assertEqual(results[0]["season"], 2)
        self.assertTrue(all(result["kind"] == "tv" for result in results))

    @patch.object(telegram_bot, "get_decotv_cookie", return_value="auth=session-cookie")
    @patch.object(telegram_bot, "http_json")
    def test_search_recognizes_unknown_category_with_multiple_episodes(
        self, mock_http_json, _cookie
    ):
        self.set_search_responses(mock_http_json, {
            "list": [{
                "vod_name": "Example Series",
                "vod_year": "2024",
                "type_name": "国产",
                "vod_play_url": (
                    "第1集$https://media.example/ep1.m3u8#"
                    "第2集$https://media.example/ep2.m3u8"
                ),
                "vod_play_from": "线路一",
            }],
        })

        results = telegram_bot.candidates("Example Series")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["kind"], "tv")
        self.assertEqual(len(results[0]["eps"]), 2)
        self.assertIn("2集", telegram_bot.label(results[0]))

    def test_single_episode_short_drama_is_recognized_as_tv(self):
        kind = telegram_bot.seasons.infer_item_kind(
            "movie",
            "Example Short Drama",
            {
                "type_name": "短剧",
                "vod_remarks": "更新至12集",
                "vod_play_url": "第1集$https://media.example/ep1.m3u8",
            },
        )

        self.assertEqual(kind, "tv")

    @patch.object(telegram_bot, "get_decotv_cookie", return_value="auth=session-cookie")
    @patch.object(telegram_bot, "http_json")
    def test_movie_with_multiple_playback_urls_stays_a_movie(
        self, mock_http_json, _cookie
    ):
        self.set_search_responses(mock_http_json, {
            "list": [{
                "vod_name": "Example Movie",
                "vod_year": "2024",
                "type_name": "欧美",
                "vod_play_url": (
                    "播放1$https://media.example/720p.m3u8#"
                    "播放2$https://media.example/1080p.m3u8"
                ),
                "vod_play_from": "线路一",
            }],
        })

        results = telegram_bot.candidates("Example Movie")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["kind"], "movie")
        self.assertIn("电影", telegram_bot.label(results[0]))

    @patch.object(telegram_bot, "get_decotv_cookie", return_value="auth=session-cookie")
    @patch.object(telegram_bot, "http_json")
    def test_same_series_with_separate_episode_records_is_merged(
        self, mock_http_json, _cookie
    ):
        self.set_search_responses(mock_http_json, {
            "list": [
                {
                    "vod_name": "Example Series 第1集",
                    "vod_year": "2024",
                    "type_name": "国产",
                    "vod_play_url": "第1集$https://media.example/ep1.m3u8",
                    "vod_play_from": "线路一",
                },
                {
                    "vod_name": "Example Series 第2集",
                    "vod_year": "2024",
                    "type_name": "国产",
                    "vod_play_url": "第2集$https://media.example/ep2.m3u8",
                    "vod_play_from": "线路一",
                },
            ],
        })

        results = telegram_bot.candidates("Example Series")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Example Series")
        self.assertEqual(results[0]["kind"], "tv")
        self.assertEqual(
            results[0]["eps"],
            [
                ("第1集", "https://media.example/ep1.m3u8"),
                ("第2集", "https://media.example/ep2.m3u8"),
            ],
        )
        self.assertIn("2集", telegram_bot.label(results[0]))

    @patch.object(telegram_bot, "get_decotv_cookie", return_value="auth=session-cookie")
    @patch.object(telegram_bot, "http_json")
    def test_same_title_separate_episode_urls_are_marked_as_tv(
        self, mock_http_json, _cookie
    ):
        self.set_search_responses(mock_http_json, {
            "list": [
                {
                    "vod_name": "Example Series",
                    "vod_year": "2024",
                    "type_name": "国产",
                    "vod_play_url": "第1集$https://media.example/ep1.M3U8",
                    "vod_play_from": "线路一",
                },
                {
                    "vod_name": "Example Series",
                    "vod_year": "2024",
                    "type_name": "国产",
                    "vod_play_url": "第2集$https://media.example/ep2.M3U8",
                    "vod_play_from": "线路一",
                },
            ],
        })

        results = telegram_bot.candidates("Example Series")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["kind"], "tv")
        self.assertEqual(len(results[0]["eps"]), 2)

    @patch.object(telegram_bot, "get_decotv_cookie", return_value="auth=session-cookie")
    @patch.object(telegram_bot, "http_json")
    def test_duplicate_urls_within_one_cms_result_are_removed(
        self, mock_http_json, _cookie
    ):
        self.set_search_responses(mock_http_json, {
            "list": [{
                "vod_name": "Example Movie",
                "vod_year": "2024",
                "vod_play_url": (
                    "播放$https://media.example/movie.m3u8#"
                    "重复播放$https://media.example/movie.m3u8"
                ),
                "vod_play_from": "线路一",
            }],
        })

        results = telegram_bot.candidates("Example Movie")

        self.assertEqual(
            results[0]["lines"][0]["eps"],
            [("播放", "https://media.example/movie.m3u8")],
        )

    @patch.object(telegram_bot, "get_decotv_cookie", return_value="auth=session-cookie")
    @patch.object(telegram_bot, "http_json")
    def test_same_series_with_multiple_seasons_is_marked_as_tv(
        self, mock_http_json, _cookie
    ):
        self.set_search_responses(mock_http_json, {
            "list": [
                {
                    "vod_name": "Example Series 第1季",
                    "vod_year": "2023",
                    "type_name": "国产",
                    "vod_play_url": "第1集$https://media.example/s1e1.m3u8",
                    "vod_play_from": "线路一",
                },
                {
                    "vod_name": "Example Series 第2季",
                    "vod_year": "2024",
                    "type_name": "国产",
                    "vod_play_url": "第1集$https://media.example/s2e1.m3u8",
                    "vod_play_from": "线路一",
                },
            ],
        })

        results = telegram_bot.candidates("Example Series")

        self.assertEqual(len(results), 2)
        self.assertTrue(all(result["kind"] == "tv" for result in results))
        self.assertEqual({result["season"] for result in results}, {1, 2})

    @patch.object(telegram_bot.urllib.request, "urlopen")
    def test_decotv_cookie_login_uses_admin_credentials(self, mock_urlopen):
        telegram_bot.cfg["decotv"].update({
            "admin_username": "admin",
            "admin_password": "admin-secret",
        })

        class FakeHeaders:
            def get_all(self, name):
                return ["auth=session-cookie; Path=/; HttpOnly"] if name == "Set-Cookie" else []

        class FakeResponse:
            headers = FakeHeaders()

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        mock_urlopen.return_value = FakeResponse()

        cookie = telegram_bot.get_decotv_cookie()

        request = mock_urlopen.call_args.args[0]
        self.assertEqual(cookie, "auth=session-cookie")
        self.assertEqual(request.full_url, "http://decotv:3000/api/login")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(
            json.loads(request.data),
            {"username": "admin", "password": "admin-secret"},
        )

    def test_find_library_items_matches_movie_and_season(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            movie_root = root / "movies"
            tv_root = root / "tv"
            movie_dir = movie_root / "Example Movie (2024)"
            movie_dir.mkdir(parents=True)
            (movie_dir / "Example Movie (2024).strm").write_text(
                "https://media.example/movie.m3u8\n", encoding="utf-8"
            )
            season_dir = tv_root / "Example Series (2023)" / "Season 02"
            season_dir.mkdir(parents=True)
            (season_dir / "Example Series S02E01.strm").write_text(
                "https://media.example/ep1.m3u8\n", encoding="utf-8"
            )

            with patch.object(telegram_bot.seasons, "MOVIE_ROOT", str(movie_root)), patch.object(
                telegram_bot.seasons, "TV_ROOT", str(tv_root)
            ):
                movie_matches = telegram_bot.find_library_items("Example Movie")
                tv_matches = telegram_bot.find_library_items("Example Series 第2季")

        self.assertEqual(len(movie_matches), 1)
        self.assertEqual(movie_matches[0]["kind"], "movie")
        self.assertEqual(len(tv_matches), 1)
        self.assertEqual(tv_matches[0]["season"], 2)
        self.assertEqual(len(tv_matches[0]["files"]), 1)

    def test_delete_item_removes_movie_folder_with_posters_and_keeps_library_root(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            movie_root = root / "movies"
            movie_dir = movie_root / "Example Movie (2024)"
            other_dir = movie_root / "Other Movie (2023)"
            movie_dir.mkdir(parents=True)
            other_dir.mkdir()
            strm_file = movie_dir / "Example Movie (2024).strm"
            strm_file.write_text("https://media.example/movie.m3u8\n", encoding="utf-8")
            other_file = movie_dir / "poster.jpg"
            other_file.write_bytes(b"poster")
            (movie_dir / "movie.nfo").write_text("nfo", encoding="utf-8")
            item = {
                "kind": "movie",
                "path": str(movie_dir),
                "files": [str(strm_file)],
            }

            with patch.object(telegram_bot.seasons, "MOVIE_ROOT", str(movie_root)):
                deleted = telegram_bot.delete_item(item)

            self.assertEqual(deleted, 1)
            self.assertFalse(movie_dir.exists())
            self.assertTrue(other_dir.exists())
            self.assertTrue(movie_root.exists())

    def test_delete_tv_season_keeps_series_metadata_until_last_season(self):
        with tempfile.TemporaryDirectory() as temporary:
            tv_root = Path(temporary) / "tv"
            series = tv_root / "Example Series (2024)"
            seasons_dirs = {}
            for number in (1, 2):
                season = series / f"Season {number:02d}"
                season.mkdir(parents=True)
                strm = season / f"Example Series S{number:02d}E01.strm"
                strm.write_text("https://x/1.m3u8\n", encoding="utf-8")
                (season / "poster.jpg").write_bytes(b"p")
                seasons_dirs[number] = (season, strm)
            (series / "poster.jpg").write_bytes(b"p")
            (series / "season01-poster.jpg").write_bytes(b"p")
            (series / "season02-poster.jpg").write_bytes(b"p")

            def item(number):
                season, strm = seasons_dirs[number]
                return {"kind": "tv", "season": number, "path": str(season), "files": [str(strm)]}

            with patch.object(telegram_bot.seasons, "TV_ROOT", str(tv_root)):
                telegram_bot.delete_item(item(1))
                self.assertFalse(seasons_dirs[1][0].exists())
                self.assertTrue(seasons_dirs[2][0].exists())
                self.assertTrue((series / "poster.jpg").exists())
                self.assertFalse((series / "season01-poster.jpg").exists())
                self.assertTrue((series / "season02-poster.jpg").exists())
                telegram_bot.delete_item(item(2))
                self.assertFalse(series.exists())
                self.assertTrue(tv_root.exists())

    def test_update_item_source_replaces_each_strm_url(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tv_root = root / "tv"
            season_dir = tv_root / "Example Series" / "Season 01"
            season_dir.mkdir(parents=True)
            files = []
            for episode in (1, 2):
                path = season_dir / f"Example Series S01E{episode:02d}.strm"
                path.write_text(f"https://old.example/ep{episode}.m3u8\n", encoding="utf-8")
                files.append(str(path))
            item = {"kind": "tv", "files": files}
            line = {
                "eps": [("第1集", "https://new.example/ep1.m3u8")],
                "series_eps": [
                    ("第1集", "https://new.example/ep1.m3u8"),
                    ("第2集", "https://new.example/ep2.m3u8"),
                ]
            }

            with patch.object(telegram_bot.seasons, "TV_ROOT", str(tv_root)):
                count = telegram_bot.update_item_source(item, line)

            self.assertEqual(count, 2)
            self.assertEqual(
                [Path(path).read_text(encoding="utf-8").strip() for path in files],
                ["https://new.example/ep1.m3u8", "https://new.example/ep2.m3u8"],
            )

    def test_update_item_source_maps_by_episode_number_not_position(self):
        with tempfile.TemporaryDirectory() as temporary:
            tv_root = Path(temporary) / "tv"
            season_dir = tv_root / "Example Series" / "Season 01"
            season_dir.mkdir(parents=True)
            files = []
            for episode in (1, 2, 4):
                path = season_dir / f"Example Series S01E{episode:02d}.strm"
                path.write_text("https://old.example/x.m3u8\n", encoding="utf-8")
                files.append(str(path))
            line = {"eps": [("第1集", "https://new.example/1.m3u8")], "series_eps": [
                ("第1集", "https://new.example/1.m3u8"),
                ("第2集", "https://new.example/2.m3u8"),
                ("第3集", "https://new.example/3.m3u8"),
                ("第4集", "https://new.example/4.m3u8"),
            ]}

            with patch.object(telegram_bot.seasons, "TV_ROOT", str(tv_root)):
                telegram_bot.update_item_source({"kind": "tv", "files": files}, line)

            self.assertEqual(
                [Path(path).read_text(encoding="utf-8").strip() for path in files],
                ["https://new.example/1.m3u8", "https://new.example/2.m3u8", "https://new.example/4.m3u8"],
            )
            self.assertEqual(len(list(season_dir.iterdir())), 3)

    def test_map_episode_urls_rejects_line_missing_a_local_episode_number(self):
        item = {"kind": "tv", "files": [
            "C:\\tv\\S\\Season 01\\S S01E01.strm", "C:\\tv\\S\\Season 01\\S S01E03.strm",
        ]}
        # 条目数量够（2 个）但缺第 3 集：不能错位写入
        eps = [("第1集", "https://n/1.m3u8"), ("第2集", "https://n/2.m3u8")]
        with self.assertRaisesRegex(ValueError, "集数少于本地 STRM 文件数"):
            telegram_bot.map_episode_urls(item, eps)

    def test_update_item_source_rejects_incomplete_tv_line(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tv_root = root / "tv"
            season_dir = tv_root / "Example Series" / "Season 01"
            season_dir.mkdir(parents=True)
            paths = []
            for episode in (1, 2):
                path = season_dir / f"Example Series S01E{episode:02d}.strm"
                path.write_text("https://old.example/ep.m3u8\n", encoding="utf-8")
                paths.append(str(path))

            with patch.object(telegram_bot.seasons, "TV_ROOT", str(tv_root)):
                with self.assertRaisesRegex(ValueError, "集数少于本地 STRM 文件数"):
                    telegram_bot.update_item_source(
                        {"kind": "tv", "files": paths},
                        {"eps": [("第1集", "https://new.example/ep1.m3u8")]},
                    )

            self.assertTrue(all("old.example" in Path(path).read_text(encoding="utf-8") for path in paths))

    def test_delete_command_requires_confirmation_before_unlinking(self):
        with tempfile.TemporaryDirectory() as temporary:
            movie_root = Path(temporary) / "movies"
            movie_dir = movie_root / "Example Movie (2024)"
            movie_dir.mkdir(parents=True)
            strm_file = movie_dir / "Example Movie (2024).strm"
            strm_file.write_text("https://media.example/movie.m3u8\n", encoding="utf-8")
            original_allowed = telegram_bot.ALLOWED
            telegram_bot.ALLOWED = {123}
            try:
                with patch.object(telegram_bot.seasons, "MOVIE_ROOT", str(movie_root)), patch.object(
                    telegram_bot, "tg"
                ) as mock_tg:
                    telegram_bot.handle({
                        "message": {"chat": {"id": 123}, "text": "/delete Example Movie"}
                    })
                    selection_markup = mock_tg.call_args.kwargs["reply_markup"]
                    selection_callback = selection_markup["inline_keyboard"][0][0]["callback_data"]
                    self.assertTrue(strm_file.exists())
                    telegram_bot.handle({
                        "callback_query": {
                            "id": "selection",
                            "message": {"chat": {"id": 123}},
                            "data": selection_callback,
                        }
                    })
                    confirmation_markup = mock_tg.call_args.kwargs["reply_markup"]
                    confirmation_callback = confirmation_markup["inline_keyboard"][0][0]["callback_data"]
                    self.assertTrue(strm_file.exists())
                    telegram_bot.handle({
                        "callback_query": {
                            "id": "confirmation",
                            "message": {"chat": {"id": 123}},
                            "data": confirmation_callback,
                        }
                    })
                    self.assertFalse(strm_file.exists())
            finally:
                telegram_bot.ALLOWED = original_allowed

    def test_edit_options_show_measured_line_quality(self):
        item = {
            "kind": "movie",
            "name": "Example Movie",
            "full": "Example Movie",
            "year": "2024",
            "season": 1,
            "files": ["C:\\media\\movies\\Example Movie.strm"],
        }
        result = {
            "name": "Example Movie",
            "full": "Example Movie",
            "season": 1,
            "explicit": False,
            "year": "2024",
            "kind": "movie",
            "lines": [{
                "label": "Source/1080p",
                "eps": [("播放", "https://media.example/1080p.m3u8")],
            }],
        }
        with patch.object(telegram_bot, "candidates", return_value=[result]), patch.object(
            telegram_bot.probe,
            "rank",
            side_effect=lambda lines, _log: [
                {**lines[0], "_info": "1920x1080 / 8.0Mbps"}
            ],
        ), patch.object(telegram_bot, "say") as mock_say:
            telegram_bot.show_edit_sources(123, item)

        markup = mock_say.call_args.args[2]
        self.assertIn("1920x1080 / 8.0Mbps", markup[0][0]["text"])
        self.assertTrue(markup[0][0]["callback_data"].startswith("editsrc:"))

    def test_edit_options_mark_current_line(self):
        with tempfile.TemporaryDirectory() as temporary:
            strm = Path(temporary) / "Example Movie.strm"
            strm.write_text("https://two.example/movie.m3u8\n", encoding="utf-8")
            item = {
                "kind": "movie", "name": "Example Movie", "full": "Example Movie",
                "year": "2024", "season": 1, "files": [str(strm)],
            }
            result = {
                "name": "Example Movie", "full": "Example Movie", "season": 1,
                "explicit": False, "year": "2024", "kind": "movie",
                "lines": [
                    {"label": "One", "eps": [("播放", "https://one.example/movie.m3u8")]},
                    {"label": "Two", "eps": [("播放", "https://two.example/movie.m3u8")]},
                ],
            }
            with patch.object(telegram_bot, "candidates", return_value=[result]), patch.object(
                telegram_bot.probe, "rank",
                side_effect=lambda lines, _log: [{**line, "_info": "x"} for line in lines],
            ), patch.object(telegram_bot, "say") as mock_say:
                telegram_bot.show_edit_sources(123, item)

        markup = mock_say.call_args.args[2]
        self.assertNotIn("当前", markup[0][0]["text"])
        self.assertTrue(markup[1][0]["text"].startswith("✅当前"))

    def test_edit_options_mark_current_line_tv_uses_first_episode(self):
        self.assertEqual(telegram_bot._line_urls({"eps": [("1", "u1")], "series_eps": [("1", "u1"), ("2", "u2")]}), {"u1", "u2"})

    def test_add_flow_shows_measured_routes_and_adds_the_selected_route(self):
        candidate = {
            "name": "Example Movie",
            "full": "Example Movie",
            "season": 1,
            "explicit": False,
            "year": "2024",
            "kind": "movie",
            "eps": [("播放", "https://media.example/first.m3u8")],
            "lines": [
                {"label": "Source One/线路一", "eps": [("播放", "https://one.example/movie.m3u8")]},
                {"label": "Source Two/线路二", "eps": [("播放", "https://two.example/movie.m3u8")]},
            ],
        }
        ranked = [
            {
                **candidate["lines"][0],
                "_info": "1080p / 8.0Mbps, 首包0.42s",
            },
            {
                **candidate["lines"][1],
                "_info": "720p / 5.0Mbps, 首包0.81s",
            },
        ]
        previous_pending = telegram_bot.pending_actions.copy()
        original_allowed = telegram_bot.ALLOWED
        telegram_bot.pending_actions.clear()
        telegram_bot.ALLOWED = {123}
        try:
            with patch.object(
                telegram_bot.probe, "rank", return_value=ranked
            ), patch.object(telegram_bot, "say") as mock_say:
                telegram_bot.show_add_sources(123, candidate)

            prompt, buttons = mock_say.call_args.args[1:3]
            self.assertIn("清晰度", prompt)
            self.assertIn("首包响应时间", prompt)
            self.assertIn("Source One", buttons[0][0]["text"])
            self.assertIn("1080p", buttons[0][0]["text"])
            self.assertIn("0.42s", buttons[0][0]["text"])
            self.assertIn("Source Two", buttons[1][0]["text"])
            callback_data = buttons[1][0]["callback_data"]

            with patch.object(telegram_bot, "tg"), patch.object(
                telegram_bot, "do_add"
            ) as mock_do_add:
                telegram_bot.handle({
                    "callback_query": {
                        "id": "route-selection",
                        "message": {"chat": {"id": 123}},
                        "data": callback_data,
                    }
                })

            mock_do_add.assert_called_once_with(123, candidate, ranked[1])
            self.assertNotIn(123, telegram_bot.pending_actions)
        finally:
            telegram_bot.pending_actions.clear()
            telegram_bot.pending_actions.update(previous_pending)
            telegram_bot.ALLOWED = original_allowed

    def test_dynamic_add_skips_preplayback_route_probe_and_selection(self):
        candidate = {
            "name": "Example Show",
            "full": "Example Show",
            "season": 1,
            "explicit": True,
            "year": "2024",
            "kind": "tv",
            "lines": [
                {"label": "Short", "eps": [("第1集", "https://one.example/1.m3u8")]},
                {
                    "label": "Complete",
                    "eps": [
                        ("第1集", "https://two.example/1.m3u8"),
                        ("第2集", "https://two.example/2.m3u8"),
                    ],
                },
            ],
        }
        telegram_bot.cfg["playback"] = {"dynamic": True, "token": "p" * 32}

        with patch.object(telegram_bot.probe, "rank") as rank, patch.object(
            telegram_bot, "do_add"
        ) as do_add:
            telegram_bot.show_add_sources(123, candidate)

        rank.assert_not_called()
        do_add.assert_called_once_with(123, candidate, candidate["lines"][1])

    def test_direct_add_search_still_requires_route_selection(self):
        candidate = {
            "name": "Example Movie",
            "season": 1,
        }
        with patch.object(telegram_bot, "candidates", return_value=[candidate]), patch.object(
            telegram_bot, "show_add_sources"
        ) as mock_show, patch.object(telegram_bot, "do_add") as mock_do_add, patch.object(
            telegram_bot, "say"
        ):
            telegram_bot.search_and_reply(123, "Example Movie", direct=True)

        mock_show.assert_called_once_with(123, candidate)
        mock_do_add.assert_not_called()

    def test_same_movie_from_different_sources_is_one_version_with_both_routes(self):
        candidates = [
            {
                "name": "Example Movie",
                "full": "Example Movie",
                "season": 1,
                "explicit": False,
                "year": "2024",
                "kind": "movie",
                "eps": [("播放", "https://one.example/movie.m3u8")],
                "lines": [{"label": "Source One", "eps": [("播放", "https://one.example/movie.m3u8")]}],
            },
            {
                "name": "Example Movie",
                "full": "Example Movie",
                "season": 1,
                "explicit": False,
                "year": "2024",
                "kind": "movie",
                "eps": [("播放", "https://two.example/movie.m3u8")],
                "lines": [{"label": "Source Two", "eps": [("播放", "https://two.example/movie.m3u8")]}],
            },
        ]

        with patch.object(telegram_bot, "candidates", return_value=candidates), patch.object(
            telegram_bot, "say"
        ) as mock_say, patch.object(
            telegram_bot.probe,
            "rank",
            side_effect=lambda lines, _log: [
                {**line, "_info": "1920x1080 / 9.0Mbps/需2.0, 0.30s"} for line in lines
            ],
        ):
            telegram_bot.search_and_reply(123, "Example Movie")

        buttons = mock_say.call_args.args[2]
        self.assertEqual(len(buttons), 1)
        self.assertIn("1920x1080 · 0.30s", buttons[0][0]["text"])
        self.assertEqual(
            [line["label"] for line in telegram_bot.cache[123][0]["lines"]],
            ["Source One", "Source Two"],
        )

    def test_search_results_drop_candidates_whose_routes_all_fail_probe(self):
        def make(name, url):
            return {
                "name": "Example Movie", "full": "Example Movie", "season": 1,
                "explicit": False, "year": "2024", "kind": "movie",
                "eps": [("播放", url)],
                "lines": [{"label": name, "eps": [("播放", url)]}],
            }

        candidates = [make("Dead", "https://dead.example/m.m3u8"), make("Live", "https://live.example/m.m3u8")]

        def fake_rank(lines, _log):
            return [
                {**line, "_info": "1920x1080 / 9.0Mbps/需2.0, 0.30s"}
                for line in lines if "live" in line["eps"][0][1]
            ]

        with patch.object(telegram_bot, "candidates", return_value=candidates), patch.object(
            telegram_bot, "say"
        ) as mock_say, patch.object(telegram_bot.probe, "rank", side_effect=fake_rank):
            telegram_bot.search_and_reply(123, "Example Movie")

        buttons = mock_say.call_args.args[2]
        self.assertEqual(len(buttons), 1)
        self.assertIn("Live", buttons[0][0]["text"])
        self.assertNotIn("测速失败", buttons[0][0]["text"])

    def test_search_merges_same_movie_across_sources_and_warns_when_too_many(self):
        def make(name, year, source):
            url = f"https://{source}.example/{name}{year}.m3u8"
            return {
                "name": name, "full": name, "season": 1, "explicit": False,
                "year": year, "kind": "movie", "eps": [("播放", url)],
                "lines": [{"label": source, "eps": [("播放", url)]}],
            }

        candidates = [make("Spider", "2002", f"s{i}") for i in range(6)]
        candidates += [make(f"Spider {n}", "2010", "x") for n in range(14)]

        with patch.object(telegram_bot, "candidates", return_value=candidates), patch.object(
            telegram_bot, "say"
        ) as mock_say, patch.object(
            telegram_bot.probe, "rank",
            side_effect=lambda lines, _log: [{**l, "_info": "1080p / 9.0Mbps/需2.0, 0.30s"} for l in lines],
        ):
            telegram_bot.search_and_reply(123, "Spider")

        buttons = [call.args[2] for call in mock_say.call_args_list if len(call.args) > 2][-1]
        self.assertEqual(len(buttons), telegram_bot.PROBE_MAX_CANDIDATES)
        self.assertEqual(len(telegram_bot.cache[123][0]["lines"]), 6)
        self.assertIn("建议细化搜索条件", mock_say.call_args.args[1])
        self.assertIn("15", mock_say.call_args.args[1])

    def test_merge_versions_uses_majority_kind_not_any_tv_vote(self):
        def make(source, kind):
            return {
                "name": "Example", "full": "Example", "season": 1, "explicit": False,
                "year": "2024", "kind": kind, "eps": [("播放", f"https://{source}/m.m3u8")],
                "lines": [{"label": source, "eps": [("播放", f"https://{source}/m.m3u8")]}],
            }

        merged = telegram_bot.merge_versions([
            make("a", "movie"), make("b", "movie"), make("c", "tv"),
        ])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["kind"], "movie")
        self.assertNotIn("_votes", merged[0])

        explicit = make("d", "movie")
        explicit["explicit"] = True
        self.assertEqual(
            telegram_bot.merge_versions([make("a", "movie"), explicit])[0]["kind"], "tv"
        )

    @patch.object(telegram_bot, "get_decotv_cookie", return_value="auth=session-cookie")
    @patch.object(telegram_bot, "http_json")
    def test_multi_version_movie_in_aggregate_search_stays_movie(self, mock_http_json, _cookie):
        telegram_bot.cfg["decotv"].update({
            "admin_username": "admin", "admin_password": "admin-secret",
        })
        mock_http_json.return_value = {"results": [{
            "id": "m1", "source": "s1", "source_name": "Source One",
            "title": "Example Movie", "year": "2024", "type_name": "动作",
            "episodes": ["https://one.example/1.m3u8", "https://one.example/2.m3u8"],
            "episodes_titles": ["国语", "粤语"],
        }]}

        results = telegram_bot.candidates("Example Movie")

        self.assertEqual(results[0]["kind"], "movie")

    def test_edit_ignores_series_result_for_movie_and_movie_result_for_series(self):
        def result(kind, urls):
            return {
                "name": "Example", "full": "Example", "season": 1, "explicit": kind == "tv",
                "year": "2024", "kind": kind,
                "lines": [{"label": "S", "eps": [(str(i), u) for i, u in enumerate(urls, 1)]}],
            }

        movie = {"kind": "movie", "name": "Example", "full": "Example", "year": "2024",
                 "season": 1, "files": ["m.strm"]}
        series = {"kind": "tv", "name": "Example", "full": "Example", "year": "2024",
                  "season": 1, "files": ["e1.strm"]}
        with patch.object(telegram_bot, "probe") as mock_probe, patch.object(
            telegram_bot, "say"
        ) as mock_say:
            mock_probe.rank.side_effect = lambda lines, _log: [{**l, "_info": "x"} for l in lines]
            with patch.object(telegram_bot, "candidates", return_value=[
                result("tv", ["https://s/1.m3u8", "https://s/2.m3u8", "https://s/3.m3u8"]),
            ]):
                telegram_bot.show_edit_sources(1, movie)
            self.assertIn("没有找到", mock_say.call_args.args[1])
            mock_probe.rank.assert_not_called()

            with patch.object(telegram_bot, "candidates", return_value=[
                result("movie", ["https://s/1.m3u8"]),
            ]):
                telegram_bot.show_edit_sources(1, series)
            self.assertIn("没有找到", mock_say.call_args.args[1])
            mock_probe.rank.assert_not_called()

    def test_edit_series_probes_first_episode_and_retains_full_source(self):
        item = {
            "kind": "tv",
            "name": "Example Series",
            "full": "Example Series",
            "year": "2024",
            "season": 1,
            "files": [
                "C:\\media\\tv\\Example Series\\Season 01\\S01E01.strm",
                "C:\\media\\tv\\Example Series\\Season 01\\S01E02.strm",
            ],
        }
        result = {
            "name": "Example Series",
            "full": "Example Series",
            "season": 1,
            "explicit": True,
            "year": "2024",
            "kind": "tv",
            "lines": [{
                "label": "Source/线路一",
                "eps": [
                    ("第1集", "https://media.example/ep1.m3u8"),
                    ("第2集", "https://media.example/ep2.m3u8"),
                ],
            }],
        }
        previous_pending = telegram_bot.pending_actions.copy()
        telegram_bot.pending_actions.clear()
        try:
            with patch.object(telegram_bot, "candidates", return_value=[result]), patch.object(
                telegram_bot.probe, "rank", side_effect=lambda lines, _log: lines
            ) as mock_rank, patch.object(telegram_bot, "say"):
                telegram_bot.show_edit_sources(123, item)

            ranked_candidates = mock_rank.call_args.args[0]
            self.assertEqual(
                ranked_candidates[0]["eps"],
                [("第1集", "https://media.example/ep1.m3u8")],
            )
            self.assertEqual(
                ranked_candidates[0]["series_eps"],
                [
                    ("第1集", "https://media.example/ep1.m3u8"),
                    ("第2集", "https://media.example/ep2.m3u8"),
                ],
            )
            self.assertEqual(
                telegram_bot.pending_actions[123]["lines"][0]["series_eps"],
                ranked_candidates[0]["series_eps"],
            )
        finally:
            telegram_bot.pending_actions.clear()
            telegram_bot.pending_actions.update(previous_pending)

    def test_help_lists_delete_and_edit_commands(self):
        original_allowed = telegram_bot.ALLOWED
        telegram_bot.ALLOWED = {123}
        try:
            with patch.object(telegram_bot, "tg") as mock_tg:
                telegram_bot.handle({
                    "message": {"chat": {"id": 123}, "text": "/help"}
                })
        finally:
            telegram_bot.ALLOWED = original_allowed

        help_text = mock_tg.call_args.kwargs["text"]
        self.assertIn("/delete 片名", help_text)
        self.assertIn("/edit 片名", help_text)
        self.assertIn("分辨率", help_text)

    def test_season_migration_previews_before_confirmation_and_applies_on_click(self):
        preview = subprocess.CompletedProcess(
            ["migrate_seasons.py"], 0,
            "[预览]: Example S02 (2集) -> Example/Season 02\n共 1 个季目录待迁移(加 --apply 执行)\n",
            "",
        )
        applied = subprocess.CompletedProcess(
            ["migrate_seasons.py", "--apply"], 0,
            "移动: Example S02 (2集) -> Example/Season 02\n共 1 个季目录已迁移\n",
            "",
        )
        original_allowed = telegram_bot.ALLOWED
        telegram_bot.ALLOWED = {123}
        try:
            with patch.object(telegram_bot.subprocess, "run", side_effect=[preview, applied]) as mock_run, patch.object(
                telegram_bot, "tg"
            ) as mock_tg, patch.object(telegram_bot, "refresh_jellyfin") as mock_refresh:
                telegram_bot.handle({
                    "message": {"chat": {"id": 123}, "text": "/migrate"}
                })

                self.assertEqual(mock_run.call_count, 1)
                self.assertEqual(mock_run.call_args.args[0][-1], "/opt/m3u/migrate_seasons.py")
                markup = mock_tg.call_args.kwargs["reply_markup"]
                callback_data = markup["inline_keyboard"][0][0]["callback_data"]
                self.assertTrue(callback_data.startswith("migrateapply:"))

                telegram_bot.handle({
                    "callback_query": {
                        "id": "migration",
                        "message": {"chat": {"id": 123}},
                        "data": callback_data,
                    }
                })

                self.assertEqual(mock_run.call_count, 2)
                self.assertEqual(mock_run.call_args.args[0][-1], "--apply")
                mock_refresh.assert_called_once()
        finally:
            telegram_bot.ALLOWED = original_allowed

    def test_season_migration_does_not_offer_confirmation_when_nothing_is_pending(self):
        result = subprocess.CompletedProcess(
            ["migrate_seasons.py"], 0,
            "共 0 个季目录待迁移(加 --apply 执行)\n",
            "",
        )
        with patch.object(telegram_bot.subprocess, "run", return_value=result), patch.object(
            telegram_bot, "say"
        ) as mock_say:
            telegram_bot.run_season_migration(123)

        self.assertEqual(mock_say.call_count, 1)
        self.assertEqual(len(mock_say.call_args.args), 2)
        self.assertIn("共 0 个季目录待迁移", mock_say.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
