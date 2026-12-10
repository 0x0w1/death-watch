package com.astartes.voxterminal.ui.screen

import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.scrollBy
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.wear.compose.foundation.lazy.ScalingLazyColumn
import androidx.wear.compose.foundation.lazy.itemsIndexed
import androidx.wear.compose.foundation.lazy.rememberScalingLazyListState
import com.astartes.voxterminal.data.VoxMessageBus
import com.astartes.voxterminal.system.Launchable
import com.astartes.voxterminal.system.launch
import com.astartes.voxterminal.system.loadLaunchables
import com.astartes.voxterminal.ui.components.TypewriterText
import com.astartes.voxterminal.ui.theme.LocalVoxFeedback
import com.astartes.voxterminal.ui.theme.LocalVoxTheme
import com.astartes.voxterminal.ui.theme.LocalVoxType
import kotlinx.coroutines.flow.Flow

/** 처음 몇 줄만 타자기로 찍는다(진동이 너무 길어지지 않게). */
private const val TYPED_ROWS = 6

/**
 * RITES: 설치된 앱 목록. 홈을 바꾸면 순정 앱 서랍에 갈 수 없으니 여기서 앱을 연다.
 * 베젤로 스크롤, 뒤로 가기·[RETURN]으로 터미널 복귀.
 */
@Composable
fun RitesScreen(rotary: Flow<Float>, onBack: () -> Unit) {
    val context = LocalContext.current
    val type = LocalVoxType.current
    val theme = LocalVoxTheme.current
    val feedback = LocalVoxFeedback.current
    val apps = remember { loadLaunchables(context) }
    val state = rememberScalingLazyListState()
    var launching by remember { mutableStateOf<Launchable?>(null) }

    LaunchedEffect(state) { rotary.collect { state.scrollBy(it) } }
    LaunchedEffect(launching) {
        val app = launching ?: return@LaunchedEffect
        feedback?.alert()
        beat(450)
        runCatching { launch(context, app) }
            .onFailure { VoxMessageBus.system("RITE REFUSED: ${app.label}") }
        launching = null
    }

    Box(Modifier.fillMaxSize()) {
        ScalingLazyColumn(
            state = state,
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(horizontal = 28.dp, vertical = 36.dp),
            rotaryScrollableBehavior = null,
        ) {
            item {
                TypewriterText("== RITES ${apps.size} ==", style = type.title, cursor = false, charDelayMs = 22)
            }
            itemsIndexed(apps, key = { _, app -> app.component.flattenToShortString() }) { i, app ->
                val row = Modifier
                    .fillMaxWidth()
                    .clickable(enabled = launching == null) { launching = app }
                    .padding(vertical = 4.dp)
                TypewriterText(
                    "> ${app.label}",
                    animate = i < TYPED_ROWS,
                    cursor = false,
                    charDelayMs = 20,
                    startDelayMs = 250L + i * 150L,
                    maxLines = 1,
                    modifier = row,
                )
            }
            item {
                BasicText(
                    "[RETURN]",
                    style = type.key.copy(textAlign = TextAlign.Center),
                    overflow = TextOverflow.Clip,
                    modifier = Modifier.clickable(onClick = onBack).padding(10.dp),
                )
            }
        }
        launching?.let {
            Box(Modifier.fillMaxSize().padding(30.dp), contentAlignment = Alignment.Center) {
                TypewriterText(
                    "> INVOKING ${it.label}",
                    style = type.bodyAccent.copy(background = theme.background),
                    charDelayMs = 18,
                )
            }
        }
    }
}
