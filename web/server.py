"""Local web app.   Run from the project folder:  python -m web.server

It uses your API keys and club data, so it listens only on 127.0.0.1, refuses other Host
names, and only accepts JSON posts (another website cannot send those without permission).
Conversations and plans are kept in memory: restarting the server clears them.
"""
from __future__ import annotations

import os
import re
import threading
from datetime import date
from pathlib import Path

import anthropic
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from markdown_it import MarkdownIt
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from treasurer import places, planner, review, sources, tools
from treasurer.roster import list_people

from . import chat

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
PORT = 8000
DOWNLOADS = ("itinerary.md", "travel_roster.txt")
# No raw HTML and no images: chat and itinerary text can contain pasted material.
_markdown = MarkdownIt("commonmark", {"html": False, "linkify": False}).enable("table").disable("image")


def render(text: str) -> str:
    return _markdown.render(text)


class Session:
    def __init__(self):
        self.histories: dict[str, list] = {"budget": [], "planner": []}
        self.plan: planner.Plan | None = None
        self.locks = {name: threading.Lock() for name in ("budget", "planner", "plan")}


class Base(BaseModel):
    session: str


class ChatIn(Base):
    mode: str
    text: str = ""
    form: dict = {}
    rate: float = planner.DEFAULT_RATE  # the mileage slider, so chat ranks like the screen


class SearchIn(Base):
    form: dict
    rate: float = planner.DEFAULT_RATE
    fees: dict | None = None


class PlanIn(Base):
    rate: float = planner.DEFAULT_RATE
    paperwork: dict = {}
    confirmed: dict = {}
    fees: dict | None = None  # estimated bag fees, if the treasurer changed them


class PickIn(PlanIn):
    category: str
    id: str


class ChangesIn(Base):
    section: int
    note: str


class PlacesIn(Base):
    query: str
    token: str


class PlaceIn(Base):
    id: str
    token: str


def create_app(*, budget_path: str | None = None, fetch_factory=None, geo_fetch=None, reply=None,
               today: date | None = None, out_root: str = "output", places_fetch=None) -> FastAPI:
    budget_path = budget_path or tools.BUDGET_PATH
    fetch_factory = fetch_factory or sources.get_fetch
    sessions: dict[str, Session] = {}
    app = FastAPI(title="Treasurer", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def json_posts_only(request: Request, call_next):
        if request.method == "POST" and not request.headers.get("content-type", "").startswith(
                "application/json"):
            return JSONResponse({"detail": "Send JSON."}, status_code=415)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    def session(sid: str) -> Session:
        if not re.fullmatch(r"[A-Za-z0-9-]{8,64}", sid):
            raise HTTPException(400, "Bad session id")
        return sessions.setdefault(sid, Session())

    def plan_of(s: Session) -> planner.Plan:
        if s.plan is None:
            raise HTTPException(409, "Search again: this plan is no longer in memory.")
        return s.plan

    def guard(work):
        """Turn expected problems into a message the page can show."""
        try:
            return work()
        except HTTPException:
            raise
        except FileNotFoundError as e:
            raise HTTPException(400, f"Missing file: {e.filename}")
        except (ValueError, KeyError, RuntimeError, OSError) as e:
            raise HTTPException(400, str(e))

    def with_fees(s: Session, body: PlanIn) -> planner.Plan:
        p = plan_of(s)
        p.set_fees(body.fees or {})
        return p

    def shown(s: Session, body: PlanIn) -> dict:
        p = with_fees(s, body)
        return {"view": p.view(body.rate), "quote": p.quote(body.paperwork, body.confirmed),
                "unpicked": p.unpicked(), "vehicles": p.vehicle_count(body.paperwork),
                "rooms": p.rooms}

    @app.get("/api/config")
    def config():
        return guard(lambda: {
            "demo": sources.demo_mode(), "today": (today or date.today()).isoformat(),
            "has_claude_key": bool(os.environ.get("ANTHROPIC_API_KEY")) or reply is not None,
            "people": list_people(budget_path), "default_rate": planner.DEFAULT_RATE,
            "address_lookup": places_fetch is not None or places.available()})

    def checked(pattern: str, value: str) -> str:
        if not re.fullmatch(pattern, value):
            raise HTTPException(400, "Bad address lookup request")
        return value

    @app.post("/api/places")
    def suggestions(body: PlacesIn):
        session(body.session)
        text = body.query.strip()[:200]
        token = checked(r"[A-Za-z0-9-]{8,64}", body.token)
        if len(text) < 3:
            return {"suggestions": []}
        return guard(lambda: {"suggestions": places.suggest(text, token, places_fetch or places.google)})

    @app.post("/api/place")
    def place(body: PlaceIn):
        session(body.session)
        place_id = checked(r"[A-Za-z0-9_-]{5,400}", body.id)
        token = checked(r"[A-Za-z0-9-]{8,64}", body.token)
        return guard(lambda: places.address(place_id, token, places_fetch or places.google))

    def results_for_chat(s: Session, rate: float) -> dict | None:
        """Summing up can run lookups and change the plan, so it takes the plan's lock. A
        problem with the results shouldn't stop Claude from filling in the form."""
        with s.locks["plan"]:
            try:
                return s.plan.summary_for_chat(rate) if s.plan else None
            except Exception:
                return None

    @app.post("/api/chat")
    def talk(body: ChatIn):
        s = session(body.session)
        if body.mode not in s.histories:
            raise HTTPException(400, "Unknown mode")
        text = body.text.strip()
        if not text:
            raise HTTPException(400, "Type a message first.")
        history = s.histories[body.mode]
        with s.locks[body.mode]:
            try:
                if body.mode == "budget":
                    return {"html": render(chat.budget_chat(history, text, reply=reply, today=today))}
                out = chat.planner_chat(history, text, body.form, list_people(budget_path),
                                        results_for_chat(s, body.rate), reply=reply, today=today)
            except (anthropic.AnthropicError, TypeError) as e:  # TypeError: no API key at all
                raise HTTPException(502, f"Claude could not be reached: {e}")
            except (ValueError, OSError) as e:
                raise HTTPException(400, str(e))
        return {"html": render(out["text"]), "filled": out["filled"], "guessed": out["guessed"]}

    @app.post("/api/reset")
    def reset(body: ChatIn):
        s = session(body.session)
        if body.mode in s.histories:
            # A new list, not clear(): a reply still on its way writes to the old one.
            s.histories[body.mode] = []
        if body.mode == "planner":
            with s.locks["plan"]:  # after any search or pick that is still running
                s.plan = None
        return {"ok": True}

    @app.post("/api/search")
    def search(body: SearchIn):
        s = session(body.session)

        def work():
            form, problems = planner.clean_patch(body.form, list_people(budget_path))
            if problems:
                raise ValueError("; ".join(problems))
            p = planner.Plan(form, budget_path, fetch=fetch_factory(), geo_fetch=geo_fetch,
                             reserve=tools.RESERVE, today=today, out_root=out_root)
            p.search()
            s.plan = p
            return shown(s, PlanIn(session=body.session, rate=body.rate, fees=body.fees))
        with s.locks["plan"]:
            return guard(work)

    @app.post("/api/view")
    def view(body: PlanIn):
        s = session(body.session)
        with s.locks["plan"]:
            return guard(lambda: shown(s, body))

    @app.post("/api/pick")
    def pick(body: PickIn):
        s = session(body.session)

        def work():
            plan_of(s).pick(body.category, body.id)
            return shown(s, body)
        with s.locks["plan"]:
            return guard(work)

    @app.post("/api/itinerary")
    def itinerary(body: PlanIn):
        s = session(body.session)

        def work():
            out = with_fees(s, body).itinerary(body.paperwork, body.confirmed)
            return {**out, "html": render(out.pop("text"))}
        with s.locks["plan"]:
            return guard(work)

    @app.post("/api/approve")
    def approve(body: Base):
        s = session(body.session)
        with s.locks["plan"]:
            return guard(lambda: plan_of(s).approve())

    @app.post("/api/changes")
    def changes(body: ChangesIn):
        s = session(body.session)
        with s.locks["plan"]:
            return guard(lambda: plan_of(s).request_changes(body.section, body.note))

    @app.get("/api/download/{sid}/{name}")
    def download(sid: str, name: str):
        p = plan_of(session(sid))
        if name not in DOWNLOADS or not (p.folder / name).exists():
            raise HTTPException(404, "No such file yet")
        if name == "itinerary.md":
            text = (p.folder / name).read_text(encoding="utf-8")
            if review.status(str(p.folder / "review.json"), text) != review.APPROVED:
                return FileResponse(p.folder / name, filename="itinerary-DRAFT.md")
            # The approved copy loses its DRAFT heading. The file on disk stays as reviewed,
            # because the approval is tied to that exact text.
            return Response(text.replace(" (DRAFT)", "", 1), media_type="text/markdown",
                            headers={"Content-Disposition": f'attachment; filename="{name}"'})
        return FileResponse(p.folder / name, filename=name)

    app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
    return app


def main() -> None:
    import uvicorn

    os.chdir(ROOT)  # data/ and output/ are relative to the project folder
    port = int(os.environ.get("PORT", PORT))
    print(f"Treasurer is at http://127.0.0.1:{port}"
          + ("  (SAMPLE travel data: no RAPIDAPI_KEY)" if sources.demo_mode() else ""))
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
