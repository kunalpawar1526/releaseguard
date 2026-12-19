"""Local-only, read-only release simulator."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
from app import evaluate
from demo import simulate
from probes import cases

SCENARIOS = {name: data for name, data, expected in cases() if expected != "INVALID"}


def page(key):
    result = evaluate(SCENARIOS[key])
    blocked = result["decision"] == "BLOCK"
    report = simulate(blocked)
    nav = "".join(f'<a href="/?case={name}" class="{"selected" if name == key else ""}">{name.title()}</a>'
                  for name in SCENARIOS)
    cards = ""
    for label, field, suffix in [("p95 latency", "p95_ms", "ms"),
                                 ("5xx rate", "error_pct", "%"), ("Sample size", "requests", "req")]:
        cards += f"""<article>{label}<strong>{result['candidate'][field]:g} <small>{suffix}</small></strong>
        Baseline &nbsp; {result['baseline'][field]:g} {suffix}</article>"""
    reason = " · ".join(result["reasons"]) or "All three checks passed"
    color = "#ff9a7c" if blocked else "#60e8bf"
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>ReleaseGuard | Release lab</title>
    <style>
    *{{box-sizing:border-box}}body{{background:#09131f;color:#ecf3f9;font:16px/1.5 system-ui;margin:auto;
    max-width:1000px;padding:4vw}}header,.row,nav{{display:flex;align-items:center;gap:12px;flex-wrap:wrap}}
    header,.row{{justify-content:space-between}}header{{border-bottom:1px solid #263749;padding-bottom:20px}}
    b{{font-size:21px}}span,small{{color:#99afc3;font:14px monospace}}h1{{font-size:clamp(32px,5vw,50px);letter-spacing:-2px;margin:40px 0 12px}}
    a{{color:#bbcede;text-decoration:none;border:1px solid #334458;border-radius:30px;padding:7px 16px}}
    .selected,a:hover{{color:#09131f;background:#b8d6ff}}section,article{{background:#112132;padding:24px;border-radius:14px}}
    article{{flex:1;min-width:190px;color:#a7bed4}}strong{{display:block;font-size:36px;color:white}}
    section{{margin:22px 0}}em{{color:{color};font:bold 28px monospace}}p{{color:#b4c7d8}}
    .bar{{height:12px;border-radius:4px;background:linear-gradient(90deg,#88baff 90%,#f8cd72 90%);margin:16px 0}}
    </style><header><b>◈ &nbsp;ReleaseGuard</b><span>LOCAL SIMULATION / v1 → v2</span></header>
    <h1>Release lab</h1><p>Select a sample to compare candidate requests with the baseline.</p>
    <nav>{nav}</nav><section class="row"><em>{result['decision']}</em>{reason}</section>
    <div class="row">{cards}</div>
    <section><div class="row"><b>Canary simulation</b><em>{report[-1]['stage']}</em></div>
    <div class="bar"></div><div class="row"><span>Initial split · v1 90% / v2 10%</span>
    <span>Final · v{report[-1]['primary']} 100%</span></div>
    <p>{"A blocked sample triggers a simulated probe failure after the split." if blocked else "The candidate passed synthetic probes and took all simulated traffic."}</p></section>
    <small>Policy &nbsp; 5xx ≤ 1% &nbsp; / &nbsp; p95 ≤ 500 ms &nbsp; / &nbsp; p95 increase ≤ 25%</small></html>"""


class Dashboard(BaseHTTPRequestHandler):
    def do_GET(self):
        query = parse_qs(urlsplit(self.path).query)
        key = query.get("case", ["healthy"])[0]
        if key not in SCENARIOS:
            return self.send_error(404)
        body = page(key).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print("Open http://127.0.0.1:8080")
    ThreadingHTTPServer(("127.0.0.1", 8080), Dashboard).serve_forever()
