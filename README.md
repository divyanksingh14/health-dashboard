# Health Dashboard

A local health and training dashboard for tracking recovery, workouts, nutrition, hydration, and a 14-week marathon plan. It runs on your computer and displays its data in a browser.

## Features

- Readiness, Body Battery, stress, and sleep trends
- Marathon training plan with planned and completed sessions
- Calories, macros, and hydration tracking
- Demo data for exploring the dashboard without connecting an account
- Optional Garmin Connect, Strava, and Apple Health data sources
- Optional AI-written insights using the Anthropic API

## Requirements

- Python 3.9 or newer
- A modern web browser

Optional data sources need their own credentials or exported data. Garmin integration also needs the `garminconnect` package:

```bash
python -m pip install garminconnect
```

## Run locally

1. Clone or download this repository.
2. Copy `config.example.json` to `config.json`.
3. Edit `config.json` for your preferred data sources. The default `demo` source works without credentials.
4. Start the server:

   ```bash
   python server.py
   ```

5. Open [http://localhost:8765](http://localhost:8765).

The server listens on `127.0.0.1` (your own computer). Data is refreshed on demand and cached for up to 15 minutes.

## Configuration

Set `sources` to the connectors you want to use. For example, `"sources": ["demo"]` uses generated sample data; `"sources": ["garmin", "strava"]` enables those configured connectors.

The example configuration documents the supported fields:

- `garmin`: `email` and `password`
- `strava`: `client_id`, `client_secret`, and `refresh_token`
- `apple_health`: `export_path` to an Apple Health export XML file
- `anthropic_api_key`: optional key for AI-generated insights; alternatively set the `ANTHROPIC_API_KEY` environment variable
- `goal_time`, `plan_start`, `calorie_target`, and `water_target_ml`: dashboard plan and targets

Keep personal credentials, health exports, and your real `config.json` private. `config.json` is excluded by `.gitignore`; only the placeholder `config.example.json` belongs in the repository. Review files before publishing because health information is sensitive.

## Adding a connector

Place a Python file in a `connectors/` directory. Register a function with `register("source_name")`; it receives `(cfg, days)` and returns a dictionary containing optional `days` and `workouts` lists, as used by the built-in connectors in `server.py`. Then add the source name and its settings to `config.json`.

## Privacy and limitations

This is a personal project, not a medical device. Its scores and insights are for personal tracking and are not medical advice. The AI insight prompt asks for no medical diagnosis. When enabled, insight data is sent to Anthropic's API. Garmin and Strava connectors contact their respective services, and Apple Health data is read from the local export path you configure.

The repository does not currently include a license. Until a license is added, ordinary copyright restrictions apply to reuse.
