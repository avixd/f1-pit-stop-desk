# F1 Race Strategy Intelligence

An end-to-end Microsoft Fabric project on public Formula 1 data: pipeline, machine learning, Power BI model and a **Fabric App** called Pit Stop Desk. It answers one question: **is one more pit stop worth it?**

It covers 93 races and 104,280 laps, 2023 to 2026. Data loads in batches after a race; nothing here is live or real-time.

## What it shows

| Skill | Evidence |
| --- | --- |
| Data engineering | One pipeline with a check at every layer. Re-runs resume and add no duplicates |
| Honest machine learning | Two models tested on unseen seasons against five simple rules. Both missed the 10% target set beforehand, so the simple rules are in use |
| Semantic modelling | Every figure recalculated from source: 112 of 112 checks, 15,162 values |
| Security | A data leak and hidden-instruction attacks reproduced, then blocked. See [security](docs/security.md) |
| An app that ends in a decision | A call, the doubt around it, and a private record of what was decided |

## Results

- **Break-even wear:** shows how much tyre wear makes one more stop pay off. It matched the usual number of stops in 67% of 81 dry races. Giving every race the same answer scores 56%.
- **Planning the next visit:** tyre wear from the previous race at a circuit pointed to the right number of stops in 76% of 50 dry races. Copying last time's stops scored 68%, and one fixed answer 52%. Safety cars didn't repeat: last time was a worse guide than always expecting one.
- **Chance of a stop within three laps:** machine learning beat the best simple rule by 5.1% on 2025 and 3.6% on 2026. The target was 10%.
- **Tyre wear:** machine learning did 3% worse than a simple rule on 2025 and 4% worse on 2026. It stayed worse under all seven assumptions tested.

No team has used this, time gains are estimates, and nothing here shows a better race result. See the [model card](docs/model-card.md) for limits.

## How it works

`01_bronze` (OpenF1 API to raw JSON) > `02_silver` (typed tables, quality gate) > `03_gold` (star schema) > `04_train` (two LightGBM models, each against five simple rules, tracked in MLflow) > `05_score` (stop chances, break-even wear, wear curves, drift) > `07_publish` (business layer for the semantic model)

The `f1_refresh` pipeline runs these in order.

- **Safe to re-run:** saved files are skipped, so a failed run resumes. Races from the last 14 days are refetched for corrections.
- **Checked at every layer:** an error stops the run before anything is overwritten.
- **Parameterised:** seasons, reloads, training and the pass mark are pipeline parameters. Everything else is in `config/settings.json`.
- **Honest model use:** if the model misses its pass mark, scoring uses a simple rule instead.

| Read this | For |
| --- | --- |
| [Status](docs/status.md) | What is done, and how to resume |
| [Semantic model and app](docs/semantic-model.md) | Architecture, business layer, DAX rules and tests |
| [Measures](docs/measures.md) | Every measure and how it branches |
| [Data dictionary](docs/data-dictionary.md) | Every table and column |
| [Refresh cadence](docs/refresh-cadence.md) | Schedule, parameters and what to do when a run fails |
| [Walkthrough](docs/walkthrough.md) | How to build it, use cases and benefits |
| [Race replay](docs/realtime.md) | A real-time feed from past data: design and tests. Not run in Fabric yet |
| [Security](docs/security.md) | Attacks tried, results, films and remaining risks |
| [Release](docs/release.md) | The final freeze, and the checks before going public |
| [Governance](docs/governance.md) | Ownership, access, retention and quality rules |
| [Model card](docs/model-card.md) | Assumptions, limits and results |
| [Data and licence](docs/data-and-licence.md) | Sources and terms |

## Set up in Fabric

**Without Git:** import `setup/00_setup.ipynb` into the `F1-Engineering` workspace and run it. It does steps 2 and 3 for you. After a code change, rebuild it with `python scripts/build_setup_notebook.py` and run it again.

**With Git:**

1. Push this repository to a private GitHub repo.
2. Create the `F1-Engineering` workspace on the trial capacity. In Workspace settings > Git integration, connect the repo with the folder set to `fabric`.
3. In the `f1_lake` lakehouse, upload `src/f1` to `Files/lib/f1` and the three files in `config` to `Files/config`.
4. Run `00_check`. Both addresses must return 200. If a notebook reports no default lakehouse, attach `f1_lake` to it.
5. Run `01_bronze` with `seasons = "2023"`, then `02_silver` and `03_gold`, as a first test.
6. Run the `f1_refresh` pipeline with its defaults. The first load should take about 25 minutes or more because of OpenF1's rate limit.

## Develop

    pip install -r requirements.txt pytest mlflow
    pytest -q
    python scripts/build_fabric_items.py   # regenerates fabric/ after editing notebook cells
    python scripts/build_docs.py           # regenerates the data dictionary page
    python scripts/build_semantic_model.py # regenerates the model and measure pages
    cd app && npm install && npm run sample   # the app on simulated data

Edit notebook cells in `scripts/build_fabric_items.py`, not in both places.

## Credits and licence

Race data comes from [OpenF1](https://openf1.org), under CC BY-NC-SA 4.0: non-commercial use, with credit, shared alike. No race data is stored in this repository, and the app's sample data is simulated. The app started from Microsoft's Fabric template ([MIT](app/LICENSE-template.txt)). See [data and licence](docs/data-and-licence.md).

This project's own code is under the [MIT licence](LICENSE). That covers the code only, not the race data.

This is an unofficial project with no link to Formula 1, the FIA or any team.
