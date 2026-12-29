# Race replay: a real-time feed from past data

**State: written and tested outside Fabric. No Fabric item exists yet, and nothing has streamed.** Until it has, don't describe this project as real-time.

One past race's car readings are sent again at their original pace, or faster. Every event carries `is_replay = true`. Live OpenF1 data needs a paid subscription, so it isn't used.

```mermaid
flowchart LR
  A["OpenF1 history<br/>saved once in f1_lake"] --> B["Sender<br/>Kafka protocol"]
  B --> C["f1_replay<br/>Eventstream"]
  C -->|direct ingestion| D["telemetry_raw<br/>every row, repeats included"]
  D --> E["telemetry_clean<br/>one row per reading"]
  E --> F["feed_health, feed_delay,<br/>speed_trace"]
  F --> G["Checked against Python<br/>and the planted faults"]
```

## How the feed is proved

A check that has never seen a fault proves nothing, so the sender plants faults and records them. All values are assumptions, set under `replay` in `config/settings.json`.

| Fault | Planted | The check must report |
| --- | --- | --- |
| Lost reading | 0.2% of events | A gap in that car's numbering |
| Late reading | 0.5%, 6 seconds late | Late, but still counted once |
| Repeat | 1%, 2 seconds later | A repeat, and the first copy kept |
| Silent car | One car for 45 seconds of race time | The car's number and the length of the silence |

A run passes only if every planted fault is counted exactly, and if the database and Python give the same figures for every car. Results go to `ops_replay_run`.

A long natural gap in one car's data could be mistaken for the planted silence. The run would then fail that check, and the gap should be looked at by hand.

## Volume, honestly

Estimates, before any run: about 3.7 readings a second per car, so about 75 a second for the field. That is not high volume. Runs at 10 and 50 times speed, about 750 and 3,700 a second, test the same path harder. Report what was measured, including how far the sender fell behind.

## Choices

- **Kafka protocol:** an existing producer could be pointed at the same address without new code.
- **Direct ingestion:** no processing step runs in the Eventstream, which keeps capacity use low. Cleaning happens in the database, where the raw rows can still be checked.
- **Raw rows are kept as they arrived.** Removing repeats on arrival would hide a faulty feed.
- **The car number is the message key**, so one car's readings stay in order.
- **The sending key** is fetched for each run, stays in memory and is never printed or saved.
- **Storage** is kept for 30 days.

## Run it

1. Run `tools/deploy_replay.py`. It lists three items, `f1_realtime`, `f1_telemetry` and `f1_replay`, and creates nothing.
2. Set `CREATE = True` and run it again.
3. Set `SPEED` and `RACE_MINUTES`, then run `tools/run_replay.py`.
4. Stop the notebook session when finished.
