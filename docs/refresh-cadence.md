# Refresh cadence

**No schedule is switched on.** The first 2027 race is 12 to 14 March and the Fabric trial ends around 3 February, so there is no new data to load before then. Runs are manual until a lasting capacity exists.

| Data | Changes | Planned refresh (Toronto time) | Why |
| --- | --- | --- | --- |
| Race data and gold tables | After each race | Mondays 05:40, March to December | Free access starts 30 minutes after a session. Monday also catches early corrections |
| Recent races | Source corrections | Refetched for 14 days after the race | Set by `refresh_recent_days` |
| Wear model | Slowly | After every fourth race, or when drift passes the limit below | Retraining weekly adds cost and little new evidence |
| Semantic model | After gold | After a successful pipeline run | Never publish data that failed its checks |
| Full reload | Rarely | By hand, with `force_reload = true` | Only if the source restates history |

## Limits to watch

- **Freshness:** `latest_race_is_recent` warns after 21 days. That is expected in the winter break.
- **Drift:** review the model if a new season's error is over 1.5 times its 2025 validation error. This limit is an assumption.
- **Off-season:** a run makes one call per season and skips every saved file.

## Pipeline parameters: `f1_refresh`

| Parameter | Default | Use |
| --- | --- | --- |
| `seasons` | blank (all in `sources.json`) | `2023` for a first test, `2027` for a weekly run |
| `force_reload` | false | Fetch saved files again |
| `refresh_recent_days` | -1 (uses `settings.json`) | 0 turns refetching off |
| `run_training` | true | Set to false for weekly runs |
| `reload_model` | true | Reload the Power BI model once the tables are saved. False leaves the app on its earlier figures |
| `pass_mark` | -1 (uses `settings.json`) | For testing only. Don't lower it to make a model pass |

## Sharing the F4 capacity

A trial F4 has 8 Spark cores, and 16 at most in bursts. One standard session uses at least 8, so it runs one or two sessions at once. A session that is still closing counts too: restarting twice in a row blocks the next start for several minutes. Attach `f1_lake` to a notebook instead of using `%%configure -f`, which restarts the session every time.

When the limit is reached, a new one is refused with error 430 (`TooManyRequestsForCapacity`) while another is running or closing, including one from another project. Each pipeline step retries twice, two minutes apart. Don't schedule two projects at the same time.

## Reload limit

`F1-App` is a Pro workspace, so Power BI accepts [eight automatic reloads a day](https://learn.microsoft.com/power-bi/connect-data/refresh-data#understanding-data-refresh). Weekly runs never come near it, but a day of testing can. The run then fails with a plain message, the tables are already saved, and the app keeps its last good figures. **Refresh now** on the model's settings page isn't counted.

## If a run fails

1. Open `ops_step_log` and find the failed step and its error.
2. **Ingestion:** run the pipeline again. Only missing files are fetched.
3. **Quality:** find failed rows in `ops_quality_results`. The last good tables are still in place, because nothing is saved until the checks pass.
4. **Bad source file:** delete that file from `Files/bronze` and run again.
5. Don't loosen a limit in `settings.json` without recording why in the commit.
