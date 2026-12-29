# Model card

Two models were built and tested the same way. Neither reached its target, so the pipeline uses a simple rule for both.

| Model | Target on 2025 | Result on 2025 | Result on 2026 | Rule in use |
|---|---|---|---|---|
| Tyre wear | 10% lower error than the best simple rule | 3% worse | 4% worse | `steady_rate` |
| Stop within three laps | 10% lower log loss than the best simple rule | 5.1% better | 3.6% better | `logistic` |

**Correction, 28 December 2026:** a "medical car deployed" message had been read as a safety car in one race, Melbourne 2026. The data is corrected. The models weren't retrained, because they learn from 2023 and 2024 only. The 2026 results below were measured before the correction, so they may move slightly.

# Tyre wear

- **Predicts:** seconds lost per lap against laps 2 to 4 of the same stint, after adding back the race-long gain from fuel burn and track grip.
- **Trained on:** 2023 and 2024. Design choices were made by training on 2023 and scoring on 2024 only (`tools/design_trial.py`).
- **Pass mark:** 10% lower mean absolute error on 2025 than the best of five simple rules, chosen with hindsight. 2026 is reported whatever it shows.
- **Excluded laps:** pit in and out laps, safety car, red flag, rain, and laps slower than 1.05 times the driver's median.
- **Status: the machine learning model failed.** Scoring uses the simple `steady_rate` rule. The strategy output isn't reliable enough to give advice.

## Results on real data, second round, 28 December 2026

Mean absolute error in seconds; lower is better. Model version 2.

| Season | Laps | Constant | One line | Tyre rate | Tyre and circuit rate | Steady rate | LightGBM |
|---|---|---|---|---|---|---|---|
| 2025 | 15,289 | 0.663 | 0.614 | **0.605** | 0.699 | 0.614 | 0.626 |
| 2026 | 12,753 | 0.709 | **0.705** | 0.738 | 0.756 | 0.726 | 0.732 |

- LightGBM is 3% worse than the best simple rule on 2025 and 4% worse on 2026.
- Early stopping kept 2 trees. Beyond a basic wear rate, little carries over from one season to the next.
- Comparing drivers on the same lap did help. It cut the best rule's 2024 error from 0.683 to 0.568 seconds.
- Errors aren't comparable with round one, because the wear target is now measured more precisely.

**Strategy check on seasons not used for tuning:**

| Drives | Scored | Actual stops | Recommended stops | Same number | "Change plan" |
|---|---|---|---|---|---|
| 2025, no safety car | 83 | 1.16 | 1.83 | 33% | 41% |
| 2025, safety car or red flag | 206 | 1.84 | 1.71 | 69% | 59% |
| 2026, safety car or red flag | 218 | 1.98 | 1.56 | 37% | 66% |

In 2025 races without a safety car, recommended stops are 0.67 above the real number. The limit is 0.5, so this fails. The wear multiplier fitted on 2023 and 2024 (1.5) doesn't carry over.

**What does hold up**

- Starting a lap within 1 second of the car ahead cost 0.33 s in 2023 and 0.36 s in 2024. From 1 to 2 seconds behind, it cost 0.13 s and 0.18 s.
- Average wear is 0.055 to 0.064 s a lap (standard error 0.004 to 0.005).
- Podiums for Monza and Silverstone 2025 match the published results.

### Round one, for the record

The first model scored 15.7% better than a rate per tyre and circuit on 2025, and passed the original mark. That opponent was weak: a single rate per tyre did as well as the model. The mark was then made harder, not easier. Round one also recommended one stop for every drive, and ignored the tyre limits at Lusail and the two-stop rule at Monaco in 2025.

## Assumptions to check

All values are in `config/settings.json`.

| Assumption | Value | Why it matters |
|---|---|---|
| Race-long gain margin | 0.5 seconds over a race | Sets the width of the gain range |
| Fuel fallback | 110 kg to 2025, 75 kg in 2026, at 0.03 seconds per kg | Used only if a season has fewer than 8 usable races |
| Longest stint | 95th percentile seen, per tyre | Stops the search extrapolating |
| Wear multiplier | Fitted on 2023 and 2024 stop counts | Assumes teams are right on average, so it can't show that a whole field was wrong |
| Wear margin | 20% either way | Widens the gain range for wear uncertainty |
| Same tyre name, same tyre | SOFT means the same at every race | It doesn't: the supplier picks different rubber for each circuit, so pace is an average |

## How tyre pace and wear are separated

Drivers are compared on the same lap of the same race. Fuel load and track condition are then shared, so what differs is the tyre, its age and the driver, and the driver's average is removed too. This gives tyre pace, wear and the race-long gain for each season without assuming a fuel effect. Standard errors come from leaving out one race at a time.

An earlier version compared a driver's own stints using an assumed fuel effect. On real 2023 data it found soft, medium and hard almost equally fast when new, so it was replaced.

Close traffic and effects shared by the whole field on a lap are measured and removed too.

**Remaining bias:** teams choose tyres to suit their situation, and stop before a tyre fails, so heavy wear is rarely seen.

## How the plan search works

1. Apply the race's rules, such as tyre-set limits.
2. Scale predicted wear so that average stop counts match real ones in the 2023 and 2024 races without a safety car.
3. Find the fastest legal one-stop or two-stop plan.
4. Price the actual and recommended plans under 27 combinations of race-long gain, pit loss and wear. The lowest and highest gains form the range.

This search is evidence only. It failed its stop-count check, so the app shows no recommended plan.

`06_sensitivity` retrains the model with one assumption changed at a time. Run it after any model change and record the results here.

**Results, 29 December 2026** (2025 races, trained on 2023 and 2024):

| Assumption | Model error, s | Against the best simple rule | Average recommended stops (actual 1.64) |
| --- | --- | --- | --- |
| As configured | 0.626 | 3.5% worse | 1.75 |
| Fuel gain assumed, not measured | 0.768 | 3.4% worse | 1.76 |
| Gain half a second less | 0.629 | 3.2% worse | 1.69 |
| Gain half a second more | 0.623 | 3.8% worse | 1.79 |
| Reference laps 3 to 6 | 0.559 | 6.4% worse | 1.72 |
| Slow-lap limit 1.07 | 0.629 | 2.9% worse | 1.75 |
| No same-lap adjustment | 0.781 | 3.5% worse | 1.76 |

The decision to use a simple rule doesn't depend on these assumptions: the model is worse than it in all seven. Errors in different rows measure slightly different targets, so compare each with its own simple rule, not with other rows.

## Limits

- `estimated_gain_s` compares two plans using the same model. It isn't time a team really lost.
- Overtaking, safety car timing, rivals' choices and the traffic a car rejoins into aren't modelled. Teams also stop before a tyre fails, so the data rarely shows heavy wear. Long stints, and so one-stop plans, probably look better than they are.
- Races with rain tyres or unfinished runs aren't scored.
- `race_had_neutral_laps` marks races where a safety car could explain the actual choice.

# Stop within three laps

- **Predicts:** the chance that a driver changes tyres at the end of any of the next three laps, for every driver and lap.
- **Trained on:** 2023 and 2024. Every input was known when the lap ended. Rivals' stops are matched by clock time, because a car behind finishes the same lap later. A test deletes all later data and checks that no input changes.
- **Target, set before any result was seen:** 10% lower log loss on 2025 than the best of five simple rules, chosen with hindsight.
- **Status: missed the target.** It is better than every simple rule on both unseen seasons, but by less than the target. The pipeline uses `logistic`, a formula based on tyre, tyre age, laps left, safety car and the two-tyre rule.

## Results on real data, 28 December 2026

| Season | Predictions | Followed by a stop | Best simple rule | Its log loss | LightGBM log loss | Its precision | LightGBM precision |
|---|---|---|---|---|---|---|---|
| 2025 | 23,111 | 8.5% | `logistic` | 0.2547 | 0.2417 | 0.25 | 0.30 |
| 2026 | 22,411 | 9.7% | `age_and_laps_left` | 0.2957 | 0.2850 | 0.19 | 0.28 |

Precision is average precision. Guessing would score the share followed by a stop.

**How well the chances in use (`logistic`) matched what happened**

| Chance given | 2025: average chance | 2025: stopped | 2026: average chance | 2026: stopped |
|---|---|---|---|---|
| Under 5% | 2.8% | 2.0% | 2.9% | 3.3% |
| 5 to 10% | 7.3% | 3.6% | 7.3% | 6.0% |
| 10 to 20% | 14.4% | 12.0% | 14.0% | 13.8% |
| 20 to 30% | 23.8% | 18.5% | 24.6% | 14.9% |
| 30 to 50% | 34.4% | 33.1% | 36.3% | 27.3% |

Chances from 20 to 30% ran high, most of all in 2026.

## How the design was chosen

Each of 2023 and 2024 was scored by a model trained on the other (`tools/pit_trial.py`). Track temperature and share of race done were dropped: they nearly identify each race, so the model memorised races. The average gain rose from 6.8% to 8.4%, and the design was then frozen in Git before 2025 and 2026 were scored.

## Limits

- A safety car triggers many stops, and nobody can see one coming.
- Drivers with an incomplete tyre record are left out.
- A tyre change under a red flag counts as a stop.

# Break-even wear

One more stop costs the pit loss and removes some laps on old tyres. Break-even wear is the first divided by the second. It is arithmetic, not a trained model.

**Check against real races:** 81 dry races, 2023 to 2026.

| Measured wear in that race | Races | Typical driver stopped at least twice |
|---|---|---|
| Above break-even for a second stop | 26 | 85% |
| Below it | 55 | 42% |

So it points the right way but doesn't settle the question. It agrees with the typical stop count in 54 of 81 races (67%). Always saying "two or more" would be right in 45 (56%).

- Wear is measured from the whole race, so this check uses hindsight. Before a race, the user has to assume a wear figure.
- It assumes equal stints, steady wear and one kind of tyre. It ignores safety cars and traffic.
- Measured wear is probably too low, because teams stop before a tyre fails.
- Measured wear is blank for races where anyone used wet-weather tyres, because a drying track hides wear.
