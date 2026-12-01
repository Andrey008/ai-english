package com.aienglish.companion.ui

import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import com.aienglish.companion.data.ServerMode
import com.aienglish.companion.data.api.ApiResult
import com.aienglish.companion.ui.nav.PsychNavHost
import androidx.compose.ui.Modifier
import com.aienglish.companion.AppContainer
import com.aienglish.companion.ui.nav.AppNavHost
import com.aienglish.companion.ui.nav.Routes
import com.aienglish.companion.ui.theme.AiEnglishTheme

@Composable
fun AiEnglishApp(appContainer: AppContainer) {
    CompositionLocalProvider(LocalAppContainer provides appContainer) {
        val appearance by appContainer.appearanceStore.appearanceFlow.collectAsState(initial = null)
        // First DataStore read still in flight: nothing yet, rather than a
        // flash of the wrong theme.
        val loadedAppearance = appearance ?: return@CompositionLocalProvider
        AiEnglishTheme(loadedAppearance) {
            Surface(modifier = Modifier.fillMaxSize()) {
                val config by appContainer.serverConfigStore.configFlow.collectAsState(initial = null)
                val mode by appContainer.serverModeStore.modeFlow.collectAsState(initial = null)
                // The server decides the mode (ADR-0019); ask it whenever the
                // server settings change. Offline: the last known mode stays.
                LaunchedEffect(config) {
                    if (config?.isConfigured == true) {
                        val me = appContainer.apiClient.authMe()
                        if (me is ApiResult.Success) appContainer.serverModeStore.set(ServerMode.fromId(me.data.mode))
                    }
                }
                val current = config
                val currentMode = mode
                if (current != null && currentMode != null) {
                    key(currentMode) {
                        if (currentMode == ServerMode.PSYCHOLOGY) {
                            PsychNavHost(
                                serverConfigStore = appContainer.serverConfigStore,
                                startDestination = if (current.isConfigured) Routes.Clients else Routes.ServerSetup,
                            )
                        } else {
                            AppNavHost(
                                serverConfigStore = appContainer.serverConfigStore,
                                startDestination = if (current.isConfigured) Routes.Conversations else Routes.ServerSetup,
                            )
                        }
                    }
                }
                // config == null: first DataStore read still in flight, blank frame — acceptable
                // for this scaffolding story, no splash screen polish needed yet.
            }
        }
    }
}
