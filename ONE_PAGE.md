# Mini Clinical Data Platform: design, limits and AI log

**Answer: 66 patients.** A separate script in plain Python, sharing no code with the pipeline, gave the same number.

## Design

Load as text → clean → make private → check for leaks → publish. Raw identities stay in memory, and nothing is published unless every input row is accounted for and the leak check passes.

| Found in the data | Decision | Rows |
|---|---|---|
| Dates and timestamps mixed | Keep the calendar date as written, drop the time | all |
| Repeated rows | Remove if patient, time, code and value (or stop date) match | 1,265 labs, 93 drugs |
| Same drug and start, different stop | Keep and flag: they may be separate prescriptions | 16,910 |
| Stop before start | Blank the stop, keep the start: the start is what questions use | 70 |
| Events after death | Keep and flag: death certificates are filed days later | 2,222 |
| Unit label is wrong | Globulin says g/L, but 2.0–3.5 is only possible in g/dL. Fix the label, not the number | 27,413 with eGFR |
| Blank stop or encounter | Keep as unknown. A blank patient, code, date or value is removed | see report |

**Privacy.** Names, addresses and all IDs become keyed hashes. Each patient's dates move back by one secret number of days, so the gaps between events, and the answer, stay the same. Age is worked out before the shift, and birth dates are dropped. ECG traces are withheld because a heartbeat can identify a person.

**Several queries that together reveal one person.** Two allowed counts, 50 and 49, expose one patient by subtraction. We coded a first defence: the server remembers each answered group and refuses a new one that contains it, or sits inside it, with a difference of 1–9 people. This idea came from our own report: listing the patients left after each filter would have shown a drop of under 10. For real use we would add user accounts, a query budget per person, a permanent log across users, and small random noise, because refusals can also leak hints and three or more queries can be combined.

## Limits and what we left out

- `clean.duckdb` still has one row per event. A rare pattern could identify someone, so it needs controlled access; only the counts are meant for sharing.
- The query memory resets when the server restarts, and there is no login.
- Value limits cover 14 common tests. Other tests get unit checks only.
- An unclosed quote in a CSV swallows the lines after it. We report how many, but cannot recover them.
- Left out to keep it small and working: race, location and costs (no question needs them), more file formats, and natural-language questions.

## AI log

- **Used for:** Claude Code (Claude Opus 5.6) compared the three problems, profiled the data, and wrote the code, tests and first draft of this page.
- **What it got wrong, and the fix:**
  - An unknown birth date became age 90, because SQL's `least()` ignores blanks. That patient would have counted as an adult. A test caught it.
  - The pipeline crashed on a file mixing Windows and Unix line endings. It now loads.
  - Drug names came out as "albuterol / actuat metered dose inhaler". The name parser was fixed.
  - Globulin truly measured in g/L was rejected instead of converted.
- **What we changed or rejected:** _[Write this yourself: what you checked, changed or refused.]_
