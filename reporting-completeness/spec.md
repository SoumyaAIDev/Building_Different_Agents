# Reporting-completeness dashboard specification

This final working specification combines the supplied take-home brief with an automated audit of
the sample files. The implementation uses the stated rules below; outstanding programme questions
are listed explicitly and should be confirmed before operational use. The UI is Streamlit, selected
from the user's requested Streamlit/Tkinter options; the brief permits any framework.

## Problem in five lines

1. Programme Managers need to see whether every team assigned to a campaign is reporting each day.
2. The current denominator uses teams that have ever reported, hiding teams that never submit.
3. The denominator must instead come from the uploaded, date-ranged team assignment list.
4. A team is complete for a day when it submits one or more reports on its assigned local date.
5. Unknown, duplicate, late, or out-of-assignment records must be handled visibly, not silently.

## Metric

For campaign-local calendar day `D`:

```text
completeness(D) = count(distinct assigned team IDs with >= 1 eligible report on D)
                 / count(distinct team IDs assigned on D)
```

- The campaign's `utc_offset` is the fixed offset used to turn a timestamp instant into its
  campaign-local date. The sample has `Africa/Lagos` and `+01:00`.
- A team's assignment range is `assigned_from` through `assigned_to`; this specification treats both
  dates are inclusive. A blank `assigned_to` means the campaign end date.
- Multiple eligible reports from the same team on the same day count once in the numerator. Keep
  every report row for review.
- Assigned teams with no report stay in the denominator and appear as missing.
- Reports from unknown teams or outside that team's assignment dates stay stored and visible with
  an exclusion reason; they do not count in the numerator.
- Before a team list is uploaded, show **Denominator not configured** and no percentage. This stays
  true even though the example `teams.csv` exists in the repository; the UI upload is the action
  that configures assignments.
- If a configured day has zero assigned teams, show **No teams assigned** and no percentage.
- A report's local day outside the campaign range is retained and shown as out of campaign; it
  does not count in the metric.

## Automated sample-data audit

The audit script is [audit_sample_data.py](audit_sample_data.py). It reads all three files in
`data/` using Python's standard library. Command run:

```powershell
& 'C:\Users\Bhargav\AppData\Roaming\uv\python\cpython-3.10.17-windows-x86_64-none\python.exe' audit_sample_data.py
```

The script uses only the standard library; Python 3.10 was used for this analysis run. The app
runtime is still expected to use Python 3.12 as specified in the brief.

### Definite issues and review signals

| Finding | Exact rows / teams | Recommended dashboard treatment |
| --- | --- | --- |
| Mixed timestamp offsets: 23 records use UTC `Z` / `+00:00`; the other 159 use `+01:00`. | `R0001, R0002, R0004, R0021, R0027, R0039, R0040, R0043, R0045, R0057, R0058, R0060, R0061, R0064, R0092, R0093, R0107, R0111, R0127, R0147, R0148, R0149, R0166` use UTC. | Preserve raw timestamp, convert the instant to campaign offset for the day, and show an offset-normalization note for these rows. |
| A UTC timestamp falls on the next campaign-local date. | `R0057` (`T012`, `2026-03-04T23:40:00Z`) becomes `2026-03-05 00:40 +01:00`. | Count on 5 March; show raw and interpreted local time in the data issue detail. |
| Reports occur within 60 minutes of local midnight. | `R0037` (`T007`, 3 Mar 23:52 +01), `R0038` (`T007`, 4 Mar 00:14 +01), `R0057` (`T012`, 5 Mar 00:40 +01). | Use the converted calendar date with no grace period; flag as near-midnight for review. |
| Duplicate team-day submissions. | `T003` on 4 March: `R0046` and `R0052`. | Count `T003` once on 4 March, retain both reports, and show the duplicate-day relationship. |
| Unknown reporting team. | `R0069` references `T099`, absent from `teams.csv`. | Retain, exclude from the metric, and show “unknown team ID”. |
| Report outside assignment dates. | `R0114` is from `T010` on 8 March; `T010` is assigned 2–6 March. | Retain, exclude from the metric, and show “outside assignment dates”. |
| Assigned team has no reports in the sample. | `T015`. | Count it in each assigned day denominator and show it missing for each such day. |
| Teams begin after the campaign starts. | `T021` starts 5 March; `T022` starts 7 March. | Count each only from its `assigned_from`; these are valid dated assignments, not errors. |
| Campaign label is explicitly a placeholder. | `campaign.json`: ID `SAMPLE-CAMPAIGN`; name `Sample vaccination campaign (replace with the real campaign.json)`. | Show a sample-campaign warning until real metadata is supplied. |
| Possible cross-field count anomaly: children exceed households in 113/182 rows. | `R0005, R0006, R0008, R0009, R0010, R0012, R0013, R0015, R0016, R0017, R0018, R0019, R0020, R0021, R0026, R0027, R0029, R0030, R0031, R0032, R0038, R0041, R0043, R0045, R0046, R0047, R0049, R0052, R0053, R0054, R0056, R0059, R0060, R0061, R0062, R0063, R0064, R0065, R0066, R0067, R0069, R0072, R0077, R0078, R0079, R0081, R0082, R0085, R0086, R0087, R0092, R0096, R0097, R0098, R0100, R0101, R0102, R0105, R0108, R0109, R0110, R0112, R0113, R0114, R0115, R0116, R0117, R0118, R0119, R0120, R0122, R0123, R0124, R0125, R0126, R0127, R0129, R0131, R0132, R0134, R0135, R0136, R0140, R0141, R0143, R0146, R0147, R0149, R0150, R0151, R0152, R0155, R0157, R0158, R0159, R0161, R0162, R0163, R0164, R0165, R0168, R0169, R0170, R0171, R0172, R0173, R0174, R0177, R0178, R0179, R0180, R0181, R0182`. | Flag as a review signal only. More than one vaccinated child per household is plausible; do not reject or alter completeness without a programme rule. |

### Checks with no findings

- No report IDs or team IDs are duplicated in their own files.
- No malformed timestamps, missing required source values, negative activity counts, or invalid
  assignment ranges were found.
- No report falls outside the campaign dates after local-time conversion.
- Every campaign day in the sample has at least one team assigned.

### Sample metric with the provided roster

This table is for auditing only. Until the roster is uploaded in the UI, the product must show no
percentage.

| Campaign day | Reporting / assigned | Completeness |
| --- | ---: | ---: |
| 2026-03-02 | 20 / 23 | 87.0% |
| 2026-03-03 | 17 / 23 | 73.9% |
| 2026-03-04 | 18 / 23 | 78.3% |
| 2026-03-05 | 17 / 24 | 70.8% |
| 2026-03-06 | 17 / 24 | 70.8% |
| 2026-03-07 | 15 / 24 | 62.5% |
| 2026-03-08 | 18 / 24 | 75.0% |
| 2026-03-09 | 21 / 24 | 87.5% |
| 2026-03-10 | 19 / 24 | 79.2% |
| 2026-03-11 | 17 / 24 | 70.8% |

The T003 duplicate counts once. `R0069` / `T099` is unknown and `R0114` is out of assignment,
so neither contributes to the numerator.

## Ambiguities, options, and implemented decisions

1. **Which date defines a report day?**
   - Option A: use the date characters written in `submitted_at`.
   - Option B: parse the timestamp as an instant and convert it to `utc_offset` from
     `campaign.json`.
   - Option C: reject timestamps whose explicit offset differs from the campaign offset.
   - **Decision: B.** It follows the brief, handles `Z` correctly, and makes `R0057` a 5 March
     report. Keep and display the source timestamp and offset so the normalization is auditable.

2. **Should near-midnight reports get a grace window?**
   - Option A: always use the converted calendar date.
   - Option B: allow a programme-defined grace window such as 30 or 60 minutes.
   - Option C: infer the prior workday from submission time.
   - **Decision: A until the programme team supplies a cutoff rule.** The metric should not invent
     a deadline. Flag `R0037`, `R0038`, and `R0057` for review.

3. **Are assignment dates inclusive?**
   - Option A: both `assigned_from` and `assigned_to` are inclusive.
   - Option B: `assigned_to` is the first unassigned date.
   - Option C: require a separate effective-removal date.
   - **Decision: A.** This is the most direct reading of date ranges and can be stated clearly in
     the upload instructions. Under this rule `T010` remains assigned through 6 March.

4. **What does a blank `assigned_to` mean?**
   - Option A: assigned indefinitely.
   - Option B: assigned through this campaign's end.
   - Option C: invalid upload until an end date is provided.
   - **Decision: B.** The metric is defined only for campaign days, so the campaign end gives a
     finite denominator range without extra assumptions outside the campaign.

5. **Does a roster upload replace the current list or describe a delta?**
   - Option A: each file is the full roster; omitted active teams are removed effective on the
     upload's campaign-local date.
   - Option B: each file only adds/updates listed teams; removals require `assigned_to`.
   - Option C: require explicit add/remove actions in the UI.
    - **Decision: A for the simple upload workflow.** Preserve old assignment intervals and report
      history; never delete team rows. Assignment-window edits and removals take effect on the upload
      date, so they cannot rewrite earlier days. A returning team's next interval starts on the
      later of its uploaded `assigned_from` and the upload date. Re-uploading a bad file changes nothing.

6. **How should reports from unknown or unassigned teams behave?**
   - Option A: reject those report rows at startup.
   - Option B: keep and show them with a reason, but exclude them from the metric.
   - Option C: automatically add the team to the roster.
   - **Decision: B.** It matches the brief and avoids silently changing the denominator. Apply it
     to `R0069` and `R0114`.

7. **What counts as a valid team roster upload?**
   - Option A: reject the whole upload and list every validation issue.
   - Option B: accept valid rows and skip invalid rows.
   - Option C: coerce or guess invalid IDs and dates.
   - **Decision: A.** It is the explicit requirement and prevents a partial denominator update.
     Validate required headers, non-empty unique IDs, date formats, `assigned_to >= assigned_from`,
     and at least one usable team before committing anything.

8. **What do children counts larger than household counts mean?**
   - Option A: reject them as impossible.
   - Option B: accept silently.
   - Option C: retain and show a review warning, without affecting completeness.
   - **Decision: C pending confirmation.** Multiple vaccinated children per household is plausible,
     while 113 rows are worth making visible as review signals.

9. **What should “today” mean for a historical campaign?**
   - Option A: use `APP_TODAY` when set, otherwise the real current date in campaign local time.
   - Option B: always default to the campaign's last day.
   - Option C: clamp the current date to the campaign range.
   - **Decision: A.** It supports deterministic tests and demos without relabeling a different day
     as today. If today is outside the campaign, show all campaign dates and no today highlight.
     Require `APP_TODAY` to be an ISO date; an invalid value should be a visible configuration
     error, not a silent fallback.

10. **How should days with no assigned teams display?**
    - Option A: 0%.
    - Option B: 100%.
    - Option C: no percentage, with “No teams assigned”.
    - **Decision: C.** It avoids implying reporting performance when there is no denominator and
      is required by the brief.

11. **What if a source timestamp has no offset or is malformed?**
    - Option A: assume campaign local time.
    - Option B: reject/retain as an excluded issue and show the exact reason.
    - Option C: guess from nearby reports.
    - **Decision: B.** Do not infer a timezone. Preserve the row for review but do not count it
      until its day is unambiguous. No such row exists in the sample.

12. **Should campaign start/end dates be included?**
    - Option A: both boundaries included.
    - Option B: end date excluded.
    - Option C: report-defined dates override campaign boundaries.
    - **Decision: A.** Campaign dates are naturally an inclusive reporting window. Keep out-of-range
      reports visible with a reason and exclude them from daily completeness.

## Five questions for the programme team

1. Should a team's `assigned_to` date be its final assigned day, or the first day it is no longer
   assigned? This specification treats it as the final assigned day.
2. Do the `Z` timestamps represent true UTC instants? This specification converts all aware instants to the
   campaign's `+01:00` offset, which moves `R0057` to 5 March.
3. Is there an agreed reporting cutoff or grace period after midnight? This specification uses the local
   calendar date without a grace period.
4. Is each re-upload the complete current roster, with omitted teams removed on upload day, or a
   delta where removals must be explicit?
5. Is `T099` a valid team that was omitted from the roster, and can one household contribute more
   than one vaccinated child? This determines how to resolve `R0069` and whether the 113 count
   warnings are valid activity or data errors.

## UI requirements for data inconsistencies

- Provide a visible **Data issues** area with the report/team ID, source value, interpreted value
  where applicable, inclusion/exclusion status, and a plain-language reason.
- Show the roster-not-configured warning before an upload; never render a numeric percentage then.
- For configured days, show reporting teams, missing assigned teams, and duplicate submissions.
- Keep excluded reports available in the UI rather than dropping them during load.
- Show campaign placeholder metadata and the 113 count relationship candidates as review items.
- Make issue counts navigable to their exact rows. The script output and this spec give the initial
  issue inventory.

## Open questions after the first clarification batch

- If the team says `T099` is real, what canonical team ID and assignment dates should replace or
  supplement it?
- If timestamps without offsets are allowed, what source timezone should be recorded for them?
- Should team IDs be case-sensitive, or may the upload normalizer uppercase/lowercase them?
- Should an uploaded roster be versioned with uploader and upload time for audit?

## Out of scope for this take-home

- Multiple simultaneous campaigns or editing campaign metadata in the UI.
- Live device report submission; the supplied `reports.csv` is loaded at startup.
- Editing report values or changing the definition of `households_visited` and
  `children_vaccinated`.
- Alerts, email/SMS notifications, and user accounts/role management.
- General-purpose analytics beyond daily completeness, team-by-day status, and visible data issues.
- Automatically repairing, deleting, remapping, or silently dropping inconsistent source records.

