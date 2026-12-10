package com.astartes.voxterminal

import android.app.ActivityManager
import android.app.admin.DevicePolicyManager
import android.content.ComponentName
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Bundle
import android.view.MotionEvent
import android.view.ViewConfiguration
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.core.view.InputDeviceCompat
import androidx.core.view.ViewConfigurationCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.astartes.voxterminal.system.VoxDeviceAdminReceiver
import com.astartes.voxterminal.ui.components.CrtOverlay
import com.astartes.voxterminal.ui.screen.RitesScreen
import com.astartes.voxterminal.ui.screen.TerminalScreen
import com.astartes.voxterminal.ui.screen.TerminalViewModel
import com.astartes.voxterminal.ui.theme.VoxTheme
import kotlinx.coroutines.flow.MutableSharedFlow

private enum class Screen { TERMINAL, RITES }

/**
 * 홈 런처 엔트리 포인트 (com.astartes.voxterminal/.MainActivity).
 *
 * - 몰입형 전체 화면: 시스템 바를 숨기고, 가장자리 스와이프로만 잠깐 보이게 한다.
 * - LockTask: 기기 소유자로 지정됐거나 허용 목록에 있으면 키오스크로 고정한다(README 참고).
 * - 회전 베젤: [onGenericMotionEvent]에서 받아 [rotary] 흐름으로 화면에 넘긴다.
 */
class MainActivity : ComponentActivity() {

    private val rotary = MutableSharedFlow<Float>(extraBufferCapacity = 32)
    private val homePressed = MutableSharedFlow<Unit>(extraBufferCapacity = 1)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enterImmersive()
        val feedback = (application as VoxApplication).feedback

        setContent {
            val vm: TerminalViewModel = viewModel()
            val theme by vm.theme.collectAsStateWithLifecycle()
            var screen by rememberSaveable { mutableStateOf(Screen.TERMINAL) }
            LaunchedEffect(Unit) { homePressed.collect { screen = Screen.TERMINAL } }

            VoxTheme(theme, feedback) {
                Box(Modifier.fillMaxSize().background(theme.background)) {
                    when (screen) {
                        Screen.TERMINAL -> TerminalScreen(vm, rotary, onOpenRites = { screen = Screen.RITES })
                        Screen.RITES -> RitesScreen(rotary, onBack = { screen = Screen.TERMINAL })
                    }
                    CrtOverlay()
                }
                BackHandler(enabled = screen == Screen.RITES) { screen = Screen.TERMINAL }
                // 기본 홈일 때 터미널에서 뒤로 가기를 삼킨다(홈에서 빠져나갈 곳이 없다).
                BackHandler(enabled = screen == Screen.TERMINAL && isDefaultHome()) { }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        enterImmersive()
        startLockTaskIfPermitted()
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) enterImmersive()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        homePressed.tryEmit(Unit) // 홈 버튼을 다시 누르면 터미널로
    }

    /** 회전 베젤 / 회전 크라운. 아래로 돌리면 양수(아래로 스크롤). */
    override fun onGenericMotionEvent(event: MotionEvent): Boolean {
        if (event.action == MotionEvent.ACTION_SCROLL &&
            event.isFromSource(InputDeviceCompat.SOURCE_ROTARY_ENCODER)
        ) {
            val factor = ViewConfigurationCompat.getScaledVerticalScrollFactor(ViewConfiguration.get(this), this)
            rotary.tryEmit(-event.getAxisValue(MotionEvent.AXIS_SCROLL) * factor)
            return true
        }
        return super.onGenericMotionEvent(event)
    }

    private fun enterImmersive() {
        WindowCompat.setDecorFitsSystemWindows(window, false)
        WindowCompat.getInsetsController(window, window.decorView).apply {
            hide(WindowInsetsCompat.Type.systemBars())
            systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        }
    }

    /**
     * 기기 소유자면 자기 자신을 LockTask 허용 목록에 올리고, 허용돼 있으면 키오스크를 건다.
     * 기기 소유자가 아니면 아무것도 하지 않는다(일반 홈 런처로만 동작).
     */
    private fun startLockTaskIfPermitted() {
        val dpm = getSystemService(DevicePolicyManager::class.java) ?: return
        if (dpm.isDeviceOwnerApp(packageName)) {
            dpm.setLockTaskPackages(ComponentName(this, VoxDeviceAdminReceiver::class.java), arrayOf(packageName))
        }
        val am = getSystemService(ActivityManager::class.java)
        if (dpm.isLockTaskPermitted(packageName) && am.lockTaskModeState == ActivityManager.LOCK_TASK_MODE_NONE) {
            runCatching { startLockTask() }
        }
    }

    private fun isDefaultHome(): Boolean {
        val home = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME)
        return packageManager.resolveActivity(home, PackageManager.MATCH_DEFAULT_ONLY)
            ?.activityInfo?.packageName == packageName
    }
}
