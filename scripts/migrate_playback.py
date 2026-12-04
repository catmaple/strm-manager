#!/usr/bin/env python3
import json
import os
import re
import shutil
import sys
import time
import urllib.parse

import seasons


CONFIG = os.environ.get("STRM_CONFIG_PATH", "/opt/m3u/config.json")
DATA_DIR = os.environ.get("STRM_DATA_DIR", "/data")
SEASON_DIR = re.compile(r"^Season (\d{1,2})$", re.IGNORECASE)
EPISODE_FILE = re.compile(r"S(\d{1,2})E(\d{1,4})", re.IGNORECASE)


def existing_files():
    movies = "/media/movies"
    if os.path.isdir(movies):
        for folder in sorted(os.listdir(movies)):
            directory = os.path.join(movies, folder)
            if not os.path.isdir(directory):
                continue
            title, year = seasons.split_folder(folder)
            for name in sorted(os.listdir(directory)):
                if name.lower().endswith(".strm"):
                    yield os.path.join(directory, name), title, year, "movie", 1, 1

    tv_root = "/media/tv"
    if os.path.isdir(tv_root):
        for folder in sorted(os.listdir(tv_root)):
            series_dir = os.path.join(tv_root, folder)
            if not os.path.isdir(series_dir):
                continue
            title, year = seasons.split_folder(folder)
            for season_name in sorted(os.listdir(series_dir)):
                season_match = SEASON_DIR.fullmatch(season_name)
                season_dir = os.path.join(series_dir, season_name)
                if not season_match or not os.path.isdir(season_dir):
                    continue
                season = int(season_match.group(1))
                for name in sorted(os.listdir(season_dir)):
                    if not name.lower().endswith(".strm"):
                        continue
                    episode_match = EPISODE_FILE.search(name)
                    if not episode_match or int(episode_match.group(1)) != season:
                        continue
                    yield (
                        os.path.join(season_dir, name), title, year, "tv",
                        season, int(episode_match.group(2)),
                    )


def main():
    apply = "--apply" in sys.argv
    with open(CONFIG, encoding="utf-8") as config_file:
        config = json.load(config_file)
    if not (config.get("playback") or {}).get("dynamic"):
        raise SystemExit("配置未启用动态播放地址")
    if not (config.get("playback") or {}).get("token"):
        raise SystemExit("播放解析令牌未配置，请重启 STRM Manager 后重试")

    stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns() % 1_000_000_000:09d}"
    backup_root = os.path.join(DATA_DIR, "backups", "playback-migration", stamp)
    migrated = 0
    for path, title, year, kind, season, episode in existing_files():
        with open(path, encoding="utf-8") as stream_file:
            current = stream_file.read().strip()
        parsed = urllib.parse.urlsplit(current)
        if parsed.path.endswith("/playback/resolve"):
            continue
        url = seasons.playback_url(config, title, year, kind, season, episode)
        if not url:
            continue
        print(f"{'迁移' if apply else '待迁移'}: {path}")
        if apply:
            relative = os.path.relpath(path, "/media")
            backup = os.path.join(backup_root, relative)
            os.makedirs(os.path.dirname(backup), mode=0o700, exist_ok=True)
            shutil.copy2(path, backup)
            os.chmod(backup, 0o600)
            seasons.atomic_write(path, url + "\n")
        migrated += 1

    print(f"{'已迁移' if apply else '待迁移'} {migrated} 个 STRM 文件。")
    if apply and migrated:
        print(f"原始地址备份：{backup_root}")
    elif not apply:
        print("确认列表无误后，使用 --apply 执行；默认仅预览，不修改文件。")


if __name__ == "__main__":
    main()
