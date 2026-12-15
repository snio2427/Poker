"""Bundle mobile_pwa/ into a standalone HTML and sync GitHub Pages docs/ folder."""

import json
import os
import shutil

PWA_ASSETS = (
    "index.html",
    "styles.css",
    "engine.js",
    "worker.js",
    "screenshot_reader.js",
    "app.js",
    "manifest.json",
    "sw.js",
    "icon.svg",
    "poker_standalone.html",
)


def build() -> tuple[str, str]:
    root = os.path.dirname(os.path.abspath(__file__))
    pwa_dir = os.path.join(root, "mobile_pwa")
    docs_dir = os.path.join(root, "docs")

    def read_text(rel: str) -> str:
        with open(os.path.join(pwa_dir, rel), "r", encoding="utf-8") as f:
            return f.read()

    html = read_text("index.html")
    css = read_text("styles.css")
    engine_js = read_text("engine.js")
    worker_js = read_text("worker.js").replace('importScripts("engine.js");', engine_js)
    reader_js = read_text("screenshot_reader.js")
    app_js = read_text("app.js")

    def safe_script(src: str) -> str:
        return src.replace("</script>", "<\\/script>")

    html = html.replace('<link rel="manifest" href="./manifest.json" />\n  ', "")
    html = html.replace('<link rel="icon" type="image/svg+xml" href="./icon.svg" />\n  ', "")
    html = html.replace(
        '<link rel="stylesheet" href="./styles.css" />',
        f"<style>\n{css}\n  </style>",
    )

    inline_bundle = (
        f"<script>\nwindow.__INLINE_WORKER_SRC__ = {json.dumps(worker_js)};\n</script>\n"
        f"<script>\n{safe_script(engine_js)}\n</script>\n"
        f"<script>\n{safe_script(reader_js)}\n</script>\n"
        f"<script>\n{safe_script(app_js)}\n</script>"
    )

    external_scripts = (
        '<script src="./engine.js"></script>\n'
        '  <script src="./screenshot_reader.js"></script>\n'
        '  <script src="./app.js"></script>'
    )
    if external_scripts not in html:
        raise RuntimeError("Could not locate external script block in mobile_pwa/index.html")

    standalone = html.replace(external_scripts, inline_bundle)
    out_path = os.path.join(pwa_dir, "poker_standalone.html")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(standalone)

    # Sync to docs/ for one-click GitHub Pages deployment
    os.makedirs(docs_dir, exist_ok=True)
    for asset in PWA_ASSETS:
        shutil.copy2(os.path.join(pwa_dir, asset), os.path.join(docs_dir, asset))
    with open(os.path.join(docs_dir, ".nojekyll"), "w", encoding="utf-8") as f:
        f.write("")

    return out_path, docs_dir


if __name__ == "__main__":
    out, docs = build()
    size_kb = os.path.getsize(out) / 1024.0
    print(f"Generated standalone HTML: {out} ({size_kb:.1f} KB)")
    print(f"Synced GitHub Pages folder: {docs}")
