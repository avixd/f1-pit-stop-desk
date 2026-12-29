# Walkthrough: how to build it, what it is for, and why it helps

## Build it

1. Create two workspaces: `F1-Engineering` on Fabric capacity, and `F1-App` as Pro.
2. Run the setup notebook, then the `f1_refresh` pipeline. See the [README](../README.md).
3. Run `tools/deploy_model.py`, then `tools/dax_check.py`. Every check must pass.
4. In `F1-App`, create an empty app named Pit Stop Desk. A tenant admin must allow Fabric Apps and the HorizonDB database. Limit the database setting to a small security group.
5. Put the new app's address in `allowedRedirectUris` in `app/rayfin/rayfin.yml`, and the workspace and model IDs below it.
6. Run `python scripts/build_app_package.py`, and publish as described in [status](status.md).
7. Run `tools/live_security_check.py`. Save and delete one test decision.

## Use cases performed on the live app

| Use case | Result, 28 December 2026 |
| --- | --- |
| Judge a finished race | Abu Dhabi 2026: does not pay off, estimated at -3.9 s with a 23.4 s pit loss. Teams typically stopped twice |
| Test a cheaper stop | At an assumed 12.3 s: pays off, +7.1 s |
| Compare a season | Wear against break-even for every 2026 race |
| Watch rivals | Chance of a stop within three laps, by lap |
| Plan the next visit (29 December) | Abu Dhabi: plan for one stop, going by 2026. The same method was right for 2024 and 2025 and wrong for 2026 |
| Find races worth studying (29 December) | 5 of 11 teams stood out in 2026. Red Bull gained most, 1.9 places a race. It mostly shows race speed, so it points to races rather than ranking tactics |
| Record a decision | Saved, read back unchanged, deleted |

## Benefits

- It ends in a call, a reason and a record, not only a chart.
- It says "too close to call" when it is.
- Every figure comes from one Power BI model, checked against the source tables.

## What it can't claim

No team has used it. Time gains are estimates. Nothing here shows a better race result. Data loads in batches, so it shows no real-time or high-volume processing.
