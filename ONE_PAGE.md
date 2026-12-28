# Mini Clinical Data Platform: design, limits and AI log

**Answer: 66 patients.** A separate script in plain Python, sharing no code with the pipeline, gave the same number, and matched 13 more questions of other kinds.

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

**Privacy.** Names, addresses and all IDs become keyed hashes. Each patient's dates move back by one secret number of days, so the gaps between events, and the answer, stay the same. Age is worked out before the shift, and birth dates are dropped. ECG traces are withheld because a heartbeat can identify a person.

**Several queries that together reveal one person.** Two allowed counts, 50 and 49, expose one patient by subtraction. We coded a first defence: the server remembers each answered group and refuses a new one that contains it, or sits inside it, with a difference of 1–9 people. This idea came from our own report: listing the patients left after each filter would have shown a drop of under 10. The page now sends those steps through the same check and joins a refused step to the next. A stricter rule, where every overlap between groups needs 10 people, would also stop three or more queries being combined, but in our trial it answered only 3 of 10 ordinary questions, against 9 for ours. For real use we would add accounts, a query budget per person, a permanent log and small random noise, because refusals also leak hints.

## Limits and what we left out

- `clean.duckdb` still has one row per event. A rare pattern could identify someone, so it needs controlled access; only the counts are meant for sharing.
- The query memory resets when the server restarts, there is no login, and three or more overlapping answers could still be combined.
- Questions join filters with AND. There is no OR, and time windows count only from the first dose.
- Value limits cover 14 common tests. Other tests get unit checks only.
- Left out to stay small: race, location and costs (no question needs them), other file formats, plain-English questions.

## AI log

- **Used for:** An AI coding assistant compared the three problems, profiled the data, and wrote the code, tests and first draft of this page.
- **What it got wrong, and the fix:**
  - An unknown birth date became age 90, because SQL's `least()` ignores blanks. That patient would have counted as an adult. A test caught it.
  - The pipeline crashed on a file mixing Windows and Unix line endings. It now loads.
  - The first upload failed on a clean install because a package was not listed. GitHub now tests every push on a clean machine.
  - Drug names came out as "albuterol / actuat metered dose inhaler". The name parser was fixed.
  - Globulin truly measured in g/L was rejected instead of converted.
- **What we changed or rejected:** The first version was not enough for us, so we asked for wider questions, a page that shows how patients narrow down to 66, and automatic tests on GitHub. In testing, a stricter overlap rule was rejected because it answered only 3 of 10 ordinary questions, and the plain step-by-step list was changed because it would have exposed a drop of under 10 patients. The assistant ran these checks; we did not review every line by hand.
