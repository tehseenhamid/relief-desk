"""Reading: the only place a language model is used.

The model turns messy English / Roman Urdu into short fact lines. It never adds,
compares, or decides anything: planner.py and rules.py do that in plain code.
"""
import json, os, re, shutil, subprocess, tempfile, time

MODEL = "claude-haiku-5-5"   # small model: this is extraction, not reasoning

PROMPT = """You read flood-relief messages in English and Roman Urdu. This is plain transcription: answer at once, without thinking first. Output facts only, as lines. Never calculate, never judge whether a message is right.
Dates MM-DD, times 24h HH:MM, plain numbers. Leave unknown fields empty. Include outdated facts too. Write only lines the message supports.
Every message must appear, adverts too. Each starts with: id|sender|RANK|AREA|date
RANK: authority (district, NGO head, finance), lead (coordinator, donor, supplier), field (driver, volunteer, villager), outside. AREA: shelter food transport medical budget shifts
Then one line per fact it states:
family_size|people per family
families|number   (the sender's own count of displaced families, even if it disputes another; skip counts quoted from others)
families_part|place|number   (one of several places that add up)
families_new|number   (more have arrived since the last count)
families_left|number   (went home)
people|number   (only when people, not families, are counted)
wc_share|percent women and children
camp|name|capacity in people
separate|camp or all|group kept apart
reach|camp|NAMES   (a road change decides who can get to this camp. NAMES = every type still able to, such as boat, bus; all = road open again; none = nobody at all. Only for camps the message names)
shut|camp, vehicle or person|first date|last date   (closed, booked, broken or away on those dates)
dates|first day|last day
ration|kg|family/day or person/day
count_rule|higher, lower, latest or official   (only if the message says how to settle counts that disagree)
fund|name|total Rs|allowed uses from: food medical shelter transport any
release|fund name|Rs|date
lock|yes   (money may not move between funds)
reserve|fund name|Rs that must be left over   (only if the message asks to keep some back)
price|ITEM|Rs|kg, family, person or unit|start date if stated, +1 if it says tomorrow   (every cost or rate. ITEM = ration, bedding, medicine or another item)
vehicle|type|how many|kg each|Rs per trip
powered|vehicle type that has a generator or power for a cold box or fridge
fleet|type|change in number such as -1   (broken down or added; then no vehicle line)
cold|items that need a powered cold box
doctor|name|from-until   (like 10:00-15:00, or -15:00 when only the end is given)
volunteers|number
volunteers_new|number
volunteers_left|number
max_hours|hours per person per day
camp_hours|open|close
shift|hours
min_shift|camp or all|volunteers per shift
hours|vehicle, road or all|from-until   (travel allowed only then)
cap|subject|number|trips/day, kg/day, people or Rs
need|item|quantity|unit|family, person, family/day or person/day|AREA   (an extra supply people must get, never a price)
rule|AREA|any other constraint no line above can hold, under 15 words, English
skip|reason   (nothing the plan needs)
Someone offering, asking or planning to do something is not a changed limit. Write only a do line for it:
do|carry|vehicle|kg, or days of ration like 30d for a month, or empty|ration, medicine or other|camp
do|spend|fund name|Rs|use
do|house|camp|number|people or families
do|mix|camp or all   (men placed in the women and children section, or no separate section)
do|work|who|hours per day|until time
Use one name per camp, vehicle and fund throughout."""


def split_messages(text):
    """Cut a file into messages without changing a word of them."""
    text = text.replace("\r\n", "\n").replace("﻿", "").strip()
    lines = text.split("\n")
    num = re.compile(r"^\s*(?:[-=*#\[(]+\s*)?(?:(?:message|msg|no\.?)\s*)?#?\s*(\d{1,3})\s*(?:[.):|\]\t/,-]|of\b|$|\s{2,})", re.I)
    starts, want = [], None
    for i, line in enumerate(lines):
        m = num.match(line)
        if m and (want is None and int(m[1]) <= 100 or want is not None and int(m[1]) == want):
            starts.append(i)
            want = int(m[1]) + 1
    if len(starts) < 2:
        starts = [i for i, l in enumerate(lines) if re.match(r"^\s*\W*(from|sender)\b\W*:", l, re.I)]
    if len(starts) >= 2:
        # anything above the first message (a title) travels with it, so nothing is lost
        cuts = [0] + starts[1:] + [len(lines)]
        blocks = ["\n".join(lines[a:b]) for a, b in zip(cuts, cuts[1:])]
    else:
        blocks = re.split(r"\n\s*(?:[-=*_]{3,}\s*)?\n+|\n\s*[-=*_]{3,}\s*\n", text)
    return [b.strip() for b in blocks if re.search(r"\w", b)]


# ---------------------------------------------------------------- model access
def _env():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if os.path.exists(path):
        for line in open(path):
            k, _, v = line.strip().partition("=")
            if k and v:
                os.environ.setdefault(k, v.strip("\"'"))


def _usage(u):
    """Token counts exactly as the model reported them; cached input is still input."""
    inp = sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return {"input": inp, "output": u["output_tokens"], "total": inp + u["output_tokens"]}


def _via_sdk(user, timeout):
    import anthropic
    r = anthropic.Anthropic(timeout=timeout, max_retries=0).messages.create(
        model=MODEL, max_tokens=8000, system=PROMPT,
        thinking={"type": "disabled"}, output_config={"effort": "low"},
        messages=[{"role": "user", "content": user}])
    if r.stop_reason == "refusal":
        raise RuntimeError("model declined the request")
    return "".join(b.text for b in r.content if b.type == "text"), r.model, _usage(r.usage.to_dict())


def _via_login(user, timeout):
    """Same model through the Claude Code login, for a laptop without an API key."""
    cmd = [shutil.which("claude") or "claude", "-p", "--model", MODEL, "--system-prompt", PROMPT,
           "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands",
           "--no-session-persistence", "--effort", "low", "--output-format", "json"]
    env = dict(os.environ, MAX_THINKING_TOKENS="0")
    p = subprocess.run(cmd, input=user, capture_output=True, text=True, timeout=timeout,
                       cwd=tempfile.gettempdir(), env=env)
    d = json.loads(p.stdout)
    if d.get("is_error"):
        raise RuntimeError(str(d.get("result"))[:200])
    used = [m for m, v in d["modelUsage"].items() if v["outputTokens"]]
    return d["result"], ", ".join(used), _usage(d["usage"])


def call_model(user, timeout):
    _env()
    t = time.time()
    rec = {"area": "reading", "model": MODEL, "input": PROMPT + "\n\n" + user, "output": "", "tokens": None, "error": None}
    try:
        fn = _via_sdk if os.environ.get("ANTHROPIC_API_KEY") else _via_login
        if fn is _via_login:
            rec["wrapper"] = "called through the Claude Code login, which adds its own short preamble; those tokens are included above"
        rec["output"], rec["model"], rec["tokens"] = fn(user, timeout)
    except Exception as e:                       # a model failure must never crash the plan
        rec["error"] = f"{type(e).__name__}: {str(e)[:200]}"
    rec["seconds"] = round(time.time() - t, 1)
    return rec


# ---------------------------------------------------------------- parsing
KEYS = set(re.findall(r"^(\w+)\|", PROMPT, re.M))


# which field must hold a number above zero for the fact to mean anything
NEEDS_NUMBER = {"family_size": 1, "families": 1, "families_part": 2, "families_new": 1, "families_left": 1, "people": 1,
                "wc_share": 1, "camp": 2, "ration": 1, "fund": 2, "reserve": 2, "release": 2, "price": 2, "vehicle": 2, "fleet": 2,
                "volunteers": 1, "volunteers_new": 1, "volunteers_left": 1, "max_hours": 1, "shift": 1, "min_shift": 2, "dates": 1}


WORTH_A_RETRY = ("camp", "families", "fund", "price", "doctor", "ration", "reach")


def drastic(parts):
    """Cutting a camp off completely is believed only when a second reading agrees."""
    return parts[0] == "reach" and parts[2].strip().lower() == "none"


def complete(parts):
    if parts[0] in ("doctor", "hours"):
        return any(re.search(r"\d", p) for p in parts[2:])
    if parts[0] == "vehicle" and any(p and not p[0].isdigit() for p in parts[3:5]):
        return False
    if parts[0] == "reach" and (len(parts) < 3 or re.fullmatch(r"(only )?(vehicles?|names?)?( types?)?", parts[2].strip().lower())):
        return False                                    # the model copied the placeholder instead of filling it in
    i = NEEDS_NUMBER.get(parts[0])
    return i is None or len(parts) > i and bool(re.search(r"[1-9]", parts[i]))


def parse(output, ids, first=True):
    """Keep well-formed lines only. A bad line is dropped and reported, never guessed at."""
    facts, bad, src = [], [], None
    for line in output.splitlines():
        if not line.strip(" `"):
            continue
        parts = [p.strip() for p in line.strip().strip("`").split("|")]
        head = re.sub(r"^\[?(\d+)\]?([\s-]+\d+)?$", r"\1", parts[0])   # 3, [3] and "[3] 3" all mean message 3
        if head.isdigit() and int(head) in ids:
            src, parts = int(head), parts[1:]
            if parts and parts[0] not in KEYS:
                facts.append({"src": src, "key": "from", "v": parts + [""] * 6})
                continue
        if parts[0] in KEYS and not any(parts[1:]):
            continue                                    # an empty line says nothing
        if src and len(parts) > 1 and parts[0] in KEYS and complete(parts) and not (first and drastic(parts)):
            facts.append({"src": src, "key": parts[0], "v": parts[1:] + [""] * 6})
        elif src:
            bad.append((src, line.strip()))
    # an unusable line matters only if the same fact was not also given properly
    good = {(f["src"], f["key"]) for f in facts}
    bad = [(i, b) for i, b in bad if (i, b.split("|")[0]) not in good]
    return facts, bad


def read(messages, context, budget_s, on_call):
    """One call for all messages; a second call only for messages the first one missed."""
    todo, facts, notes, held = list(messages), [], [], []
    deadline = time.time() + budget_s
    for attempt in range(2):
        left = deadline - time.time()
        if not todo or left < 5:
            break
        user = (context + "\n\n" if context else "") + "\n".join(f"[{m['id']}] {m['text']}" for m in todo)
        rec = call_model(user, left * (0.6 if attempt == 0 else 1))
        on_call(rec)
        got, bad = parse(rec["output"], {m["id"] for m in todo}, attempt == 0)
        notes += [f"Message {i}: unusable line from the model ignored: {b}" for i, b in bad]
        for f in [f for f in got if f["key"] == "from" and f["v"][1].lower() == "outside"]:
            if not any(g["src"] == f["src"] and g is not f for g in got):     # an outsider with nothing to say
                got.append({"src": f["src"], "key": "skip", "v": ["no facts for the plan"] + [""] * 6})
        again = {i for i, b in bad if b.split("|")[0] in WORTH_A_RETRY and "|0|" not in b + "|"
                 and not any(f["src"] == i and f["key"] == "do" for f in got)} if attempt == 0 else set()
        seen = {f["src"] for f in got if f["key"] != "from"}
        spare = [f for f in got if f["src"] in again]          # used only if the second reading fails
        facts = [f for f in facts if f["src"] not in seen] + [f for f in got if f["src"] not in again]
        held = (held if attempt else []) + spare
        todo = [m for m in todo if m["id"] not in seen or m["id"] in again]
    have = {f["src"] for f in facts if f["key"] != "from"}
    facts += [f for f in held if f["src"] not in have]
    have |= {f["src"] for f in held}
    return facts, [m["id"] for m in messages if m["id"] not in have], notes
