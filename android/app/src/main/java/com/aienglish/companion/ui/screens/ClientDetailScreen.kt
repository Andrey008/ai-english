package com.aienglish.companion.ui.screens

import android.widget.Toast
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.aienglish.companion.data.api.ApiResult
import com.aienglish.companion.data.api.Client
import com.aienglish.companion.data.api.ConversationSummary
import com.aienglish.companion.service.SessionStartRequest
import com.aienglish.companion.ui.LocalAppContainer
import com.aienglish.companion.ui.components.Avatar
import kotlinx.coroutines.launch

/** One client (EPIC-11): before the first finished session only name, age
 * and gender (decision 16); afterwards the whole card, including what the
 * client was hiding. Starts a consultation; lists this client's sessions. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ClientDetailScreen(
    clientId: String,
    onBack: () -> Unit,
    onStarted: () -> Unit,
    onOpenSession: (String) -> Unit,
) {
    val appContainer = LocalAppContainer.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val mic = rememberMicPermission()
    val forcePhoneMic by appContainer.audioPrefsStore.forcePhoneMicFlow.collectAsState(initial = false)
    val sessionActive by appContainer.wsSessionClient.sessionActiveFlow.collectAsState()
    var client by remember { mutableStateOf<Client?>(null) }
    var sessions by remember { mutableStateOf<List<ConversationSummary>>(emptyList()) }
    var error by remember { mutableStateOf<String?>(null) }
    var confirmDelete by remember { mutableStateOf(false) }

    LaunchedEffect(clientId) {
        when (val result = appContainer.apiClient.getClient(clientId)) {
            is ApiResult.Success -> client = result.data
            else -> error = result.problemRu("Не удалось загрузить клиента")
        }
        val all = appContainer.apiClient.listConversations()
        if (all is ApiResult.Success) sessions = all.data.filter { it.characterId == clientId }
    }

    fun start(c: Client) {
        val captureStarted = appContainer.voiceSessionLauncher.start(
            context,
            SessionStartRequest(characterName = c.name, characterId = c.id, useHeadsetMic = !forcePhoneMic),
        )
        if (!captureStarted) {
            Toast.makeText(context, "Микрофон недоступен — клиент вас не услышит.", Toast.LENGTH_LONG).show()
        }
        onStarted()
    }

    if (confirmDelete) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            title = { Text("Удалить клиента?") },
            text = { Text("Карточка и память клиента о встречах удалятся. Записи прошлых сессий останутся во вкладке «Сессии».") },
            confirmButton = {
                TextButton(onClick = {
                    confirmDelete = false
                    scope.launch {
                        when (val result = appContainer.apiClient.deleteClient(clientId)) {
                            is ApiResult.Success -> onBack()
                            else -> error = result.problemRu("Не удалось удалить")
                        }
                    }
                }) { Text("Удалить") }
            },
            dismissButton = { TextButton(onClick = { confirmDelete = false }) { Text("Отмена") } },
        )
    }

    Scaffold(
        topBar = {
            TopAppBar(
                navigationIcon = {
                    IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Назад") }
                },
                title = { Text(client?.name ?: "Клиент") },
                actions = {
                    if (client != null) {
                        IconButton(onClick = { confirmDelete = true }) {
                            Icon(Icons.Default.Delete, contentDescription = "Удалить клиента")
                        }
                    }
                },
            )
        },
    ) { padding ->
        Column(
            modifier = Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(16.dp),
        ) {
            error?.let { Text(it, color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(bottom = 12.dp)) }
            val c = client
            if (c == null) {
                if (error == null) CircularProgressIndicator()
                return@Column
            }
            Avatar(c.name, size = 72.dp)
            Text(c.fullName, style = MaterialTheme.typography.headlineSmall, modifier = Modifier.padding(top = 12.dp))
            Text("${ageRu(c.age)} · ${c.genderRu}", style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant)

            when {
                sessionActive -> OutlinedButton(onClick = onStarted, modifier = Modifier.fillMaxWidth().padding(top = 20.dp).height(56.dp)) {
                    Text("Вернуться к текущей сессии")
                }
                !mic.granted -> Button(onClick = mic.request, modifier = Modifier.fillMaxWidth().padding(top = 20.dp).height(56.dp)) {
                    Text("Разрешить микрофон")
                }
                else -> Button(onClick = { start(c) }, modifier = Modifier.fillMaxWidth().padding(top = 20.dp).height(56.dp)) {
                    Text(if (c.sessions == 0) "Начать консультацию" else "Начать следующую встречу")
                }
            }

            val card = c.card
            if (card == null) {
                Text(
                    "Остальное клиент расскажет сам. Полная карточка — с тем, что он скрывает, — откроется после первой сессии.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 16.dp),
                )
            } else {
                Card(modifier = Modifier.fillMaxWidth().padding(top = 20.dp)) {
                    Column(modifier = Modifier.padding(16.dp)) {
                        Text("Карточка клиента", style = MaterialTheme.typography.titleMedium)
                        CardField("Рождение", "${dateRu(card.birthDate) ?: card.birthDate}, ${card.birthTime}, ${card.birthPlace}")
                        CardField("Запрос", card.topic)
                        CardField("Как формулирует", card.presentingProblem)
                        CardField("Работа", card.occupation)
                        CardField("Семья", card.family)
                        CardField("Манера речи", card.speechStyle)
                        CardField("Поведение на консультации", card.opennessRu)
                        CardField("Что скрывает", card.hiddenLayer)
                    }
                }
            }

            if (sessions.isNotEmpty()) {
                Text("Сессии", style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 24.dp, bottom = 8.dp))
                sessions.forEach { s ->
                    Column(modifier = Modifier.fillMaxWidth().clickable { onOpenSession(s.id) }.padding(vertical = 10.dp)) {
                        Text(s.title ?: s.topic ?: "Сессия", style = MaterialTheme.typography.bodyLarge)
                        Text(
                            listOfNotNull(dateRu(s.startedAt), "реплик: ${s.turns}").joinToString(" · "),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun CardField(label: String, value: String) {
    Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary,
        modifier = Modifier.padding(top = 12.dp))
    Text(value, style = MaterialTheme.typography.bodyMedium)
}
