package com.astartes.voxterminal.ui.theme

import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import com.astartes.voxterminal.R
import com.astartes.voxterminal.feedback.VoxFeedbackEngine

/** AMOLED 검정(#000000) 위에 쓰는 진영별 인광 팔레트. */
enum class ThemePreset(
    val label: String,
    val primary: Color,
    val accent: Color,
) {
    MECHANICUS("ADEPTUS MECHANICUS", Color(0xFF00FF41), Color(0xFFFF2A2A)),
    GUARD("IMPERIAL GUARD", Color(0xFFFFB000), Color(0xFFE8E8D0)),
    INQUISITION("INQUISITION", Color(0xFFFF2A2A), Color(0xFFFFB000)),
    ;

    val background: Color get() = Color.Black
    val dim: Color get() = primary.copy(alpha = 0.55f)

    fun next(): ThemePreset = entries[(ordinal + 1) % entries.size]
}

/** 픽셀 폰트. 다른 폰트로 바꾸려면 res/font/ 에 넣고 여기만 고친다(README 참고). */
val PixelMono = FontFamily(Font(R.font.galmuri_mono11, FontWeight.Normal))
val PixelBold = FontFamily(Font(R.font.galmuri11_bold, FontWeight.Bold))

/** 450/480px 원형 화면 기준 크기. 픽셀 폰트가 뭉개지지 않게 11의 배수 근처로 맞췄다. */
class VoxTypography(theme: ThemePreset) {
    val body = TextStyle(fontFamily = PixelMono, fontSize = 12.sp, lineHeight = 16.sp, color = theme.primary)
    val bodyAccent = body.copy(color = theme.accent)
    val small = TextStyle(fontFamily = PixelMono, fontSize = 10.sp, lineHeight = 13.sp, color = theme.dim)
    val key = TextStyle(fontFamily = PixelBold, fontSize = 11.sp, color = theme.primary)
    val title = TextStyle(fontFamily = PixelBold, fontSize = 11.sp, color = theme.accent)
}

val LocalVoxTheme = staticCompositionLocalOf { ThemePreset.MECHANICUS }
val LocalVoxType = staticCompositionLocalOf { VoxTypography(ThemePreset.MECHANICUS) }
val LocalVoxFeedback = staticCompositionLocalOf<VoxFeedbackEngine?> { null }

@Composable
fun VoxTheme(
    preset: ThemePreset,
    feedback: VoxFeedbackEngine?,
    content: @Composable () -> Unit,
) {
    CompositionLocalProvider(
        LocalVoxTheme provides preset,
        LocalVoxType provides VoxTypography(preset),
        LocalVoxFeedback provides feedback,
        content = content,
    )
}
