"""Tables, columns and relationships of the semantic model.

ARCHITECTURE
- Import mode, because the model must keep working after the Fabric trial ends. Direct Lake needs capacity.
- A plain star: facts in the middle, dimensions around them, filters flow one way, from dimension to fact.
  Two-way filters were not needed and make results harder to predict.
- Dimensions don't link to each other. A driver changes team, so "Driver" holds one row per driver per race.
- No date table. The model has one date per race and no year-to-date logic; Season does that job.
- Facts of different grain stay in separate tables. Break-even is per race and stop count, laps are per driver.
- Three small tables stand alone (Model check, Data check, Refresh) because no race or driver filter should change them.
- What-if tables hold only the values a user may choose. Nothing joins to them; measures read the choice.

Columns are (source column, name in the model, type, options). Options: hide, key, fmt, sort (column to sort by),
no_mdx (skip the Excel hierarchy, which saves memory on number columns nobody groups by).
"""
INT, NUM, TXT, BOOL, DATE = "int64", "double", "string", "boolean", "dateTime"

TABLES = {
"Race": ("mart_race", "Dimension", [
    ("race_key", "Race key", INT, dict(hide=1, key=1)), ("season", "Season", INT, {}), ("race", "Race", TXT, dict(sort="Race date")), ("circuit", "Circuit", TXT, {}),
    ("country", "Country", TXT, {}), ("race_date", "Race date", DATE, dict(fmt="d mmm yyyy")), ("race_laps", "Race laps", INT, {}),
    ("track_temp_c", "Track temperature (C)", NUM, dict(fmt="0.0")), ("had_safety_car", "Had safety car", BOOL, {}), ("wet_tyres_used", "Wet tyres used", BOOL, {}),
    ("safety_car_last_visit", "Safety car last visit", NUM, dict(hide=1, fmt="0"))]),
"Driver": ("mart_entry", "Dimension", [
    ("entry_key", "Entry key", INT, dict(hide=1, key=1)), ("driver", "Driver", TXT, {}), ("code", "Code", TXT, {}), ("team", "Team", TXT, {}), ("car_number", "Car number", INT, {}),
    ("finish_position", "Finish position", NUM, dict(fmt="0")), ("result", "Result", TXT, {})]),
"Tyre": ("mart_tyre", "Dimension", [
    ("tyre_key", "Tyre key", INT, dict(hide=1, key=1)), ("tyre", "Tyre", TXT, dict(sort="Tyre key")), ("fresh_pace_s", "Fresh pace", NUM, dict(hide=1, fmt="0.000")),
    ("fresh_pace_se", "Fresh pace error", NUM, dict(fmt="0.000")), ("wear_s_per_lap", "Wear per lap", NUM, dict(hide=1, fmt="0.000")), ("wear_se", "Wear error", NUM, dict(fmt="0.000")),
    ("races_measured", "Races measured", NUM, dict(fmt="0"))]),
"Chance band": ("mart_chance_band", "Dimension", [
    ("band_key", "Band key", INT, dict(hide=1, key=1)), ("chance_band", "Chance band", TXT, dict(sort="Band key"))]),
"Lap": ("mart_lap", "Fact", [
    ("race_key", "Race key", INT, dict(hide=1)), ("entry_key", "Entry key", INT, dict(hide=1)), ("tyre_key", "Tyre key", INT, dict(hide=1)), ("band_key", "Band key", INT, dict(hide=1)),
    ("lap", "Lap", INT, {}), ("position", "Position", INT, {}), ("tyre_age", "Tyre age", INT, {}), ("lap_time_s", "Lap time (s)", NUM, dict(hide=1, no_mdx=1)),
    ("is_safety_car", "Safety car", BOOL, {}), ("stop", "Stop", INT, dict(hide=1, no_mdx=1)), ("stop_chance", "Stop chance", NUM, dict(hide=1, no_mdx=1)),
    ("stopped_soon", "Stopped soon", INT, dict(hide=1, no_mdx=1))]),
"Race result": ("mart_race_result", "Fact", [
    ("race_key", "Race key", INT, dict(hide=1)), ("entry_key", "Entry key", INT, dict(hide=1)), ("position_after_lap_1", "Position after lap 1", NUM, dict(hide=1, fmt="0")),
    ("finish_position", "Finish", NUM, dict(hide=1, fmt="0")), ("usual_finish", "Usual finish", NUM, dict(hide=1, no_mdx=1)), ("places_gained", "Places gained", NUM, dict(hide=1, no_mdx=1)),
    ("started", "Started", INT, dict(hide=1)), ("finished", "Finished", INT, dict(hide=1))]),
"Break-even": ("mart_break_even", "Fact", [
    ("race_key", "Race key", INT, dict(hide=1)), ("from_stops", "From stops", INT, {}), ("to_stops", "To stops", INT, {}), ("pit_loss_low_s", "Pit loss low", NUM, dict(hide=1)),
    ("pit_loss_s", "Pit loss", NUM, dict(hide=1)), ("pit_loss_high_s", "Pit loss high", NUM, dict(hide=1)), ("age_laps_saved", "Tyre-age laps saved", INT, dict(hide=1)),
    ("measured_wear_s", "Measured wear", NUM, dict(hide=1)), ("laps_measured", "Laps measured", INT, dict(hide=1)), ("typical_stops", "Typical stops", NUM, dict(hide=1)),
    ("wear_last_visit_s", "Wear last visit", NUM, dict(hide=1)), ("stops_last_visit", "Stops last visit", NUM, dict(hide=1))]),
"Expected wear": ("mart_wear", "Fact", [
    ("race_key", "Race key", INT, dict(hide=1)), ("tyre_key", "Tyre key", INT, dict(hide=1)), ("tyre_age", "Tyre age", INT, {}), ("expected_wear_s", "Expected wear", NUM, dict(hide=1, no_mdx=1))]),
"Wear error": ("mart_wear_error", "Fact", [
    ("race_key", "Race key", INT, dict(hide=1)), ("error_s", "Error", NUM, dict(hide=1)), ("laps_scored", "Laps scored", INT, dict(hide=1))]),
"Model check": ("mart_model_check", "Standalone", [
    ("check_key", "Check key", INT, dict(hide=1, key=1)), ("model", "Model", TXT, {}), ("seasons", "Seasons", TXT, {}), ("use", "Use", TXT, {}), ("error_measure", "Error measure", TXT, {}),
    ("predictions", "Predictions", INT, {}), ("best_simple_rule", "Best simple rule", TXT, {}), ("simple_rule_error", "Simple rule error", NUM, dict(hide=1)),
    ("model_error", "Model error", NUM, dict(hide=1)), ("passed", "Target met", BOOL, {}), ("rule_in_use", "Rule in use", TXT, {})]),
"Data check": ("mart_data_check", "Standalone", [
    ("check_key", "Check key", INT, dict(hide=1, key=1)), ("layer", "Layer", TXT, {}), ("check", "Check", TXT, {}), ("dimension", "Dimension", TXT, {}), ("severity", "Severity", TXT, {}),
    ("failed", "Failed", INT, dict(hide=1)), ("observed", "Observed", NUM, dict(fmt="0.###")), ("expected", "Expected", TXT, {})]),
"Refresh": ("mart_refresh", "Standalone", [
    ("refresh_key", "Refresh key", INT, dict(hide=1, key=1)), ("source_checked_at", "Source checked at", DATE, dict(fmt="d mmm yyyy hh:nn")), ("published_at", "Published at", DATE, dict(fmt="d mmm yyyy hh:nn")),
    ("last_race_date", "Last race", DATE, dict(fmt="d mmm yyyy"))]),
}

# What-if inputs. Whole numbers, so that a filter always finds the value; see the measures that read them.
WHAT_IF = {
"What-if pit loss": ("Pit loss a user can try, from 5 to 45 seconds. Whole tenths, because decimals aren't exact and a filter could miss",
                     'SELECTCOLUMNS ( GENERATESERIES ( 50, 450 ), "Tenths", [Value], "Pit loss (s)", DIVIDE ( [Value], 10 ) )', [("Tenths", INT, "0", True), ("Pit loss (s)", NUM, "0.0", False)]),
"What-if wear": ("Tyre wear a user can try, from 0 to 0.300 seconds per lap of tyre age. Whole thousandths",
                 'SELECTCOLUMNS ( GENERATESERIES ( 0, 300 ), "Thousandths", [Value], "Wear", DIVIDE ( [Value], 1000 ) )', [("Thousandths", INT, "0", True), ("Wear", NUM, "0.000", False)]),
}

# Many side, one side. All single direction.
RELATIONSHIPS = [("Lap", "Race key", "Race"), ("Lap", "Entry key", "Driver"), ("Lap", "Tyre key", "Tyre"), ("Lap", "Band key", "Chance band"),
                 ("Race result", "Race key", "Race"), ("Race result", "Entry key", "Driver"),
                 ("Break-even", "Race key", "Race"), ("Expected wear", "Race key", "Race"), ("Expected wear", "Tyre key", "Tyre"), ("Wear error", "Race key", "Race")]
