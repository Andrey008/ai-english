package com.aienglish.companion.data.api

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** `GET /auth/me` (ADR-0017): which device token the server accepted,
 * and the server's product mode (`english` | `psychology`, ADR-0019). */
@Serializable
data class AuthMe(
    val device: AuthDevice? = null,
    @SerialName("auth_required") val authRequired: Boolean = true,
    val mode: String = "english",
)

@Serializable
data class AuthDevice(val id: String, val name: String)
