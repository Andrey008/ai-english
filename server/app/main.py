"""FastAPI app factory."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket
from pydantic import BaseModel, Field

from app.auth import AuthMiddleware, config_flag
from app.character_memory import CharacterMemoryService
from app.claude_gateway import ClaudeGateway
from app.config import app_mode, auth_db_config, get_config
from app.conversation_engine import ConversationEngine
from app.db import Database
from app.interview.prep_client import PrepClient, PrepUnavailable
from app.interview.translation import translate_missing
from app.logging_setup import configure_logging
from app.presets import CharacterPreset, PresetExistsError, PresetNotFoundError, PresetStore
from app.psychology.card import public_view
from app.psychology.client_gen import ClientGenerationError, ClientGenerator
from app.scenarios import ScenarioDefinition, ScenarioExistsError, ScenarioNotFoundError, ScenarioStore
from app.session_registry import SessionRegistry
from app.stats import DEFAULT_IDLE_CAP_S, compute_stats
from app.stt_service import STTService
from app.tts_service import TTSService
from app.vocabulary import VocabularyService
from app.ws_session import handle_ws_session

logger = logging.getLogger("ai_english.server")


def create_app() -> FastAPI:
    configure_logging()
    config = get_config()
    security = config.get("security") or {}
    # API docs list every route for whoever finds the server: off unless
    # asked for (ADR-0017).
    docs = config_flag(security.get("api_docs"), default=False)
    app = FastAPI(
        title="AI English Voice Companion — Server",
        docs_url="/docs" if docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.state.config = config
    mode = app_mode(config)
    app.state.mode = mode
    psychology = mode == "psychology"
    auth_required = config_flag(security.get("auth_required"), default=True)
    app.add_middleware(AuthMiddleware, db_getter=lambda: app.state.auth_db, enabled=auth_required)
    if not auth_required:
        logger.warning("auth_disabled", extra={"hint": "every route is open to anyone who can reach the port"})
    app.state.stt_service = STTService(config)
    app.state.tts_service = TTSService(config)
    app.state.conversation_engine = ConversationEngine(config)
    app.state.session_registry = SessionRegistry()
    app.state.db = Database(config)
    # Device tokens may live in another DB (psychology mode reuses the
    # English one, ADR-0019) so one token works in both modes.
    auth_config = auth_db_config(config)
    app.state.auth_db = Database(auth_config) if auth_config else app.state.db
    app.state.preset_store = PresetStore(config)
    app.state.scenario_store = ScenarioStore(config)
    app.state.character_memory_service = CharacterMemoryService(config, app.state.db)
    app.state.vocabulary_service = VocabularyService(config, app.state.db)
    app.state.claude_gateway = ClaudeGateway(config)
    app.state.prep_client = PrepClient(config)
    app.state.background_tasks = set()
    app.state.client_generator = ClientGenerator(config)
    app.state.client_gen_lock = asyncio.Lock()
    app.state.interviews = {}  # session_id → InterviewState (survives a reconnect)

    async def translate_prep_questions() -> None:
        """EPIC-10: fill the RU→EN question cache in the background.
        Missing prep or gateway is not an error for the server."""
        try:
            base = await app.state.prep_client.fetch()
            await translate_missing(base.questions, app.state.db, app.state.claude_gateway)
        except PrepUnavailable as exc:
            logger.info("interview_translation_skipped", extra={"reason": str(exc)})
        except Exception:
            logger.exception("interview_translation_error")

    @app.on_event("startup")
    async def on_startup() -> None:
        logger.info(
            "server_startup",
            extra={
                "stt_engine": config["stt"]["engine"],
                "llm_model": config["llm"]["model"],
                "tts_engine": config["tts"]["engine"],
                "mode": mode,
            },
        )
        await app.state.db.start()
        if app.state.auth_db is not app.state.db:
            await app.state.auth_db.start()
        await app.state.stt_service.start()
        await app.state.tts_service.start()
        await app.state.conversation_engine.check_ready()
        logger.info("conversation_engine_ready", extra={"model": config["llm"]["model"]})
        # Load the model now, not on the first conversation (keep_alive
        # then keeps it loaded between sessions).
        warm = asyncio.create_task(app.state.conversation_engine.warm_model())
        app.state.background_tasks.add(warm)
        warm.add_done_callback(app.state.background_tasks.discard)
        if not psychology:  # the seed is an English character; clients are generated
            app.state.preset_store.ensure_seed()
        logger.info("preset_store_ready", extra={"count": len(app.state.preset_store.list())})
        if psychology:
            logger.info("prep_translation_skipped", extra={"reason": "psychology mode"})
        elif app.state.claude_gateway.configured:
            task = asyncio.create_task(translate_prep_questions())
            app.state.background_tasks.add(task)
            task.add_done_callback(app.state.background_tasks.discard)
        else:
            logger.info("claude_gateway_not_configured")

    @app.on_event("shutdown")
    async def on_shutdown() -> None:
        await app.state.stt_service.stop()
        await app.state.tts_service.stop()
        await app.state.db.stop()
        if app.state.auth_db is not app.state.db:
            await app.state.auth_db.stop()

    @app.get("/healthz")
    async def healthz() -> dict:
        logger.info("healthz_check")
        # session_active: the menu-bar app won't switch modes mid-conversation.
        return {"status": "ok", "mode": mode,
                "session_active": app.state.session_registry.held_session_id is not None}

    @app.get("/auth/me")
    async def auth_me(request: Request) -> dict:
        """The device this token belongs to. Clients call it to check the
        server address and token together."""
        device = getattr(request.state, "device", None)
        return {"device": device, "auth_required": auth_required, "mode": mode}

    @app.post("/warmup", status_code=202)
    async def warmup() -> dict:
        """The app calls this when it opens, so the model is in memory by
        the time a conversation starts. Answers at once; the load (~10s
        cold) runs in the background."""
        engine = app.state.conversation_engine
        if await engine.model_loaded():
            return {"model_loaded": True}
        task = asyncio.create_task(engine.warm_model())
        app.state.background_tasks.add(task)
        task.add_done_callback(app.state.background_tasks.discard)
        return {"model_loaded": False}

    def english_only() -> None:
        """English-only features don't exist in psychology mode: vocabulary,
        and /characters (psychology clients go through /clients, which hides
        the card until the first finished session)."""
        if psychology:
            raise HTTPException(status_code=404, detail="not available in psychology mode")

    english = [Depends(english_only)]

    def psychology_only() -> None:
        if not psychology:
            raise HTTPException(status_code=404, detail="only in psychology mode")

    psych = [Depends(psychology_only)]

    async def client_view(preset: CharacterPreset, counts: dict | None = None) -> dict:
        if counts is None:
            counts = (await app.state.db.session_counts_by_character()).get(preset.id)
        counts = counts or {"sessions": 0, "finished": 0, "last_started_at": None}
        return {"id": preset.id, **public_view(preset.client_card, unlocked=counts["finished"] > 0),
                "sessions": counts["sessions"], "last_session_at": counts["last_started_at"]}

    def get_client_preset(client_id: str) -> CharacterPreset:
        preset = app.state.preset_store.get(client_id)
        if preset is None or preset.session_mode != "client" or preset.client_card is None:
            raise HTTPException(status_code=404, detail=f"client {client_id!r} not found")
        return preset

    def client_presets() -> list[CharacterPreset]:
        return [p for p in app.state.preset_store.list() if p.session_mode == "client" and p.client_card]

    @app.post("/clients", status_code=201, dependencies=psych)
    async def generate_client() -> dict:
        """A new random client (EPIC-11 STORY-11-03). Takes ~15-20s (one
        LLM call); one generation at a time."""
        async with app.state.client_gen_lock:
            taken = {f"{p.client_card.first_name} {p.client_card.last_name}" for p in client_presets()}
            try:
                preset = await app.state.client_generator.generate(taken)
            except ClientGenerationError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            app.state.preset_store.create(preset)
        return await client_view(preset)

    @app.get("/clients", dependencies=psych)
    async def list_clients() -> list[dict]:
        """Most recently seen first; never-seen (new) clients on top."""
        counts = await app.state.db.session_counts_by_character()
        views = [await client_view(p, counts.get(p.id)) for p in client_presets()]
        return sorted(views, key=lambda v: (v["sessions"] == 0, v["last_session_at"] or ""), reverse=True)

    @app.get("/clients/{client_id}", dependencies=psych)
    async def get_client(client_id: str) -> dict:
        return await client_view(get_client_preset(client_id))

    @app.delete("/clients/{client_id}", status_code=204, dependencies=psych)
    async def delete_client(client_id: str) -> None:
        get_client_preset(client_id)
        app.state.preset_store.delete(client_id)
        await app.state.db.delete_character_memory(client_id)

    @app.websocket("/ws/session")
    async def ws_session(websocket: WebSocket) -> None:
        await handle_ws_session(websocket)

    @app.post("/characters", status_code=201, dependencies=english)
    async def create_character(preset: CharacterPreset) -> CharacterPreset:
        try:
            return app.state.preset_store.create(preset)
        except PresetExistsError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/characters", dependencies=english)
    async def list_characters() -> list[CharacterPreset]:
        return app.state.preset_store.list()

    @app.get("/characters/{character_id}", dependencies=english)
    async def get_character(character_id: str) -> CharacterPreset:
        preset = app.state.preset_store.get(character_id)
        if preset is None:
            raise HTTPException(status_code=404, detail=f"character {character_id!r} not found")
        return preset

    @app.put("/characters/{character_id}", dependencies=english)
    async def update_character(character_id: str, preset: CharacterPreset) -> CharacterPreset:
        try:
            return app.state.preset_store.update(character_id, preset)
        except PresetNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete("/characters/{character_id}", status_code=204, dependencies=english)
    async def delete_character(character_id: str) -> None:
        if not app.state.preset_store.delete(character_id):
            raise HTTPException(status_code=404, detail=f"character {character_id!r} not found")

    @app.delete("/characters/{character_id}/memory", status_code=204, dependencies=english)
    async def delete_character_memory(character_id: str) -> None:
        if app.state.preset_store.get(character_id) is None:
            raise HTTPException(status_code=404, detail=f"character {character_id!r} not found")
        await app.state.db.delete_character_memory(character_id)

    @app.get("/conversations")
    async def list_conversations() -> list[dict]:
        """Past conversations (ADR-0015), most recently active first."""
        active = app.state.session_registry.held_session_id
        rows = await app.state.db.list_conversations()
        return [conversation_summary(row, app.state.preset_store, active) for row in rows]

    @app.get("/conversations/{session_id}")
    async def get_conversation(session_id: str) -> dict:
        row = await app.state.db.get_session(session_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"conversation {session_id!r} not found")
        turns = await app.state.db.get_transcript(session_id)
        user_turns = [t for t in turns if t["role"] == "user"]
        summary = conversation_summary(
            {**row, "turns": len(turns), "user_turns": len(user_turns),
             "last_turn_at": turns[-1]["ts"] if turns else None,
             "topic": user_turns[0]["text"] if user_turns else None},
            app.state.preset_store, app.state.session_registry.held_session_id,
        )
        return {**summary, "transcript": turns}

    @app.patch("/conversations/{session_id}")
    async def rename_conversation(session_id: str, body: ConversationRename) -> dict:
        """The user's own title; later wrap-ups keep it."""
        if not await app.state.db.rename_session(session_id, " ".join(body.title.split())):
            raise HTTPException(status_code=404, detail=f"conversation {session_id!r} not found")
        return await get_conversation(session_id)

    @app.delete("/conversations/{session_id}", status_code=204)
    async def delete_conversation(session_id: str) -> None:
        if app.state.session_registry.held_session_id == session_id:
            raise HTTPException(status_code=409, detail="conversation is active")
        if not await app.state.db.delete_session(session_id):
            raise HTTPException(status_code=404, detail=f"conversation {session_id!r} not found")

    @app.post("/scenarios", status_code=201)
    async def create_scenario(scenario: ScenarioDefinition) -> ScenarioDefinition:
        try:
            return app.state.scenario_store.create(scenario)
        except ScenarioExistsError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/scenarios")
    async def list_scenarios() -> list[ScenarioDefinition]:
        return app.state.scenario_store.list()

    @app.get("/scenarios/{scenario_id}")
    async def get_scenario(scenario_id: str) -> ScenarioDefinition:
        scenario = app.state.scenario_store.get(scenario_id)
        if scenario is None:
            raise HTTPException(status_code=404, detail=f"scenario {scenario_id!r} not found")
        return scenario

    @app.put("/scenarios/{scenario_id}")
    async def update_scenario(scenario_id: str, scenario: ScenarioDefinition) -> ScenarioDefinition:
        try:
            return app.state.scenario_store.update(scenario_id, scenario)
        except ScenarioNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete("/scenarios/{scenario_id}", status_code=204)
    async def delete_scenario(scenario_id: str) -> None:
        if not app.state.scenario_store.delete(scenario_id):
            raise HTTPException(status_code=404, detail=f"scenario {scenario_id!r} not found")

    @app.get("/stats")
    async def get_stats(days: int = Query(30, ge=1, le=366), tz: str | None = None) -> dict:
        """Practice stats (`app/stats.py`). `tz`: IANA zone for day
        boundaries; defaults to the server's local zone."""
        try:
            zone = ZoneInfo(tz) if tz else datetime.now().astimezone().tzinfo
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=f"unknown timezone {tz!r}") from exc
        store = app.state.preset_store

        def name(character_id):
            preset = store.get(character_id) if character_id else None
            return preset.name if preset else None

        def is_interview(character_id):
            preset = store.get(character_id) if character_id else None
            return preset is not None and preset.session_mode == "interview"

        return compute_stats(
            await app.state.db.stats_turns(),
            now=datetime.now(timezone.utc), tz=zone, days=days,
            idle_cap_s=float((app.state.config.get("stats") or {}).get("idle_cap_s", DEFAULT_IDLE_CAP_S)),
            character_name=name, is_interview=is_interview,
        )

    @app.get("/vocabulary", dependencies=english)
    async def list_vocabulary(status: str | None = Query(None, pattern=VOCAB_STATUS_PATTERN)) -> list[dict]:
        """Words collected from conversations (AE-5), newest first."""
        rows = await app.state.db.list_vocabulary(status)
        return [vocabulary_item(row, app.state.preset_store) for row in rows]

    @app.post("/vocabulary", status_code=201, dependencies=english)
    async def add_vocabulary(body: VocabularyAdd) -> dict:
        """A word typed in by hand. Saved at once; translation and
        explanation are filled in by the local LLM afterwards — after the
        conversation if one is running (not to slow it down), else now."""
        active = app.state.session_registry.held_session_id
        service = app.state.vocabulary_service
        word_id = await service.add_manual(body.word, body.translation_ru, active)
        if word_id is None:
            raise HTTPException(status_code=422, detail="not a word or a short expression")
        if active is None:
            task = asyncio.create_task(service.enrich_pending())
            app.state.background_tasks.add(task)
            task.add_done_callback(app.state.background_tasks.discard)
        return vocabulary_item(await app.state.db.get_vocabulary(word_id), app.state.preset_store)

    @app.post("/vocabulary/status", dependencies=english)
    async def set_vocabulary_statuses(body: VocabularyBulkStatus) -> dict:
        """Several at once, e.g. everything just copied → `added`."""
        await app.state.db.set_vocabulary_status(body.ids, body.status)
        return {"updated": len(body.ids)}

    @app.patch("/vocabulary/{word_id}", dependencies=english)
    async def set_vocabulary_status(word_id: str, body: VocabularyStatus) -> dict:
        db = app.state.db
        if await db.get_vocabulary(word_id) is None:
            raise HTTPException(status_code=404, detail=f"word {word_id!r} not found")
        await db.set_vocabulary_status([word_id], body.status)
        return vocabulary_item(await db.get_vocabulary(word_id), app.state.preset_store)

    @app.delete("/vocabulary/{word_id}", status_code=204, dependencies=english)
    async def delete_vocabulary(word_id: str) -> None:
        if not await app.state.db.delete_vocabulary(word_id):
            raise HTTPException(status_code=404, detail=f"word {word_id!r} not found")

    return app


TOPIC_MAX_CHARS = 80
VOCAB_STATUS_PATTERN = r"^(new|added|dismissed)$"


class VocabularyStatus(BaseModel):
    status: str = Field(pattern=VOCAB_STATUS_PATTERN)


class VocabularyAdd(BaseModel):
    word: str = Field(min_length=1, max_length=80, pattern=r"\S")
    translation_ru: str | None = Field(None, max_length=80)


class VocabularyBulkStatus(VocabularyStatus):
    ids: list[str] = Field(min_length=1, max_length=500)


def vocabulary_item(row: dict, preset_store: PresetStore) -> dict:
    preset = preset_store.get(row["character_id"]) if row.get("character_id") else None
    return {
        "id": row["id"],
        "word": row["word"],
        "context": row.get("context"),
        "explanation": row.get("explanation"),
        "translation_ru": row.get("translation_ru"),
        "source": row["source"],
        "status": row["status"],
        "times_seen": row["times_seen"],
        "created_at": row["created_at"],
        "last_seen_at": row["last_seen_at"],
        "session_id": row.get("session_id"),
        "session_title": row.get("session_title"),
        "character_name": preset.name if preset else None,
    }


class ConversationRename(BaseModel):
    title: str = Field(min_length=1, max_length=120, pattern=r"\S")


def conversation_summary(row: dict, preset_store: PresetStore, active_session_id: str | None) -> dict:
    """One `/conversations` list item. `title` comes from the wrap-up
    (ADR-0015); older rows only have `topic`, the first user line.
    A conversation whose character was deleted can't be continued."""
    preset = preset_store.get(row["character_id"]) if row.get("character_id") else None
    topic = " ".join((row.get("topic") or "").split())
    if len(topic) > TOPIC_MAX_CHARS:
        topic = topic[:TOPIC_MAX_CHARS].rsplit(" ", 1)[0] + "…"
    return {
        "id": row["id"],
        "character_id": row.get("character_id"),
        "character_name": preset.name if preset else None,
        "scenario_id": row.get("scenario_id"),
        "english_level": row.get("english_level"),
        "title": row.get("title"),
        "topic": topic or None,
        "started_at": row["started_at"],
        "last_turn_at": row.get("last_turn_at"),
        "turns": row.get("turns", 0),
        "user_turns": row.get("user_turns", 0),
        "active": row["id"] == active_session_id,
        "can_resume": preset is not None or not row.get("character_id"),
    }


app = create_app()
