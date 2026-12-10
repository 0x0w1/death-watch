package com.astartes.voxterminal.ui.components

import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.style.TextAlign
import com.astartes.voxterminal.ui.theme.LocalVoxFeedback
import com.astartes.voxterminal.ui.theme.LocalVoxType
import kotlinx.coroutines.delay

const val CHAR_DELAY_MS = 40L
private const val CURSOR = "█"

/** 점선(....)은 빠르게, 구두점에서는 잠깐 멈춘다. */
private fun pauseAfter(ch: Char, base: Long): Long = when (ch) {
    '.' -> base / 3
    ',', ':', '>' -> base * 3
    '!', '?' -> base * 5
    ' ' -> base / 2
    else -> base
}

/**
 * 문자열을 한 글자씩 찍는다.
 *
 * - 글자가 찍힐 때마다 [onChar]가 불린다. 기본값은 피드백 엔진의 비프음+진동.
 * - 다 찍으면 [onLineEnd](기본: '빅')와 [onDone]이 불린다.
 * - [key]나 [text]가 바뀌면 처음부터 다시 찍는다. [animate]=false면 바로 다 보여 준다.
 */
@Composable
fun TypewriterText(
    text: String,
    modifier: Modifier = Modifier,
    style: TextStyle = LocalVoxType.current.body,
    key: Any? = Unit,
    animate: Boolean = true,
    charDelayMs: Long = CHAR_DELAY_MS,
    startDelayMs: Long = 0,
    cursor: Boolean = true,
    textAlign: TextAlign = TextAlign.Start,
    maxLines: Int = Int.MAX_VALUE,
    onChar: ((Char) -> Unit)? = LocalVoxFeedback.current?.let { engine -> { ch: Char -> engine.key(ch) } },
    onLineEnd: (() -> Unit)? = LocalVoxFeedback.current?.let { engine -> { engine.lineEnd(); Unit } },
    onDone: () -> Unit = {},
) {
    val charCallback by rememberUpdatedState(onChar)
    val lineEndCallback by rememberUpdatedState(onLineEnd)
    val doneCallback by rememberUpdatedState(onDone)

    var shown by remember(text, key) { mutableIntStateOf(if (animate) 0 else text.length) }
    var blink by remember { mutableStateOf(true) }
    val finished = shown >= text.length

    LaunchedEffect(text, key, animate) {
        if (!animate) {
            shown = text.length
            return@LaunchedEffect
        }
        shown = 0
        delay(startDelayMs)
        for (i in text.indices) {
            shown = i + 1
            charCallback?.invoke(text[i])
            delay(pauseAfter(text[i], charDelayMs))
        }
        lineEndCallback?.invoke()
        doneCallback()
    }
    LaunchedEffect(finished, cursor) {
        blink = true
        while (finished && cursor) {
            delay(530)
            blink = !blink
        }
    }

    BasicText(
        text = buildAnnotatedString {
            append(text.take(shown))
            if (cursor && (!finished || blink)) append(CURSOR)
        },
        modifier = modifier,
        style = style.copy(textAlign = textAlign),
        maxLines = maxLines,
    )
}
