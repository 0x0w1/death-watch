package com.astartes.voxterminal.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.astartes.voxterminal.system.BatteryState
import com.astartes.voxterminal.system.LinkState
import com.astartes.voxterminal.ui.theme.LocalVoxTheme
import com.astartes.voxterminal.ui.theme.LocalVoxType

/** 바이오 스캔 상태. */
sealed interface BioScan {
    data object Idle : BioScan
    data object Scanning : BioScan
    data class Reading(val bpm: Int) : BioScan
    data object NoSensor : BioScan
    data object Denied : BioScan
}

/**
 * 상단 상태바: 배터리 / 심박(바이오 스캔) / 폰 링크.
 * 원형 화면 위쪽은 좁아서 한 줄 22칸 안에 들어가게 짧게 쓴다. 예) `PWR87+ HR072 LNK`
 */
@Composable
fun VoxStatusBar(
    battery: BatteryState?,
    scan: BioScan,
    link: LinkState,
    modifier: Modifier = Modifier,
) {
    val theme = LocalVoxTheme.current
    val type = LocalVoxType.current

    val pwr = battery?.let { "PWR" + (if (it.percent < 0) "--" else it.percent.toString()) + (if (it.charging) "+" else "") } ?: "PWR--"
    val hr = when (scan) {
        BioScan.Idle -> "HR---"
        BioScan.Scanning -> "HR..."
        is BioScan.Reading -> "HR" + scan.bpm.toString().padStart(3, '0')
        BioScan.NoSensor -> "HR N/A"
        BioScan.Denied -> "HR LCK"
    }
    val lnk = when (link) {
        LinkState.LINKED -> "LNK"
        LinkState.LOST -> "L/X"
        LinkState.UNKNOWN -> "L/?"
    }
    val low = battery != null && battery.percent in 0..15 && !battery.charging

    Row(modifier, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        BasicText(pwr, style = if (low) type.small.copy(color = theme.accent) else type.small)
        BasicText(hr, style = if (scan is BioScan.Reading) type.small.copy(color = theme.primary) else type.small)
        BasicText(lnk, style = if (link == LinkState.LOST) type.small.copy(color = theme.accent) else type.small)
    }
}
