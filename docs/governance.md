# Governance

This is a one-person portfolio project, so the controls are light. Each one states what enforces it.

| Area | Rule | Enforced by |
| --- | --- | --- |
| Ownership | The owner decides on data, definitions and releases | This document |
| Definitions | One description per table and column, in `config/dictionary.json` | Pipeline stops if a gold table's columns differ from it |
| Classification | Race data is public but non-commercial; `ops_` tables are internal | Listed per table in the dictionary |
| Personal data | Only public names of professional drivers. No contact, health or biometric data | Fields chosen in `transform.py` |
| Licence | CC BY-NC-SA 4.0: credit the sources, no commercial use, share alike | `docs/data-and-licence.md`; release check |
| Lineage | Every run has a `run_id`; every score has a model version and MLflow run | `ops_` tables |
| Model risk | A model that misses its pass mark isn't used | `05_score` falls back to the baseline |
| Change control | Code and settings change through GitHub with tests. Never edit in Fabric only | GitHub Actions; Fabric Git sync |
| Secrets | None needed. Tokens stay in the service that uses them | `.gitignore`; scan on every push |
| Outbound data | The app may contact only its own backend. See [security](security.md) | Browser policy; `tests/test_security.py` |

## Access

| Who | `F1-Engineering` | `F1-App` |
| --- | --- | --- |
| Owner | Admin | Admin |
| App viewers | None | App access, plus Build on the semantic model |

Give the least access that works, to named people. Review it before each release.

## Retention

| Data | Kept |
| --- | --- |
| Raw JSON | Until the project ends, so every table can be rebuilt |
| Silver and gold | Current version; rebuilt each run |
| `ops_` logs | Until the project ends |
| Everything in Fabric | At risk when the trial ends. Code is in GitHub; raw data must be downloaded or fetched again |

## Naming

- `silver_` for cleaned tables, `dim_` and `fact_` for the star schema, `ops_` for logs.
- Notebooks are numbered in run order. Units are in column names, such as `_s` for seconds.

## Quality

Rules cover six dimensions: completeness, uniqueness, validity, consistency, accuracy and timeliness. Limits are in `config/settings.json`.

- **Error:** the run stops and the last good tables stay in place.
- **Warn:** logged, shown on the app's trust page, and reviewed by the owner.

### Rejected stints

A stint that ends before it starts is moved to `silver_stint_rejected`, never repaired by guesswork. Its laps aren't used for training, and that driver's race isn't scored. One reject logs a warning. More than 0.5% of all stints stops the run.
