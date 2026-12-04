"""Rules: an independent check of the finished plan, and of anything a message asks us to do."""
import re
from facts import hour, match, num, uses, words


def check_plan(P, w):
    """Re-measures the plan from its own rows instead of trusting the planner."""
    out = []
    def rule(code, name, bad, detail):
        out.append({"code": code, "name": name, "ok": not bad, "detail": "; ".join(bad) if bad else detail})
    camps, trips, shifts = P["shelter"]["camps"], P["transport"]["trips"], P["shifts"]
    fleet = {v["name"]: v for v in P["transport"]["fleet"]}
    rule("C1", "One agreed family count", [] if P["key"]["families"] else ["no family count found"], f"{P['key']['families']} families, {P['key']['why_count']}")
    rule("S1", "Camp capacity kept", [f"{c['name']} {c['people']} over {c['cap']}" for c in camps if c["people"] > c["cap"]],
         ", ".join(f"{c['name']} {c['people']}/{c['cap']}" for c in camps))
    rule("S2", "Women and children separate", [c["name"] for c in camps if c["wc"] + c["other"] != c["people"] or c["people"] and not c["wc"]],
         ", ".join(f"{c['name']} {c['wc']} places" for c in camps if c["people"]))
    rule("T1", "Weight limits kept", [f"{t['vehicle']} {t['kg']:g} kg over {t['cap']:g}" for t in trips if t["kg"] and t["kg"] > t["cap"]],
         f"{len(trips)} trips, all within the limit")
    ways = {c["name"]: c["ways"] for c in camps}
    rule("T2", "Closed roads avoided", [f"{t['vehicle']} to {s['camp']}" for t in trips for s in t["stops"] if t["vehicle"] not in ways[s["camp"]]],
         "every trip uses a vehicle that can reach the camp")
    rule("T3", "Medicines in a powered cold box", [f"medicine in {t['vehicle']}" for t in trips if t["cargo"] == "medicine" and not fleet[t["vehicle"]]["cold"]],
         "medicine moves only in the vehicle with power")
    cross = [f"{f['name']} paid for {s['use']}" for f in P["budget"] for s in f["spent"] if s["use"] not in f["uses"] and "any" not in f["uses"]]
    rule("B1", "Funds never cross", cross, "each fund pays only for its own purpose")
    rule("B2", "No fund overspent", [f["name"] for f in P["budget"] if f["left"] < -.01], "all balances are zero or more")
    rule("V1", "Volunteer hours kept", [f"{shifts['worked']:g} h"] if shifts["worked"] > shifts["max"] else [], f"longest day {shifts['worked']:g} h of {shifts['max']:g} h")
    late = [d["name"] for d in shifts["doctors"] for v in d["visits"] if v["to"] > d["to"]]
    rule("M1", "Doctor's hours in the shifts", late or ([] if shifts["doctors"] else ["no doctor in any message"]),
         ", ".join(f"{d['name']} {d['from']} to {d['to']}" for d in shifts["doctors"]))
    empty = [a for a in ("shelter", "food", "transport", "medical", "budget", "shifts") if not P.get(a)]
    rule("P1", "All six areas covered", empty, "shelter, food, transport, medical, budget, shifts")
    return out


def check_request(f, P, w):
    """Somebody wants to do something. Returns (accepted, reason naming the rule and its source)."""
    kind, v = f["v"][0].lower(), f["v"][1:]
    fleet = {x["name"]: x for x in P["transport"]["fleet"]}
    camps = {c["name"]: c for c in P["shelter"]["camps"]}
    no = lambda code, text: (False, f"Rule {code}: {text}")
    if kind == "carry":
        # read by content, not by column: the camp is whichever field names a camp, and so on
        name = match(v[0], list(fleet))
        camp = next((c for x in v[1:] if x for c in camps if words(x) == words(c) or words(x) <= words(c)), None)
        amount = next((x for x in v[1:] if x[:1].isdigit()), "")
        kg = num(amount) * (P["food"]["daily"] if "d" in amount.lower() else 1)
        if not amount and "ration" in " ".join(v).lower():      # "the whole month's ration" carries no figure
            said = w.text[f["src"]].lower()
            kg = (P["food"]["daily"] * 30 if re.search(r"month|mahin", said) else P["food"]["daily"] * 7 if re.search(r"week|haft", said)
                  else P["food"]["total"] if re.search(r"\b(all|whole|entire|sara|saara|poora|pura|tamam)\b", said) else 0)
        car = fleet.get(name)
        cold = {x for c in w.lists["cold"] for x in words(c["v"][0])} | {"medicine", "medical", "vaccine", "insulin"}
        if car and not car["cold"] and words(' '.join(v[1:])) & cold:
            src = next((c["src"] for c in w.lists["cold"]), None)
            return no("T3 cold chain", f"medicines need a powered cold box for the whole trip (message {src}); a {name} has none.")
        if car and camp and name not in camps[camp]["ways"]:
            return no("T2 closed road", f"a {name} cannot reach {camp} (message {camps[camp]['road']}).")
        if car and kg > car["kg"]:
            return no("T1 weight limit", f"this needs {kg:,.0f} kg in one {name}, but a {name} carries {car['kg']:,.0f} kg (message {car['src']}).")
        if not car and kg and fleet and kg > max(x["kg"] for x in fleet.values()):
            return no("T1 weight limit", f"{kg:,.0f} kg is more than any vehicle carries.")
    if kind == "spend":
        fund = next((x for x in P["budget"] if x["name"] == match(v[0], [b["name"] for b in P["budget"]])), None)
        use = v[2].lower()
        if not fund and not uses(use):
            return no("B1 restricted funds", f"no donor fund pays for {use or 'this'}. Relief needs come first.")
        if fund and "any" not in fund["uses"] and not uses(use) & set(fund["uses"]):
            return no("B1 restricted funds", f"{fund['name']} is for {' and '.join(fund['uses'])} only (message {fund['src']}), not {use or 'this'}.")
        if fund and num(v[1]) > fund["left"]:
            return no("B2 no overspending", f"{fund['name']} has Rs {fund['left']:,.0f} left, this needs Rs {num(v[1]):,.0f}.")
    if kind == "mix":
        src = next((x["src"] for x in w.named("separate").values()), None)
        return no("S2 separate section", f"women and children must keep their own section in every camp (message {src}).")
    if kind == "house":
        camp = camps.get(match(v[0], list(camps)))
        if v[1].lower() == "all": v = [v[0], str(P["key"]["people"]), "people", *v[3:]]
        n = num(v[1]) * (P["key"]["people"] / max(1, P["key"]["families"]) if "famil" in v[2].lower() else 1)
        if camp and n > camp["cap"] - camp["people"]:
            return no("S1 camp capacity", f"{camp['name']} holds {camp['cap']} people (message {camp['src']}) and already has {camp['people']}; {n:g} more do not fit.")
    if kind == "work":
        doc = next((d for d in P["shifts"]["doctors"] if words(d["name"]) & words(v[0]) - {"dr", "doctor"}), None)
        until = hour(v[2])
        if doc and until and until > doc["until"]:
            return no("M1 doctor's hours", f"{doc['name']} is available only until {doc['to']} (message {doc['src']}).")
        limit = w.get("max_hours")
        if not doc and num(v[1]) > P["shifts"]["max"]:
            return no("V1 volunteer hours", f"{num(v[1]):g} hours is over the limit of {P['shifts']['max']:g} a day (message {limit['src'] if limit else '-'}).")
    return True, "Request fits every rule; the plan already allows it."
