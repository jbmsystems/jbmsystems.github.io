#!/usr/bin/env python3
"""Bygger sidan till dist/ från src/.

  dist/index.html        från src/template.html (loggan inbäddad som SVG-kod), med teknikbandet, tjänsterna, teamet
                         och referenserna förrenderade på svenska (se prerender nedan)
  dist/404.html          från src/404.html
  dist/img/*.webp        porträtten (520 px, skapade av scripts/portraits.py), och img/azure.png
  dist/fonts/*.woff2     typsnitten, så att inget hämtas från Google
  dist/favicon.svg, favicon-32.png, apple-touch-icon.png, og.png
  dist/robots.txt, sitemap.xml, profiler/*.pdf

Kör från repots rot:  python3 scripts/build.py   och öppna sedan dist/index.html.
Deployen (.github/workflows/deploy.yml) kör samma skript och publicerar dist/.
"""
import base64
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
ASSETS = SRC / "assets"
DIST = ROOT / "dist"

# Små bilder som bäddas in som base64 i stället för egna filer (inga just nu: Azure-loggan är en egen fil, img/azure.png,
# eftersom den annars hamnar två gånger i sidan när teknikbandet förrenderas).
EMBED: dict[str, str] = {}
# Loggan (från scripts/logo.py) bäddas in som SVG-kod, så att den tar färgen från CSS (currentColor).
INLINE = {"LOGO": "logo.svg"}
PORTRAITS = ["johan", "malik", "bari", "sylwester"]
ICONS = ["favicon.svg", "favicon-32.png", "apple-touch-icon.png", "og.png"]
PAGES = {"template.html": "index.html", "404.html": "404.html"}


def render(path: pathlib.Path) -> str:
    html = path.read_text(encoding="utf-8")
    for key, name in EMBED.items():
        data = (ASSETS / name).read_bytes()
        mime = {"png": "image/png", "svg": "image/svg+xml"}.get(name.rsplit(".", 1)[1], "image/jpeg")
        html = html.replace("{{" + key + "}}", f"data:{mime};base64," + base64.b64encode(data).decode())
    for key, name in INLINE.items():
        html = html.replace("{{" + key + "}}", (ASSETS / name).read_text(encoding="utf-8").strip())
    if "{{" in html and "}}" in html.split("{{", 1)[1]:
        left = html.split("{{", 1)[1].split("}}", 1)[0]
        raise SystemExit(f"Okänd platshållare kvar i {path.name}: {{{{{left}}}}}")
    return html


# Delarna som JavaScript (render() i template.html) fyller i. De förrenderas på svenska, så att sökmotorer, AI-sök och
# länkförhandsvisningar som inte kör JavaScript ser tjänsterna, teamet och referenserna. Sidan ser likadan ut för
# besökare: render() skriver samma innehåll igen när sidan laddas, och vid språkbyte.
PRERENDER = {
    "band": '<ul class="tlogos" id="band"></ul>',
    "svc": '<div class="svc" id="svc"></div>',
    "team": '<div class="team" id="team"></div>',
    "cases": '<div class="cases" id="cases"></div>',
    "more": '<ol id="more"></ol>',
}


def prerender(page: pathlib.Path) -> None:
    """Kör sidan i en webbläsare utan nät och skriver in det som render() ritar. Kräver Playwright
    (pip install playwright) och Chromium eller Chrome. Saknas de byggs sidan som förut, utan förrendering."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("::warning::Playwright saknas (pip install playwright): sidan byggs utan förrendering.")
        return
    html = page.read_text(encoding="utf-8")
    with sync_playwright() as pw:
        browser = None
        # Playwrights egen Chromium, Chrome på GitHubs byggmaskiner, eller den förinstallerade i Claude Code i molnet.
        for opts in ({}, {"channel": "chrome"}, {"executable_path": "/opt/pw-browsers/chromium"}):
            try:
                browser = pw.chromium.launch(**opts)
                break
            except Exception:
                continue
        if browser is None:
            print("::warning::Hittade ingen Chromium eller Chrome: sidan byggs utan förrendering.")
            return
        # Reducerad rörelse: då delar reveal() inte upp rubrikerna i ord och tecken, och landskapet ritas en gång.
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce", locale="sv-SE")
        pg = ctx.new_page()
        pg.route("**/*", lambda r: r.continue_() if r.request.url.startswith("file:") else r.abort())
        pg.goto(page.resolve().as_uri(), wait_until="load")
        parts = pg.evaluate(
            """ids => Object.fromEntries(ids.map(id => {
                 const el = document.getElementById(id).cloneNode(true);
                 el.querySelectorAll('.sg').forEach(s => s.replaceChildren());  // färgskenen ritas av JS
                 return [id, el.innerHTML];
               }))""",
            list(PRERENDER),
        )
        browser.close()
    for key, empty in PRERENDER.items():
        if html.count(empty) != 1 or not parts.get(key):
            raise SystemExit(f"Förrenderingen hittade inte {empty} i index.html, eller så var den tom")
        html = html.replace(empty, empty.replace("></", ">" + parts[key] + "</"))
    page.write_text(html, encoding="utf-8")
    print("Förrenderade " + ", ".join(PRERENDER))


def main() -> int:
    if DIST.exists():
        shutil.rmtree(DIST)
    (DIST / "img").mkdir(parents=True)
    for src, out in PAGES.items():
        (DIST / out).write_text(render(SRC / src), encoding="utf-8")
    for name in PORTRAITS:
        shutil.copy2(ASSETS / f"{name}.webp", DIST / "img" / f"{name}.webp")
    shutil.copy2(ASSETS / "azure.png", DIST / "img" / "azure.png")
    for name in ICONS:
        shutil.copy2(ASSETS / name, DIST / name)
    shutil.copytree(SRC / "fonts", DIST / "fonts")
    shutil.copytree(SRC / "static", DIST, dirs_exist_ok=True)
    shutil.copytree(ROOT / "profiler", DIST / "profiler")
    (DIST / ".nojekyll").touch()
    prerender(DIST / "index.html")
    total = sum(f.stat().st_size for f in DIST.rglob("*") if f.is_file() and f.parent.name != "profiler")
    page = (DIST / "index.html").stat().st_size
    print(f"Byggde dist/ (index.html {page // 1024} kB, allt utom profilerna {total // 1024} kB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
