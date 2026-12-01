package com.aienglish.companion.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.PersonAdd
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.aienglish.companion.data.api.ApiResult
import com.aienglish.companion.data.api.Client
import com.aienglish.companion.ui.LocalAppContainer
import com.aienglish.companion.ui.components.Avatar
import kotlinx.coroutines.launch

/** "21 год", "34 года", "38 лет". */
fun ageRu(age: Int): String {
    val word = when {
        age % 100 in 11..14 -> "лет"
        age % 10 == 1 -> "год"
        age % 10 in 2..4 -> "года"
        else -> "лет"
    }
    return "$age $word"
}

/** "2026-11-23T08:36:59+00:00" -> "23.11.2026". */
fun dateRu(iso: String?): String? = iso?.take(10)?.split("-")?.takeIf { it.size == 3 }
    ?.let { (y, m, d) -> "$d.$m.$y" }

internal fun ApiResult<*>.problemRu(what: String): String = when (this) {
    is ApiResult.HttpError -> "$what: сервер ответил ${code}" + (if (code == 404) " (сервер в английском режиме?)" else "")
    is ApiResult.NetworkError -> "$what: нет связи с сервером"
    is ApiResult.Success -> ""
}

/** Psychology mode's home (EPIC-11): the generated clients, "Новый клиент"
 * makes another (~15-20 s, one LLM call on the server). */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ClientsScreen(onOpen: (String) -> Unit, onOpenActive: () -> Unit) {
    val appContainer = LocalAppContainer.current
    val scope = rememberCoroutineScope()
    var clients by remember { mutableStateOf<List<Client>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var creating by remember { mutableStateOf(false) }
    val sessionActive by appContainer.wsSessionClient.sessionActiveFlow.collectAsState()

    fun load() {
        scope.launch {
            when (val result = appContainer.apiClient.listClients()) {
                is ApiResult.Success -> { clients = result.data; error = null }
                else -> error = result.problemRu("Не удалось загрузить клиентов")
            }
        }
    }

    // Back from a client or a session: the counts may have changed.
    val lifecycleOwner = LocalLifecycleOwner.current
    DisposableEffect(lifecycleOwner) {
        val observer = LifecycleEventObserver { _, event -> if (event == Lifecycle.Event.ON_RESUME) load() }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
    }

    fun create() {
        creating = true
        scope.launch {
            when (val result = appContainer.apiClient.createClient()) {
                is ApiResult.Success -> onOpen(result.data.id)
                else -> error = result.problemRu("Не удалось создать клиента")
            }
            creating = false
        }
    }

    Scaffold(
        topBar = { TopAppBar(title = { Text("Клиенты") }) },
        floatingActionButton = {
            ExtendedFloatingActionButton(
                onClick = { if (!creating) create() },
                icon = {
                    if (creating) CircularProgressIndicator(modifier = Modifier.size(24.dp), strokeWidth = 2.dp)
                    else Icon(Icons.Default.PersonAdd, contentDescription = null)
                },
                text = { Text(if (creating) "Клиент приходит…" else "Новый клиент") },
            )
        },
    ) { padding ->
        Column(modifier = Modifier.fillMaxSize().padding(padding)) {
            if (sessionActive) {
                Button(onClick = onOpenActive, modifier = Modifier.fillMaxWidth().padding(16.dp)) {
                    Text("Вернуться к текущей сессии")
                }
            }
            error?.let {
                Text(it, color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(16.dp))
            }
            val list = clients
            when {
                list == null && error == null -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator()
                }
                list.isNullOrEmpty() -> Text(
                    "Пока нет клиентов. Нажмите «Новый клиент» — придёт человек со своей историей и запросом. " +
                        "Сначала вы узнаете только имя, возраст и пол, остальное он расскажет сам.",
                    style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(24.dp),
                )
                else -> LazyColumn {
                    items(list, key = { it.id }) { client ->
                        ClientRow(client) { onOpen(client.id) }
                        HorizontalDivider()
                    }
                }
            }
        }
    }
}

@Composable
private fun ClientRow(client: Client, onClick: () -> Unit) {
    Row(
        modifier = Modifier.fillMaxWidth().clickable(onClick = onClick).padding(horizontal = 16.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Avatar(client.name, size = 48.dp)
        Column(modifier = Modifier.weight(1f)) {
            Text("${client.name}, ${ageRu(client.age)}", style = MaterialTheme.typography.titleMedium)
            val sessions = when (client.sessions) {
                0 -> "новый клиент"
                else -> "сессий: ${client.sessions}" + (dateRu(client.lastSessionAt)?.let { " · последняя $it" } ?: "")
            }
            Text(
                "${client.genderRu} · $sessions",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            client.card?.let {
                Text(it.topic, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}
