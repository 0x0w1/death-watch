package com.astartes.voxterminal.data

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import java.util.concurrent.atomic.AtomicLong

enum class Priority { ROUTINE, URGENT }

/**
 * 터미널에 찍힐 한 줄.
 * [channel]은 출처 태그(SYS, KAKAO, SMS, LINK …), [sender]는 비어 있을 수 있다.
 */
data class VoxMessage(
    val id: Long,
    val channel: String,
    val sender: String?,
    val body: String,
    val at: Long = System.currentTimeMillis(),
    val priority: Priority = Priority.ROUTINE,
) {
    /** 화면에 찍히는 문자열. */
    val line: String
        get() = when {
            channel == VoxMessageBus.SYSTEM -> "> $body"
            sender.isNullOrBlank() -> "[$channel] $body"
            else -> "[$channel] $sender: $body"
        }
}

/**
 * 알림 서비스·Data Layer·데모·UI가 함께 쓰는 FIFO 메시지 큐.
 * 앞(오래된 것)에서 빠지고 뒤(새 것)로 들어온다. 최대 [CAPACITY]줄을 남긴다.
 * 화면은 아직 안 찍은 줄을 id 순서대로 하나씩 타자기로 찍는다.
 */
object VoxMessageBus {
    const val SYSTEM = "SYS"
    const val CAPACITY = 48
    private const val MAX_BODY = 90

    private val nextId = AtomicLong(0)
    private val _log = MutableStateFlow<List<VoxMessage>>(emptyList())
    val log: StateFlow<List<VoxMessage>> = _log.asStateFlow()

    fun push(
        channel: String,
        body: String,
        sender: String? = null,
        priority: Priority = Priority.ROUTINE,
    ): VoxMessage {
        val clean = body.replace(Regex("\\s+"), " ").trim().let {
            if (it.length > MAX_BODY) it.take(MAX_BODY - 1) + "…" else it
        }
        val message = VoxMessage(nextId.getAndIncrement(), channel, sender?.trim(), clean, priority = priority)
        _log.update { (it + message).takeLast(CAPACITY) }
        return message
    }

    fun system(body: String, priority: Priority = Priority.ROUTINE) = push(SYSTEM, body, priority = priority)

    fun clear() = _log.update { emptyList() }
}
