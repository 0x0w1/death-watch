package com.astartes.voxterminal.service

import android.app.Notification
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import android.util.Log
import com.astartes.voxterminal.data.Priority
import com.astartes.voxterminal.data.VoxMessageBus

/**
 * 워치에 뜬 알림(폰에서 넘어온 카카오톡·문자 포함)을 가로채 터미널 FIFO 큐에 넣는다.
 *
 * 권한은 사용자가 설정에서 켜거나, scripts/deploy_launcher.sh 가
 * `cmd notification allow_listener` 로 부여한다.
 */
class VoxNotificationService : NotificationListenerService() {

    private val lastSeen = object : LinkedHashMap<String, String>() {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, String>?) = size > 64
    }

    override fun onNotificationRemoved(sbn: StatusBarNotification) {
        lastSeen.remove(sbn.key)
    }

    override fun onListenerConnected() {
        // 재설치·재바인딩 때마다 다시 연결되므로 프로세스당 한 번만 알린다.
        if (!announced) {
            announced = true
            VoxMessageBus.system("VOX INTERCEPT ARMED.")
        }
    }

    override fun onNotificationPosted(sbn: StatusBarNotification) {
        if (sbn.packageName == packageName || sbn.isOngoing) return
        val n = sbn.notification
        if (n.flags and Notification.FLAG_GROUP_SUMMARY != 0) return

        val extras = n.extras
        val title = extras.getCharSequence(Notification.EXTRA_TITLE)?.toString()
        val text = (extras.getCharSequence(Notification.EXTRA_BIG_TEXT)
            ?: extras.getCharSequence(Notification.EXTRA_TEXT))?.toString()
        if (text.isNullOrBlank()) return
        // 같은 알림이 갱신만 되며 다시 올라오는 경우(같은 key, 같은 내용)는 한 번만 찍는다.
        if (lastSeen.put(sbn.key, "$title|$text") == "$title|$text") return

        val channel = channelFor(sbn.packageName)
        val urgent = n.category == Notification.CATEGORY_CALL || n.category == Notification.CATEGORY_ALARM
        Log.d(TAG, "intercept ${sbn.packageName} → $channel")
        VoxMessageBus.push(
            channel = channel,
            sender = title,
            body = text,
            priority = if (urgent) Priority.URGENT else Priority.ROUTINE,
        )
    }

    private fun channelFor(pkg: String): String = when {
        pkg == "com.kakao.talk" -> "KAKAO"
        pkg in SMS_PACKAGES -> "SMS"
        pkg.contains("dialer") || pkg.contains("telecom") -> "CALL"
        else -> "VOX"
    }

    private companion object {
        const val TAG = "VoxIntercept"
        @Volatile var announced = false
        val SMS_PACKAGES = setOf(
            "com.samsung.android.messaging",
            "com.google.android.apps.messaging",
            "com.android.mms",
            "com.google.android.wearable.app", // 일부 기기에서 폰 알림을 이 패키지로 브리지한다
        )
    }
}
