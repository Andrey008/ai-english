package com.aienglish.companion.ui.nav

import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Chat
import androidx.compose.material.icons.filled.People
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.navigation.NavDestination.Companion.hierarchy
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import com.aienglish.companion.data.ServerConfigStore
import com.aienglish.companion.ui.screens.ClientDetailScreen
import com.aienglish.companion.ui.screens.ClientsScreen
import com.aienglish.companion.ui.screens.ConversationDetailScreen
import com.aienglish.companion.ui.screens.ConversationListScreen
import com.aienglish.companion.ui.screens.ServerSetupScreen
import com.aienglish.companion.ui.screens.SettingsScreen
import com.aienglish.companion.ui.screens.VoiceSessionScreen

private data class PsychTab(val route: String, val label: String, val icon: androidx.compose.ui.graphics.vector.ImageVector)

private val psychTabs = listOf(
    PsychTab(Routes.Clients, "Клиенты", Icons.Default.People),
    PsychTab(Routes.Conversations, "Сессии", Icons.AutoMirrored.Filled.Chat),
    PsychTab(Routes.Settings, "Настройки", Icons.Default.Settings),
)
private val psychTabRoutes = psychTabs.map { it.route }.toSet()

/** Psychology mode's navigation (EPIC-11, ADR-0019): the server decides the
 * mode, [com.aienglish.companion.ui.AiEnglishApp] picks this host or
 * [AppNavHost]. No Words / Stats / Characters / English level here. */
@Composable
fun PsychNavHost(serverConfigStore: ServerConfigStore, startDestination: String) {
    val navController = rememberNavController()
    val backStackEntry by navController.currentBackStackEntryAsState()
    val currentRoute = backStackEntry?.destination?.route

    fun navigateToTab(route: String) {
        navController.navigate(route) {
            popUpTo(navController.graph.findStartDestination().id) { saveState = true }
            launchSingleTop = true
            restoreState = true
        }
    }

    fun openSession() {
        navController.navigate(Routes.VoiceSession) { launchSingleTop = true }
    }

    Scaffold(
        contentWindowInsets = WindowInsets(0, 0, 0, 0),
        bottomBar = {
            if (currentRoute in psychTabRoutes) {
                NavigationBar {
                    psychTabs.forEach { tab ->
                        NavigationBarItem(
                            selected = backStackEntry?.destination?.hierarchy?.any { it.route == tab.route } == true,
                            onClick = { navigateToTab(tab.route) },
                            icon = { Icon(tab.icon, contentDescription = tab.label) },
                            label = { Text(tab.label) },
                        )
                    }
                }
            }
        },
    ) { padding ->
        NavHost(
            navController = navController,
            startDestination = startDestination,
            modifier = Modifier.padding(padding).consumeWindowInsets(padding),
        ) {
            composable(Routes.ServerSetup) {
                ServerSetupScreen(
                    store = serverConfigStore,
                    onSaved = {
                        navController.navigate(Routes.Clients) { popUpTo(Routes.ServerSetup) { inclusive = true } }
                    },
                )
            }
            composable(Routes.Clients) {
                ClientsScreen(
                    onOpen = { id -> navController.navigate(Routes.clientDetail(id)) },
                    onOpenActive = { openSession() },
                )
            }
            composable(
                route = Routes.ClientDetail,
                arguments = listOf(navArgument("clientId") { type = NavType.StringType }),
            ) { entry ->
                ClientDetailScreen(
                    clientId = entry.arguments?.getString("clientId").orEmpty(),
                    onBack = { navController.popBackStack() },
                    onStarted = { openSession() },
                    onOpenSession = { id -> navController.navigate(Routes.conversationDetail(id)) },
                )
            }
            composable(Routes.Conversations) {
                ConversationListScreen(
                    onNew = { navigateToTab(Routes.Clients) },
                    onOpen = { id -> navController.navigate(Routes.conversationDetail(id)) },
                    onOpenActive = { openSession() },
                )
            }
            composable(
                route = Routes.ConversationDetail,
                arguments = listOf(navArgument("conversationId") { type = NavType.StringType }),
            ) { entry ->
                ConversationDetailScreen(
                    conversationId = entry.arguments?.getString("conversationId").orEmpty(),
                    onBack = { navController.popBackStack() },
                    onContinued = { openSession() },
                )
            }
            composable(Routes.VoiceSession) {
                VoiceSessionScreen(onClose = { navController.popBackStack() }, psychology = true)
            }
            composable(Routes.Settings) { SettingsScreen() }
        }
    }
}
