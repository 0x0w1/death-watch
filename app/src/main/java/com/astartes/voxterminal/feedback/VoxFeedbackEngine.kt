package com.astartes.voxterminal.feedback

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.os.SystemClock
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.util.Log
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.cancel
import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.launch
import java.util.concurrent.Executors
import kotlin.math.PI
import kotlin.math.min
import kotlin.math.sin
import kotlin.random.Random

/**
 * 8비트 '삐비비빅' 비프음과 햅틱을 함께 내는 엔진.
 *
 * - 소리: [AudioTrack] 스트림에 사각파·사인파 PCM을 그때그때 써 넣는다(미리 합성해 둔 버퍼).
 * - 진동: 소리를 써 넣는 바로 그 순간 15ms 원샷 진동을 건다. 둘 다 한 스레드에서 순서대로 처리해 어긋나지 않는다.
 * - 너무 촘촘한 글자 이벤트는 [MIN_KEY_GAP_MS] 안에서 건너뛰어 모터가 뭉개지지 않게 한다.
 */
class VoxFeedbackEngine(context: Context) : AutoCloseable {

    enum class Tone { KEY, LINE_END, ALERT, ERROR }

    @Volatile var soundEnabled = true
    @Volatile var hapticsEnabled = true

    private val vibrator: Vibrator =
        context.getSystemService(VibratorManager::class.java).defaultVibrator
    private val amplitudeControl = vibrator.hasAmplitudeControl()

    private val dispatcher = Executors.newSingleThreadExecutor { r -> Thread(r, "vox-feedback") }
        .asCoroutineDispatcher()
    private val scope = CoroutineScope(SupervisorJob() + dispatcher)
    private val events = Channel<Tone>(capacity = 6, onBufferOverflow = BufferOverflow.DROP_OLDEST)

    private val track: AudioTrack? = runCatching { buildTrack() }
        .onFailure { Log.w(TAG, "AudioTrack 생성 실패, 소리 없이 진동만 낸다", it) }
        .getOrNull()

    // 미리 합성한 소리. 글자 소리는 음높이 4개 중 하나를 고른다.
    private val keyTones = KEY_FREQS.map { square(it, 15) }
    private val lineEndTone = square(1760.0, 15) + silence(20) + square(2637.0, 18)
    private val alertTone = square(880.0, 40) + silence(40) + square(880.0, 40) + silence(40) + sine(1320.0, 90)
    private val errorTone = square(220.0, 120) + silence(30) + square(165.0, 160)

    private var lastKeyAt = 0L

    init {
        track?.play()
        scope.launch {
            for (tone in events) render(tone)
        }
    }

    /** 글자 하나가 찍혔을 때. 공백은 소리·진동 없음. */
    fun key(ch: Char) {
        if (ch.isWhitespace()) return
        val now = SystemClock.uptimeMillis()
        if (now - lastKeyAt < MIN_KEY_GAP_MS) return
        lastKeyAt = now
        events.trySend(Tone.KEY)
    }

    fun lineEnd() = events.trySend(Tone.LINE_END)
    fun alert() = events.trySend(Tone.ALERT)
    fun error() = events.trySend(Tone.ERROR)

    private fun render(tone: Tone) {
        // 진동을 먼저 걸고 곧바로 소리를 써 넣는다.
        if (hapticsEnabled && vibrator.hasVibrator()) vibrator.vibrate(haptic(tone))
        if (soundEnabled && track != null) {
            val pcm = when (tone) {
                Tone.KEY -> keyTones[Random.nextInt(keyTones.size)]
                Tone.LINE_END -> lineEndTone
                Tone.ALERT -> alertTone
                Tone.ERROR -> errorTone
            }
            track.write(pcm, 0, pcm.size)
        }
    }

    private fun haptic(tone: Tone): VibrationEffect = when (tone) {
        Tone.KEY -> VibrationEffect.createOneShot(
            KEY_PULSE_MS,
            if (amplitudeControl) Random.nextInt(110, 200) else VibrationEffect.DEFAULT_AMPLITUDE,
        )
        Tone.LINE_END -> waveform(longArrayOf(0, 15, 20, 25), intArrayOf(0, 140, 0, 255))
        Tone.ALERT -> waveform(longArrayOf(0, 40, 40, 40, 40, 90), intArrayOf(0, 200, 0, 200, 0, 255))
        Tone.ERROR -> waveform(longArrayOf(0, 120, 30, 160), intArrayOf(0, 255, 0, 255))
    }

    private fun waveform(timings: LongArray, amps: IntArray): VibrationEffect =
        if (amplitudeControl) VibrationEffect.createWaveform(timings, amps, -1)
        else VibrationEffect.createWaveform(timings, -1)

    private fun buildTrack(): AudioTrack {
        val format = AudioFormat.Builder()
            .setSampleRate(SAMPLE_RATE)
            .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
            .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
            .build()
        val minBuffer = AudioTrack.getMinBufferSize(
            SAMPLE_RATE, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT,
        )
        return AudioTrack.Builder()
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_ASSISTANCE_SONIFICATION)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                    .build(),
            )
            .setAudioFormat(format)
            .setTransferMode(AudioTrack.MODE_STREAM)
            .setPerformanceMode(AudioTrack.PERFORMANCE_MODE_LOW_LATENCY)
            .setBufferSizeInBytes(minBuffer)
            .build()
    }

    override fun close() {
        events.close()
        scope.cancel()
        track?.run { runCatching { stop() }; release() }
        dispatcher.close()
    }

    private companion object {
        const val TAG = "VoxFeedback"
        const val SAMPLE_RATE = 22_050
        const val KEY_PULSE_MS = 15L
        const val MIN_KEY_GAP_MS = 30L
        const val VOLUME = 0.22
        val KEY_FREQS = listOf(1318.5, 1480.0, 1760.0, 1975.5)

        fun samples(ms: Int) = SAMPLE_RATE * ms / 1000

        /** 양 끝 1.5ms를 부드럽게 줄여 '틱' 하는 잡음을 없앤다. */
        fun envelope(i: Int, n: Int): Double {
            val ramp = samples(1).coerceAtLeast(16) * 3 / 2
            return min(1.0, min(i, n - 1 - i).toDouble() / ramp)
        }

        fun square(freq: Double, ms: Int): ShortArray {
            val n = samples(ms)
            val period = SAMPLE_RATE / freq
            return ShortArray(n) { i ->
                val high = (i % period) < period / 2
                ((if (high) 1 else -1) * VOLUME * envelope(i, n) * Short.MAX_VALUE).toInt().toShort()
            }
        }

        fun sine(freq: Double, ms: Int): ShortArray {
            val n = samples(ms)
            return ShortArray(n) { i ->
                (sin(2 * PI * freq * i / SAMPLE_RATE) * VOLUME * envelope(i, n) * Short.MAX_VALUE).toInt().toShort()
            }
        }

        fun silence(ms: Int) = ShortArray(samples(ms))
    }
}
