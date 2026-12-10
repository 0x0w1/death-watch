package com.astartes.voxterminal

import android.app.Application
import com.astartes.voxterminal.feedback.VoxFeedbackEngine

/** 프로세스 하나에 피드백 엔진(AudioTrack·진동기) 하나만 둔다. */
class VoxApplication : Application() {
    val feedback: VoxFeedbackEngine by lazy { VoxFeedbackEngine(this) }
}
