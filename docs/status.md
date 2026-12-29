# Status

The pipeline, Power BI model and app run on real data for 2023 to 2026. 106 of 106 model checks and 13 of 13 live security checks passed on 29 December 2026.

- Data loads in batches after a race. Nothing is real-time. A [race replay](realtime.md) is designed and tested, but not run in Fabric.
- Two machine learning models missed their targets, so simple rules are used. See the [model card](model-card.md).

## Publish the app

1. Put your own workspace, model and app address in `app/rayfin/rayfin.yml`.
2. Run `python scripts/build_app_package.py`, paste `setup/01_deploy_app.py` into a Fabric notebook, and run it. It builds and tests only.
3. Add `DEPLOY = True` as the first line and run it again.

Create a connection named `f1-lake-sql` to your lakehouse before you run `tools/deploy_model.py`.
