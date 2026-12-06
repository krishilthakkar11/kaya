"""Static wiring check; this does not replace browser interaction QA."""
import re
from html.parser import HTMLParser
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

class IDs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids=set()
    def handle_starttag(self,tag,attrs):
        for key,value in attrs:
            if key=="id": self.ids.add(value)

parser=IDs()
parser.feed((ROOT/"web/index.html").read_text(encoding="utf-8"))
script="\n".join(path.read_text(encoding="utf-8") for path in sorted((ROOT/"web").rglob("*.js")))
refs=set(re.findall(r"\$\('#([a-zA-Z0-9_-]+)'\)",script))
# Result templates create these literal IDs after a request; validate them too.
generated=set(re.findall(r'''\bid=["']([a-zA-Z0-9_-]+)["']''',script))
missing=refs-parser.ids-generated
print("Missing DOM IDs:",sorted(missing))
raise SystemExit(bool(missing))
