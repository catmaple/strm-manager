# DecoTV + STRM Manager

[简体中文](README.md) | English | [MIT License](LICENSE)

This project integrates DecoTV, Jellyfin, and the STRM management tools in a Docker Compose stack. It generates STRM files for Jellyfin libraries; when playback is requested, STRM Manager searches DecoTV, validates candidate sources, and tries another candidate when one is unavailable.

The project stores only configuration and media metadata locally. Generated `.strm` files contain a Manager resolver URL rather than a pre-saved video source URL. The project does not download or store video files; playback availability depends on those services and sources.

**This project does not provide, host, or distribute video content or video sources.** Users are responsible for configuring sources and ensuring they have lawful access to the content they use.

The existing STRM Python scripts, web configuration console, and scheduled jobs are packaged in the `strm-manager` container. Docker Compose starts four services:

| Service | Purpose | Address |
|---|---|---|
| DecoTV | Video-source browsing and request proxy | `http://SERVER_IP:3000` |
| Redis | DecoTV persistent storage | Compose network only |
| Jellyfin | Media library and playback server | `http://SERVER_IP:8096` |
| STRM Manager | Web console, scripts, and scheduler | `http://SERVER_IP:8080` by default |

Application configuration, Redis data, and Jellyfin data are stored under the deployment directory's `data/` folder. STRM files are stored separately on the host: `/media/movies` and `/media/shows`. Inside the containers, the scripts use `/media/movies` and `/media/tv`; Compose maps the host's `/media/shows` to `/media/tv`.

## Requirements

These instructions target Debian 12 or Ubuntu Linux. Allow at least 2 CPU cores and 4 GB RAM, plus sufficient storage for Jellyfin metadata and cache. Python, cron, and Redis do not need to be installed on the host.

Install Docker Engine and the Compose plugin:

```bash
apt update && apt upgrade -y
apt install -y curl ca-certificates openssl
curl -fsSL https://get.docker.com | sh
systemctl enable --now docker

docker version
docker compose version
```

## Install and configure

Create a deployment directory and download the Compose file and environment template:

```bash
mkdir -p /opt/strm-manager
cd /opt/strm-manager

curl -fsSLo compose.yaml \
  https://raw.githubusercontent.com/catmaple/strm-manager/main/compose.yaml
curl -fsSLo .env.example \
  https://raw.githubusercontent.com/catmaple/strm-manager/main/.env.example
cp .env.example .env
chmod 600 .env
```

Generate unique credentials and edit `.env`:

```bash
printf 'STRM_ADMIN_PASSWORD=%s\n' "$(openssl rand -hex 16)"
printf 'STRM_SESSION_SECRET=%s\n' "$(openssl rand -hex 32)"
printf 'DECOTV_PASSWORD=%s\n' "$(openssl rand -hex 16)"
nano .env
```

Replace every `CHANGE_ME` value. Do not reuse the DecoTV password as the STRM Manager password.

| Variable | Purpose |
|---|---|
| `STRM_ADMIN_USER` | Web-console username |
| `STRM_ADMIN_PASSWORD` | Web-console password; at least 12 characters |
| `STRM_SESSION_SECRET` | Session signing secret; at least 32 characters |
| `STRM_PORT` | Host port for the console; default `8080` |
| `STRM_HOST_BIND` | Host interface for the console; default `0.0.0.0`, use `127.0.0.1` for local-only access |
| `TZ` | Container time zone; default `Asia/Shanghai` |
| `DECOTV_USERNAME` / `DECOTV_PASSWORD` | DecoTV administrator credentials used to initialize the service; set STRM Manager's source-sync credentials in its DecoTV administrator fields in the web console |
| `STRM_MANAGER_IMAGE` / `JELLYFIN_IMAGE` | Image references; default to the published GHCR `latest` images |

Keep `.env` private and out of public repositories. Avoid unescaped `$` characters in values because Docker Compose performs variable interpolation.

Create persistent data and media directories:

```bash
mkdir -p \
  data/manager \
  data/redis \
  data/jellyfin/config \
  data/jellyfin/cache \
  /media/movies \
  /media/shows

chown -R 999:999 data/redis
chown -R 1000:1000 data/jellyfin/config data/jellyfin/cache
```

The UID/GID values above are common defaults; verify them for the image versions you deploy. STRM Manager must be able to write to `/media/movies` and `/media/shows`, and Jellyfin must be able to read them.

The deployment data layout is:

```text
data/
  manager/
    config.json       # Created from defaults at first startup
    crawl_state.json
    health.json
    logs/
    backups/
  redis/
  jellyfin/
    config/
    cache/

/media/
  movies/             # Movie STRM files
  shows/              # TV STRM files
```

## Start the stack

The published images are recommended; cloning the repository or building images is not needed for a normal deployment.

```bash
cd /opt/strm-manager
docker compose config -q
docker compose pull
docker compose up -d
docker compose ps
```

The stack uses `ghcr.io/decohererk/decotv:latest`, `redis:7-alpine`, `ghcr.io/catmaple/strm-manager-jellyfin:latest`, and `ghcr.io/catmaple/strm-manager:latest`. The Jellyfin image is based on the official Jellyfin image and installs the project's FFmpeg/FFprobe wrappers at Jellyfin's fixed executable paths. GitHub Actions publishes the project images when code is pushed to `main` or a `v*` tag is created. GHCR packages must be public for anonymous pulls.

## Verify services

Check container status and logs:

```bash
cd /opt/strm-manager
docker compose ps
docker compose logs --tail 50 decotv
docker compose logs --tail 50 decotv-redis
docker compose logs --tail 50 jellyfin
docker compose logs --tail 100 strm-manager
```

Check HTTP endpoints, Redis, and the Jellyfin FFmpeg wrappers:

```bash
curl -I --max-time 10 http://127.0.0.1:3000/
curl -i --max-time 10 http://127.0.0.1:8096/health
docker exec decotv-redis redis-cli ping
docker exec jellyfin ls -l \
  /usr/lib/jellyfin-ffmpeg/ffmpeg \
  /usr/lib/jellyfin-ffmpeg/ffmpeg.real \
  /usr/lib/jellyfin-ffmpeg/ffprobe \
  /usr/lib/jellyfin-ffmpeg/ffprobe.real
docker exec jellyfin /usr/lib/jellyfin-ffmpeg/ffmpeg -version
```

Redis should return `PONG`; Jellyfin's health endpoint should return HTTP success (for example, `200 Healthy`). The wrapper executables and their original `.real` binaries should all exist. `ffmpeg -version` should exit successfully.

## First-time service setup

### DecoTV

Open `http://SERVER_IP:3000/login` and sign in with `DECOTV_USERNAME` and `DECOTV_PASSWORD` from `.env`.

1. Configure and verify the video sources in DecoTV.
2. Verify the DecoTV administrator can access its admin configuration and configured sources. STRM Manager uses this one administrator account for source syncing and crawling; no separate script account is needed.
3. Verify source browsing, search, and playback.
4. If DecoTV is expected to use Redis, confirm its administration page does not report local-storage mode and inspect `data/redis/`.

If DecoTV logs Redis connection errors, verify the Redis environment-variable names supported by the deployed DecoTV version; these can change upstream.

### Jellyfin

Open `http://SERVER_IP:8096` and complete the initial setup.

1. Create a Jellyfin administrator.
2. Add a Movies library at `/media/movies`.
3. Add a Shows/TV library at `/media/tv` (mapped to the host's `/media/shows`).
4. Consider disabling chapter-image extraction and Trickplay/preview generation to reduce probing of remote STRM streams.
5. Create an API key under Dashboard → Advanced → API Keys and enter it in the STRM Manager configuration.
6. The FFmpeg path is fixed at `/usr/lib/jellyfin-ffmpeg/ffmpeg`. The custom image installs the wrapper there and keeps the original executable as `/usr/lib/jellyfin-ffmpeg/ffmpeg.real`; do not try to change the path to `/wrapper/ffmpeg` in Jellyfin.
7. In each library's settings, enable **TheMovieDb/TMDb** as a metadata and image provider and set the preferred metadata language to Simplified Chinese. Refresh metadata once for existing libraries. Jellyfin retrieves posters and descriptions from TMDb independently of DecoTV.

New STRM files use `http://strm-manager:8080`, the Manager's Compose-network address, so Jellyfin must be able to reach the STRM Manager container. Existing STRM files retain their saved URLs. Preview and then migrate them with:

```bash
docker exec strm-manager python /opt/m3u/migrate_playback.py
docker exec strm-manager python /opt/m3u/migrate_playback.py --apply
```

Original STRM files are backed up under `data/manager/backups/playback-migration/`; scan the Jellyfin libraries after migration. Whenever Jellyfin accesses a dynamic resolver URL, Manager searches and checks the HLS playlist and first segment. Media probing during a library scan may also trigger resolution. Up to 20 candidates are tried in DecoTV order; if all fail, Jellyfin receives an error. This fallback happens before playback starts and does not guarantee seamless switching after an in-progress stream fails.

The resolver token is stored in Manager configuration and embedded in `.strm` URLs to authorize Jellyfin requests; do not expose `.strm` contents or Manager configuration.

To check a real HLS stream with the wrapper, use a valid playback URL:

```bash
docker exec jellyfin /usr/lib/jellyfin-ffmpeg/ffprobe -v error \
  -show_entries stream=codec_type,codec_name -of compact \
  -i "https://REPLACE_WITH_A_VALID_PLAYBACK_URL/index.m3u8"
```

## Configure STRM Manager

With the default bind address, open `http://SERVER_IP:8080` and sign in with `STRM_ADMIN_USER` and `STRM_ADMIN_PASSWORD`.

For local-only access, set this in `.env` and apply it:

```dotenv
STRM_HOST_BIND=127.0.0.1
```

```bash
docker compose up -d strm-manager
```

Then open <http://127.0.0.1:8080> on the server, or use an SSH tunnel from your workstation:

```bash
ssh -L 8080:127.0.0.1:8080 USER@SERVER_IP
```

The console and login page support Simplified Chinese and English. The language selector is available at the top of the page and its choice is stored in the current browser; changing the language does not alter configuration.

Do not expose the management console, DecoTV, or Jellyfin administration directly to the public internet. Use a VPN, SSH tunnel, or a properly secured HTTPS reverse proxy for remote access.

### Configuration and operations

The console is split into five tabs (Accounts & Services, Sources, Scheduled Tasks, Telegram, and Advanced Filters), and each tab saves independently. Save DecoTV administrator credentials in Accounts & Services first, then open Sources to sync source options. The Sources tab also includes an **Automatically select available sources** option: when enabled, STRM Manager can switch to another available source if one fails; when disabled, you must manually select exactly one source and save.

The web form manages the existing `config.json` format. Use Docker service names inside the Compose network, not `127.0.0.1`. The initial configuration uses values such as:

```json
{
  "decotv": {
    "url": "http://decotv:3000",
    "admin_username": "admin",
    "admin_password": "ENTER THE DECOTV ADMIN PASSWORD IN THE WEB CONSOLE"
  },
  "jellyfin": {
    "url": "http://jellyfin:8096",
    "api_key": "JELLYFIN API KEY"
  },
  "crawl": {
    "sources": [],
    "auto_select_source": false
  }
}
```

STRM Manager uses one set of DecoTV administrator credentials entered in the web console for both source syncing and crawling logins. The administrator username defaults to `admin`; credentials are stored as `decotv.admin_username` and `decotv.admin_password` in `data/manager/config.json`. No separate script account or second set of DecoTV credentials is needed. Protect `config.json`. If authentication fails, verify the credentials and configured DecoTV URL. If sign-in succeeds but no sources are loaded, configure them in DecoTV first and make sure STRM Manager can reach the configured DecoTV URL. The **Validate and Save** button remains disabled until the source sync finishes. The console also supports scheduled jobs, connection tests, Dry Run, and manual DecoTV default-category scans, source-category scans, source rechecks, and statistics.

Only **Validate and Save** persists the submitted form. Test Connection, Dry Run, and manual job actions do not save pending form edits. Configuration saves keep up to 10 backups. Passwords, Telegram tokens, and Jellyfin API keys are masked; leaving a secret field blank preserves its current value. The full-config viewer also redacts secrets.

Some advanced fields, such as `list_urls`, are intentionally hidden from the form. Existing hidden fields are preserved when the form is saved. To edit hidden fields or remove a saved secret, back up and edit `data/manager/config.json` directly.

Validate the configuration and list configured source categories:

```bash
cd /opt/strm-manager
docker compose exec strm-manager python -m json.tool /data/config.json
docker compose exec strm-manager python /opt/m3u/crawl.py --types
```

`crawl.py --types` should list categories from configured sources. If `crawl.sources` is empty or a source is unreachable, fix the configuration before starting a full crawl.

`auto.py` gets titles from `list_urls`, and `crawl.py` uses `crawl.sources` for categories and item/episode metadata. In dynamic resolver mode, these tasks no longer preselect or probe playback URLs for `.strm` files; DecoTV sources are searched and validated when playback is requested. With dynamic resolution disabled, the original route-probing behavior remains. Configure valid DecoTV administrator credentials; without them, aggregate search falls back to `cms_apis`.

## Test STRM generation and playback

Start with a small Dry Run:

```bash
docker compose exec strm-manager python /opt/m3u/crawl.py --dry --new 5 --pages 5
```

Review the preview and confirm movie/TV classification. The Dry Run button in the web console runs `crawl.py --dry` synchronously and shows the result on the page (300-second maximum; on timeout the process is stopped and the output so far is shown). It uses a temporary copy of the form config, never modifies `config.json`, and does not save crawl state. Scheduled jobs run queued in the background and need no immediate result; `auto.py`, `crawl.py`, `recheck.py` and `stats.py` all notify through the Telegram bot when they finish (`auto.py` and `crawl.py` only when something was added). Then run a small real crawl using a category ID returned by `--types`:

```bash
docker compose exec strm-manager python /opt/m3u/crawl.py --new 5 --pages 5 --type 6
```

Check generated files:

```bash
find /media/movies /media/shows -name '*.strm' -type f | head
```

Scan the libraries in Jellyfin and test playback in both the Jellyfin web player and the target client apps (VidHub, Infuse, or SenPlayer). Playback history and resume position are managed by Jellyfin and the client, not stored in STRM files.

Other useful commands:

```bash
docker compose exec strm-manager python /opt/m3u/add.py "TITLE"
docker compose exec strm-manager python /opt/m3u/recheck.py --dry --force
docker compose exec strm-manager python /opt/m3u/stats.py --no-send
```

`add.py` uses DecoTV's aggregated search (`/api/search`) to obtain item and episode metadata; in dynamic resolver mode it does not pre-probe or save the returned playback URLs. Without DecoTV administrator credentials, it falls back to `cms_apis`.

## Scheduled jobs, manual runs, and logs

The default schedule uses the `TZ` time zone. The scheduled crawl uses `auto.py` by default; it can be switched to `crawl.py` in the console:

- Daily batch crawl: random time between 01:00 and 03:59
- Daily source recheck: random time between 05:00 and 06:59 (skipped in dynamic resolver mode)
- Weekly statistics: random weekday, between 08:00 and 11:59

To avoid every user hitting the video sources at the same moment, these times are generated randomly on first start and saved to `config.json`; they then stay fixed, and configs that already store explicit times are not changed. They can be changed in the web form.

The console lets you enable or disable the scheduler and individual jobs, change their run times, choose `auto.py` (DecoTV default categories) or `crawl.py` (configured video sources) for the scheduled crawl, and choose whether scheduled jobs send Telegram notifications. This setting does not affect notifications for manually started jobs. The console also has buttons to start each task manually.

Only one job runs at a time. Scheduled jobs that fall due in the same minute are queued and run one after another rather than dropped; a manual start while another job is running is skipped with a log message.

TV episode numbers in generated STRM files (`S01E04`) follow the episode names reported by the source (`第4集`, `EP04`, `04`), so a source with missing episodes or extras does not shift later episodes. Trailers, featurettes, and specials (预告/花絮/特辑) are ignored. If names cannot be parsed, files are numbered by position. STRM files are written atomically, so Jellyfin never reads a half-written file.

In dynamic resolver mode, `recheck.py` skips fixed-URL rechecks because every playback request searches and validates candidates again. With dynamic resolution disabled, it continues to recheck and update fixed playback URLs.

After a scheduled batch crawl (`auto.py` or `crawl.py`) completes successfully, movie reorganization runs automatically; there is no separate console button. It scans the TV library for single-season, single-file candidates and moves an item to Movies only when the configured CMS confirms it is a movie and its category, title/year, and STRM playback URL match unambiguously. Multi-episode directories, uncertain matches, and destination conflicts are left untouched and logged.

Movies can be misclassified when a CMS category is mapped as TV or multiple movie playback links are interpreted as episodes. Crawl classification now prefers the CMS item's category and explicit season information, falling back to the configured category mapping when metadata is unclear. Review `crawl.sources` mappings if misclassification continues.

Scheduled and manual jobs do not run concurrently.

Logs are persisted under `data/manager/logs/`:

```bash
docker compose logs -f strm-manager
tail -n 100 data/manager/logs/scheduler.log
tail -n 100 data/manager/logs/crawl.log
tail -n 100 data/manager/logs/recheck.log
```

To use the Telegram bot, configure `telegram.token` and at least one authorized ID in `telegram.allowed_chat_ids`. Enter multiple chat IDs as comma-separated numbers in the form. The bot only responds to authorized IDs and restarts automatically when its token or allowed-ID list changes.

### Telegram statistics, search, deletion, and source switching

1. Create a Telegram bot and copy its Bot Token into `telegram.token` in the web console.
2. Find your numeric Telegram Chat ID and enter it in `telegram.allowed_chat_ids`. Separate multiple IDs with commas. After saving, confirm the console reports that the Telegram bot is running.
3. Open a private chat with the bot and send `/start` or `/help` to see the available commands.

| Command or action | What it does |
|---|---|
| `/stats` or `/status` | Replies with movie/TV counts, crawl progress, source health, disk space, and DecoTV/Jellyfin status. It only reports the current state; it does not update the weekly statistics snapshot. |
| Type and send a title directly (no `/` command needed), for example `Example Movie` | Reuses the DecoTV page's aggregated search, relevance ranking, and source+ID deduplication. Results for the same version (title + season + year) are merged across sources, and each button shows resolution and response time. If there are more than 12 distinct versions, only the first 12 are shown with a hint to refine the keywords (for example, add a subtitle). Selecting a version creates dynamic resolver STRM files and requests a Jellyfin library scan; sources are searched and validated when playback starts. |
| `/add TITLE` | Searches for a title; skips version selection only when there is a unique match. It creates dynamic resolver STRM files; Manager finds a source when playback starts. |
| `/delete TITLE` | Finds local movie/TV items, asks you to select a target and confirm; removes the selected movie folder or TV season folder (`.strm`, posters, NFO and all other files). Deleting a series' last season also removes the series folder and its posters; series-level artwork is kept while other seasons remain. |
| `/edit TITLE` | In dynamic resolver mode, manual source switching is unnecessary: candidates are searched and validated for each playback. Manual route selection remains available when dynamic resolution is disabled. |
| `/migrate` | Previews migration of legacy TV season folders; click the confirmation button to move files when migration candidates are found. |
| `/scan` | Requests a Jellyfin library scan. |
| `/crawl` | Runs one source-category crawl, capped at 30 new items. |
| `/auto` | Runs one DecoTV chart/list crawl. |
| `/recheck` | Skips fixed-route rechecks in dynamic resolver mode; runs a recheck when dynamic resolution is disabled. |

At playback time, Manager uses an authenticated DecoTV administrator session to read all enabled, non-adult sources and search them through DecoTV's aggregate endpoint. It matches by title, year, and episode, then probes HLS before redirecting; the source list is refreshed for each playback resolution. Without DecoTV administrator credentials, searches fall back to `cms_apis`. `crawl.sources` continues to supply categories and video metadata; `auto.py` still gets its title list from `list_urls`. If no Jellyfin API key is configured, wait for Jellyfin's scheduled scan or trigger a library scan manually. Only search for and add content you are authorized to access.

To obtain your Chat ID, send a message to the bot and read `message.chat.id` from the Telegram Bot API `getUpdates` response. Treat the Bot Token like a password. Never share API URLs containing the token, terminal output, or screenshots that expose it.

## Update and build from source

To update a published deployment:

```bash
cd /opt/strm-manager
curl -fsSLo compose.yaml \
  https://raw.githubusercontent.com/catmaple/strm-manager/main/compose.yaml
docker compose pull
docker compose up -d
docker compose ps
```

Back up `data/` and `.env` before upgrades. To pin a release, set matching published image tags in `.env`:

```dotenv
STRM_MANAGER_IMAGE=ghcr.io/catmaple/strm-manager:v1.0.0
JELLYFIN_IMAGE=ghcr.io/catmaple/strm-manager-jellyfin:v1.0.0
```

Build locally only when modifying the source:

```bash
git clone https://github.com/catmaple/strm-manager.git
cd strm-manager
cp .env.example .env
# Edit .env and create persistent data directories.
docker compose -f compose.yaml -f compose.build.yaml up -d --build
```

## Troubleshooting

| Symptom | Checks |
|---|---|
| Console is unavailable | Run `docker compose ps` and `docker compose logs --tail 100 strm-manager`; verify the admin password is at least 12 characters and the session secret is at least 32 characters. |
| DecoTV reports local storage or Redis errors | Inspect `docker compose logs --tail 100 decotv decotv-redis`; verify the Redis environment variables supported by your DecoTV version. |
| Source categories cannot be discovered | Check CMS URLs, `crawl.sources`, and the DecoTV login endpoint/payload expected by the deployed version. |
| STRM files exist but Jellyfin shows no items | Check host paths `/media/movies` and `/media/shows`; in Jellyfin, library paths must be `/media/movies` and `/media/tv`. Then scan the library. |
| HLS playback fails | Confirm Jellyfin uses `/usr/lib/jellyfin-ffmpeg/ffmpeg`; test a real HLS URL with `/usr/lib/jellyfin-ffmpeg/ffprobe` and inspect the FFmpeg transcode log for the specific failure. |
| GHCR image pull fails | Confirm the image has been published and the GitHub Packages are public; authenticate with `docker login ghcr.io` if the packages are private. |

### Docker Hub IPv6 or registry connectivity errors

An error such as `dial tcp [IPv6 address]:443: connect: network is unreachable` occurs while connecting to Docker Hub; it is not a Redis or Compose configuration error. Check connectivity from the host:

```bash
# HTTP 401 is a normal anonymous response from the Docker registry.
curl -4 -I --connect-timeout 10 https://registry-1.docker.io/v2/

# This may fail if the host has no IPv6 route or egress.
curl -6 -I --connect-timeout 10 https://registry-1.docker.io/v2/
ip -6 route
```

If both IPv4 and IPv6 fail, configure Docker Engine to use a reachable proxy or a trusted registry mirror. If IPv4 works and IPv6 does not, repair IPv6 routing or configure the daemon to use the available network path. Shell proxy variables do not automatically apply to the Docker daemon. Avoid pinning a temporary CDN address in `/etc/hosts`.

Example systemd proxy configuration (replace the placeholders with your own proxy settings):

```bash
mkdir -p /etc/systemd/system/docker.service.d
cat > /etc/systemd/system/docker.service.d/proxy.conf <<'EOF'
[Service]
Environment="HTTP_PROXY=http://PROXY_HOST:PORT"
Environment="HTTPS_PROXY=http://PROXY_HOST:PORT"
Environment="NO_PROXY=localhost,127.0.0.1,.local"
EOF

systemctl daemon-reload
systemctl restart docker
docker info | grep -i proxy
```

Restarting Docker may interrupt running containers. Do this during a maintenance window. After fixing connectivity, retry the image pull:

```bash
cd /opt/strm-manager
docker compose pull
docker compose up -d
docker compose ps
```

## Important notes

- STRM files contain links; Jellyfin and the playback client manage watch history and resume progress.
- Verify DecoTV's Redis settings, login API path, and request fields against the deployed DecoTV version.
- Test source access, crawling, Jellyfin library scans, and playback in a non-production environment before migrating production data.
