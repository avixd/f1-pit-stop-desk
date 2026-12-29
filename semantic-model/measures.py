"""Every measure in the model, in dependency order. This is the only place a business figure is defined.

HOW THE MEASURES BRANCH
Each measure sits on one of three layers and may only build on the layers below it:

  1 Base      reads columns. One aggregation, no opinion. Names say what is counted.
  2 Derived   reads measures only. Ratios, differences and what-if inputs.
  3 Decision  reads measures only. Turns numbers into a call a strategist can act on.

Why bother:
- A rule changes in one place. If "pit loss" is ever redefined, break-even wear, the net gain and the
  call all follow, because none of them touches the column.
- A wrong figure can be traced by walking down the branch, not by re-reading every formula.
- tests/test_semantic_model.py enforces the layers, so the structure can't quietly decay.

Comments inside the DAX explain why, not what, and travel with the measure into Power BI.
Fields: name, topic, layer, format, description, DAX.
"""
SECONDS, RATE, PERCENT, WHOLE = "0.0", "0.000", "0.0%", "#,0"
BASE, DERIVED, DECISION = "1 Base", "2 Derived", "3 Decision"
RACES, STOP, EXTRA, TYRES, TRUST = "Race facts", "Stop chance", "One more stop", "Tyres", "Trust"
DAY, PLAN = "Race day", "Before the race"

MEASURES = [
# ---------------------------------------------------------------- Race facts
("Races", RACES, BASE, WHOLE, "Races in the current selection", """
COUNTROWS ( Race )
"""),
("Driver laps", RACES, BASE, WHOLE, "Laps driven, counting each driver separately", """
COUNTROWS ( Lap )
"""),
("Tyre changes", RACES, BASE, WHOLE, "Tyre changes made", """
// Stop is stored as 0 or 1, so this is a plain column scan.
// COUNTROWS ( FILTER ( Lap, ... ) ) gives the same number but builds a table first.
SUM ( Lap[Stop] )
"""),
("Average lap time", RACES, BASE, "0.000", "Average lap time in seconds, all laps", """
AVERAGE ( Lap[Lap time (s)] )
"""),

# ---------------------------------------------------------------- Race day
("Starts", DAY, BASE, WHOLE, "Race starts, counting each driver separately", """
SUM ( 'Race result'[Started] )
"""),
("Finishes", DAY, BASE, WHOLE, "Starts that ended in a classified finish", """
SUM ( 'Race result'[Finished] )
"""),
("Average finish", DAY, BASE, SECONDS, "Average finishing position. Retirements are left out", """
AVERAGE ( 'Race result'[Finish] )
"""),
("Average position after lap 1", DAY, BASE, SECONDS, "Average position at the start of lap 2", """
AVERAGE ( 'Race result'[Position after lap 1] )
"""),
("Average usual finish", DAY, BASE, SECONDS, "Average finish of all drivers who held the same positions after lap 1", """
AVERAGE ( 'Race result'[Usual finish] )
"""),
("Places gained a race", DAY, BASE, "+0.0;-0.0;0.0", "Places gained against the usual finish from the same position. Above zero is better", """
// Averages the row values, not [Average usual finish] less [Average finish]: a finisher whose lap 1
// position is unknown has no yardstick, and would sit in one average but not the other.
AVERAGE ( 'Race result'[Places gained] )
"""),
("Results compared", DAY, BASE, WHOLE, "Finishes that have a usual finish to compare with", """
COUNT ( 'Race result'[Places gained] )
"""),
("Spread of places gained", DAY, BASE, "0.00", "Standard deviation of places gained. A building block for the margin", """
STDEV.S ( 'Race result'[Places gained] )
"""),
("Stops by finishers", DAY, BASE, WHOLE, "Tyre changes by drivers who were classified as finished", """
CALCULATE ( SUM ( Lap[Stop] ), KEEPFILTERS ( Driver[Result] = "Finished" ) )
"""),
("Stops under a safety car", DAY, BASE, WHOLE, "Tyre changes made on a lap run under a safety car, virtual safety car or red flag", """
CALCULATE ( SUM ( Lap[Stop] ), KEEPFILTERS ( Lap[Safety car] = TRUE () ) )
"""),
("Finish rate", DAY, DERIVED, PERCENT, "Share of starts that ended in a classified finish", """
DIVIDE ( [Finishes], [Starts] )
"""),
("Stops per finish", DAY, DERIVED, SECONDS, "Average tyre changes by drivers who finished", """
// Finishers only. A driver who retires on lap 5 made no stops, which says nothing about the plan.
DIVIDE ( [Stops by finishers], [Finishes] )
"""),
("Share of stops under a safety car", DAY, DERIVED, PERCENT, "Share of tyre changes made when a stop costs less, under a safety car or red flag", """
// Zero is a real answer here, so a team that made stops but none under a safety car shows 0%, not blank.
IF ( [Tyre changes] > 0, DIVIDE ( [Stops under a safety car] + 0, [Tyre changes] ) )
"""),
("Margin of places gained", DAY, DERIVED, "0.0", "How far the average could be off by chance, about 95% of the time", """
// Two standard errors. Below ten results the spread itself is too uncertain to use, so no margin is given.
IF ( [Results compared] >= 10, 2 * DIVIDE ( [Spread of places gained], SQRT ( [Results compared] ) ) )
"""),
("Places gained low", DAY, DERIVED, "+0.0;-0.0;0.0", "Low end of the likely range of places gained", """
IF ( NOT ISBLANK ( [Margin of places gained] ), [Places gained a race] - [Margin of places gained] )
"""),
("Places gained high", DAY, DERIVED, "+0.0;-0.0;0.0", "High end of the likely range of places gained", """
IF ( NOT ISBLANK ( [Margin of places gained] ), [Places gained a race] + [Margin of places gained] )
"""),
("Race day: call", DAY, DECISION, None, "Gains places, Loses places, No clear difference, or Too few results", """
// The same principle as the pit-stop call: speak only when the whole range is on one side of zero.
SWITCH (
    TRUE (),
    ISBLANK ( [Starts] ), BLANK (),
    ISBLANK ( [Margin of places gained] ), "Too few results",
    [Places gained low] > 0, "Gains places",
    [Places gained high] < 0, "Loses places",
    "No clear difference"
)
"""),

# ---------------------------------------------------------------- Stop chance
("Calls made", STOP, BASE, WHOLE, "Driver laps that have a stop chance. Training seasons have none", """
// COUNT skips blanks, so seasons used for training never dilute a rate below.
COUNT ( Lap[Stop chance] )
"""),
("Average stop chance", STOP, BASE, PERCENT, "ESTIMATE. Average chance of a tyre change within three laps", """
// For one driver on one lap this is simply that driver's chance.
AVERAGE ( Lap[Stop chance] )
"""),
("Stops that followed", STOP, BASE, WHOLE, "Calls that were followed by a tyre change within three laps", """
SUM ( Lap[Stopped soon] )
"""),
("Actual stop rate", STOP, DERIVED, PERCENT, "Share of calls that were followed by a tyre change within three laps", """
// Total over total, never an average of rates: a race with more laps must count for more.
DIVIDE ( [Stops that followed], [Calls made] )
"""),
("Chance minus actual", STOP, DERIVED, "+0.0%;-0.0%;0.0%", "Average chance less the actual rate. Above zero means the chances ran high", """
// Blank, not zero, when nothing was called: "no evidence" must not look like "perfect".
IF ( [Calls made] > 0, [Average stop chance] - [Actual stop rate] )
"""),
("Track record of this band", STOP, DECISION, PERCENT, "How often drivers really stopped when given a chance in the same band, all scored races", """
// Answers "how far should I trust this chance?" for the row on screen.
// The user's race, driver and tyre filters are dropped on purpose. A single race holds too few
// calls to judge a band by.
VAR Band = SELECTEDVALUE ( Lap[Band key] )
RETURN
    IF (
        NOT ISBLANK ( Band ),
        CALCULATE ( [Actual stop rate], REMOVEFILTERS (), 'Chance band'[Band key] = Band )
    )
"""),

# ---------------------------------------------------------------- One more stop
("Pit loss (s)", EXTRA, BASE, SECONDS, "Seconds lost per stop at this circuit, median", """
// Break-even has one row for a second stop and one for a third, with the same pit loss on both.
// AVERAGE is right whether one or both are selected; SUM would double it.
AVERAGE ( 'Break-even'[Pit loss] )
"""),
("Pit loss low (s)", EXTRA, BASE, SECONDS, "Seconds lost per stop, lower quartile", """
AVERAGE ( 'Break-even'[Pit loss low] )
"""),
("Pit loss high (s)", EXTRA, BASE, SECONDS, "Seconds lost per stop, upper quartile", """
AVERAGE ( 'Break-even'[Pit loss high] )
"""),
("Measured wear", EXTRA, BASE, RATE, "Wear measured in the race, in seconds per lap of tyre age. Blank for wet races", """
AVERAGE ( 'Break-even'[Measured wear] )
"""),
("Typical stops", EXTRA, BASE, SECONDS, "Median tyre changes by drivers who finished the race", """
AVERAGE ( 'Break-even'[Typical stops] )
"""),
("Tyre-age laps saved", EXTRA, BASE, WHOLE, "Laps of tyre age removed from the race by one more stop", """
// The saving is different for a second and a third stop, so exactly one row may count.
// Going from one stop to two is the usual question, so that is the default.
VAR FromStops = SELECTEDVALUE ( 'Break-even'[From stops], 1 )
RETURN
    IF (
        HASONEVALUE ( Race[Race key] ),
        CALCULATE ( SUM ( 'Break-even'[Tyre-age laps saved] ), 'Break-even'[From stops] = FromStops )
    )
"""),
("Pit loss used (s)", EXTRA, DERIVED, SECONDS, "The pit loss the user entered, otherwise the circuit's median", """
// The one switch between fact and what-if for pit loss. Everything downstream reads this measure,
// so no other formula needs to know that a what-if exists.
COALESCE ( [What-if pit loss (s)], [Pit loss (s)] )
"""),
("What-if pit loss (s)", EXTRA, BASE, SECONDS, "The pit loss the user entered. Blank if none", """
// The input is kept in whole tenths. Decimals such as 23.4 aren't exact in binary, so a filter
// on them can miss.
DIVIDE ( SELECTEDVALUE ( 'What-if pit loss'[Tenths] ), 10 )
"""),
("What-if wear", EXTRA, BASE, RATE, "The tyre wear the user entered. Blank if none", """
// Whole thousandths, for the same reason as the pit loss.
DIVIDE ( SELECTEDVALUE ( 'What-if wear'[Thousandths] ), 1000 )
"""),
("Wear used", EXTRA, DERIVED, RATE, "The wear the user entered, otherwise the wear measured in the race", """
COALESCE ( [What-if wear], [Measured wear] )
"""),
("Break-even wear", EXTRA, DERIVED, RATE, "ESTIMATE. Tyre wear at which one more stop pays for itself, in seconds per lap of tyre age", """
// Cost of the stop divided by the old-tyre laps it removes.
// Blank for several races at once: an average break-even describes no race anyone can drive.
DIVIDE ( [Pit loss used (s)], [Tyre-age laps saved] )
"""),
("Break-even wear low", EXTRA, DERIVED, RATE, "ESTIMATE. Break-even wear if stops go as well as the best quarter", """
// Keeps the circuit's own spread around whatever pit loss is in use, including a what-if.
DIVIDE ( [Pit loss used (s)] - ( [Pit loss (s)] - [Pit loss low (s)] ), [Tyre-age laps saved] )
"""),
("Break-even wear high", EXTRA, DERIVED, RATE, "ESTIMATE. Break-even wear if stops go as badly as the worst quarter", """
DIVIDE ( [Pit loss used (s)] + ( [Pit loss high (s)] - [Pit loss (s)] ), [Tyre-age laps saved] )
"""),
("Net gain of one more stop (s)", EXTRA, DERIVED, "+0.0;-0.0;0.0", "ESTIMATE. Seconds gained over the race by one more stop. Below zero is a loss", """
// Without a wear figure there is no estimate. Blank wear would otherwise count as zero wear
// and report the whole pit loss as a confident-looking loss. Blank laps saved (no single race
// selected) would do the same.
IF (
    NOT ISBLANK ( [Wear used] ) && NOT ISBLANK ( [Tyre-age laps saved] ),
    [Wear used] * [Tyre-age laps saved] - [Pit loss used (s)]
)
"""),
("One more stop: call", EXTRA, DECISION, None, "Pays off, Does not pay off, Too close to call, or No dry wear measured", """
// The range matters more than the midpoint. A call is made only when wear is outside the whole
// break-even range; anything inside it is within normal pit-stop variation.
VAR Wear = [Wear used]
VAR Low = [Break-even wear low]
VAR High = [Break-even wear high]
RETURN
    SWITCH (
        TRUE (),
        ISBLANK ( Low ), BLANK (),                       // no single race selected
        ISBLANK ( Wear ), "No dry wear measured",
        Wear > High, "Pays off",
        Wear < Low, "Does not pay off",
        "Too close to call"
    )
"""),
("Dry races compared", EXTRA, BASE, WHOLE, "Races with a dry wear figure, used to check the break-even rule", """
// KEEPFILTERS: narrow the user's selection, never replace it.
CALCULATE (
    COUNTROWS ( 'Break-even' ),
    KEEPFILTERS ( 'Break-even'[From stops] = 1 ),
    KEEPFILTERS ( NOT ISBLANK ( 'Break-even'[Measured wear] ) )
)
"""),
("Races where the rule agreed", EXTRA, BASE, WHOLE, "Dry races where break-even and the typical number of stops pointed the same way", """
// Works on columns, although a per-race loop over [Break-even wear] would read more naturally.
// That loop re-filters the model once per race; this reads each row once. The two are compared in
// tools/dax_check.py. It also ignores what-ifs on purpose: history should be judged on facts.
SUMX (
    CALCULATETABLE (
        'Break-even',
        KEEPFILTERS ( 'Break-even'[From stops] = 1 ),
        KEEPFILTERS ( NOT ISBLANK ( 'Break-even'[Measured wear] ) )
    ),
    VAR RuleSaysTwo = 'Break-even'[Measured wear] * 'Break-even'[Tyre-age laps saved] > 'Break-even'[Pit loss]
    VAR DriversMadeTwo = 'Break-even'[Typical stops] >= 2
    RETURN IF ( RuleSaysTwo = DriversMadeTwo, 1, 0 )
)
"""),
("Dry races with two or more stops", EXTRA, BASE, WHOLE, "Dry races where the typical driver stopped at least twice", """
CALCULATE (
    COUNTROWS ( 'Break-even' ),
    KEEPFILTERS ( 'Break-even'[From stops] = 1 ),
    KEEPFILTERS ( NOT ISBLANK ( 'Break-even'[Measured wear] ) ),
    KEEPFILTERS ( 'Break-even'[Typical stops] >= 2 )
)
"""),
("Rule agreement", EXTRA, DERIVED, PERCENT, "Share of dry races where the break-even rule matched the typical number of stops", """
DIVIDE ( [Races where the rule agreed], [Dry races compared] )
"""),
("Agreement by always guessing", EXTRA, DERIVED, PERCENT, "Best share possible by giving every race the same answer", """
// A rule is only worth showing beside what a constant guess would score.
VAR ShareOfTwo = DIVIDE ( [Dry races with two or more stops], [Dry races compared] )
RETURN IF ( NOT ISBLANK ( ShareOfTwo ), MAX ( ShareOfTwo, 1 - ShareOfTwo ) )
"""),

# ---------------------------------------------------------------- Before the race
("Races with a safety car", PLAN, BASE, WHOLE, "Races that had a safety car, virtual safety car or red flag", """
// + 0, because a circuit that never had one should read 0, not blank. The filter keeps the user's selection.
IF ( NOT ISEMPTY ( Race ), CALCULATE ( COUNTROWS ( Race ), KEEPFILTERS ( Race[Had safety car] = TRUE () ) ) + 0 )
"""),
("Wear at the last visit", PLAN, BASE, RATE, "Wear measured at the previous race here. Blank unless both races were dry", """
AVERAGE ( 'Break-even'[Wear last visit] )
"""),
("Dry visits compared", PLAN, BASE, WHOLE, "Dry races whose previous race at the same circuit was dry too", """
CALCULATE ( COUNT ( 'Break-even'[Stops last visit] ), KEEPFILTERS ( 'Break-even'[From stops] = 1 ) )
"""),
("Right using last-visit wear", PLAN, BASE, WHOLE, "Dry visits where the previous visit's wear pointed to the number of stops drivers then made", """
// The same test as [Races where the rule agreed], with one change that matters: the wear is the previous
// visit's. That is known before the race, so this scores a forecast and the other scores hindsight.
SUMX (
    CALCULATETABLE (
        'Break-even',
        KEEPFILTERS ( 'Break-even'[From stops] = 1 ),
        KEEPFILTERS ( NOT ISBLANK ( 'Break-even'[Stops last visit] ) )
    ),
    VAR RuleSaysTwo = 'Break-even'[Wear last visit] * 'Break-even'[Tyre-age laps saved] > 'Break-even'[Pit loss]
    VAR DriversMadeTwo = 'Break-even'[Typical stops] >= 2
    RETURN IF ( RuleSaysTwo = DriversMadeTwo, 1, 0 )
)
"""),
("Right by repeating last-visit stops", PLAN, BASE, WHOLE, "Dry visits where drivers again made one stop, or again made two or more", """
SUMX (
    CALCULATETABLE (
        'Break-even',
        KEEPFILTERS ( 'Break-even'[From stops] = 1 ),
        KEEPFILTERS ( NOT ISBLANK ( 'Break-even'[Stops last visit] ) )
    ),
    VAR TwoBefore = 'Break-even'[Stops last visit] >= 2
    VAR TwoNow = 'Break-even'[Typical stops] >= 2
    RETURN IF ( TwoBefore = TwoNow, 1, 0 )
)
"""),
("Compared visits with two or more stops", PLAN, BASE, WHOLE, "Dry visits compared where the typical driver stopped at least twice", """
CALCULATE (
    COUNT ( 'Break-even'[Stops last visit] ),
    KEEPFILTERS ( 'Break-even'[From stops] = 1 ),
    KEEPFILTERS ( 'Break-even'[Typical stops] >= 2 )
)
"""),
("Return visits", PLAN, BASE, WHOLE, "Races at a circuit that was visited before, wet or dry", """
COUNT ( Race[Safety car last visit] )
"""),
("Return visits with a safety car", PLAN, BASE, WHOLE, "Return visits that had a safety car", """
CALCULATE ( COUNT ( Race[Safety car last visit] ), KEEPFILTERS ( Race[Had safety car] = TRUE () ) )
"""),
("Return visits like the last one", PLAN, BASE, WHOLE, "Return visits that matched the previous visit on having a safety car or not", """
SUMX (
    CALCULATETABLE ( Race, KEEPFILTERS ( NOT ISBLANK ( Race[Safety car last visit] ) ) ),
    IF ( Race[Had safety car] = ( Race[Safety car last visit] = 1 ), 1, 0 )
)
"""),
("Forecast from last-visit wear", PLAN, DERIVED, PERCENT, "Share of dry visits where the previous visit's wear gave the right number of stops", """
DIVIDE ( [Right using last-visit wear], [Dry visits compared] )
"""),
("Forecast from last-visit stops", PLAN, DERIVED, PERCENT, "Share of dry visits where repeating the previous visit's stops was right", """
DIVIDE ( [Right by repeating last-visit stops], [Dry visits compared] )
"""),
("Forecast by always guessing", PLAN, DERIVED, PERCENT, "Best share possible by giving every dry visit the same number of stops", """
VAR ShareOfTwo = DIVIDE ( [Compared visits with two or more stops], [Dry visits compared] )
RETURN IF ( NOT ISBLANK ( ShareOfTwo ), MAX ( ShareOfTwo, 1 - ShareOfTwo ) )
"""),
("Safety car forecast from last visit", PLAN, DERIVED, PERCENT, "Share of return visits where the safety car did the same as last time", """
DIVIDE ( [Return visits like the last one], [Return visits] )
"""),
("Safety car forecast by always guessing", PLAN, DERIVED, PERCENT, "Best share possible by giving every return visit the same answer", """
VAR ShareWith = DIVIDE ( [Return visits with a safety car], [Return visits] )
RETURN IF ( NOT ISBLANK ( ShareWith ), MAX ( ShareWith, 1 - ShareWith ) )
"""),
("Before the race: expected stops", PLAN, DECISION, None, "One, or Two or more, going by the previous visit's wear. Blank without two dry races", """
// Uses the midpoint, not the range, because it is there to be scored: every race needs an answer.
// The plan for the next visit uses [One more stop: call], which may say it is too close.
SWITCH (
    TRUE (),
    ISBLANK ( [Break-even wear] ) || ISBLANK ( [Wear at the last visit] ), BLANK (),
    [Wear at the last visit] > [Break-even wear], "Two or more",
    "One"
)
"""),

# ---------------------------------------------------------------- Tyres
("Fresh pace against medium (s)", TYRES, BASE, "+0.000;-0.000;0.000", "Seconds a lap against a fresh medium tyre. Below zero is faster", """
// One tyre at a time. The figures are differences from medium, so averaging them means nothing.
SELECTEDVALUE ( Tyre[Fresh pace] )
"""),
("Average wear by tyre", TYRES, BASE, RATE, "Seconds lost per lap of tyre age, all races", """
SELECTEDVALUE ( Tyre[Wear per lap] )
"""),
("Expected wear (s)", TYRES, BASE, RATE, "ESTIMATE. Seconds lost on a lap to tyre wear, at the race's track temperature", """
AVERAGE ( 'Expected wear'[Expected wear] )
"""),

# ---------------------------------------------------------------- Trust
("Laps scored for wear", TRUST, BASE, WHOLE, "Laps behind the wear error", """
SUM ( 'Wear error'[Laps scored] )
"""),
("Total wear error (s)", TRUST, BASE, SECONDS, "Error times laps. A building block for the average, not for display", """
SUMX ( 'Wear error', 'Wear error'[Error] * 'Wear error'[Laps scored] )
"""),
("Wear error (s)", TRUST, DERIVED, RATE, "Average error of the wear estimate, weighted by laps", """
// The table holds an average per race. Averaging those would let a rain-shortened race with
// 60 usable laps weigh as much as one with 900.
DIVIDE ( [Total wear error (s)], [Laps scored for wear] )
"""),
("Model error", TRUST, BASE, "0.0000", "Error of the machine learning model, for one model and season", """
// Seconds for one model and log loss for the other, so a blend of rows would mean nothing.
IF ( HASONEVALUE ( 'Model check'[Check key] ), SUM ( 'Model check'[Model error] ) )
"""),
("Best simple rule error", TRUST, BASE, "0.0000", "Error of the best simple rule, for one model and season", """
IF ( HASONEVALUE ( 'Model check'[Check key] ), SUM ( 'Model check'[Simple rule error] ) )
"""),
("Improvement over simple rule", TRUST, DERIVED, "+0.0%;-0.0%;0.0%", "How far machine learning beats the best simple rule. Below zero means it lost", """
// Worked out again from the two errors, so it can't disagree with the numbers shown beside it.
IF ( NOT ISBLANK ( [Best simple rule error] ), 1 - DIVIDE ( [Model error], [Best simple rule error] ) )
"""),
("Checks run", TRUST, BASE, WHOLE, "Data quality checks in the latest run", """
COUNTROWS ( 'Data check' )
"""),
("Checks failed", TRUST, BASE, WHOLE, "Data quality checks that didn't pass", """
SUM ( 'Data check'[Failed] )
"""),
("Serious checks failed", TRUST, BASE, WHOLE, "Failed checks of the kind that stops the pipeline. Should always be zero", """
CALCULATE ( SUM ( 'Data check'[Failed] ), KEEPFILTERS ( 'Data check'[Severity] = "error" ) )
"""),
("Last race loaded", TRUST, BASE, "d mmm yyyy", "Date of the latest race in the data", """
// REFRESH is a DAX keyword, so this table name must stay in quotes.
MAX ( 'Refresh'[Last race] )
"""),
("Days since last check for new races", TRUST, BASE, WHOLE, "Days since the source was last checked", """
// UTCNOW, because the source times are stored in UTC.
DATEDIFF ( MAX ( 'Refresh'[Source checked at] ), UTCNOW (), DAY )
"""),
("Data status", TRUST, DECISION, None, "Whether the data is fit to use, in words", """
SWITCH (
    TRUE (),
    ISBLANK ( [Checks run] ), "No checks recorded",
    [Serious checks failed] > 0, "Do not use: a serious check failed",
    [Checks failed] > 0, "Usable, with warnings",
    "All checks passed"
)
"""),
]
MEASURES = [(n, t, l, f, d, x.strip("\n")) for n, t, l, f, d, x in MEASURES]
