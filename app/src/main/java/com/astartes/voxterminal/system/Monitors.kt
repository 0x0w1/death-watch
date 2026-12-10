package com.astartes.voxterminal.system

import android.app.admin.DeviceAdminReceiver
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.os.BatteryManager
import com.google.android.gms.wearable.Wearable
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.tasks.await

data class BatteryState(val percent: Int, val charging: Boolean)

/** 배터리 잔량. 시스템 sticky 브로드캐스트를 구독한다. */
fun batteryFlow(context: Context): Flow<BatteryState> = callbackFlow {
    fun parse(intent: Intent?): BatteryState {
        val level = intent?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
        val scale = intent?.getIntExtra(BatteryManager.EXTRA_SCALE, 100) ?: 100
        val status = intent?.getIntExtra(BatteryManager.EXTRA_STATUS, -1) ?: -1
        return BatteryState(
            percent = if (level < 0 || scale <= 0) -1 else level * 100 / scale,
            charging = status == BatteryManager.BATTERY_STATUS_CHARGING ||
                status == BatteryManager.BATTERY_STATUS_FULL,
        )
    }
    val receiver = object : BroadcastReceiver() {
        override fun onReceive(c: Context, intent: Intent) {
            trySend(parse(intent))
        }
    }
    val sticky = context.registerReceiver(receiver, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
    trySend(parse(sticky))
    awaitClose { context.unregisterReceiver(receiver) }
}.distinctUntilChanged()

/** 심박 센서 값(bpm). 권한이 없거나 센서가 없으면 바로 끝난다. 0은 '아직 측정 중'. */
fun heartRateFlow(context: Context): Flow<Int> = callbackFlow {
    val sm = context.getSystemService(SensorManager::class.java)
    val sensor = sm?.getDefaultSensor(Sensor.TYPE_HEART_RATE)
    if (sensor == null) {
        close(NoSensorException())
        return@callbackFlow
    }
    val listener = object : SensorEventListener {
        override fun onSensorChanged(e: SensorEvent) {
            trySend(e.values.firstOrNull()?.toInt() ?: 0)
        }
        override fun onAccuracyChanged(s: Sensor?, accuracy: Int) = Unit
    }
    sm.registerListener(listener, sensor, SensorManager.SENSOR_DELAY_NORMAL)
    awaitClose { sm.unregisterListener(listener) }
}

class NoSensorException : IllegalStateException("heart rate sensor not present")

enum class LinkState { UNKNOWN, LINKED, LOST }

/** 폰(Data Layer 노드)과의 연결 상태. 15초마다 확인한다. */
fun linkFlow(context: Context): Flow<LinkState> = flow {
    val client = Wearable.getNodeClient(context)
    while (true) {
        val state = runCatching { client.connectedNodes.await() }
            .map { if (it.isEmpty()) LinkState.LOST else LinkState.LINKED }
            .getOrDefault(LinkState.UNKNOWN)
        emit(state)
        delay(15_000)
    }
}.distinctUntilChanged()

data class Launchable(val label: String, val component: ComponentName)

/** 워치에 설치된 런처 앱 목록(자기 자신 제외). */
fun loadLaunchables(context: Context): List<Launchable> {
    val pm = context.packageManager
    val query = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
    return pm.queryIntentActivities(query, PackageManager.MATCH_ALL)
        .filter { it.activityInfo.packageName != context.packageName }
        .map {
            Launchable(
                label = it.loadLabel(pm).toString().trim(),
                component = ComponentName(it.activityInfo.packageName, it.activityInfo.name),
            )
        }
        .distinctBy { it.component }
        .sortedBy { it.label.lowercase() }
}

fun launch(context: Context, app: Launchable) {
    context.startActivity(
        Intent(Intent.ACTION_MAIN)
            .addCategory(Intent.CATEGORY_LAUNCHER)
            .setComponent(app.component)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED),
    )
}

/** 기기 소유자로 지정됐을 때 LockTask 허용 목록을 설정하기 위한 관리자 수신기. */
class VoxDeviceAdminReceiver : DeviceAdminReceiver()
