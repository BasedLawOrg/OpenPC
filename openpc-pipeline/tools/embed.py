"""Write the data block into OpenPC.html, touching nothing else.

Only the text between /* OPC:DATA:BEGIN */ and /* OPC:DATA:END */ is
replaced. After writing, the file is read back and checked: everything outside
the markers must be byte-identical to before, and the block must parse back to
the same data. So app-code fixes in OpenPC.html can never be lost to a rebuild.

  python3 tools/embed.py --verify     # parse the app's current data block and print counts
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path

import common as C


def render_block(data: dict) -> str:
    js = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    # Keep the payload inert inside <script>: no "</script>" or "<!--", and
    # no raw U+2028/U+2029 line separators.
    js = js.replace("</", "<\\/").replace("<!--", "<\\!--").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return "\n" + C.ASSIGN + js + ";\n\n"


def embed(html_path: Path, data: dict, *, write: bool = True) -> bool:
    """Return True if the file changed (or would change, when write=False)."""
    html = html_path.read_text(encoding="utf-8")
    before, old_block, after = C.split_html(html)
    new_block = render_block(data)
    if new_block == old_block:
        return False
    if not write:
        return True
    new_html = before + new_block + after
    fd, tmp = tempfile.mkstemp(dir=html_path.parent, prefix=html_path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(new_html)
        check = Path(tmp).read_text(encoding="utf-8")
        b2, blk2, a2 = C.split_html(check)
        if b2 != before or a2 != after:
            raise SystemExit("embed: text outside the data markers changed; aborting (OpenPC.html untouched)")
        if C.read_embedded(check) != json.loads(json.dumps(data)):
            raise SystemExit("embed: data block did not round-trip; aborting (OpenPC.html untouched)")
        os.replace(tmp, html_path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return True


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--html", type=Path, default=C.APP_HTML)
    ap.add_argument("--verify", action="store_true", help="parse the data block and print counts")
    args = ap.parse_args()
    data = C.read_embedded(args.html.read_text(encoding="utf-8"))
    print(f"{args.html.name}: {len(data['offenses'])} offenses, {len(data['texts'])} texts, meta={data.get('meta')}")


if __name__ == "__main__":
    main()
