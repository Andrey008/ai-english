package com.aienglish.companion.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

/** What the server is running (ADR-0019): English practice or the
 * psychology trainer. One APK serves both; the UI follows the server. */
enum class ServerMode(val id: String) {
    ENGLISH("english"),
    PSYCHOLOGY("psychology");

    companion object {
        fun fromId(id: String?): ServerMode = entries.firstOrNull { it.id == id } ?: ENGLISH
    }
}

private val Context.serverModeDataStore: DataStore<Preferences> by preferencesDataStore(name = "server_mode")

/** The last mode the server reported, so the right UI shows at once (and
 * offline) instead of flashing the English screens on the psychology phone. */
class ServerModeStore(private val context: Context) {
    private val keyMode = stringPreferencesKey("mode")

    val modeFlow: Flow<ServerMode> = context.serverModeDataStore.data.map { prefs ->
        ServerMode.fromId(prefs[keyMode])
    }

    suspend fun set(mode: ServerMode) {
        context.serverModeDataStore.edit { prefs -> prefs[keyMode] = mode.id }
    }
}
