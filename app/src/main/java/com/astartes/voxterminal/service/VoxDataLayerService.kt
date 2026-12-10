package com.astartes.voxterminal.service

import com.astartes.voxterminal.data.Priority
import com.astartes.voxterminal.data.VoxMessageBus
import com.google.android.gms.wearable.MessageEvent
import com.google.android.gms.wearable.WearableListenerService

/**
 * 폰 컴패니언 앱(아직 없음)이 Wearable Data Layer로 보낸 메시지를 받는다.
 *
 * - `/vox/message` : 본문 UTF-8 문자열 → 일반 수신
 * - `/vox/alert`   : 본문 UTF-8 문자열 → 긴급 수신
 */
class VoxDataLayerService : WearableListenerService() {

    override fun onMessageReceived(event: MessageEvent) {
        val body = event.data.toString(Charsets.UTF_8)
        when (event.path) {
            PATH_MESSAGE -> VoxMessageBus.push("LINK", body)
            PATH_ALERT -> VoxMessageBus.push("LINK", body, priority = Priority.URGENT)
        }
    }

    companion object {
        const val PATH_MESSAGE = "/vox/message"
        const val PATH_ALERT = "/vox/alert"
    }
}
