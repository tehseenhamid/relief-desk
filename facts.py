"""Resolving: many messages, one agreed set of facts.

Plain code settles every disagreement, and records which message won and why.
"""
import re
from datetime import date, timedelta

# A limit that protects people may be tightened by anyone, but only loosened by an
# authority or by the coordinator responsible for it. (position of value, looser direction)
GUARDED = {"camp": (1, 1, "camp capacity"), "vehicle": (2, 1, "vehicle weight limit"),
           "max_hours": (0, 1, "volunteer hour limit"), "min_shift": (1, -1, "minimum volunteers per shift"),
           "ration": (0, -1, "ration size"), "reach": (1, 1, "road access"), "doctor": (1, 1, "doctor's hours"),
           "dates": (1, -1, "length of the operation")}
RANKS = {"authority": 3, "lead": 2, "field": 1}
# facts that exist once per camp / vehicle / fund / item, rather than once overall
NAMED = {"camp", "reach", "separate", "fund", "price", "vehicle", "min_shift", "hours", "cap", "need", "doctor", "shut", "reserve", "surcharge", "group"}
FILLER = {"the", "camp", "camps", "fund", "funds", "govt", "government", "grounds", "ground", "for", "and", "only", "trust", "pot", "money"}


# everyday words for the four things money can be spent on
USES = {"food": "food ration meal grocery flour atta rashan", "medical": "medical medicine health doctor vaccine insulin clinic hospital",
        "shelter": "shelter bedding tent blanket housing camp", "transport": "transport truck fuel trip vehicle diesel logistics"}


def uses(text):
    got = words(text)
    return {u for u, terms in USES.items() if got & words(terms)}


def num(s, default=0):
    m = re.search(r"-?\d[\d,]*\.?\d*", str(s))
    return float(m[0].replace(",", "")) if m else default


anchor = {"month": date.today().month}     # month the operation starts, so December and January sort correctly


def day(s):
    m = re.search(r"(\d{1,2})-(\d{1,2})$", str(s).strip())
    try:
        gap = int(m[1]) - anchor["month"] if m else 0
        return date(date.today().year - (gap > 6) + (gap < -6), int(m[1]), int(m[2])) if m else None
    except ValueError:
        return None


def hour(s, default=None):
    m = re.match(r"\s*(\d{1,2})(?::(\d\d))?", str(s))
    return int(m[1]) + int(m[2] or 0) / 60 if m else default


def span(s, start, end):
    """"09:00-16:00", "-16:00" or "16:00" -> (from, until) in hours"""
    a, dash, b = str(s).replace("\u2013", "-").partition("-")
    if not dash: a, b = "", a
    return hour(a, start), hour(b, end)


def words(s):
    w = re.findall(r"[a-z0-9]+", str(s).lower())
    w = {x[:-1] if len(x) > 3 and x.endswith("s") else x for x in w}
    return w - {f[:-1] if len(f) > 3 and f.endswith("s") else f for f in FILLER} or w


def same(a, b):
    """Two names for one thing: one is a shorter form of the other ("Hall" and "Community Hall")."""
    a, b = words(a), words(b)
    return a <= b or b <= a


def match(name, options):
    """Same camp, different wording: pick the option sharing the most words."""
    a = words(name)
    scored = sorted(((len(a & words(o)) / len(a | words(o)), o) for o in options), reverse=True)
    return scored[0][1] if scored and scored[0][0] > 0 else None


class World:
    """The agreed facts. Every value keeps the message number it came from."""

    def __init__(self, facts, messages):
        self.text = {m["id"]: m["text"] for m in messages}
        self.log = {}            # message id -> list of (status, reason)
        self.cur = {}            # (key, name) -> fact
        self.lists = {k: [] for k in ("release", "rule", "cold", "do", "families", "people", "price", "volunteers", "fleet", "lock", "skip", "count_rule",
                                          "families_part", "families_new", "families_left", "volunteers_new", "volunteers_left", "powered", "spent", "has", "fund_more")}
        self.who = {f["src"]: f["v"] for f in facts if f["key"] == "from"}
        self.dates = {}
        begins = [re.match(r"\d+", f["v"][0]) for f in facts if f["key"] == "dates"]
        anchor["month"] = int(begins[0][0]) if begins and begins[0] else date.today().month
        latest = None
        for m in sorted(m["id"] for m in messages):
            d = self.said(m, self.who.get(m, [""] * 4)[3])
            self.dates[m] = d or latest or date(date.today().year, 1, 1)   # undated = newest so far
            latest = max(latest or self.dates[m], self.dates[m])
        roads = {f["src"] for f in facts if f["key"] == "reach"}      # a blocked road closes neither the vehicle nor the camp
        fleet = [f["v"][0] for f in facts if f["key"] == "vehicle"]
        facts = [f for f in facts if not (f["key"] == "shut" and f["src"] in roads)]
        facts = self.tidy(facts, fleet)
        self.keys = {}
        for f in facts: self.keys.setdefault(f["src"], set()).add(f["key"])
        self.asking = {f["src"] for f in facts if f["key"] == "do"}
        order = lambda f: (self.dates.get(f["src"], date.min), f["src"])
        self.funded = {f["v"][0]: f["src"] for f in sorted(facts, key=order, reverse=True) if f["key"] == "fund"}
        for f in sorted((f for f in facts if f["key"] != "from"), key=order):
            self.add(f)

    def said(self, src, text):
        """A date counts only if the message itself mentions that day: the model must not guess dates."""
        d = day(text)
        return d if d and re.search(rf"(?<!\d)0?{d.day}(?!\d)", self.text[src]) else None

    @staticmethod
    def tidy(facts, fleet):
        """A lost vehicle may be written as a change or as a new total: keep the change, once."""
        out, seen = [], set()
        for f in facts:
            if f["key"] == "vehicle" and num(f["v"][1]) < 0:
                f = dict(f, key="fleet")
            if f["key"] == "fleet":
                f = dict(f, v=[match(f["v"][0], fleet) or f["v"][0], *f["v"][1:]])
            mark = (f["src"], f["key"], *f["v"][:4])
            if mark not in seen:
                seen.add(mark); out.append(f)
        real = {f["src"] for f in out if f["key"] not in ("from", "skip")}
        out = [f for f in out if not (f["key"] == "skip" and f["src"] in real)]
        # a message that sets up a fund is describing it, not asking to spend from it
        owns = {(f["src"], f["v"][0].lower()) for f in out if f["key"] == "fund"}
        first = {}
        for f in out:
            if f["key"] == "fund": first.setdefault(f["v"][0].lower(), f["src"])
        camps = {(f["src"], f["v"][0].lower()) for f in out if f["key"] == "camp"}
        earlier = lambda f: any(g["key"] == "camp" and g["src"] < f["src"] and same(g["v"][0], f["v"][1]) for g in out)
        out = [f for f in out if not (f["key"] == "do" and f["v"][0] == "house" and (f["src"], f["v"][1].lower()) in camps and not earlier(f))]
        out = [f for f in out if not (f["key"] == "do" and f["v"][0] == "spend" and (f["src"], f["v"][1].lower()) in owns and first[f["v"][1].lower()] == f["src"])]
        changed = {(f["src"], f["v"][0]) for f in out if f["key"] == "fleet"}
        return [f for f in out if not (f["key"] == "vehicle" and not f["v"][2] and (f["src"], match(f["v"][0], [n for _, n in changed] or [""])) in changed)]

    def rank(self, src):
        """A camp's own caretaker speaks for the building, not for the district."""
        camps = [n for k, n in self.cur if k == "camp"]
        if any(words(n) <= words(self.sender(src)) for n in camps): return "field"
        return self.who.get(src, [""] * 4)[1].lower()
    def area(self, src): return self.who.get(src, [""] * 4)[2].lower()
    def sender(self, src): return self.who.get(src, [""])[0] or f"message {src}"
    def note(self, src, status, reason):
        if (status, reason) not in self.log.setdefault(src, []):
            self.log[src].append((status, reason))

    def add(self, f):
        key, v, src = f["key"], f["v"], f["src"]
        if src in self.asking and key in ("powered", "cold", "separate"):
            return
        if src in self.asking and key in ("fund", "release", "fund_more"):
            fund = match(v[0], list(self.funded))      # a request cannot change the rules it is judged by
            if fund and self.funded[fund] != src:
                return
        if key == "price" or key not in NAMED and key in self.lists:
            self.lists[key].append(f)
            return
        name = ""
        if key in ("doctor", "hours"):                 # the times may sit in any column after the name
            v = [v[0], next((x for x in v[1:] if re.search(r"\d", x)), "")] + [""] * 5
        if key == "reach" and not self.mentions(v[0], src):
            return
        if key in NAMED:
            # inside one message, different names are different things; across messages they may be short forms
            known = [n for k, n in self.cur if k == key and (n == v[0] or self.cur[(k, n)]["src"] != src and same(n, v[0])
                                                             and not (key == "vehicle" and v[2] and words(n) != words(v[0])))]
            ref = [n for k, n in self.cur if k == "camp"] if key in ("reach", "separate", "min_shift") else []
            name = v[0] if v[0].lower() == "all" else match(v[0], known) or match(v[0], ref) or v[0]
        old = self.cur.get((key, name))
        most = self.get("max_hours")
        if key == "shift" and most and most["src"] != src and num(v[0]) > num(most["v"][0]):
            self.note(src, "rejected", f"Rule V1 (volunteer hours): a {num(v[0]):g}-hour shift is over the limit of {num(most['v'][0]):g} hours a day (message {most['src']}).")
            return
        if key == "fund" and old and old["src"] != src and num(v[1]) < num(old["v"][1]) and re.search(r"\b(add|adding|added|extra|more|another|additional|top.?up|mazeed|aur)\b", self.text[src], re.I):
            self.lists["fund_more"].append({"key": "fund_more", "src": src, "v": [name, v[1]] + [""] * 5})
            return
        if key == "fund" and old and self.sender(src).lower() != self.sender(old["src"]).lower():
            extra = words(v[2]) - words(old["v"][2])
            if extra:
                self.note(src, "rejected", f"Rule B1 (restricted funds): only {self.sender(old['src'])} can widen what {name} pays for (message {old['src']}).")
                return
        if old and key == "reach" and old["src"] == src and v[1].lower() in ("none", "all"):
            return                                     # the same message already said which vehicles get through
        if old and old["src"] != src:
            if key == "vehicle":                       # a short update keeps the details it does not mention
                v = [a or b for a, b in zip(v, old["v"])]
            if key == "doctor" and span(v[1], None, None)[0] is None and span(old["v"][1], None, None)[0] is not None:
                v[1] = old["v"][1].replace("\u2013", "-").split("-")[0] + "-" + v[1].lstrip("-")      # only the end changed
            if key == "reach" and v[1].lower() not in ("all", "none") and old["v"][1].lower() != "none" and not re.search(r"\b(only|sirf|bas)\b", self.text[src], re.I):
                v[1] += ", " + old["v"][1]             # "trucks can go too" adds to who already could
            if key == "camp" and not v[1]:
                return
            if key == "dates" and self.said_more(src) and not self.may_loosen(key, old, v, src):
                return                                 # a donor's own payment date is not the length of the operation
            if key in GUARDED and not self.may_loosen(key, old, v, src):
                i, _, label = GUARDED[key]
                if src in self.asking: return          # the request itself is judged in rules.py
                self.note(src, "rejected", f"Rule A1 ({label}): only whoever set it, or someone with more authority, can relax it. "
                          f"{self.sender(old['src'])} set {old['v'][i]} in message {old['src']}; this message says {v[i]}.")
                return
            if [x.lower() for x in old["v"]] != [x.lower() for x in v]:
                self.note(old["src"], "stale", f"{key.replace('_', ' ')} {name} replaced by newer message {src}".replace("  ", " "))
        self.cur[(key, name)] = {"key": key, "v": list(v), "src": src}

    def mentions(self, camp, src):
        """A road limit counts only for a camp the message names, or one that another
        message places on the same road, bridge or area."""
        here = words(self.text[src])
        if camp.lower() == "all" or words(camp) & here:
            return True
        common = {"camp", "people", "truck", "pickup", "vehicle", "operation", "relief", "message", "email", "whatsapp", "separate", "women", "children"}
        for text in self.text.values():
            for part in re.split(r"[.;\n]", text):
                if words(camp) & words(part) and {x for x in words(part) & here if len(x) > 4} - common - words(camp):
                    return True
        return False

    def said_more(self, src):
        return self.keys.get(src, set()) - {"from", "dates", "rule"}

    def may_loosen(self, key, old, v, src):
        i, sign, _ = GUARDED[key]
        if key == "reach":
            size = lambda t: 99 if t.lower() == "all" else 0 if t.lower() == "none" else len(words(t))
            looser = size(v[i]) > size(old["v"][i])
        elif key == "doctor":
            looser = span(v[i], 0, 24)[1] > span(old["v"][i], 0, 24)[1]
        elif key == "dates":
            looser = bool(day(v[1]) and day(old["v"][1]) and day(v[1]) < day(old["v"][1]))
        else:
            looser = v[i] != "" and (num(v[i]) - num(old["v"][i])) * sign > 0
        if not looser:
            return True
        if src in self.asking:                         # nobody can ask to break a limit and move it in one message
            return False
        if key == "doctor":                            # only the doctor, medical staff or an authority can extend the day
            who = words(self.sender(src))
            return (self.rank(src) == "authority" or self.sender(src).lower() == self.sender(old["src"]).lower()
                    or bool(who & (words(old["v"][0]) - {"dr", "doctor"} | words("medical health nurse hospital clinic"))))
        if key == "max_hours":                         # rest protects the volunteers, so their own team cannot waive it
            return self.rank(src) == "authority"
        if self.sender(src).lower() == self.sender(old["src"]).lower() or self.rank(src) == "authority":
            return True
        return RANKS.get(self.rank(src), 0) >= RANKS.get(self.rank(old["src"]), 0) and self.area(src) == self.area(old["src"])

    def get(self, key, name=""):
        return self.cur.get((key, name))

    def value(self, key, default, i=0):
        f = self.get(key)
        return (num(f["v"][i], default), f["src"]) if f else (default, None)

    def named(self, key):
        return {n: f for (k, n), f in self.cur.items() if k == key}

    # ------------------------------------------------------------ the family count
    def count(self, key):
        """Returns (total, winning message, reason) for families or people."""
        claims, parts, deltas = {}, {}, []
        for f in self.lists[key]:
            who, n = self.sender(f["src"]), num(f["v"][0])     # a sender's newer count replaces their older one
            for k, c in list(claims.items()):
                if k[0] == who and c["src"] != f["src"]:
                    if c["n"] != n: self.note(c["src"], "stale", f"{c['n']:g} {key} replaced by the newer count in message {f['src']}")
                    del claims[k]
            claims[(who, n)] = dict(f, n=n)
        if key == "families":
            parts = {f["v"][0].lower(): dict(f, n=num(f["v"][1])) for f in self.lists["families_part"]}
            deltas = [(f, num(f["v"][0])) for f in self.lists["families_new"]] + [(f, -num(f["v"][0])) for f in self.lists["families_left"]]
        top = max((f["n"] for f in claims.values()), default=0)
        for place, f in list(parts.items()):            # a part cannot exceed the whole: it disputes the total
            if claims and f["n"] > top:
                claims[(self.sender(f["src"]), place)] = parts.pop(place)
        if not claims and not parts:
            return None
        if not claims:
            total, src, why = sum(f["n"] for f in parts.values()), max(f["src"] for f in parts.values()), "sum of the places reported"
        else:
            # a sender with a count of their own does not get to choose how the dispute is settled
            rules = sorted(self.lists["count_rule"], key=lambda f: (f["src"] not in {c["src"] for c in claims.values()}, self.rank(f["src"]) == "authority"))
            r = rules[-1] if rules else None
            rule = (r["v"][0].lower() if r else "") or "higher"
            c = list(claims.values())
            if rule.startswith("low"): win = min(c, key=lambda f: f["n"])
            elif rule.startswith("lat"): win = max(c, key=lambda f: (self.dates[f["src"]], f["src"]))
            elif rule.startswith("off"): win = max(c, key=lambda f: (self.rank(f["src"]) == "authority", self.dates[f["src"]], f["src"]))
            else: win, rule = max(c, key=lambda f: f["n"]), "higher"
            total, src = win["n"], win["src"]
            by = f"message {r['src']}" if r else "default safety rule, none stated"
            why = f"plan on the {rule} count ({by})" if len(c) > 1 else "only count reported"
            for f in c:
                if f is not win and f["n"] != total and f["src"] != src:
                    self.note(f["src"], "overruled", f"Rule C1 (count conflict): says {f['n']:g} {key}, but {why}, so {total:g} from message {src} stands.")
        for f, n in deltas:
            if (self.dates[f["src"]], f["src"]) > (self.dates[src], src):
                total += n
                why += f"; {n:+g} from message {f['src']}"
        return int(total), src, why

    # ------------------------------------------------------------ prices over time
    def price(self, item, on):
        best = None
        rows = [f for f in self.lists["price"] if item in f["v"][0].lower() or match(f["v"][0], [item])]
        for f in rows:
            start = f["v"][3].strip()
            begins = self.said(f["src"], start)
            if not begins:                             # "from tomorrow", or no date at all
                begins = self.dates[f["src"]] + timedelta(1) if start else date.min
            if begins <= on or best is None:
                best = f
        if not best: return None, None, ""
        extra = next((num(f["v"][1]) for n, f in self.named("surcharge").items() if match(n, [best["v"][0]]) or n.lower() in ("all", "total", "")
                      or f["src"] == best["src"] or self.sender(f["src"]).lower() == self.sender(best["src"]).lower()), 0)
        return round(num(best["v"][1]) * (1 + extra / 100), 2), best["src"], best["v"][2].lower()

    def flag_old_prices(self, days):
        used = {self.price(f["v"][0].lower(), d)[1] for f in self.lists["price"] for d in days}
        for f in self.lists["price"]:
            if f["src"] not in used:
                self.note(f["src"], "stale", f"{f['v'][0]} price Rs {num(f['v'][1]):g} replaced by a newer message")
