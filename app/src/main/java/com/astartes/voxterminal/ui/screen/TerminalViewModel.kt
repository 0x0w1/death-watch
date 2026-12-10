package com.astartes.voxterminal.ui.screen

import android.app.Application
import android.content.Context
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.astartes.voxterminal.VoxApplication
import com.astartes.voxterminal.data.DemoScript
import com.astartes.voxterminal.data.Priority
import com.astartes.voxterminal.data.VoxMessageBus
import com.astartes.voxterminal.system.LinkState
import com.astartes.voxterminal.system.NoSensorException
import com.astartes.voxterminal.system.batteryFlow
import com.astartes.voxterminal.system.heartRateFlow
import com.astartes.voxterminal.system.linkFlow
import com.astartes.voxterminal.ui.components.BioScan
import com.astartes.voxterminal.ui.theme.ThemePreset
import kotlinx.coroutines.Job
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeout

enum class LogMode { LIVE, ARCHIVE }

class TerminalViewModel(app: Application) : AndroidViewModel(app) {

    private val prefs = app.getSharedPreferences("vox", Context.MODE_PRIVATE)
    private val feedback = (app as VoxApplication).feedback

    private val _theme = MutableStateFlow(
        ThemePreset.entries.getOrElse(prefs.getInt(KEY_THEME, 0)) { ThemePreset.MECHANICUS },
    )
    val theme: StateFlow<ThemePreset> = _theme.asStateFlow()

    private val _mode = MutableStateFlow(LogMode.LIVE)
    val mode: StateFlow<LogMode> = _mode.asStateFlow()

    private val _scan = MutableStateFlow<BioScan>(BioScan.Idle)
    val scan: StateFlow<BioScan> = _scan.asStateFlow()

    /** 화면이 다 찍은 마지막 메시지 id. 이보다 큰 것은 차례로 타자기로 찍는다. */
    private val _typedUpTo = MutableStateFlow(-1L)
    val typedUpTo: StateFlow<Long> = _typedUpTo.asStateFlow()

    val log = VoxMessageBus.log
    val battery = batteryFlow(app).stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)
    val link = linkFlow(app).stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), LinkState.UNKNOWN)

    private var scanJob: Job? = null

    init {
        if (!booted) {
            booted = true
            runDemo()
        } else {
            // 액티비티가 다시 만들어진 경우: 이미 찍힌 것은 다시 찍지 않는다.
            _typedUpTo.value = log.value.lastOrNull()?.id ?: -1L
        }
    }

    /** 데모 모드: 부팅 시퀀스를 찍고, 잠시 뒤 수신 두 건을 넣는다. */
    private fun runDemo() = viewModelScope.launch {
        DemoScript.boot.forEach { VoxMessageBus.system(it) }
        delay(14_000)
        DemoScript.transmissions.take(2).forEach { (channel, sender, body) ->
            VoxMessageBus.push(channel, body, sender)
            delay(9_000)
        }
    }

    fun markTyped(id: Long) {
        if (id > _typedUpTo.value) _typedUpTo.value = id
    }

    fun toggleMode() {
        _mode.value = if (_mode.value == LogMode.LIVE) LogMode.ARCHIVE else LogMode.LIVE
    }

    fun showArchive() {
        _mode.value = LogMode.ARCHIVE
    }

    fun cycleTheme() {
        val next = _theme.value.next()
        _theme.value = next
        prefs.edit().putInt(KEY_THEME, next.ordinal).apply()
        VoxMessageBus.system("THEME >> ${next.label}")
    }

    /** [SCAN]: 심박을 한 번 잰다. 20초 안에 값이 없으면 NO SIGNAL. */
    fun startScan() {
        scanJob?.cancel()
        scanJob = viewModelScope.launch {
            _scan.value = BioScan.Scanning
            VoxMessageBus.system("BIO-SCAN INITIATED...")
            try {
                val bpm = withTimeout(20_000) { heartRateFlow(getApplication()).first { it > 0 } }
                _scan.value = BioScan.Reading(bpm)
                VoxMessageBus.system("BIO-SCAN: HR $bpm BPM")
            } catch (_: TimeoutCancellationException) {
                _scan.value = BioScan.Idle
                VoxMessageBus.system("BIO-SCAN: NO SIGNAL")
                feedback.error()
            } catch (_: NoSensorException) {
                _scan.value = BioScan.NoSensor
                VoxMessageBus.system("AUSPEX: NO BIO SENSOR")
                feedback.error()
            } catch (_: SecurityException) {
                scanDenied()
            }
        }
    }

    fun scanDenied() {
        _scan.value = BioScan.Denied
        VoxMessageBus.system("BIO-SCAN: ACCESS DENIED", Priority.URGENT)
        feedback.error()
    }

    private companion object {
        const val KEY_THEME = "theme"

        /** 프로세스당 한 번만 부팅 시퀀스를 재생한다. */
        @Volatile var booted = false
    }
}
