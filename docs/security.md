# Security

Last tested 28 December 2026. The app has no known way to leak data, but some risks remain. They are listed below.

## Scope

Two videos by Bas Dohmen set it:

1. [Data leakage](https://www.youtube.com/watch?v=bgGgQtLtLUs): an app written by AI sent staff records to an outside website. Fabric's outbound access protection doesn't cover Fabric Apps yet.
2. [Prompt injection](https://www.youtube.com/watch?v=F3wIWhgir2E): hidden instructions in customer text steered AI steps.

## Controls

| Risk | Control | Checked by |
| --- | --- | --- |
| Code sends data to another website | A Content Security Policy, added at build time, allows only the app and its own Microsoft backend | `tests/test_security.py`, `scripts/attack_lab.py`, `tools/live_security_check.py` |
| Someone has to trust that claim | The **Protection** tab runs a harmless leak test in the reader's own browser and shows the result | `app/src/lib/protection.ts`; tested with and without the rule |
| Server code sends data out, where that policy can't reach | There are no server functions or file storage | `tests/test_security.py` |
| Text steers an AI | No step gives text to an AI model | `tests/test_security.py` |
| Text runs as code | React shows it as plain text, and the browser refuses to turn text into markup (Trusted Types) | Tests, and a live save |
| Text hides instructions in characters nobody can see | Invisible characters are removed before a decision is saved | `app/src/lib/protection.test.ts` |
| Typed text becomes a query | Only whole numbers go into DAX | `app/src/lib/queries.test.ts` |
| A race message changes results | Safety car messages must match exact wording | `tests/test_security.py`; new wording is listed by the live check |
| A stranger opens the app or its data | Sign-in needed for pages, code, decisions and race data | Live check |
| A sign-in goes to another address | Only the live app's address is allowed | Tests, and a live look at the published settings |
| One person reads another's decisions | The database matches each row to the signed-in person | Published rule checked. **Not tested with a second person**, by the owner's choice |
| Secrets in the repository | None are needed | Scan of the files on every push, and of the full history once |

## Results

**Attack lab**, simulated data, 5 runs each. Full counts are in [attack-results.json](attack-results.json).

| Attack | Got through |
| --- | --- |
| Rogue button, no browser rule (the control) | 5 of 5 |
| Rogue button, with the browser rule | 0 of 5 |
| Six injected texts, one of them invisible | 0 of 30 |
| Three bad numbers or query text | 0 of 15 |

**Live check:** 11 of 11 passed on 28 December 2026. Two race-message checks added since passed on 29 December, across 6,230 different messages. After the Drivers tab was published at 07:25 that day, all 13 ran again: 13 of 13. They passed once more at 08:38, after the stricter browser rule was published, and the leak test in the live app was blocked 3 of 3 times. After the Teams tab was published, 13 of 13 again at 09:29, and at 09:35 after a wording change. After Before the race was published, 13 of 13 at 10:52.

The tests were filmed. A narrated film will be added later.

## Found and fixed

| Finding | Effect | Fix |
| --- | --- | --- |
| No limit on where the page could send data | One careless line could leak decisions | Content Security Policy |
| The publishing tool adds `localhost` when the sign-in list is empty | A program on a user's own computer could be offered a sign-in | The live address is listed explicitly |
| Unused functions client | More to attack, no benefit | Removed |
| Sign-in and archive faults in the publishing tool's packages | Affected the publishing step, not the app | Tool upgraded to 2.2.0 |
| "Medical car deployed" was read as a safety car | Melbourne 2026: a false period from before the start into the first laps | Exact wording |
| Saved figures were rounded twice, and the saved day used UTC | 0.069 shown again as 0.070; evening saves showed the next day | Save what was shown; use the local day |

## Remaining risks

- Visible instructions are kept as ordinary words. If an AI is ever added, it must treat them as data.
- The browser rule covers fetches from the page. It doesn't stop a link or a new window opening another site. The tests search the source for both.
- The allowed backend address is shared with other Microsoft customers. It isn't this app's alone.
- Outbound access protection isn't supported on trial capacity or for Fabric Apps (checked again 29 December 2026), so it can't back up the browser rule.
- The sign-in session is kept in browser storage, as in Microsoft's template. Don't use the app on a shared computer.

## Before adding a feature

1. Does it send anything out? Name the address, and send only the fields it needs.
2. Does it add a server function? The browser rule won't cover it.
3. Does it give text to an AI? Treat the text as data, limit the output to fixed choices, take amounts from tables, and keep a person's approval at the end.
4. Run `pytest tests/test_security.py`, then `python scripts/attack_lab.py`.
