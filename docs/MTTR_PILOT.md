# Measuring real MTTR in a pilot plant

The evaluation's time-to-fix numbers (`eval/results/REPORT.md`, section 5) are an **estimate**: measured reply latency plus speaking time, against a manual baseline built from stated assumptions. This protocol is how a pilot plant measures the real effect on mean time to repair (MTTR).

## Design

- **Two months, same plant:** a baseline month with today's way of working, then a Kaam-Saathi month. If the plant has two similar lines, run both months in parallel instead, one line with Kaam-Saathi and one without, and swap after a month.
- **Same machines and fault mix:**
  - pick 6–10 machines with frequent, comparable breakdowns, such as pumps, compressors, conveyors and presses;
  - compare like with like by fault code or fault family;
  - report each family separately, and the overall figure weighted by the baseline mix.
- **Same people:** the same technicians and shifts in both periods. Note any staffing change.
- **What does not change:** spares stock policy, the approval rules and the CMMS. Kaam-Saathi creates work orders through the same CMMS.

## What to record for every breakdown

All times come from the CMMS or from the Kaam-Saathi event log. Times in IST.

| Field | Baseline month | Kaam-Saathi month |
| --- | --- | --- |
| Fault reported (machine stops or alarm) | CMMS ticket open time | Same |
| First diagnosis action (technician at the machine) | Technician notes the time | First Kaam-Saathi question (`session_start`) |
| Correct fix identified | Technician notes the time, supervisor confirms | First cited answer later confirmed correct |
| Work order confirmed | CMMS | `confirm_action` event |
| Machine back in service | CMMS close time | Same |
| Escalated to a senior? Waited for parts? | Yes or no, with minutes | Same |

- **MTTR** = machine back in service − fault reported. It is the headline number.
- **Diagnosis time** = correct fix identified − first diagnosis action. This is the part Kaam-Saathi is meant to shorten.
- **Separate out waiting** for parts, approvals and contractors, so a stock-out does not hide a diagnosis gain.

## Sample size and analysis

- Aim for at least 30 breakdowns in each period, across the chosen machines.
- Compare medians and the 90th percentile. Repair times are skewed, and means hide that.
- Use a Mann-Whitney U test per fault family, and a bootstrap 95% confidence interval for the change in the median.
- Report the escalation rate (calls to a senior) and the first-time-fix rate for both periods.
- **Do not claim** a saving bigger than the confidence interval allows. Name confounders: new spares, a new hire, a seasonal load change.

## What Kaam-Saathi provides for the pilot

- **Supervisor console metrics:** median and p90 reply latency, actions, approvals, escalations, languages and top faults.
- **The `events` table:**
  - every session, turn, tool call and action, with times;
  - export it for the analysis with `SELECT * FROM events WHERE created_at BETWEEN ...`.
- **Work orders** are created in the plant's CMMS (the `rest` CMMS adapter), so the CMMS remains the system of record for MTTR.

## Ethics and consent

Tell technicians what is recorded and why. Recorded items are session text, tool calls and timings; the app keeps no audio. Use the data to improve the process, not to rate individuals.
