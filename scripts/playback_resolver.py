#!/usr/bin/env python3
import urllib.parse

import decotv_search
import probe
import seasons


MAX_CANDIDATES = 20


def candidate_urls(records, title, year, kind, season, episode):
    wanted_title = seasons.clean(title).casefold()
    urls = []
    seen = set()
    for _source, record in records:
        raw_title = str(record.get("vod_name") or "")
        base, source_season, explicit_season = seasons.parse_title(raw_title)
        if seasons.clean(base).casefold() != wanted_title:
            continue
        record_year = str(record.get("vod_year") or "").strip()
        if year and record_year and record_year != year:
            continue
        if kind == "tv":
            if explicit_season and source_season != season:
                continue
            if seasons.infer_item_kind("tv", raw_title, record) != "tv":
                continue
        elif seasons.infer_item_kind("movie", raw_title, record) != "movie":
            continue

        for _line, episodes in seasons.parse_play_lines(record):
            if kind == "tv":
                matches = [
                    url for number, url in seasons.number_episodes(episodes)
                    if number == episode
                ]
            else:
                matches = [episodes[0][1]] if episodes else []
            for url in matches:
                if any(ord(char) < 32 or ord(char) == 127 for char in url):
                    continue
                try:
                    parsed = urllib.parse.urlsplit(url)
                except ValueError:
                    continue
                if (
                    parsed.scheme not in {"http", "https"}
                    or not parsed.hostname
                    or parsed.username
                    or parsed.password
                    or url in seen
                ):
                    continue
                seen.add(url)
                urls.append(url)
                if len(urls) >= MAX_CANDIDATES:
                    return urls
    return urls


def resolve(config, title, year, kind, season, episode, http_json, log=print):
    cookie = decotv_search.get_cookie(config, log)
    sources = decotv_search.get_sources(config, cookie, http_json, log)
    records = decotv_search.search_all(
        config, title, sources, cookie, http_json, log
    )
    urls = candidate_urls(records, title, year, kind, season, episode)
    if not urls:
        raise LookupError("没有找到与影片或集数匹配的播放源")

    for index, url in enumerate(urls, 1):
        if probe.available(url):
            log(f"播放源验证通过（候选 {index}/{len(urls)}）")
            return url
        log(f"播放源不可用，继续尝试下一个（候选 {index}/{len(urls)}）")
    raise LookupError("所有匹配的播放源均不可用")
