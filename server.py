"""Dashboard: shows what ./relief saved, and runs the same command for a pasted message."""
import json, os, shutil, subprocess, tempfile, threading, webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import relief
import report

ROOT = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(ROOT, "runs")
STATE = os.path.join(RUNS, "state.json")
PORT = int(os.environ.get("PORT", 8000))
CHROME = next((p for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", shutil.which("google-chrome"),
                           shutil.which("chromium"), shutil.which("chrome")) if p and os.path.exists(p)), None)
job = {"running": False, "stage": "", "error": ""}
STAGES = {"MODEL CALL": "settle", "DECISIONS": "plan", "RULE CHECKS": "check"}


def pdf():
    """The plan as a PDF. Chrome prints the same page that /plan shows."""
    with tempfile.TemporaryDirectory() as d:
        page, out = os.path.join(d, "plan.html"), os.path.join(d, "plan.pdf")
        open(page, "w", encoding="utf-8").write(report.html(json.load(open(STATE))))
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--user-data-dir={d}/profile",
                        f"--print-to-pdf={out}", "file://" + page], capture_output=True, timeout=30)
        return open(out, "rb").read()


def work(path):
    p = subprocess.Popen([os.path.join(ROOT, "relief"), path], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    last = ""
    for line in p.stdout:
        last = line.strip() or last
        for mark, stage in STAGES.items():
            if line.startswith(mark): job["stage"] = stage
    job.update(running=False, stage="", error="" if p.wait() == 0 else last)


class Page(BaseHTTPRequestHandler):
    def send(self, body, kind="application/json", code=200, name=None):
        body = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        if name: self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/app"):
            page = "home.html" if self.path == "/" else "app.html"
            self.send(open(os.path.join(ROOT, "ui", page), "rb").read(), "text/html")
        elif self.path.startswith("/img/") and self.path[5:] in os.listdir(os.path.join(ROOT, "ui", "img")):
            self.send(open(os.path.join(ROOT, "ui", "img", self.path[5:]), "rb").read(), "image/webp")
        elif self.path == "/prefs.js":
            self.send(open(os.path.join(ROOT, "ui", "prefs.js"), "rb").read(), "text/javascript")
        elif self.path == "/api/status":
            self.send(json.dumps(dict(job, version=os.path.getmtime(STATE) if os.path.exists(STATE) else 0)))
        elif self.path == "/api/state":
            self.send(open(STATE, "rb").read() if os.path.exists(STATE) else "{}")
        elif self.path in ("/plan", "/plan.pdf") and os.path.exists(STATE):
            if self.path == "/plan.pdf" and CHROME:
                try: return self.send(pdf(), "application/pdf", name="relief-plan.pdf")
                except (OSError, subprocess.SubprocessError): pass      # no PDF: the printable page still works
            self.send(report.html(json.load(open(STATE))), "text/html")
        elif self.path == "/api/file":
            path = os.path.join(RUNS, "plan_and_trace.txt")
            self.send(open(path, "rb").read() if os.path.exists(path) else "No run yet.", "text/plain")
        else:
            self.send("{}", code=404)

    def do_POST(self):
        text = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8", "replace")
        local = self.headers.get("Origin", "").split("//")[-1] == self.headers.get("Host")
        if self.path == "/api/whatif" and local and os.path.exists(STATE):
            try: return self.send(json.dumps(relief.what_if(relief.load(), json.loads(text)), default=str))
            except Exception as e: return self.send(json.dumps({"error": str(e)}), code=400)
        if self.path != "/api/run" or not text.strip() or job["running"] or not local:
            return self.send(json.dumps({"ok": False}), code=409)
        os.makedirs(os.path.join(RUNS, "inbox"), exist_ok=True)
        path = os.path.join(RUNS, "inbox", f"{datetime.now():%H%M%S}.txt")
        open(path, "w", encoding="utf-8").write(text)      # saved exactly as given
        job.update(running=True, stage="read", error="")
        threading.Thread(target=work, args=(path,), daemon=True).start()
        self.send(json.dumps({"ok": True}))

    def log_message(self, *a): pass


if __name__ == "__main__":
    print(f"Relief Desk is open at http://localhost:{PORT}  (Ctrl+C to stop)")
    if not os.environ.get("NO_OPEN"): webbrowser.open(f"http://localhost:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Page).serve_forever()
