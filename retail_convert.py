"""Usage: python retail_convert.py article.html  ->  article_retail.html (relabels text only)."""
import re, sys, pathlib
NAMES = [("CNC-", "PICK-"), ("DRILL-", "LABEL-"), ("POL-", "DOCK-"), ("AeroParts", "Paris store"), ("HydroTec", "Lyon store"),
 ("AgriMec", "Lille store"), ("RailFix", "Nantes store"), ("MediTool", "Online shop"), ("Cutting", "Picking"), ("cutting", "picking"),
 ("Drilling", "Labelling"), ("drilling", "labelling"), ("Polishing", "Loading"), ("polishing", "loading")]
PROSE = [("CNC machine", "picking station"), ("CNC", "picking station"), ("raw piece of metal", "store order"), ("metal parts", "store orders"),
 ("Production orders", "Store orders"), ("production order", "store order"), ("Production manager", "Fulfilment manager"),
 ("manufacturing", "fulfilment"), ("manufacturer", "retailer"), ("Machine", "Station"), ("machine", "station"),
 ("Workshop", "Warehouse"), ("workshop", "warehouse"), ("Factory", "Warehouse"), ("factory", "warehouse"), ("FACTORY", "WAREHOUSE"),
 ("breakdown", "outage"), ("industrial", "retail"), ("Industrial", "Retail"), ("Customer", "Store"), ("\U0001F3ED", "\U0001F6D2"),
 ("to cut", "to pick"), ("can cut", "can pick"), ("every cut", "every picking job"), ("drill agents", "labelling agents")]
def swap(t, pairs):
    for a, b in pairs: t = t.replace(a, b)
    return t
def convert(s):
    out, mode = [], None
    for part in re.split(r"(<[^<>]*>)", s):
        tag = re.match(r"<(/?)(style|script|pre)\b", part)
        if tag: mode = None if tag[1] else tag[2]
        if part.startswith("<"):
            part = re.sub(r'(aria-label|data-tip|data-n)="([^"]*)"', lambda m: f'{m[1]}="{swap(swap(m[2], NAMES), PROSE)}"', part)
        elif mode == "pre": part = swap(part, NAMES)   # code keeps its variable names
        elif mode is None: part = swap(swap(part, NAMES), PROSE)
        out.append(part)
    s = "".join(out)
    # rewrite the two intro paragraphs that describe metal work
    s = re.sub(r"<p>Imagine a small .*?</p>", "<p>Imagine a retailer’s small warehouse that <b>replenishes its stores</b>. Each order is <b>picked</b> from stock, <b>labelled</b> and <b>loaded</b> onto a truck. Each task has two stations, one faster and one cheaper per hour.</p>", s, 1, re.S)
    s = re.sub(r"<p><b>What does [^<]*mean\?</b>.*?</p>", "<p><b>PICK-1, PICK-2</b> are two picking zones, <b>LABEL</b> two labelling benches and <b>DOCK</b> two loading docks. All data is invented.</p>", s, 1, re.S)
    # drop the metal-tool drawings and their glossary rows
    s = re.sub(r'<div class="anim"><div class="sc"><svg[^>]*aria-label="The three kinds of work.*?</svg></div><div class="ctl"></div></div>', "", s, 1, re.S)
    s = re.sub(r"<tr><td>Machining</td>.*?</tr>", "", s, 1, re.S)
    how = ("<div class=\"box\"><b>Bidding in 5 steps</b><ol><li>Announce a task whose earlier steps are done, most urgent order first.</li>"
           "<li>Each able station finds the earliest slot where it and a skilled employee are both free.</li>"
           "<li>It bids: score = cost in EUR + finish time in minutes after 08:00.</li><li>Lowest score wins.</li>"
           "<li>The slot is booked, so later bids see it. Repeat until no task is left.</li></ol></div>")
    s = s.replace("<h3>First bids of the run</h3>", how + "<h3>First bids of the run</h3>", 1)
    s = s.replace("Picking planes", "Cutting planes").replace("picking planes", "cutting planes")
    return s
if __name__ == "__main__":
    p = pathlib.Path(sys.argv[1]); o = p.with_name(p.stem + "_retail.html")
    o.write_text(convert(p.read_text(encoding="utf-8")), encoding="utf-8"); print("written", o)
