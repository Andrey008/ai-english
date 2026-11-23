package com.aienglish.companion

import com.aienglish.companion.data.ServerMode
import com.aienglish.companion.data.ws.ConsultationTime
import com.aienglish.companion.ui.screens.ageRu
import com.aienglish.companion.ui.screens.dateRu
import org.junit.Assert.assertEquals
import org.junit.Test

/** EPIC-11 psychology-mode helpers. */
class PsychologyUiTest {
    @Test
    fun ageIsDeclined() {
        assertEquals(
            listOf("21 год", "22 года", "25 лет", "11 лет", "12 лет", "34 года", "111 лет"),
            listOf(21, 22, 25, 11, 12, 34, 111).map(::ageRu),
        )
    }

    @Test
    fun isoDateBecomesRussian() {
        assertEquals("23.11.2026", dateRu("2026-11-23T08:36:59.727720+00:00"))
        assertEquals(null, dateRu(null))
    }

    @Test
    fun consultationCountsDownFromWhatTheServerSaid() {
        val t = ConsultationTime(limitS = 2700, elapsedS = 600, phase = "running", receivedAtMs = 1_000_000)
        assertEquals(2100, t.remainingS(1_000_000))
        assertEquals(2040, t.remainingS(1_060_000))
        assertEquals(0, t.remainingS(1_000_000 + 3_000_000))
    }

    @Test
    fun unknownModeIsEnglish() {
        assertEquals(ServerMode.PSYCHOLOGY, ServerMode.fromId("psychology"))
        assertEquals(ServerMode.ENGLISH, ServerMode.fromId(null))
        assertEquals(ServerMode.ENGLISH, ServerMode.fromId("chess"))
    }
}
