package com.aienglish.companion.data.ws

/** Mirrors every server->client message in `server/app/ws_session.py`'s
 * documented protocol (`proto_version` 1), plus connection-lifecycle
 * events this client itself generates (reconnect attempts, giving up) —
 * those aren't part of the wire protocol, but callers need them to show a
 * real "reconnecting..." state instead of silence. */
sealed class WsEvent {
    data class SessionReady(val sessionId: String, val reconnected: Boolean) : WsEvent()

    data class SessionState(val state: SessionPhase) : WsEvent()

    data class TranscriptFinal(val text: String) : WsEvent()

    data class ResponseTextChunk(val text: String, val sentenceIndex: Int) : WsEvent()

    data class AudioChunkBoundary(val phase: BoundaryPhase, val sentenceIndex: Int) : WsEvent()

    /** One binary TTS PCM16 frame, tagged with the sentence it belongs to
     * (tracked client-side from the surrounding boundary events — the wire
     * frames themselves carry no sentence index). */
    data class AudioChunk(val sentenceIndex: Int, val pcm: ByteArray) : WsEvent()

    /** Non-fatal per protocol — a single turn's STT/TTS/LLM failure, not a
     * session-ending error. Callers should show it transiently, not tear
     * the session down. */
    data class ServerError(val message: String) : WsEvent()

    /** The server stored a [WsSessionClient.sendBookmark] (AE-5). */
    data object BookmarkSaved : WsEvent()

    /** Clean server-acknowledged end (either the client sent `session_end`,
     * or the server closed the session for another reason after this). */
    data object SessionEnded : WsEvent()

    /** The socket dropped without a `session_ended` — connection lost, not
     * a clean end. A reconnect attempt follows unless the session was
     * explicitly ended. */
    data object ConnectionLost : WsEvent()

    data class Reconnecting(val attempt: Int) : WsEvent()

    /** Reconnect attempts exhausted — this client will not retry again on
     * its own; the caller must call [WsSessionClient.connect] again (which
     * starts a fresh session, since the server's reconnect grace window
     * has almost certainly passed by then). */
    data object ReconnectFailed : WsEvent()

    /** The client won't connect at all: missing or rejected token, or an
     * unencrypted connection to a public host (ADR-0017). Retrying can't
     * help; [message] says what to fix in Settings. */
    data class ConnectRefused(val message: String) : WsEvent()
}

/** PREPARING: only at session start, while the server warms the LLM up
 * (the mic stays closed until the next phase). */
enum class SessionPhase { PREPARING, LISTENING, PROCESSING, SPEAKING }

/** Details of [SessionPhase.PREPARING]: [expectedS] is the server's rough
 * estimate for a progress bar, [modelLoading] means the model itself is
 * being loaded into memory (the slow, ~10s case). */
data class PrepareInfo(val expectedS: Double, val modelLoading: Boolean, val startedAtMs: Long)

enum class BoundaryPhase { START, END }

/** A psychology consultation's clock (EPIC-11): `session_ready.consultation`
 * and `consultation_time`. The countdown runs on the phone from
 * [elapsedS] at [receivedAtMs]; [phase] is `running`, `wrap_up` or `over`. */
data class ConsultationTime(val limitS: Int, val elapsedS: Int, val phase: String, val receivedAtMs: Long) {
    fun remainingS(nowMs: Long): Int =
        (limitS - elapsedS - ((nowMs - receivedAtMs) / 1000).toInt()).coerceAtLeast(0)
}
