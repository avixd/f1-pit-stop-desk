# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {}
# META }

# CELL ********************

# MAGIC %%configure -f
# MAGIC {"defaultLakehouse": {"name": "f1_lake"}}

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Checks that Fabric can reach both data sources, and records library versions.
import requests, lightgbm, mlflow, pandas

print("pandas", pandas.__version__, "| lightgbm", lightgbm.__version__, "| mlflow", mlflow.__version__)
for url in ("https://api.openf1.org/v1/sessions?year=2025&session_name=Race", "https://api.jolpi.ca/ergast/f1/2025/results.json?limit=1"):
    r = requests.get(url, timeout=60)
    print(r.status_code, len(r.content), url)
    r.raise_for_status()

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
