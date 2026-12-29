# Semantic model and app: design and rationale

The model answers one question first: **is one more pit stop worth it?** It also shows who is likely to stop soon, and how far each figure can be trusted.

Every measure, with its place in the branching, is listed in [measures.md](measures.md). That page is generated from the model.

## Architecture

```mermaid
flowchart LR
  A["Gold tables<br/>fact_, dim_, ops_"] -->|07_publish| B["Business layer<br/>mart_ tables"]
  B -->|import| C["Semantic model<br/>F1 Strategy"]
  C -->|DAX query files| D["Pit Stop Desk app"]
  D -->|saved decisions| E[("App database")]
  A -.->|independent check| F["tools/dax_check.py"]
  C -.-> F
```

| Layer | Owns | Never does |
| --- | --- | --- |
| Gold tables | Correct, complete history | Serve users directly |
| Business layer (`src/f1/serve.py`) | Rules that are the same for every user: grain, keys, bands, which training run is current | Depend on what a user picks |
| Semantic model (`semantic-model/`) | Definitions, and anything that depends on what a user picks | Clean data |
| App (`app/`) | Wording, layout, saved decisions | Calculate a race figure |

### Why a separate business layer

- **It protects both sides.** Gold tables can change for engineering reasons without breaking a measure, because one file maps one to the other.
- **It keeps DAX short.** A rule that is always true is cheaper to run once in the pipeline than on every click, and it is covered by the pipeline's tests.
- **It stops silent loss.** `07_publish` fails if any key would not join. In Power BI, those rows would simply land under a blank.

### Why import mode

The Fabric trial ends around 3 February 2027. An imported model holds its own copy of the data, so it doesn't depend on the lakehouse to answer. Direct Lake would stop with the capacity.

### Star schema

```mermaid
erDiagram
  Race ||--o{ Lap : "Race key"
  Driver ||--o{ Lap : "Entry key"
  Tyre ||--o{ Lap : "Tyre key"
  ChanceBand ||--o{ Lap : "Band key"
  Race ||--o{ RaceResult : "Race key"
  Driver ||--o{ RaceResult : "Entry key"
  Race ||--o{ BreakEven : "Race key"
  Race ||--o{ ExpectedWear : "Race key"
  Tyre ||--o{ ExpectedWear : "Tyre key"
  Race ||--o{ WearError : "Race key"
```

| Decision | Reason |
| --- | --- |
| One-way filters only | Two-way filters weren't needed, and they make totals hard to predict |
| `Driver` has one row per driver **per race** | Drivers change teams. A single row per driver would rewrite history |
| Stop chance sits on `Lap`, not in its own table | It has the same grain. Two tables would need a many-to-many link |
| `Race result` is a fact beside the `Driver` dimension | A finish must respond to a season filter. Filters don't flow from `Race` to `Driver`, so averaging a `Driver` column would ignore the season |
| No date table | There is one date per race and no year-to-date logic. `Season` does that job |
| `Model check`, `Data check` and `Refresh` stand alone | A race filter must not change whether the data is fit to use |
| Implicit measures are off | A column dragged onto a report can't become an unofficial total |
| Whole-number keys, and 0/1 instead of true/false for counts | They compress well, and a count becomes a plain `SUM` |

## Measure branching

| Layer | Reads | Job | Example |
| --- | --- | --- | --- |
| Base | Columns | One aggregation, no opinion | `Pit loss (s)` |
| Derived | Measures only | Ratios, differences, what-if inputs | `Break-even wear` |
| Decision | Measures, plus the user's selection | A call someone can act on | `One more stop: call` |

`tests/test_semantic_model.py` fails if a measure breaks these rules.

### Race day: a fair yardstick, and when to speak

"Which teams gain places?" has two traps, and the model handles both.

- **A driver in front can only lose.** So a finish is compared with the average finish of everyone who held the same position after lap 1. That yardstick is the same for every user, so it is worked out in the business layer (`serve.race_result`).
- **An average of a few races is noisy.** `Margin of places gained` is two standard errors. `Race day: call` names a team only when the whole range is on one side of zero, the same rule as the pit-stop call.

Known limits: the yardstick includes the team's own results, two cars in one race aren't fully independent, and about one team in twenty would stand out by luck. Above all, it mostly shows race speed: in 2023 the season's fastest team also gained the most. Use it to find races worth studying, not to rank strategists.

### Before the race: a forecast, scored as one

The break-even rule is normally checked with wear measured **after** a race. That is hindsight. `Before the race` asks the question a strategist has: what did we know beforehand?

- **It only looks back.** `serve.last_visit` pairs each race with the one before it at the same circuit, in the business layer. Stops and wear are compared only when both races were dry.
- **It is scored beside simpler guesses.** `Forecast from last-visit wear` sits next to repeating last time's stops and to giving every race the same answer. A forecast that can't beat those isn't worth showing.
- **The plan may say "too close", the score may not.** The next visit uses the range, as `One more stop: call` does. The score uses the midpoint, so every race counts.

Known limits: there are few pairs, so small gaps can be luck. Pit loss is pooled over all seasons, including later ones, which makes the test slightly kinder than a real forecast. The rule weighs only tyre wear against pit loss, so it can't see race rules that force extra stops. At Lusail it suggests one stop, although teams made two or three every time.

**Result, 29 December 2026:** 76% right on 50 dry pairs, against 68% for repeating last time's stops and 52% for one fixed answer. The lead over repeating is four races, which could be luck. For safety cars, last time was right in 61% of 67 pairs, and always expecting one in 73%.

**Worked example.** A user enters a pit loss of 12.3 seconds:

1. `What-if pit loss (s)` reads the entry.
2. `Pit loss used (s)` takes it in place of the circuit's median. This is the only measure that knows a what-if exists.
3. `Break-even wear`, its low and high ends, the net gain and the call all follow, with no change to their formulas.

### Choices worth explaining

- **Total over total, never an average of rates.** A race with 900 scored laps must count for more than one with 60.
- **Blank, not zero, when there is no evidence.** `Net gain` stays blank without a wear figure. Otherwise a wet race would show a confident-looking loss.
- **What-if inputs are whole numbers** (tenths of a second, thousandths of wear). Decimals such as 23.4 aren't exact, so a filter on them can miss.
- **A call needs wear outside the whole break-even range.** Inside it, normal variation between pit stops decides the answer, so the model says "Too close to call".
- **`Track record of this band` ignores the race on screen** on purpose. One race holds too few calls to judge a band by.

## DAX validation

`tools/dax_check.py` works out each figure again in pandas from the **gold** tables, then compares it with what the model returns. It skips the business layer on purpose: checking the model against the tables it was loaded from would hide a mistake shared by both. It runs the app's own query files, so it tests what users see.

**Result, 28 December 2026: 66 of 66 checks passed, 13,019 values compared.** They cover totals and one row per race, every lap of three races (one of them wet), chance bands, break-even for every season, twelve what-ifs, and the trust figures.

It was run again after the safety car wording fix and a full data refresh at 23:19 the same day: 66 of 66 again, and no headline figure changed.

On 29 December nine checks were added for the Drivers tab: **75 of 75 passed, 13,205 values compared.** One more was added for the decision review: **76 of 76, 13,298 values.** The Teams tab added 30: seven for each of four seasons, and two over all seasons. **106 of 106, 14,638 values.** Its first run stopped on a fault in the check script itself, where two tables both held the team name. No figure in the model was wrong. Before the race added six more: **112 of 112, 15,162 values.**

The first run found two faults. Both are fixed, and each now has a test that runs without Power BI:

| Fault | Effect | Fix |
| --- | --- | --- |
| `Net gain` checked for missing wear but not for missing laps | With no race selected it showed a loss of 23.3 seconds instead of blank | Check both inputs |
| The table name `Refresh` is a DAX keyword and was not in quotes | Two measures failed, and the whole data status query came back empty. The service reports this as a success with no rows | Quote the name. The script now stops on an error hidden inside a success |

The check script had a fault too. It treated "blank equals blank" as a mismatch, so its second run reported a failure that was not real.

## Query performance

The script asks each question in two ways that should give the same answer. Every run asks about a different race, so the service can't reply from its cache, and the order alternates.

**Result, 28 December 2026.** Milliseconds, 20 runs each, measured from a notebook. An empty query takes 93, which is travel time.

| Question | Chosen way | Alternative | Chosen, 90th percentile | Alternative, 90th percentile | Same answer |
| --- | --- | --- | --- | --- | --- |
| Race desk: group in the engine, or loop over rows | 102 | 122 | 122 | 384 | Yes |
| Track record: read once, or on every row | 90 | 106 | 104 | 165 | Not compared; the two differ in shape |
| Rule check: one scan, or one filter per race | 91 | 96 | 110 | 126 | Yes |
| Tyre changes: sum a 0/1 column, or filter the table | 89 | 86 | 104 | 108 | Yes |

**What this shows.** Travel time dominates. On 104,280 laps the typical gain from a better query is 20 milliseconds at most, and nobody would notice it. The clearest benefit is fewer slow outliers on the race desk. Summing a 0/1 column was not faster. These habits matter more on larger models, and this test does not prove how much.

The first 11 app queries have a median of 90 to 133 milliseconds. The slowest single run took 381. The four added since were timed on 29 December, ten runs each: driver cards 155 (slowest run 776), decision review 122, teams 127, team races 125. Before the race added three, five runs each: 97 to 158. All but driver cards repeat the same few questions, so some of those runs may have come from the service's cache.

The service allows 120 queries a minute per user. An earlier run went over that and was slowed down, so the script now leaves a gap between timed queries.

### Rules the queries follow

- Group with `SUMMARIZECOLUMNS`, which lets the engine group while it scans. `ADDCOLUMNS` over a `CROSSJOIN` works out combinations that don't exist and then throws them away.
- Load a whole race once and move through its laps in the browser. That replaces up to 78 queries with one.
- Keep a per-row query free of figures that don't change by row. The band's track record is read once.
- Read only the columns the model uses. `Table.SelectColumns` in each partition stops a new upstream column from growing the model.
- Switch off the Excel hierarchy on number columns nobody groups by. It would take memory for no benefit.

## App

- **Queries live in files** (`app/queries/*.dax`), shared by the app and the DAX check.
- **Nothing typed becomes DAX.** Only whole numbers are put into a query, and anything else is refused.
- **The app doesn't calculate.** If the app and a Power BI report ever disagree, the cause is a filter, not a second formula.
- **Saved decisions keep the figures as they were.** A decision should be judged on what the person could see. Each user can read only their own, enforced by the database.
- **The app's agreement isn't the default choice** on the decision form, so a saved choice is a real one.

## Changing the model

1. Edit `semantic-model/measures.py` or `tables.py`.
2. Run `python scripts/build_semantic_model.py`, then `python scripts/build_setup_notebook.py`.
3. Run the tests.
4. In Fabric, run the setup notebook, `tools/deploy_model.py`, then `tools/dax_check.py`.

The model reads the lakehouse through a connection named `f1-lake-sql`. If a data load fails, sign in to that connection again first.

Never edit the model in Power BI. The next deployment would overwrite the change.
