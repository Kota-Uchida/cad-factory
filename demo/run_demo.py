"""Demo autopilot: drives the web UI through the storyboard with Playwright.

Build the UI once (`cd frontend && npm ci && npm run build`), then start the demo backend
(scripted AI, separate demo workspace, port 8001):

    cd backend
    env -u OPENAI_API_KEY LLM_PROVIDER=mock MOCK_SPEED=1 \\
        WORKSPACE_DIR=$PWD/../workspace_demo uv run uvicorn app.main:app --port 8001

Then, in another terminal (headed Chromium appears on Windows through WSLg):

    cd backend
    uv run --group demo python ../demo/run_demo.py --warmup      # first time: pre-build parts
    uv run --group demo python ../demo/run_demo.py               # one take, ~70 s
    uv run --group demo python ../demo/run_demo.py --pause       # wait for Enter between shots

Shots (storyboard, seconds in the final video):
  1  18–28  the request is typed into the input box and sent
  2  28–39  the parts assemble live; new parts are green
  3  39–56  while the agent is still working: click the bracket, ask to move it back;
            it moves and turns blue (old position flashes red, legend appears)
  4  56–75  "fixed top panel" → the AI flags the conflict with top battery swapping and
            suggests a removable cover; hold so it can be read
  5  75–84  the removable cover is built; final model + product name
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.request

from playwright.sync_api import Page, sync_playwright

PROMPT_1 = ("I'd like a small outdoor rover with a battery I can swap from the top, "
            "a Raspberry Pi 5 and a front camera.")
MOVE_ASK = "That bracket should sit a little farther back."
PROMPT_2 = "Add a fixed top panel to close the top."

PROMPT_BOX = '[data-testid="prompt"]'
RUN_BUTTON = '[data-testid="run"]'

VIEW_START = ([330, -430, 330], [0, 0, 50])
VIEW_BUILD = ([250, -330, 250], [-5, 0, 55])
VIEW_BRACKET = ([280, -210, 190], [100, 0, 60])
VIEW_REVIEW = ([60, -300, 260], [-50, 0, 60])
VIEW_HERO = ([-300, -320, 230], [0, 0, 50])

T0 = time.monotonic()


def say(msg: str) -> None:
    print(f"[{time.monotonic() - T0:6.1f}s] {msg}", flush=True)


def api(base: str, path: str, body: dict | None = None):
    req = urllib.request.Request(base + path, method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())


def wait_idle(base: str, timeout: float = 120) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if api(base, "/api/assembly")["active_run_id"] is None:
            return
        time.sleep(0.5)
    raise TimeoutError("backend still running a previous run")


def view(page: Page, v, ms: int) -> None:
    page.evaluate("([p, t, ms]) => cadDemo.setView(p, t, ms)", [v[0], v[1], ms])


def type_into(page: Page, selector: str, text: str, cps: float) -> None:
    page.click(selector)
    page.keyboard.press("Control+A")
    page.keyboard.press("Delete")
    page.keyboard.type(text, delay=1000 / cps)


def hold_until(t_end: float) -> None:
    while time.monotonic() < t_end:
        time.sleep(0.05)


def state(page: Page) -> dict:
    return page.evaluate("cadDemo.state()")


def warmup(base: str) -> None:
    """Run the whole scenario once through the API so every part build is cached."""
    say("warm-up: running the scenario once (≈ 1 min)…")
    wait_idle(base)
    api(base, "/api/reset", {"checkpoint": "cp/0"})
    run = api(base, "/api/runs", {"prompt": PROMPT_1})["run_id"]
    sent = False
    while api(base, "/api/assembly")["active_run_id"]:
        if not sent:
            time.sleep(8)
            try:
                api(base, f"/api/runs/{run}/agents/camera/message", {"text": MOVE_ASK})
                sent = True
            except Exception:  # noqa: BLE001, S110 — agent not ready yet; try again
                pass
        time.sleep(0.5)
    run = api(base, "/api/runs", {"prompt": PROMPT_2})["run_id"]
    for _ in range(60):
        try:
            api(base, f"/api/runs/{run}/review", {"decision": "alternative", "alternative": 0})
            break
        except Exception:  # noqa: BLE001 — review not raised yet
            time.sleep(0.5)
    wait_idle(base)
    say("warm-up done")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:8001")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--warmup", action="store_true", help="pre-build all parts first")
    ap.add_argument("--pause", action="store_true", help="press Enter before each shot")
    ap.add_argument("--cps", type=float, default=22, help="typing speed, characters/second")
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--screens", default="", help="folder for a screenshot at the end of each shot")
    args = ap.parse_args()
    base = args.base

    if args.warmup:
        warmup(base)

    # ---------------------------------------------------------------- setup (off camera)
    wait_idle(base)
    api(base, "/api/reset", {"checkpoint": "cp/0"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=args.headless,
            args=[f"--window-size={args.width},{args.height}", "--use-gl=angle",
                  "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": args.width, "height": args.height - 80})
        page.goto(base + "/")
        page.wait_for_function("window.cadDemo && cadDemo.hasPart('chassis_base')", timeout=90000)
        page.fill(PROMPT_BOX, "")
        view(page, VIEW_START, 10)
        page.wait_for_timeout(1500)

        def shot(n: int, title: str) -> float:
            if args.pause:
                input(f"\n>>> Shot {n}: {title} — press Enter to start ")
            say(f"SHOT {n} start · {title}")
            return time.monotonic()

        def snap(n: int) -> None:
            if args.screens:
                page.screenshot(path=f"{args.screens}/shot{n}.png")

        # ---------------------------------------------------------------- shot 1 (10 s)
        t = shot(1, "type the request and send it")
        page.wait_for_timeout(600)
        type_into(page, PROMPT_BOX, PROMPT_1, args.cps)
        page.wait_for_timeout(500)
        page.click(RUN_BUTTON)
        hold_until(t + 10)
        snap(1)

        # ---------------------------------------------------------------- shot 2 (11 s)
        t = shot(2, "parts assemble live, new parts in green")
        view(page, VIEW_BUILD, 9000)
        page.wait_for_function("cadDemo.hasPart('camera_bracket') && cadDemo.hasPart('pi5_mount')"
                               " && cadDemo.hasPart('battery_holder')", timeout=60000)
        hold_until(t + 11)
        snap(2)

        # ---------------------------------------------------------------- shot 3 (17 s)
        t = shot(3, "click the bracket while the agent works, move it back")
        view(page, VIEW_BRACKET, 1800)
        page.wait_for_timeout(2000)
        st = state(page)
        say(f"   agents: {[(a['id'], a['status']) for a in st['agents']]}")
        pt = page.evaluate("cadDemo.partScreen('camera_bracket', 10)")
        page.mouse.move(pt["x"] - 60, pt["y"] - 40)
        page.mouse.move(pt["x"], pt["y"], steps=12)
        page.wait_for_timeout(700)
        page.keyboard.down("Control")
        page.mouse.click(pt["x"], pt["y"])
        page.keyboard.up("Control")
        page.wait_for_selector('[data-testid="chat-text"]', state="visible", timeout=10000)
        page.wait_for_timeout(600)
        page.keyboard.type(MOVE_ASK, delay=1000 / args.cps)
        page.wait_for_timeout(400)
        page.keyboard.press("Enter")
        page.mouse.move(pt["x"] + 260, pt["y"] + 220, steps=15)  # move off the part: no tooltip
        page.wait_for_function("cadDemo.state().agents.some(a => a.id === 'camera' && "
                               "/from the new position/.test(a.thought))", timeout=60000)
        if args.screens:
            page.screenshot(path=f"{args.screens}/shot3_moved.png")
        page.wait_for_function("cadDemo.state().agents.some(a => a.id === 'camera' && "
                               "a.status === 'merged')", timeout=60000)
        hold_until(t + 17)
        snap(3)

        # ---------------------------------------------------------------- shot 4 (19 s)
        page.wait_for_function("!cadDemo.state().running", timeout=60000)
        if page.is_visible('[data-testid="iv-close"]'):
            page.click('[data-testid="iv-close"]')  # close the camera agent's panel from shot 3
        t = shot(4, "fixed top panel → conflict with battery swap → removable cover")
        view(page, VIEW_REVIEW, 2500)
        type_into(page, PROMPT_BOX, PROMPT_2, args.cps)
        page.wait_for_timeout(400)
        page.click(RUN_BUTTON)
        page.wait_for_selector('[data-testid="review"]', timeout=30000)
        say("   review card shown — hold for reading")
        page.wait_for_timeout(800)
        if args.screens:
            page.screenshot(path=f"{args.screens}/shot4_review.png")
        page.wait_for_timeout(5700)  # silence: let the viewer read the AI's answer
        page.click('[data-testid="review-alt-0"]')
        hold_until(t + 19)
        snap(4)

        # ---------------------------------------------------------------- shot 5 (9 s)
        t = shot(5, "removable cover built, final model, product name")
        page.wait_for_function("cadDemo.hasPart('top_cover')", timeout=60000)
        view(page, VIEW_HERO, 5000)
        page.wait_for_function("!cadDemo.state().running", timeout=60000)
        page.wait_for_timeout(1500)
        page.evaluate("cadDemo.title('CadFactory', 'Design in CAD with AI — and keep the goal in view')")
        hold_until(t + 9)
        snap(5)
        say("DONE — demo finished")
        if not args.headless:
            input("\nPress Enter to close the browser ")
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
