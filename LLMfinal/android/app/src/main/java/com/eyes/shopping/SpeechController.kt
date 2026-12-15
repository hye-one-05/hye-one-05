package com.eyes.shopping

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.view.accessibility.AccessibilityManager
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import java.util.Locale

/** App TTS is independent of microphone recognition and respects TalkBack. */
class SpeechController(context: Context) {
    private val appContext = context.applicationContext
    private val main = Handler(Looper.getMainLooper())
    private var engine: TextToSpeech? = null
    private var closed = false
    private var initialized = false
    private var generation = 0L
    private var pending: Request? = null
    private var completion: (() -> Unit)? = null
    private var lastUtterance: String? = null

    var isReady by mutableStateOf(false)
        private set
    var speaking by mutableStateOf(false)
        private set
    var availability by mutableStateOf("한국어 음성을 준비하고 있어요.")
        private set
    var enabled: Boolean = true
        set(value) { if (field != value) { field = value; if (!value) stop() } }
    var listening: Boolean = false
        set(value) { if (field != value) { field = value; if (value) stop() } }

    val talkBackEnabled: Boolean
        get() = (appContext.getSystemService(Context.ACCESSIBILITY_SERVICE) as? AccessibilityManager)
            ?.let { it.isEnabled && it.isTouchExplorationEnabled } == true

    private data class Request(val text: String, val done: (() -> Unit)?, val force: Boolean, val token: Long)

    init {
        try {
            engine = TextToSpeech(appContext) { status -> main.post { onInitialized(status) } }
        } catch (_: RuntimeException) {
            initialized = true
            availability = "음성 안내를 시작하지 못했어요. 기기의 한국어 음성 설정을 확인해 주세요."
        }
    }

    private fun onInitialized(status: Int) {
        if (closed) return
        initialized = true
        val tts = engine
        if (status != TextToSpeech.SUCCESS || tts == null) {
            pending = null
            availability = "음성 안내를 사용할 수 없어요. 기기의 음성 엔진 설정을 확인해 주세요."
            return
        }
        try {
            val supported = tts.setLanguage(Locale.KOREAN)
            if (supported == TextToSpeech.LANG_MISSING_DATA || supported == TextToSpeech.LANG_NOT_SUPPORTED) {
                pending = null
                availability = "한국어 음성 데이터가 없어요. 기기에서 한국어 음성을 설치한 뒤 앱을 다시 열어 주세요."
                return
            }
            tts.setSpeechRate(1.15f)
            tts.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                override fun onStart(utteranceId: String?) = Unit
                override fun onDone(utteranceId: String?) { main.post {
                    if (!closed && utteranceId == lastUtterance) {
                        val callback = completion
                        completion = null; lastUtterance = null; speaking = false
                        callback?.invoke()
                    }
                } }
                override fun onError(utteranceId: String?) { failed(utteranceId) }
                override fun onError(utteranceId: String?, errorCode: Int) { failed(utteranceId) }
                override fun onStop(utteranceId: String?, interrupted: Boolean) { main.post {
                    if (!closed && utteranceId?.startsWith("$generation:") == true) {
                        completion = null; lastUtterance = null; speaking = false
                    }
                } }
            })
            isReady = true
            availability = "한국어 음성으로 안내할 수 있어요."
            pending?.let { dispatch(it) }
        } catch (_: RuntimeException) {
            pending = null
            availability = "한국어 음성을 설정하지 못했어요. 기기의 음성 설정을 확인해 주세요."
        }
    }

    fun speak(text: String, onDone: (() -> Unit)? = null, force: Boolean = false) = onMain {
        if (closed || listening || text.isBlank() || (!force && (!enabled || talkBackEnabled))) return@onMain
        generation++
        completion = null; lastUtterance = null; speaking = false
        try { engine?.stop() } catch (_: RuntimeException) { }
        val request = Request(text.trim(), onDone, force, generation)
        pending = request
        if (isReady) dispatch(request) else if (initialized) pending = null
    }

    private fun dispatch(request: Request) {
        if (closed || request.token != generation || listening ||
            (!request.force && (!enabled || talkBackEnabled))) { pending = null; return }
        val tts = engine ?: return
        pending = null
        val chunks = splitSpeechText(request.text, minOf(3500, TextToSpeech.getMaxSpeechInputLength() - 1))
        if (chunks.isEmpty()) return
        completion = request.done
        lastUtterance = "${request.token}:${chunks.lastIndex}"
        speaking = true
        for ((index, chunk) in chunks.withIndex()) {
            val id = "${request.token}:$index"
            val result = try { tts.speak(chunk, if (index == 0) TextToSpeech.QUEUE_FLUSH else TextToSpeech.QUEUE_ADD, null, id) }
                catch (_: RuntimeException) { TextToSpeech.ERROR }
            if (result == TextToSpeech.ERROR) { failed(id); break }
        }
    }

    private fun failed(id: String?) { main.post {
        if (!closed && id?.startsWith("$generation:") == true) {
            stop()
            availability = "음성을 재생하지 못했어요. 기기 소리와 한국어 음성 설정을 확인해 주세요."
        }
    } }

    fun stop() = onMain {
        generation++
        pending = null; completion = null; lastUtterance = null; speaking = false
        try { engine?.stop() } catch (_: RuntimeException) { }
    }

    fun close() = onMain {
        if (!closed) {
            stop(); closed = true; isReady = false
            try { engine?.shutdown() } catch (_: RuntimeException) { }
            engine = null
        }
    }

    private fun onMain(action: () -> Unit) {
        if (Looper.myLooper() == Looper.getMainLooper()) action() else main.post { action() }
    }
}

/** Keep each UTF-16 utterance within the platform limit without dropping words. */
internal fun splitSpeechText(text: String, maxChars: Int): List<String> {
    require(maxChars > 1)
    var remaining = text.trim()
    val chunks = mutableListOf<String>()
    while (remaining.length > maxChars) {
        var end = remaining.lastIndexOfAny(charArrayOf('.', '?', '!', '\n', '。'), maxChars - 1) + 1
        if (end < maxChars / 3) end = remaining.lastIndexOf(' ', maxChars - 1)
        if (end < maxChars / 3) end = maxChars
        if (end > 0 && Character.isHighSurrogate(remaining[end - 1])) end--
        chunks += remaining.take(end).trim()
        remaining = remaining.drop(end).trimStart()
    }
    if (remaining.isNotBlank()) chunks += remaining
    return chunks
}
