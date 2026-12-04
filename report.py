"""The printable plan: one clean document a coordinator can hand out."""
from html import escape as e

CSS = """@page{size:A4;margin:14mm 14mm 16mm}*{box-sizing:border-box}
body{font:10.5pt/1.45 "Avenir Next","Segoe UI",Arial,sans-serif;color:#0e2a33;margin:0 auto;max-width:190mm;font-variant-numeric:tabular-nums;-webkit-print-color-adjust:exact;print-color-adjust:exact}
header{background:#0e2a33;color:#fff;padding:9mm 9mm 8mm;border-radius:3mm}h1{font-size:25pt;line-height:1.1;margin:0 0 2mm}header p{margin:0;color:#b9d3d8;font-size:11.5pt}
.k{display:grid;grid-template-columns:repeat(5,1fr);margin:5mm 0}.k div{padding:0 4mm;border-left:.4mm solid #bcd0d4}.k div:first-child{border:0;padding-left:0}.k b{display:block;font-size:18pt;line-height:1.2}.k span{color:#54707a}
h2{font-size:14.5pt;margin:8mm 0 2mm;padding-bottom:1mm;border-bottom:.7mm solid #0d6675;break-after:avoid}h3{font-size:11pt;margin:4mm 0 1mm;break-after:avoid}
table{width:100%;border-collapse:collapse}th{text-align:left;color:#54707a;font-weight:600}th,td{padding:1.6mm 3mm 1.6mm 0;border-bottom:.2mm solid #cfdcdf;vertical-align:top}tr{break-inside:avoid}.n{text-align:right}
.day{display:grid;grid-template-columns:20mm 1fr;border-bottom:.2mm solid #cfdcdf;padding:2.5mm 0;break-inside:avoid}.day b{font-size:12pt}.day ul{margin:0;padding:0;list-style:none}.day li{display:grid;grid-template-columns:22mm 1fr;padding:.4mm 0}.day i{font-style:normal;color:#0d6675;font-weight:600}
.warn{background:#fbeecb;border-radius:2mm;padding:3mm 4mm;margin:4mm 0;break-inside:avoid}.warn ul{margin:1mm 0 0;padding-left:5mm}small{color:#54707a;font-size:9.5pt}"""


def table(head, rows):
    cls = lambda i: ' class="n"' if head[i].startswith(">") else ""
    return ("<table><tr>" + "".join(f"<th{cls(i)}>{h.lstrip('>')}</th>" for i, h in enumerate(head)) + "</tr>"
            + "".join("<tr>" + "".join(f"<td{cls(i)}>{c}</td>" for i, c in enumerate(r)) + "</tr>" for r in rows) + "</table>")


def html(state):
    P = state.get("plan")
    if not P: return "<p>No plan yet.</p>"
    used = sum(r["total"]["total"] for r in state["runs"])
    spent = sum(r.get("cost", 0) for r in state["runs"])
    k, rs = P["key"], lambda x: f"Rs {x:,.0f}"
    out = [f'<!doctype html><html lang="en"><meta charset="utf-8"><title>Flood relief plan</title><style>{CSS}</style><header><h1>Flood relief plan</h1>'
           f"<p>{k['from']} to {k['to']}, {k['days']} days. Made with {used:,} AI tokens, worth about ${spent:.4f}.</p></header><div class='k'>"]
    for name, v in (("Families", k["families"]), ("People", k["people"]), ("Ration, kg", k["ration_kg"]),
                    (f"Loads by {P['transport']['load_vehicle']}", k["truckloads"]), ("Money used, Rs", k["spent"])):
        out.append(f"<div><b>{v:,.0f}</b><span>{e(name)}</span></div>")
    out.append("</div>")
    if P["short"]:
        out.append(f"<div class='warn'><b>Supplies fall short.</b> {e(P['priority'])}<ul>" + "".join(f"<li>{e(s['text'])}</li>" for s in P["short"]) + "</ul></div>")
    out.append("<h2>Day by day</h2>" + "".join(f"<div class='day'><b>{d['day']}</b><ul>" + "".join(f"<li><i>{a.title()}</i><span>{e(t)}</span></li>" for a, t in d["todo"]) + "</ul></div>" for d in P["daily"]))
    out.append("<h2>Shelter</h2>" + table(["Camp", ">Families", ">People", ">Places", ">Women and children section", ">Other section"],
               [[e(c["name"]), c["families"], c["people"], c["cap"], c["wc"], c["other"]] for c in P["shelter"]["camps"]]))
    out.append("<h2>Food</h2>" + table(["Buy on", ">Amount", ">Price per kg", ">Cost"], [[b["day"], f"{b['kg']:,.0f} kg", rs(b["price"]), rs(b["rs"])] for b in P["food"]["buys"]]))
    out.append("<h2>Transport</h2>" + table(["Leaves", "Vehicle", "Cargo", "Stops", ">Cost"], [[f"{t['day']}, {t['leave']}", e(t["vehicle"]), t["cargo"],
               "<br>".join(e(s["camp"]) + (f", {s['kg']:,.0f} kg" if s["kg"] else "") for s in t["stops"]), rs(t["rs"])] for t in P["transport"]["trips"]]))
    M = P["medical"]
    out.append(f"<h2>Medical</h2><p>{M['packs']:,} medicine packs. Keep cold with power for the whole trip: {e(', '.join(M['cold']) or 'nothing named')}.</p>"
               + "".join(f"<h3>{e(d['name'])}, {d['from']} to {d['to']}</h3>" + table(["Time", "Camp"], [[f"{v['from']} to {v['to']}", e(v["camp"])] for v in d["visits"]]) for d in M["doctors"]))
    out.append("<h2>Budget</h2>" + table(["Fund", "Pays only for", ">Total", ">Used", ">Left"], [[e(f["name"]), ", ".join(f["uses"]), rs(f["total"]), rs(f["total"] - f["left"]), rs(f["left"])] for f in P["budget"]]))
    out.append("<h2>Volunteer shifts, every day</h2>" + table(["Time", "Camp", "Team"], [[f"{g['from']} to {g['to']}", e(g["camp"]), ", ".join(f"V{v}" for v in g["team"]) or "Not staffed"] for g in P["shifts"]["grid"]]
               + [[f"{d['from']} to {d['to']}", e(", ".join(v["camp"] for v in d["visits"])), f"{e(d['name'])}, doctor"] for d in P["shifts"]["doctors"]]))
    if P["standing"]:
        out.append("<h2>Also must be followed</h2>" + table(["Area", "Instruction", "Source"], [[s["area"].title(), e(s["text"]), f"Message {s['src']}"] for s in P["standing"]]))
    flagged = [m for m in state["messages"] if m["status"] not in ("used", "noted")]
    if flagged:
        out.append("<h2>Messages not followed, or only in part</h2>" + table(["Message", "From", "Reason"], [[m["id"], e(m["sender"] or "Unknown"), e(m["reason"])] for m in flagged]))
    out.append("<h2>Rule checks</h2>" + table(["Rule", "Result", "Measured"], [[f"{c['code']} {e(c['name'])}", "Pass" if c["ok"] else "Fail", e(c["detail"])] for c in P["checks"]]))
    rows = [[("Full plan" if r["kind"] == "full run" else "Update") + f" {r['n']}", e(", ".join(sorted({c["model"] for c in r["calls"]})) or "None"), len(r["calls"]),
             *(f"{r['total'][t]:,}" for t in ("input", "output", "total")), f"${r.get('cost', 0):.4f}"] for r in state["runs"]]
    out.append("<h2>AI tokens used</h2><p>Tokens are as reported by the model. Value is at the model's list price. Only reading the messages uses AI.</p>" + table(["Run", "Model", ">Calls", ">Input", ">Output", ">Total", ">Value"],
               rows + [["<b>All runs</b>", "", sum(len(r["calls"]) for r in state["runs"]), "", "", f"<b>{used:,}</b>", f"<b>${spent:.4f}</b>"]]))
    return "".join(out) + "</html>"
