package com.aienglish.companion.data.audio

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioTrack
import android.os.Process
import android.os.SystemClock
import android.util.Log
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

private const val SAMPLE_RATE = 16_000
private const val TAG = "AudioPlayback"

// 10ms of PCM16 mono silence — small, so speech arriving mid-gap waits at
// most this long (plus the track buffer) behind it.
private val SILENCE_CHUNK = ByteArray(SAMPLE_RATE / 100 * 2)
private const val SILENCE_CHUNK_MS = 10

// A reply starts this much after its first audio arrives, so the chunks
// behind it have a cushion against network jitter and a slow next
// sentence (2026-11-24). Keep in sync with the server's
// PLAYBACK_TAIL_MARGIN_S, which must cover it.
private const val PREROLL_MS = 250
// This much silence in a row means we're between replies, not in a
// sentence gap: the next audio gets the pre-roll again.
private const val IDLE_AFTER_MS = 300
private const val TRACK_BUFFER_MS = 1000
private const val SILENCE_TARGET_MS = 60

/** Streaming PCM16/16kHz/mono playback (`ADR-0009` — `AudioTrack`, not
 * ExoPlayer) for TTS audio arriving over the WS protocol. One `AudioTrack`
 * spans the whole session, not one per sentence — the protocol never
 * overlaps sentences (`ws_session.py`'s `_speak_sentence` sends one fully
 * before the next state transition), so sentences just stream through
 * back-to-back; recreating the track per sentence would only add clicks/
 * gaps between them for no benefit.
 *
 * A writer thread feeds the track continuously, padding with silence
 * whenever no TTS audio is queued. Found on real hardware
 * (`STORY-05-11`): letting the track run dry between replies let the
 * output thread drop to standby after 3s, and every reply then restarted
 * the stream — over Bluetooth A2DP (+ Dolby processing on the Motorola)
 * that start is faded in, so each reply audibly ramped up from silence. */
class AudioPlayback(private val context: Context) {
    private var audioTrack: AudioTrack? = null
    private var focusRequest: AudioFocusRequest? = null
    private var writerThread: Thread? = null
    private val queue = LinkedBlockingQueue<ByteArray>()
    @Volatile private var running = false

    private val audioManager: AudioManager
        get() = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager

    fun start() {
        if (audioTrack != null) return

        val attributes = AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION)
            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
            .build()

        val request = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
            .setAudioAttributes(attributes)
            .build()
        audioManager.requestAudioFocus(request)
        focusRequest = request

        val minBufferSize = AudioTrack.getMinBufferSize(
            SAMPLE_RATE,
            AudioFormat.CHANNEL_OUT_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
        )
        // A big track buffer (speech bursts land in it, so a writer thread
        // that gets descheduled for a moment doesn't starve the speaker),
        // but only SILENCE_TARGET_MS of silence kept queued, so new speech
        // never waits behind a full buffer of it (2026-11-28: with a
        // minBufferSize*2 buffer and a normal-priority writer, speech
        // stuttered more and more as the conversation went on).
        val bufferBytes = maxOf(minBufferSize * 2, SAMPLE_RATE * 2 * TRACK_BUFFER_MS / 1000)
        val track = AudioTrack(
            attributes,
            AudioFormat.Builder()
                .setSampleRate(SAMPLE_RATE)
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                .build(),
            bufferBytes,
            AudioTrack.MODE_STREAM,
            AudioManager.AUDIO_SESSION_ID_GENERATE,
        )
        track.play()
        audioTrack = track

        queue.clear()
        running = true
        writerThread = Thread({
            Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO)
            var framesWritten = 0L
            val bufferFrames = bufferBytes / 2
            fun queuedMs(): Long {
                val head = track.playbackHeadPosition.toLong() and 0xFFFFFFFFL
                var queued = framesWritten - head
                if (queued < 0 || queued > bufferFrames) { // head reset (e.g. reroute)
                    framesWritten = head
                    queued = 0
                }
                return queued * 1000 / SAMPLE_RATE
            }
            fun writeAll(pcm: ByteArray) {
                track.write(pcm, 0, pcm.size) // blocking: waits for room
                framesWritten += pcm.size / 2
            }
            // When the speech written so far finishes playing (elapsedRealtime ms).
            var speechUntil = 0L
            // Debug stats per reply: where playback ran dry mid-reply.
            var replyAudioMs = 0
            val holes = mutableListOf<Long>()
            var underrunsAtStart = 0
            while (running) {
                val pcm = queue.poll(5, TimeUnit.MILLISECONDS)
                val now = SystemClock.elapsedRealtime()
                if (pcm == null) {
                    if (queuedMs() < SILENCE_TARGET_MS) writeAll(SILENCE_CHUNK)
                    if (replyAudioMs > 0 && now > speechUntil + IDLE_AFTER_MS) {
                        Log.i(TAG, "reply played: audio=${replyAudioMs}ms holes=${holes.size} " +
                            "holes_ms=$holes underruns=+${track.underrunCount - underrunsAtStart}")
                        replyAudioMs = 0
                        holes.clear()
                    }
                    continue
                }
                if (now > speechUntil + IDLE_AFTER_MS) {
                    // A new reply: start it PREROLL_MS late, as a cushion.
                    underrunsAtStart = track.underrunCount
                    repeat(PREROLL_MS / SILENCE_CHUNK_MS) { writeAll(SILENCE_CHUNK) }
                } else if (now > speechUntil) {
                    holes.add(now - speechUntil)
                }
                writeAll(pcm)
                replyAudioMs += pcm.size * 1000 / (SAMPLE_RATE * 2)
                speechUntil = SystemClock.elapsedRealtime() + queuedMs()
            }
        }, "AudioPlaybackWriter").apply { start() }
    }

    fun write(pcm: ByteArray) {
        if (running) queue.offer(pcm)
    }

    fun stop() {
        running = false
        writerThread?.join(500)
        writerThread = null
        queue.clear()
        audioTrack?.stop()
        audioTrack?.release()
        audioTrack = null
        focusRequest?.let { audioManager.abandonAudioFocusRequest(it) }
        focusRequest = null
    }
}
