package com.astartes.voxterminal.ui.components

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.unit.dp
import com.astartes.voxterminal.ui.theme.LocalVoxTheme
import kotlinx.coroutines.delay
import kotlin.math.sqrt
import kotlin.random.Random

/**
 * 화면 맨 위에 겹치는 CRT 효과.
 * - 3dp 간격 주사선, 원형 화면 가장자리 비네트
 * - 원에 내접하는 사각형 네 모서리의 브래킷 프레임 ⌜ ⌝ ⌞ ⌟
 * - 몇 초에 한 번, 120ms 동안 가로 띠 글리치와 픽셀 노이즈
 * 터치는 받지 않는다(그리기만 한다).
 */
@Composable
fun CrtOverlay(modifier: Modifier = Modifier, glitch: Boolean = true) {
    val theme = LocalVoxTheme.current
    var glitchSeed by remember { mutableIntStateOf(0) }

    LaunchedEffect(glitch) {
        while (glitch) {
            delay(Random.nextLong(3_000, 7_000))
            glitchSeed = Random.nextInt(1, Int.MAX_VALUE)
            delay(120)
            glitchSeed = 0
        }
    }

    Canvas(modifier.fillMaxSize()) {
        if (glitchSeed != 0) drawGlitch(glitchSeed, theme.primary)
        drawScanlines()
        drawBrackets(theme.dim)
        drawRect(
            Brush.radialGradient(
                0.72f to Color.Transparent,
                1.0f to Color.Black.copy(alpha = 0.8f),
                center = center,
                radius = size.minDimension / 2f,
            ),
        )
    }
}

private fun DrawScope.drawScanlines() {
    val step = 3.dp.toPx()
    val line = Color.Black.copy(alpha = 0.32f)
    var y = 0f
    while (y < size.height) {
        drawRect(line, topLeft = Offset(0f, y), size = Size(size.width, 1f))
        y += step
    }
}

private fun DrawScope.drawBrackets(color: Color) {
    val half = size.minDimension / 2f
    val inset = half - half / sqrt(2f) - 2.dp.toPx() // 원에 내접한 사각형 꼭짓점 근처(글자와 안 겹치게)
    val arm = 12.dp.toPx()
    val stroke = 2.dp.toPx()
    val l = inset
    val t = inset
    val r = size.width - inset
    val b = size.height - inset
    fun corner(x: Float, y: Float, dx: Float, dy: Float) {
        drawLine(color, Offset(x, y), Offset(x + dx * arm, y), stroke, StrokeCap.Square)
        drawLine(color, Offset(x, y), Offset(x, y + dy * arm), stroke, StrokeCap.Square)
    }
    corner(l, t, 1f, 1f)
    corner(r, t, -1f, 1f)
    corner(l, b, 1f, -1f)
    corner(r, b, -1f, -1f)
}

private fun DrawScope.drawGlitch(seed: Int, color: Color) {
    val rnd = Random(seed)
    repeat(rnd.nextInt(1, 4)) {
        val y = rnd.nextFloat() * size.height
        val h = rnd.nextFloat() * 10.dp.toPx() + 2.dp.toPx()
        drawRect(color.copy(alpha = 0.18f), topLeft = Offset(0f, y), size = Size(size.width, h))
    }
    val px = 2.dp.toPx()
    repeat(60) {
        drawRect(
            color.copy(alpha = rnd.nextFloat() * 0.6f),
            topLeft = Offset(rnd.nextFloat() * size.width, rnd.nextFloat() * size.height),
            size = Size(px, px),
        )
    }
}
