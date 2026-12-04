# Relief Desk

Reads messy flood-relief messages (English and Roman Urdu) and keeps a valid five-day plan for shelter, food, transport, medical, budget and volunteer shifts.

**A small model reads. Plain code decides.**

## Run it

```
./relief messages.txt     # a full pack or one new message: always this command
./relief                  # dashboard at http://localhost:8000
```

Needs Python 3.10+ and one of:

- an `ANTHROPIC_API_KEY` in the environment or a `.env` file, plus `pip install -r requirements.txt` (a `.venv` folder is picked up automatically), or
- a Claude Code login on the laptop (no packages needed).

A file with six or more messages starts a new operation. A smaller file updates the current plan. The plan and full trace are saved to `runs/plan_and_trace.txt`.

## How it works

| Step | File | Model? | What breaks without it |
|---|---|---|---|
| Read messages into short fact lines | `reader.py` | Claude Haiku | Roman Urdu and free wording could not be understood |
| Settle stale and conflicting facts | `facts.py` | no | Old prices and disputed counts would enter the plan |
| Build the six-area plan | `planner.py` | no | No plan |
| Check the plan and every request | `rules.py` | no | A plausible but wrong message would be obeyed |
| Command, trace, saved state | `relief.py` | no | No updates and no trace |
| Website, dashboard and PDF plan | `server.py`, `ui/` (website, dashboard, theme and language), `report.py` | no | The terminal trace still works |

**Why one small model.** The only language task is extraction, which a small model does well. One call reads a whole pack, so the instructions are paid for once. A second call happens only if the model skipped a message or left out a key value. Every call is tagged `reading`.

## Rules

| Code | Rule |
|---|---|
| A1 | A safety limit can be tightened by anyone, but relaxed only by whoever set it or someone with more authority |
| B1, B2 | A fund pays only for its own purpose, and only with money already released |
| C1 | Conflicting family counts are settled by the rule the messages state |
| M1 | The doctor works only the stated hours |
| S1, S2, S3 | Camp capacity is kept; women and children have their own section; people who need ramps or a clinic get a camp that has them |
| T1, T2, T3 | Weight limits; closed roads; medicines only with a powered cold box |
| V1 | Volunteer hour limit |

When supplies fall short: medicine, then food, then transport, then bedding. Women and children come first in each.

A request cannot change the rules it is judged by. A date the message never mentions is ignored. A figure that is not in the message text is believed only if a second reading agrees. If an update would break the plan, the previous valid plan stays.

## Known limits

- A new kind of constraint that has no arithmetic (for example "two women on every shift") is listed under "Also must be followed" with its source; code does not enforce it.
- When no message states a value, such as trips per vehicle per day, the planner uses a default. Defaults for family size, ration, shift length and hours are listed on the dashboard.
- Calls through the Claude Code login include that tool's own short preamble. Those tokens are counted in the trace.

## Photos

All CC0: rawpixel (flour drop, rescue boat, helicopter) and Wikimedia Commons (flooded village: "2024 floods Gadau 07"; food truck and flood camp: AMISOM Public Information).

## Presentation

[Slides](presentation/Relief-Desk.pptx) and a [PDF copy](presentation/Relief-Desk.pdf).
