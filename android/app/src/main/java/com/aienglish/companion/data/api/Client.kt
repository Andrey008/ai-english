package com.aienglish.companion.data.api

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** A generated psychology client (`/clients`, EPIC-11). Before the first
 * finished session only name, age and gender are known ([unlocked] false,
 * [card] null): the consultant finds out the rest herself. */
@Serializable
data class Client(
    val id: String,
    val name: String,
    @SerialName("full_name") val fullName: String,
    val age: Int,
    val gender: String,
    val unlocked: Boolean = false,
    val card: ClientCard? = null,
    val sessions: Int = 0,
    @SerialName("last_session_at") val lastSessionAt: String? = null,
) {
    val genderRu: String get() = if (gender == "female") "женщина" else "мужчина"
}

@Serializable
data class ClientCard(
    @SerialName("birth_date") val birthDate: String,
    @SerialName("birth_time") val birthTime: String,
    @SerialName("birth_place") val birthPlace: String,
    val topic: String,
    val openness: String,
    val occupation: String,
    val family: String,
    @SerialName("presenting_problem") val presentingProblem: String,
    @SerialName("hidden_layer") val hiddenLayer: String,
    @SerialName("speech_style") val speechStyle: String,
) {
    val opennessRu: String get() = when (openness) {
        "open" -> "открытый"
        "guarded" -> "насторожённый"
        "closed" -> "закрытый"
        "avoiding" -> "избегающий"
        "testing" -> "проверяющий консультанта"
        else -> openness
    }
}
