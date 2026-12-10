package com.astartes.voxterminal.ui.screen

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.scrollBy
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.wear.compose.foundation.lazy.ScalingLazyColumn
import androidx.wear.compose.foundation.lazy.items
import androidx.wear.compose.foundation.lazy.rememberScalingLazyListState
import com.astartes.voxterminal.data.Priority
import com.astartes.voxterminal.data.VoxMessage
import com.astartes.voxterminal.data.VoxMessageBus
import com.astartes.voxterminal.ui.components.TypewriterText
import com.astartes.voxterminal.ui.components.VoxStatusBar
import com.astartes.voxterminal.ui.theme.LocalVoxFeedback
import com.astartes.voxterminal.ui.theme.LocalVoxTheme
import com.astartes.voxterminal.ui.theme.LocalVoxType
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow

private const val LIVE_LINES = 4

/** Wear OS 6(API 36)부터 심박은 health 권한, 그 전에는 BODY_SENSORS. */
private val HEART_PERMISSION =
    if (Build.VERSION.SDK_INT >= 36) "android.permission.health.READ_HEART_RATE" else Manifest.permission.BODY_SENSORS

/**
 * 메인 복스 터미널.
 *
 * ┌ 상태바 (PWR / HR / LNK)
 * ├ 진영 이름
 * ├ 메시지 로그 — FIFO 큐에서 아직 안 찍은 줄을 하나씩 타자기로 찍는다
 * │   LIVE: 최근 몇 줄 / ARCHIVE: 전체, 베젤로 스크롤
 * └ 소프트 키 [LOG] [SCAN] [THEME]
 *
 * 로그를 길게 누르면 앱 목록(RITES)으로 간다.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun TerminalScreen(
    vm: TerminalViewModel,
    rotary: Flow<Float>,
    onOpenRites: () -> Unit,
) {
    val context = LocalContext.current
    val theme = LocalVoxTheme.current
    val type = LocalVoxType.current

    val log by vm.log.collectAsStateWithLifecycle()
    val typedUpTo by vm.typedUpTo.collectAsStateWithLifecycle()
    val mode by vm.mode.collectAsStateWithLifecycle()
    val battery by vm.battery.collectAsStateWithLifecycle()
    val link by vm.link.collectAsStateWithLifecycle()
    val scan by vm.scan.collectAsStateWithLifecycle()

    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) vm.startScan() else vm.scanDenied()
    }
    fun onScan() {
        if (ContextCompat.checkSelfPermission(context, HEART_PERMISSION) == PackageManager.PERMISSION_GRANTED) {
            vm.startScan()
        } else {
            permission.launch(HEART_PERMISSION)
        }
    }

    val pending = log.firstOrNull { it.id > typedUpTo }

    Column(
        Modifier.fillMaxSize().padding(top = 28.dp, bottom = 26.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        VoxStatusBar(battery = battery, scan = scan, link = link)
        TypewriterText(
            theme.label,
            style = type.title,
            key = theme,
            cursor = false,
            charDelayMs = 18,
            modifier = Modifier.padding(top = 2.dp),
        )

        Box(
            Modifier
                .weight(1f)
                .fillMaxWidth()
                .padding(horizontal = 30.dp)
                .clipToBounds() // ARCHIVE 목록이 진영 이름·소프트 키 위로 넘치지 않게
                .combinedClickable(
                    interactionSource = remember { MutableInteractionSource() },
                    indication = null,
                    onClick = {},
                    onLongClick = onOpenRites,
                ),
            contentAlignment = Alignment.BottomStart,
        ) {
            when (mode) {
                LogMode.LIVE -> LiveLog(
                    typed = log.filter { it.id <= typedUpTo }.takeLast(LIVE_LINES),
                    pending = pending,
                    onTyped = vm::markTyped,
                )
                LogMode.ARCHIVE -> ArchiveLog(
                    messages = log.filter { it.id <= typedUpTo },
                    rotary = rotary,
                )
            }
        }
        // LIVE에서 베젤을 돌리면 지난 로그(ARCHIVE)를 연다.
        if (mode == LogMode.LIVE) {
            LaunchedEffect(Unit) { rotary.collect { vm.showArchive() } }
        }

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 4.dp)) {
            SoftKey(if (mode == LogMode.LIVE) "[LOG]" else "[LIVE]", vm::toggleMode)
            SoftKey("[SCAN]", ::onScan)
            SoftKey("[THEME]", vm::cycleTheme)
        }
    }
}

@Composable
private fun LiveLog(typed: List<VoxMessage>, pending: VoxMessage?, onTyped: (Long) -> Unit) {
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        typed.forEach { MessageLine(it, animate = false) }
        pending?.let { MessageLine(it, animate = true, onDone = { onTyped(it.id) }) }
    }
}

@Composable
private fun ArchiveLog(messages: List<VoxMessage>, rotary: Flow<Float>) {
    val state = rememberScalingLazyListState()
    LaunchedEffect(messages.size) {
        if (messages.isNotEmpty()) state.scrollToItem(messages.lastIndex)
    }
    LaunchedEffect(state) { rotary.collect { state.scrollBy(it) } }
    ScalingLazyColumn(
        state = state,
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(vertical = 8.dp),
        autoCentering = null,
        rotaryScrollableBehavior = null, // 베젤은 MainActivity.onGenericMotionEvent 에서 받는다
    ) {
        items(messages, key = { it.id }) { MessageLine(it, animate = false) }
    }
}

/** 메시지 한 줄. 바깥에서 들어온 수신은 강조색 + 경보음 뒤에 찍는다. */
@Composable
private fun MessageLine(message: VoxMessage, animate: Boolean, onDone: () -> Unit = {}) {
    val type = LocalVoxType.current
    val feedback = LocalVoxFeedback.current
    val inbound = message.channel != VoxMessageBus.SYSTEM
    val style = if (inbound || message.priority == Priority.URGENT) type.bodyAccent else type.body

    if (animate && (inbound || message.priority == Priority.URGENT)) {
        LaunchedEffect(message.id) { feedback?.alert() }
    }
    TypewriterText(
        text = message.line,
        style = style,
        key = message.id,
        animate = animate,
        cursor = animate,
        startDelayMs = if (inbound) 450 else 60,
        maxLines = 3,
        onDone = onDone,
    )
}

@Composable
private fun SoftKey(label: String, onClick: () -> Unit) {
    val type = LocalVoxType.current
    BasicText(
        label,
        style = type.key.copy(textAlign = TextAlign.Center),
        modifier = Modifier
            .clickable(onClick = onClick)
            .padding(horizontal = 2.dp, vertical = 6.dp),
    )
}

/** 실행 전 잠깐 보여 줄 때 쓰는 유틸. */
internal suspend fun beat(ms: Long = 350) = delay(ms)
