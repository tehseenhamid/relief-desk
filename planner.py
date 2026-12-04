"""Planning: agreed facts in, six-area plan out. Arithmetic only, no model."""
import re
from datetime import timedelta
from math import ceil, floor
from facts import day, hour, match, num, span, uses, words

PRIORITY = ("When money or supplies fall short: medicine first, then food, then transport, then bedding. "
            "Inside each, women and children are served first.")


def clock(h):
    return f"{int(h) % 24:02d}:{int(round(h % 1 * 60)):02d}"


def label(d):
    return f"{d.day} {d:%b}"


class Ledger:
    """Donor money. A fund pays only for its own purposes, and only after it is released."""

    def __init__(self, w, first):
        self.funds, self.caps = [], {}
        for name, f in w.named("fund").items():
            # a fund is open to anything only when the message says so; otherwise its name decides
            allowed = uses(f["v"][2]) or ({"any"} if "any" in words(f["v"][2]) else uses(name) or {"any"})
            self.funds.append({"name": name[:1].upper() + name[1:], "total": num(f["v"][1]), "uses": allowed, "src": f["src"], "rel": [], "spent": []})
        more = {}
        for f in w.lists["fund_more"]:
            name = match(f["v"][0], [x["name"] for x in self.funds]) or match(w.sender(f["src"]), [x["name"] for x in self.funds])
            fund = next((x for x in self.funds if x["name"] == name), None)
            if fund: fund["total"] += num(f["v"][1]); more[f["src"]] = (fund, num(f["v"][1]))
        for r in w.lists["release"]:
            when, rs = w.said(r["src"], r["v"][2]) or first, num(r["v"][1])
            same = [f for f in self.funds if f["src"] == r["src"]]
            name = match(r["v"][0], [f["name"] for f in self.funds])
            fund = next((f for f in self.funds if f["name"] == name), same[0] if len(same) == 1 else None)
            if not fund:                                # dated money with no fund line: the message itself says what it is for
                fund = {"name": w.sender(r["src"]), "total": 0, "uses": uses(w.text[r["src"]]) or {"any"}, "src": r["src"], "rel": [], "spent": [], "sum": True}
                self.funds.append(fund)
            if fund.get("sum"): fund["total"] += rs
            if r["src"] in more: more.pop(r["src"])
            else:                                       # a later message about the same instalment moves it or changes it
                old = next((x for x in fund["rel"] if x[2] != r["src"] and (x[0] == when or x[1] == rs)), None)
                if old: fund["rel"].remove(old)
            fund["rel"].append((when, rs, r["src"]))
        for fund in self.funds:                         # instalments can never add up to more than the pledge
            while fund["total"] and sum(x[1] for x in fund["rel"]) > fund["total"]:
                twin = next((x for x in fund["rel"] if any(y is not x and y[1] == x[1] and y[0] >= x[0] for y in fund["rel"])), None)
                if not twin: break
                fund["rel"].remove(twin)
        for s, (fund, rs) in more.items():              # extra money with no date is ready from the start
            if fund["rel"]: fund["rel"].append((first, rs, s))
        for n, f in w.named("reserve").items():
            fund = next((x for x in self.funds if x["name"] == match(n, [x["name"] for x in self.funds])), None)
            if fund and num(f["v"][1]) < fund["total"]: fund["keep"] = num(f["v"][1])
        for s in w.lists["spent"]:                      # money that left the fund before this plan began
            names = [x["name"] for x in self.funds]
            fund = next((x for x in self.funds if x["name"] == match(s["v"][0], names)), None) or next((x for x in self.funds if uses(s["v"][2]) & x["uses"]), None)
            if fund: fund["before"] = fund.get("before", 0) + num(s["v"][1]); fund["old"] = fund.get("old", []) + [(s["v"][2] or "earlier payment", num(s["v"][1]), s["src"])]
        for f in self.funds:
            f["rel"] = sorted(f["rel"]) or [(first, f["total"], f["src"])]
        for n, c in w.named("cap").items():
            if "rs" in c["v"][2].lower():
                use = next((u for u in ("food", "medical", "shelter", "transport") if u in n.lower()), None)
                if use: self.caps[use] = num(c["v"][1])

    def free(self, f, d):
        return sum(a for day_, a, _ in f["rel"] if day_ <= d) - sum(s["rs"] for s in f["spent"]) - f.get("keep", 0) - f.get("before", 0)

    def eligible(self, use):
        return sorted((f for f in self.funds if use in f["uses"] or "any" in f["uses"]), key=lambda f: ("any" in f["uses"], len(f["uses"])))

    def can(self, use, d):
        money = sum(max(0, self.free(f, d)) for f in self.eligible(use))
        if use in self.caps:
            money = min(money, self.caps[use] - sum(s["rs"] for f in self.funds for s in f["spent"] if s["use"] == use))
        return max(0, money)

    def pay(self, use, rs, d, what):
        for f in self.eligible(use):
            part = min(rs, max(0, self.free(f, d)))
            if part > 0:
                f["spent"].append({"use": use, "rs": part, "day": label(d), "what": what})
                rs -= part
        return rs


def by_day(P, days):
    """The same plan as a to-do list for each day."""
    out = []
    for i, d in enumerate(days):
        d, todo = label(d), []
        if i == 0:
            live = [c for c in P["shelter"]["camps"] if c["people"]]
            todo.append(["shelter", f"Settle {sum(c['people'] for c in live)} people in {len(live)} camps, women and children in their own sections"])
        for c in P["shelter"]["camps"]:
            if c["people"] and d in c["shut"]: todo.append(["shelter", f"Keep {c['name']} empty today and move its families"])
        for f in P["budget"]:
            for s in f["spent"]:
                if s["day"] == d and s["use"] in ("shelter", "medical"): todo.append([s["use"], f"Hand out {s['what']}"])
        todo += [["food", f"Buy {b['kg']:,.0f} kg ration for Rs {b['rs']:,.0f}"] for b in P["food"]["buys"] if b["day"] == d]
        for t in P["transport"]["trips"]:
            if t["day"] == d: todo.append(["transport", f"{t['leave']} {t['vehicle']} takes {t['cargo']} to " + " and ".join(s["camp"] + (f" ({s['kg']:,.0f} kg)" if s["kg"] else "") for s in t["stops"])])
        row = P["food"]["rows"][i]
        todo.append(["food", f"Give out {row['give']:,.0f} kg ration" + ("" if row["give"] >= row["need"] - .01 else f" (short of {row['need']:,.0f} kg)")])
        todo += [["medical", f"{x['name']} visits " + ", ".join(f"{v['camp']} {v['from']}-{v['to']}" for v in x["visits"])] for x in P["shifts"]["doctors"] if d not in x["off"]]
        out.append({"day": d, "todo": todo})
    return out


def build(w):
    P = {"decisions": [], "short": [], "missing": [], "standing": []}
    def decide(area, text, rule, *src):
        P["decisions"].append({"area": area, "text": text, "rule": rule, "src": sorted({s for s in src if s})})
    def short(area, text, *src):
        P["short"].append({"area": area, "text": text, "src": sorted({s for s in src if s})})
    def fact(key, default, what, i=0):
        v, s = w.value(key, default, i)
        if s is None: P["missing"].append(f"{what}: not stated in any message, using {default:g}")
        return v, s

    # ---- dates and people
    f = w.get("dates")
    start = day(f["v"][0]) if f else None
    start = start or max(w.dates.values()) + timedelta(1)
    end = (day(f["v"][1]) if f else None) or start + timedelta(4)
    if end < start: end = end.replace(year=end.year + 1)
    days = [start + timedelta(i) for i in range((end - start).days + 1)]
    size, s_size = fact("family_size", 5, "People per family")
    fam, ppl = w.count("families"), w.count("people")
    if fam: families, s_fam, why = fam
    elif ppl: families, s_fam, why = ceil(ppl[0] / size), ppl[1], ppl[2]
    else: families, s_fam, why = 0, None, "no count in any message"
    people = int(round(families * size)) if fam or not ppl else ppl[0]
    share, s_share = fact("wc_share", 70, "Share of women and children (%)")
    decide("shelter", f"Plan for {families} families, {people} people", f"Rule C1: {why}", s_fam, s_size)

    # ---- vehicles
    fleet, powered = [], {match(f["v"][0], list(w.named("vehicle"))) for f in w.lists["powered"]}
    for n, f in w.named("vehicle").items():
        delta = [x for x in w.lists["fleet"] if match(x["v"][0], list(w.named("vehicle"))) == n
                 and (w.dates[x["src"]], x["src"]) > (w.dates[f["src"]], f["src"])]
        count = int(num(f["v"][1], 1) + sum(num(x["v"][1]) for x in delta))
        cap = next((num(c["v"][1]) for k, c in w.named("cap").items() if "trip" in c["v"][2] and words(k) & words(n)), None)
        fleet.append({"name": n, "count": max(0, count), "kg": num(f["v"][2]), "rs": num(f["v"][3]),
                      "cold": n in powered, "src": f["src"], "trips": cap,
                      "changed": [x["src"] for x in delta]})
    def shut_days(name):
        out = set()
        for n, f in w.named("shut").items():
            if words(n) == words(name) or match(n, [name]) and words(n) <= words(name):
                a, b = day(f["v"][1]) or start, day(f["v"][2]) or end
                out |= {d for d in days if a <= d <= b}
        return out
    def allowed(camp):
        f = w.get("reach", camp)
        if not f or f["v"][1].lower() in ("all", ""): return {v["name"] for v in fleet}
        named = {v["name"] for v in fleet if words(v["name"]) & words(f["v"][1])}
        if not named:                                   # double-check against the sentence about this camp
            for part in re.split(r"[.;\n]", w.text[f["src"]]):
                if words(camp) & words(part):
                    named |= {v["name"] for v in fleet if words(v["name"]) & words(part)}
        return named
    cold = [v for v in fleet if v["cold"] and v["count"]]

    # ---- shelter
    camps = []
    for n, f in w.named("camp").items():
        limit = min([num(f["v"][1])] + [num(c["v"][1]) for k, c in w.named("cap").items() if "people" in c["v"][2] and match(k, [n])])
        ways, off = allowed(n), shut_days(n)
        road = w.get("reach", n)
        camps.append({"name": n, "cap": int(limit), "src": f["src"], "ways": sorted(ways), "off": len(off), "shut": [label(d) for d in sorted(off)],
                      "cold": bool(ways & {v["name"] for v in cold}) or not cold, "road": road["src"] if road else None})
    left = families
    usable = [c for c in camps if c["off"] < len(days) and (c["ways"] or not fleet)]
    for c in sorted(usable, key=lambda c: (c["off"], not c["cold"], -c["cap"])):
        c["families"] = min(left, floor(c["cap"] / size))
        left -= c["families"]
    spare = int(round(left * size))                     # people whose family did not fit whole
    for c in camps:
        c.setdefault("families", 0)
        c["people"] = int(round(c["families"] * size))
        extra = min(spare, c["cap"] - c["people"]) if c in usable else 0
        if extra:                                       # family size is an average: smaller families use the last places
            c["people"] += extra; spare -= extra
            c["families"] = round(c["people"] / size, 1)
        c["wc"] = min(c["people"], ceil(c["people"] * share / 100))
        c["other"] = c["people"] - c["wc"]
        if c not in usable:
            decide("shelter", f"{c['name']} is not used", "closed for the whole operation" if c["off"] else "no vehicle can reach it", c["road"], c["src"])
    for n, f in w.named("group").items():
        need, many = words(f["v"][2]), int(num(f["v"][1]))
        good = [c for c in camps if c["people"] and any(match(h["v"][0], [c["name"]]) and (h["src"] == f["src"] or words(h["v"][1]) & need or not need) for h in w.lists["has"])]
        src_has = [h["src"] for h in w.lists["has"]]
        who = f"{many or ''} {n}".strip()
        if good: decide("shelter", f"{who}: housed in {' or '.join(c['name'] for c in good)}, places kept for them", f"Rule S3: their camp must have {f['v'][2]}", f["src"], *src_has)
        else: short("shelter", f"{who} need a camp with {f['v'][2] or 'special access'}, and no message names one. Confirm with the district first.", f["src"])
    for c in camps:
        if c["people"] and c["shut"]:
            room = sum(x["cap"] - x["people"] for x in camps if x in usable and not x["off"])
            when, f_shut = ", ".join(c["shut"]), next((f["src"] for n, f in w.named("shut").items() if match(n, [c["name"]])), None)
            decide("shelter", f"{c['name']} must be empty on {when}: {min(room, c['people'])} people move to free places in other camps", "camp not available that day", f_shut)
            if c["people"] > room:
                short("shelter", f"{when}: {c['people'] - room} people from {c['name']} need another site. Women and children take the free places first.", f_shut)
    left = ceil(spare / size)
    if left:
        short("shelter", f"{left} families ({spare} people) do not fit in the open camps. Families with children are placed first; ask the district for another site.")
    for c in camps:
        if c["people"]: decide("shelter", f"{c['name']}: {c['people']} people of {c['cap']} places", "Rule S1: never above camp capacity", c["src"])
    decide("shelter", "Families are kept whole; easily reached camps fill first", "so medicine and food arrive on good roads", *[c["src"] for c in camps])
    sep = [f["src"] for f in w.named("separate").values()]
    decide("shelter", f"Every camp has its own women-and-children section ({share:g}% of places)", "Rule S2: separate section", s_share, *sep)
    P["shelter"] = {"camps": camps, "unplaced": left}

    bank = Ledger(w, start)
    # ---- medical
    items = sorted({f["v"][0] for f in w.lists["cold"] if f["v"][0]})
    s_cold = [f["src"] for f in w.lists["cold"]]
    rate, s_rate, unit = w.price("medicine", start)
    heads = families if unit == "family" else people
    packs = heads
    if rate:
        packs = min(heads, floor(bank.can("medical", start) / rate))
        bank.pay("medical", packs * rate, start, f"{packs} medicine packs")
        if packs < heads:
            short("medical", f"Money covers {packs} of {heads} medicine packs: women and children first, then the sick and elderly, then others.", s_rate)
        decide("medical", f"{packs} medicine packs at Rs {rate:g} = Rs {packs * rate:,.0f}", "one pack per " + (unit or "person"), s_rate)

    # ---- food: buy as early as released money allows
    kg, s_kg = fact("ration", 3, "Ration kg per family per day")
    r = w.get("ration")
    daily = kg * (people if r and "person" in r["v"][1].lower() else families)
    total = daily * len(days)
    supply = next((num(c["v"][1]) for c in w.named("cap").values() if "kg/day" in c["v"][2].lower()), None)
    buys, bought = [], 0
    for i, d in enumerate(days):
        price, s_price, _ = w.price("ration", d)
        want = total - bought
        if price:
            can = floor(bank.can("food", d) / price)
            if can < want and daily:                    # cannot buy everything yet: buy whole days
                can = max(floor(can / daily) * daily, min(can, max(0, daily * (i + 1) - bought)))
            want = min(want, can)
        if supply: want = min(want, supply)
        if want > 0:
            if price: bank.pay("food", want * price, d, f"{want:,.0f} kg ration")
            buys.append({"day": label(d), "d": d, "kg": want, "price": price or 0, "rs": want * (price or 0), "src": s_price})
            bought += want
    rows, stock = [], 0
    for d in days:
        stock += sum(b["kg"] for b in buys if b["d"] == d)
        give = min(stock, daily)
        stock -= give
        rows.append({"day": label(d), "need": daily, "give": give})
        if give < daily - .01:
            short("food", f"{label(d)}: {give:,.0f} of {daily:,.0f} kg. Women and children get full rations first; the rest is shared equally.")
    decide("food", f"{total:,.0f} kg = {daily:,.0f} kg a day x {len(days)} days", "ration size x resolved count", s_kg, s_fam, f and w.get("dates")["src"] if w.get("dates") else None)
    for b in buys:
        decide("food", f"Buy {b['kg']:,.0f} kg on {b['day']} at Rs {b['price']:g} = Rs {b['rs']:,.0f}", "newest price, paid from released food money", b["src"])
    P["food"] = {"daily": daily, "total": total, "rows": rows, "buys": [{k: v for k, v in b.items() if k != "d"} for b in buys]}

    # ---- transport
    window = next((f for n, f in w.named("hours").items() if n.lower() in ("all", "road") or match(n, [v["name"] for v in fleet])), None)
    opens = hour((w.get("camp_hours") or {"v": ["8"]})["v"][0], 8)
    leave = max(opens, span(window["v"][1], opens, 24)[0]) if window else opens
    trips, owed, live = [], {c["name"]: 0 for c in camps}, [c for c in camps if c["people"]]
    housed = sum(c["families"] for c in live) or 1
    plain = [v for v in fleet if not v["cold"]]
    ship_cold = next((d for d in days if any(d not in shut_days(v["name"]) for v in cold)), None)
    if cold and ship_cold:
        van = next(v for v in cold if ship_cold not in shut_days(v["name"]))
        stops = [c["name"] for c in live if van["name"] in c["ways"]]
        if stops:
            trips.append({"day": label(ship_cold), "d": ship_cold, "vehicle": van["name"], "cargo": "medicine", "kg": None, "cap": van["kg"],
                          "cold": True, "rs": van["rs"], "stops": [{"camp": s, "kg": None} for s in stops], "src": [van["src"], *s_cold]})
        decide("medical", f"All medicines travel in the {van['name']} (powered cold box)", "Rule T3: cold chain for the whole trip", van["src"], *s_cold)
        for c in live:
            if van["name"] not in c["ways"]:
                decide("medical", f"{c['name']} cannot be reached by the {van['name']}: its medicines are held at {stops[0] if stops else 'the depot'}, "
                       "and families needing cold medicines are housed there", "Rule T3 outranks convenience", c["road"], van["src"])
    elif live:
        short("medical", "No vehicle with a powered cold box is available: cold medicines must not move until one is found.", *s_cold)
    for d in days:
        load = sum(b["kg"] for b in buys if b["d"] == d)
        given = 0
        for i, c in enumerate(live):                    # last camp takes the rounding
            part = load - given if i == len(live) - 1 else round(load * c["families"] / housed)
            owed[c["name"]] += part; given += part
        used = {v["name"]: 0 for v in fleet}
        groups = {}
        for c in live:
            ways = frozenset(n for n in c["ways"] if n in {v["name"] for v in plain}) or frozenset(c["ways"])
            groups.setdefault(ways, []).append(c["name"])
        for ways, names in sorted(groups.items(), key=lambda g: len(g[0])):
            while sum(owed[n] for n in names) > .01:
                rest = sum(owed[n] for n in names)
                for lap in range(1, 4):                 # every vehicle goes once before any goes twice
                    free = [v for v in fleet if v["name"] in ways and v["kg"] and d not in shut_days(v["name"])
                            and used[v["name"]] < v["count"] * min(lap, v["trips"] or 3)]
                    if free: break
                if not free: break
                fits = [v for v in free if v["kg"] >= rest]
                v = min(fits, key=lambda v: v["rs"]) if fits else max(free, key=lambda v: v["kg"])
                used[v["name"]] += 1
                room, stops = v["kg"], []
                for n in names:
                    put = min(room, owed[n])
                    if put > 0: stops.append({"camp": n, "kg": put}); owed[n] -= put; room -= put
                trips.append({"day": label(d), "d": d, "vehicle": v["name"], "cargo": "ration", "kg": v["kg"] - room, "cap": v["kg"], "cold": v["cold"],
                              "rs": v["rs"], "stops": stops, "src": [v["src"], *v["changed"], *[c["road"] for c in live if c["name"] in names and c["road"]]]})
    if sum(owed.values()) > 1:
        short("transport", f"{sum(owed.values()):,.0f} kg cannot be delivered with the vehicles available.")
    for t in trips:
        t["leave"] = clock(leave)
        unpaid = bank.pay("transport", t["rs"], t.pop("d"), f"{t['vehicle']} trip, {t['cargo']}")
        if unpaid > 0: short("transport", f"Rs {unpaid:,.0f} missing for the {t['vehicle']} trip on {t['day']}")
    big = max(plain or fleet, key=lambda v: v["kg"], default=None)
    loads = ceil(total / big["kg"]) if big and big["kg"] else 0
    if big: decide("transport", f"{loads} {big['name']} loads needed: {total:,.0f} kg / {big['kg']:,.0f} kg each", "Rule T1: weight limit", big["src"])
    for c in live:
        if c["road"]: decide("transport", f"{c['name']} is supplied only by: {', '.join(c['ways'])}", "Rule T2: closed road avoided", c["road"])
    P["transport"] = {"trips": trips, "loads": loads, "load_vehicle": big["name"] if big else "", "fleet": fleet}

    # ---- bedding, then anything else the messages ask for
    rate, s_rate, unit = w.price("bedding", start)
    if rate:
        need = people if unit == "person" else families
        kits = min(need, floor(bank.can("shelter", start) / rate))
        bank.pay("shelter", kits * rate, start, f"{kits} bedding kits")
        decide("shelter", f"{kits} bedding kits at Rs {rate:g} = Rs {kits * rate:,.0f}", f"one per {unit or 'family'}", s_rate)
        if kits < need: short("shelter", f"Money covers {kits} of {need} bedding kits: families with young children first.", s_rate)
    for n, f in w.named("need").items():
        if words(n) & {"ration", "bedding", "medicine"}: continue     # already planned above
        per, area = f["v"][3].lower(), next((a for a in ("food", "medical", "shelter", "transport") if a in f["v"][4].lower()), "shelter")
        qty = num(f["v"][1]) * (people if "person" in per else families) * (len(days) if "day" in per else 1)
        text, (rate, s_rate, _) = f"{qty:,.0f} {f['v'][2]} of {n} ({f['v'][1]} per {per})", w.price(n.lower(), start)
        if rate:
            unpaid = bank.pay(area, qty * rate, start, f"{n}")
            if unpaid > 0: short(area, f"Rs {unpaid:,.0f} missing for {n}", s_rate)
        P["standing"].append({"area": area, "text": text, "src": f["src"]})

    # ---- budget
    for f in bank.funds:                                # shown as payments so every balance adds up
        for what, paid, s in f.get("old", []):
            f["spent"].append({"use": next(iter(sorted(f["uses"]))), "rs": paid, "day": "before", "what": f"{what} (already paid)"})
            decide("budget", f"Rs {paid:,.0f} of {f['name']} was already spent on {what}", "only what is left can be planned", s)
    P["budget"] = [{"name": f["name"], "uses": sorted(f["uses"]), "total": f["total"] or sum(a for _, a, _ in f["rel"]), "src": f["src"],
                    "releases": [{"day": label(d), "rs": a} for d, a, _ in f["rel"]], "spent": f["spent"],
                    "left": (f["total"] or sum(a for _, a, _ in f["rel"])) - sum(s["rs"] for s in f["spent"])} for f in bank.funds]
    for f in P["budget"]:
        decide("budget", f"{f['name']}: Rs {f['total'] - f['left']:,.0f} of Rs {f['total']:,.0f} used, for {' and '.join(f['uses'])} only",
               "Rule B1: funds never cross", f["src"], *[x["src"] for x in w.lists["lock"]])

    # ---- shifts
    shut = hour((w.get("camp_hours") or {"v": ["", "20"]})["v"][1], 20)
    if shut <= opens: shut += 24
    length, s_len = fact("shift", 6, "Shift length in hours")
    most, s_max = fact("max_hours", 8, "Maximum volunteer hours a day")
    vols, s_vol = 0, None
    for f in w.lists["volunteers"]:
        vols, s_vol = num(f["v"][0]), f["src"]
    for key, sign in (("volunteers_new", 1), ("volunteers_left", -1)):
        vols += sign * sum(num(f["v"][0]) for f in w.lists[key] if (w.dates[f["src"]], f["src"]) > (w.dates.get(s_vol, w.dates[f["src"]]), s_vol or 0))
    vols = int(max(0, vols))
    slots = max(1, ceil((shut - opens) / length - .01))
    hours, grid = {i: 0 for i in range(1, vols + 1)}, []
    for s in range(slots):
        a, b = opens + s * length, min(shut, opens + (s + 1) * length)
        busy = set()
        for c in sorted(live, key=lambda c: -c["people"]):
            m = w.get("min_shift", c["name"]) or w.get("min_shift", "all") or next(iter(w.named("min_shift").values()), None)
            need = int(num(m["v"][1], 1)) if m else 1
            team = sorted((v for v in hours if v not in busy and hours[v] + b - a <= most), key=lambda v: (hours[v], v))[:need]
            for v in team: hours[v] += b - a; busy.add(v)
            grid.append({"shift": s + 1, "from": clock(a), "to": clock(b), "camp": c["name"], "need": need, "team": team, "src": m["src"] if m else None})
            if len(team) < need:
                short("shifts", f"{c['name']} shift {s + 1}: {len(team)} of {need} volunteers. Camps with most people are staffed first.", s_vol)
    doctors = []
    for n, f in w.named("doctor").items():
        a, b = span(f["v"][1], opens, shut)
        a, b = max(opens, a), min(shut, b)
        visit, at = [], a
        for i, c in enumerate(live):
            stop = b if i == len(live) - 1 else at + round((b - a) * c["people"] / (people or 1) * 2) / 2
            stop = min(b, stop)
            if stop > at: visit.append({"camp": c["name"], "from": clock(at), "to": clock(stop)}); at = stop
        off = sorted(shut_days(n))
        doctors.append({"name": n, "from": clock(a), "to": clock(b), "until": b, "visits": visit, "off": [label(d) for d in off], "src": f["src"]})
        decide("shifts", f"{n} is on duty {clock(a)} to {clock(b)} every day" + (f" except {', '.join(label(d) for d in off)}" if off else ""),
               "Rule M1: doctor's stated hours", f["src"])
    if not doctors: short("medical", "No doctor is named in any message.")
    decide("shifts", f"{vols} volunteers, {slots} shifts of {length:g} h, nobody above {max(hours.values(), default=0):g} h a day", f"Rule V1: limit {most:g} h", s_vol, s_len, s_max)
    P["shifts"] = {"grid": grid, "volunteers": vols, "max": most, "worked": max(hours.values(), default=0), "doctors": doctors, "slots": slots}
    P["medical"] = {"packs": packs, "heads": heads, "cold": items, "doctors": doctors, "trips": [t for t in trips if t["cargo"] == "medicine"]}

    # ---- constraints of a kind the planner has no arithmetic for still bind the people on the ground
    for f in w.lists["rule"]:
        area = next((a for a in ("shelter", "food", "transport", "medical", "budget", "shifts") if a in f["v"][0].lower()), "shelter")
        P["standing"].append({"area": area, "text": f["v"][1], "src": f["src"]})
    for n, f in w.named("reserve").items():
        P["standing"].append({"area": "budget", "text": f"{n}: Rs {num(f['v'][1]):,.0f} stays unspent (kept)", "src": f["src"]})
    for key in ("hours", "shut"):
        for n, f in w.named(key).items():
            text = f"{n}: travel only {f['v'][1]}" if key == "hours" else f"{n}: not available" + "".join(f" {w_} {label(day(x))}" for w_, x in (("from", f["v"][1]), ("to", f["v"][2])) if day(x))
            P["standing"].append({"area": "transport", "text": text, "src": f["src"]})
    for n, f in w.named("cap").items():
        P["standing"].append({"area": "transport", "text": f"{n}: at most {f['v'][1]} {f['v'][2]}", "src": f["src"]})
    P["key"] = {"families": families, "people": people, "ration_kg": total, "truckloads": loads, "days": len(days),
                "from": label(start), "to": label(end), "spent": sum(f["total"] - f["left"] for f in P["budget"]), "why_count": why, "src_count": s_fam}
    P["priority"] = PRIORITY
    P["daily"] = by_day(P, days)
    return P
