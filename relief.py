"""./relief messages.txt : read new messages, update the plan, print the trace."""
import json, os, sys, time
from datetime import datetime, timedelta
import planner, reader, rules
from facts import World, words as facts_words

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "runs")
STATE = os.path.join(OUT, "state.json")
PACK = 6          # a file with this many messages is a new operation; fewer is an update
AREAS = ("shelter", "food", "transport", "medical", "budget", "shifts")


def load():
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {"messages": [], "facts": [], "runs": [], "plan": None}


def save(state):
    os.makedirs(OUT, exist_ok=True)
    tmp = STATE + ".tmp"
    json.dump(state, open(tmp, "w"), ensure_ascii=False, indent=1, default=str)
    os.replace(tmp, STATE)


def known_names(state):
    """An update sends only the names already in use, not the old messages."""
    if not state["plan"]: return ""
    w = World(state["facts"], state["messages"])
    part = lambda k: ", ".join(w.named(k))
    return (f"Names already in use. Camps: {part('camp')}. Vehicles: {part('vehicle')}. Funds: {part('fund')}. "
            f"Doctors: {part('doctor')}.")


def make_plan(facts, messages):
    w = World(facts, messages)
    P = planner.build(w)
    for f in w.lists["do"]:
        ok, why = rules.check_request(f, P, w)
        w.note(f["src"], "noted" if ok else "rejected", why)
    cold = {x for c in w.lists["cold"] for x in facts_words(c["v"][0])}
    for m in messages:                                 # "insulin can go in the truck" is a request, however it was written down
        said = facts_words(m["text"])
        car = next((v for v in P["transport"]["fleet"] if facts_words(v["name"]) & said and not v["cold"]), None)
        if (car and said & cold and not said & {"not", "never", "cannot", "must", "nahi", "nahin"} and not w.keys.get(m["id"], set()) & {"vehicle", "powered", "do"}
                and w.rank(m["id"]) in ("field", "outside")):
            ok, why = rules.check_request({"src": m["id"], "v": ["carry", car["name"], "", "medicine", "", "", ""]}, P, w)
            if not ok: w.note(m["id"], "rejected", why); P["standing"] = [s for s in P["standing"] if s["src"] != m["id"]]
    for f in w.lists["skip"]:
        w.note(f["src"], "irrelevant", f["v"][0] or "nothing the plan needs")
    wanted = {"ration", "bedding", "medicine"} | {x for n in w.named("need") for x in facts_words(n)}
    for f in w.lists["price"]:                         # a quote nobody needs is not an order
        others = [x for x in facts if x["src"] == f["src"] and x["key"] not in ("from", "price", "rule")]
        if not others and not facts_words(f["v"][0]) & wanted:
            w.note(f["src"], "irrelevant", f"{f['v'][0]} for Rs {planner.num(f['v'][1]):,.0f} is not a relief need in any message, so no fund pays for it.")
    P["checks"] = rules.check_plan(P, w)
    w.flag_old_prices(op_days(w, P))
    return w, P


def op_days(w, P):
    f = w.get("dates")
    start = (planner.day(f["v"][0]) if f else None) or max(w.dates.values()) + timedelta(1)
    return [start + timedelta(i) for i in range(P["key"]["days"])]


def what_if(state, ask):
    """Re-plan an imagined change. Code only: no model, no tokens, nothing saved."""
    i = max(m["id"] for m in state["messages"]) + 1
    w = World(state["facts"], state["messages"])
    new = [("from", ["What if", "authority", "", ""])]
    if ask.get("families"): new.append(("families_new", [str(int(ask["families"]))]))
    rate = next((f for f in reversed(w.lists["price"]) if "ration" in f["v"][0].lower()), None)
    if ask.get("price") and rate:
        new.append(("price", ["ration", str(round(planner.num(rate["v"][1]) * (1 + int(ask["price"]) / 100), 2)), "kg"]))
    if ask.get("camp") in w.named("camp"): new.append(("shut", [ask["camp"]]))
    if ask.get("vehicle") in w.named("vehicle"): new.append(("fleet", [ask["vehicle"], "-1"]))
    facts = [{"src": i, "key": k, "v": v + [""] * 7} for k, v in new]
    return make_plan(state["facts"] + facts, state["messages"] + [{"id": i, "text": ""}])[1]


def status(m, w):
    """One badge per message: the most important thing that happened to it."""
    log = w.log.get(m["id"], [])
    for s in ("rejected", "overruled", "stale", "irrelevant", "noted"):
        why = [r for k, r in log if k == s]
        if why: return s, " ".join(why)
    return "used", "Facts used in the plan."


def changes(old, new):
    if not old: return []
    names = {"families": "Families", "people": "People", "ration_kg": "Ration kg", "truckloads": "Truckloads", "spent": "Money used (Rs)", "days": "Days"}
    out = [f"{t}: {old['key'][k]:,.0f} -> {new['key'][k]:,.0f}" for k, t in names.items() if round(old["key"][k]) != round(new["key"][k])]
    for a in AREAS:
        was, now = ({d["text"] for d in p["decisions"] if d["area"] == a} for p in (old, new))
        out += [f"{a}: {t}" for t in sorted(now - was)]
    return out


def run(path):
    began = time.time()
    texts = reader.split_messages(open(path, encoding="utf-8", errors="replace").read())
    state = load()
    if len(texts) >= PACK or not state["messages"]:
        if state["messages"]:
            os.replace(STATE, os.path.join(OUT, f"state-{datetime.now():%H%M%S}.json"))
        state = {"messages": [], "facts": [], "runs": [], "plan": None}
    update = bool(state["messages"])
    # a message the model could not read earlier is replaced when it is sent again
    state["messages"] = [m for m in state["messages"] if not (m.get("status") == "unread" and m["text"] in texts)]
    base = max((m["id"] for m in state["messages"]), default=0)
    new = [{"id": base + i + 1, "text": t} for i, t in enumerate(texts)]
    this = {"n": len(state["runs"]) + 1, "kind": "update" if update else "full run", "time": f"{datetime.now():%H:%M:%S}",
            "messages": [m["id"] for m in new], "calls": [], "notes": [], "result": ""}
    first = sum(len(r["calls"]) for r in state["runs"])
    say(f"\n{'=' * 78}\n{this['kind'].upper()} {this['n']}: {len(new)} message(s) from {os.path.basename(path)}\n{'=' * 78}")

    def on_call(rec):
        rec["n"] = first + len(this["calls"]) + 1
        this["calls"].append(rec)
        t = rec["tokens"]
        say(f"\nMODEL CALL {rec['n']} | model: {rec['model']} | area: {rec['area']} | {rec['seconds']} s")
        say(f"--- input ---\n{rec['input']}\n--- output ---\n{rec['output'] or '(none)'}")
        say("--- tokens (reported by the model) --- " + (f"input {t['input']}, output {t['output']}, total {t['total']}" if t else "none reported"))
        if rec.get("wrapper"): say("    note: " + rec["wrapper"])
        if rec["error"]: say(f"!!! call failed: {rec['error']}")

    facts, missed, notes = reader.read(new, known_names(state), 52 if update else 108, on_call)
    this["notes"] += notes + [f"Message {m} could not be read; the plan does not use it yet. Run it again." for m in missed]
    if not update and not facts:
        raise SystemExit("\nThe model could not be reached, so there is no plan yet. Check the connection and run the same command again.")
    messages, everything = state["messages"] + new, state["facts"] + facts
    before = state["plan"]
    try:
        w, plan = make_plan(everything, messages)
        broken = [c for c in plan["checks"] if not c["ok"]]
        if update and broken and all(c["ok"] for c in before["checks"]):
            raise ValueError("; ".join(f"Rule {c['code']} {c['name']}: {c['detail']}" for c in broken))
        for m in messages:
            if m.get("status") not in ("rejected", "noted"):      # a request is judged once, on the day it arrives
                m["status"], m["reason"] = status(m, w)
            who = w.who.get(m["id"], [""] * 4)
            m["sender"], m["area"], m["date"] = who[0], who[2], str(w.dates[m["id"]])
            if m["id"] in missed: m["status"], m["reason"] = "unread", "The model did not return facts for this message. Run it again."
        state["facts"] = everything
    except Exception as e:                        # never lose a valid plan to one bad message
        if not update: raise
        plan = before
        for m in new: m.update(status="rejected", reason=f"It would break the plan. {e}", sender="", area="", date="")
        this["notes"].append(f"Kept the previous valid plan. {e}")
    this["changes"] = changes(before, plan)
    tok = [c["tokens"] for c in this["calls"] if c["tokens"]]
    this["total"] = {k: sum(t[k] for t in tok) for k in ("input", "output", "total")}
    this["cost"] = sum(c["cost"] for c in this["calls"])
    this["seconds"] = round(time.time() - began, 1)
    state.update(messages=messages, plan=plan)
    state["runs"].append(this)
    save(state)
    report(state, this, new)
    text = plan_text(state) + "\n\nFULL TRACE\n" + "\n".join(r.get("log", "") for r in state["runs"])
    return state, text


LOG = []
def say(s=""):
    LOG.append(str(s)); print(s, flush=True)


def src(ids): return f" [from message {', '.join(map(str, ids))}]" if ids else ""


def report(state, this, new):
    P = state["plan"]
    say("\nMESSAGES")
    for m in (state["messages"] if this["kind"] == "full run" else new):
        say(f"  {m['id']:>3} {m['status'].upper():<11} {m['sender'] or '?'}: {m['reason']}")
    say("\nDECISIONS (plain code, no model)")
    for d in P["decisions"]: say(f"  {d['area']:<9} {d['text']} | {d['rule']}{src(d['src'])}")
    say(f"\nPRIORITY RULE  {P['priority']}")
    for s in P["short"]: say(f"  SHORTAGE {s['area']}: {s['text']}{src(s['src'])}")
    if not P["short"]: say("  No shortage in this plan.")
    if this["changes"]:
        say("\nWHAT CHANGED"); [say(f"  {c}") for c in this["changes"]]
    elif this["kind"] == "update": say("\nWHAT CHANGED\n  Nothing. The plan stands as it was.")
    say("\nRULE CHECKS")
    for c in P["checks"]: say(f"  {'PASS' if c['ok'] else 'FAIL'} {c['code']} {c['name']}: {c['detail']}")
    for n in this["notes"]: say(f"  NOTE {n}")
    t = this["total"]
    say(f"\nTOTAL TOKENS, {this['kind']} {this['n']}: input {t['input']}, output {t['output']}, total {t['total']} "
        f"| {len(this['calls'])} model call(s), areas: {', '.join(sorted({c['area'] for c in this['calls']})) or 'none'} | {this['seconds']} s")


def plan_text(state):
    P, k = state["plan"], state["plan"]["key"]
    L = [f"RELIEF PLAN {k['from']} to {k['to']}", f"Families {k['families']} | People {k['people']} | Ration {k['ration_kg']:,.0f} kg | {P['transport']['load_vehicle']} loads {k['truckloads']}", "", "SHELTER"]
    L += [f"  {c['name']}: {c['families']} families, {c['people']} of {c['cap']} people (women and children section {c['wc']}, other {c['other']})" for c in P["shelter"]["camps"]]
    L += ["", "FOOD"] + [f"  {r['day']}: {r['give']:,.0f} kg of {r['need']:,.0f} kg" for r in P["food"]["rows"]]
    L += [f"  Buy {b['kg']:,.0f} kg on {b['day']} at Rs {b['price']:g}/kg = Rs {b['rs']:,.0f}" for b in P["food"]["buys"]]
    L += ["", "TRANSPORT"]
    for t in P["transport"]["trips"]:
        stops = ", ".join(s["camp"] + (f" {s['kg']:,.0f} kg" if s["kg"] else "") for s in t["stops"])
        L.append(f"  {t['day']} {t['leave']} {t['vehicle']}: {t['cargo']} to {stops} (limit {t['cap']:,.0f} kg, Rs {t['rs']:,.0f})")
    L += ["", "MEDICAL", f"  {P['medical']['packs']} medicine packs. Cold items: {', '.join(P['medical']['cold']) or 'none named'}"]
    for d in P["shifts"]["doctors"]:
        L.append(f"  {d['name']} {d['from']} to {d['to']}: " + ", ".join(f"{v['camp']} {v['from']}-{v['to']}" for v in d["visits"]))
    L += ["", "BUDGET"] + [f"  {f['name']} ({', '.join(f['uses'])} only): total Rs {f['total']:,.0f}, used Rs {f['total'] - f['left']:,.0f}, left Rs {f['left']:,.0f}" for f in P["budget"]]
    L += ["", "VOLUNTEER SHIFTS"] + [f"  Shift {g['shift']} {g['from']}-{g['to']} {g['camp']}: {', '.join(f'V{v}' for v in g['team'])}" for g in P["shifts"]["grid"]]
    for d in P["shifts"]["doctors"]: L.append(f"  Doctor {d['name']}: {d['from']}-{d['to']}")
    if P["standing"]: L += ["", "ALSO MUST BE FOLLOWED"] + [f"  {s['area']}: {s['text']} [from message {s['src']}]" for s in P["standing"]]
    if P["short"]: L += ["", "SHORTAGES", f"  {P['priority']}"] + [f"  {s['area']}: {s['text']}" for s in P["short"]]
    return "\n".join(L)


if __name__ == "__main__":
    if len(sys.argv) != 2 or not os.path.exists(sys.argv[1]):
        sys.exit("Usage: ./relief messages.txt")
    state, _ = run(sys.argv[1])
    say("\n" + plan_text(state))
    state["runs"][-1]["log"] = "\n".join(LOG)
    save(state)
    final = os.path.join(OUT, "plan_and_trace.txt")
    with open(final, "w") as f:
        f.write(plan_text(state) + "\n\n" + "#" * 78 + "\nFULL TRACE\n" + "\n".join(r["log"] for r in state["runs"]) + "\n")
    print(f"\nSaved plan and full trace: {final}")
