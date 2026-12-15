package com.eyes.shopping

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner

/** Microphone permission and capture exist only inside this explicit profile dialog. */
@Composable
fun VoiceProfileDialog(
    target: VoiceTarget,
    current: Preferences,
    speech: SpeechController,
    onApply: (Preferences) -> Unit,
    onClose: () -> Unit
) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    var text by remember(target, current) { mutableStateOf("") }
    var proposal by remember(target, current) { mutableStateOf<VoicePreview?>(null) }
    var validationError by remember(target, current) { mutableStateOf<String?>(null) }
    var permissionPending by remember { mutableStateOf(false) }
    val input = remember(context, speech, target, current) {
        ProfileSpeechInput(context, speech) { recognized ->
            text = recognized
            proposal = null
            validationError = null
        }
    }
    var alive by remember(input) { mutableStateOf(true) }
    LaunchedEffect(input) {
        speech.speak("${target.label} 입력이에요. 말하기 시작을 눌러 말한 뒤 변경 내용 확인과 확인하고 적용을 눌러 주세요.")
    }
    val microphone = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (alive && permissionPending) {
            permissionPending = false
            if (granted && owner.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) input.start()
            else if (!granted) input.permissionDenied()
        }
    }
    DisposableEffect(input, owner) {
        alive = true
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_STOP) {
                permissionPending = false
                input.stop()
                speech.stop()
            }
        }
        owner.lifecycle.addObserver(observer)
        onDispose {
            alive = false
            permissionPending = false
            owner.lifecycle.removeObserver(observer)
            input.close()
        }
    }
    fun close() { input.close(); onClose() }
    fun confirm() {
        input.stop()
        speech.stop()
        try {
            proposal = VoiceProfileParser.parse(text, target, current)
            validationError = null
            proposal?.let { speech.speak(it.summary) }
        } catch (error: IllegalArgumentException) {
            proposal = null
            validationError = error.message ?: "입력 내용을 다시 확인해 주세요."
            speech.speak(validationError.orEmpty())
        }
    }
    AlertDialog(
        onDismissRequest = ::close,
        title = { Text("${target.label} 말로 입력", modifier = Modifier.semantics { heading() }) },
        text = {
            Column(Modifier.heightIn(max = 480.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(when (target) {
                    VoiceTarget.ALLERGEN -> "예: 땅콩과 대두 그리고 밀. 기존 목록에 추가해요."
                    VoiceTarget.AVOID -> "예: 카페인. 성분 이름 하나만 말해 주세요."
                    VoiceTarget.SUGAR -> "예: 십 그램. 100그램당 당류 기준을 설정해요."
                })
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(
                        shape = RectangleShape,
                        modifier = Modifier.weight(1f).heightIn(min = 48.dp),
                        enabled = !input.listening && !permissionPending,
                        onClick = {
                            proposal = null
                            validationError = null
                            speech.stop()
                            if (ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) input.start()
                            else { permissionPending = true; microphone.launch(Manifest.permission.RECORD_AUDIO) }
                        }
                    ) { Text("말하기 시작") }
                    OutlinedButton(
                        shape = RectangleShape,
                        modifier = Modifier.weight(1f).heightIn(min = 48.dp), enabled = input.listening,
                        onClick = { input.stop() }
                    ) { Text("말하기 중지") }
                }
                Text(input.status, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                Text("말하기 시작 후 최대 20초 사용 · 녹음 저장 안 함", style = MaterialTheme.typography.bodySmall)
                OutlinedTextField(
                    value = text,
                    onValueChange = { text = it.take(500); proposal = null; validationError = null },
                    modifier = Modifier.fillMaxWidth().heightIn(min = 80.dp),
                    label = { Text("인식한 내용 또는 직접 입력") },
                    enabled = !input.listening,
                    minLines = 2,
                    maxLines = 4
                )
                OutlinedButton(shape = RectangleShape, modifier = Modifier.heightIn(min = 48.dp), onClick = ::confirm, enabled = text.isNotBlank() && !input.listening) {
                    Text("변경 내용 확인")
                }
                validationError?.let { Text(it, color = MaterialTheme.colorScheme.error, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }) }
                proposal?.let { checked ->
                    Text(checked.summary, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                    TextButton(modifier = Modifier.heightIn(min = 48.dp), onClick = { speech.speak(checked.summary, force = true) }) { Text("변경 내용 듣기") }
                }
                if (input.showSettings) TextButton(
                    modifier = Modifier.heightIn(min = 48.dp),
                    onClick = {
                        input.stop()
                        try {
                            context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null)))
                        } catch (_: RuntimeException) { input.settingsUnavailable() }
                    }
                ) { Text("앱 권한 설정 열기") }
            }
        },
        confirmButton = {
            Button(shape = RectangleShape, modifier = Modifier.heightIn(min = 48.dp), enabled = proposal != null && !input.listening,
                onClick = { proposal?.let { input.close(); onApply(it.preferences) } }) { Text("확인하고 적용") }
        },
        dismissButton = { TextButton(modifier = Modifier.heightIn(min = 48.dp), onClick = ::close) { Text("취소") } }
    )
}

/** Owns one OS recognition session. The app receives text and never writes audio. */
private class ProfileSpeechInput(
    context: Context,
    private val speech: SpeechController,
    private val onText: (String) -> Unit
) {
    private val appContext = context.applicationContext
    private val main = Handler(Looper.getMainLooper())
    private var recognizer: SpeechRecognizer? = null
    private var generation = 0L
    private var closed = false
    private var timeout: Runnable? = null
    var listening by mutableStateOf(false)
        private set
    var status by mutableStateOf("말하기 시작을 누르거나 아래에 직접 입력해 주세요.")
        private set
    var showSettings by mutableStateOf(false)
        private set

    fun start() {
        if (closed || listening) return
        stop()
        showSettings = false
        try {
            if (!SpeechRecognizer.isRecognitionAvailable(appContext)) {
                status = "기기에 음성 인식 서비스가 없어요. 아래에 직접 입력해 주세요."
                showSettings = true
                return
            }
            val token = ++generation
            val engine = SpeechRecognizer.createSpeechRecognizer(appContext)
            recognizer = engine
            engine.setRecognitionListener(object : RecognitionListener {
                private fun active() = !closed && token == generation
                override fun onReadyForSpeech(params: Bundle?) { if (active()) status = "듣고 있어요. 항목 이름만 말해 주세요." }
                override fun onBeginningOfSpeech() = Unit
                override fun onRmsChanged(rmsdB: Float) = Unit
                override fun onBufferReceived(buffer: ByteArray?) = Unit
                override fun onEndOfSpeech() { if (active()) status = "말씀하신 내용을 확인하고 있어요." }
                override fun onError(error: Int) {
                    if (!active()) return
                    val message = when (error) {
                        SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> "마이크 권한이 꺼져 있어요. 권한을 허용하거나 직접 입력해 주세요."
                        SpeechRecognizer.ERROR_RECOGNIZER_BUSY -> "다른 앱이 음성 인식을 사용 중이에요. 잠시 후 다시 시도하거나 직접 입력해 주세요."
                        SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT, SpeechRecognizer.ERROR_SERVER -> "음성 인식에 연결하지 못했어요. 연결을 확인하거나 직접 입력해 주세요."
                        SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> "말씀을 인식하지 못했어요. 다시 말하거나 직접 입력해 주세요."
                        else -> "음성 인식을 마쳤어요. 인식한 내용을 확인하거나 직접 입력해 주세요."
                    }
                    finish(message)
                    if (error == SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS) showSettings = true
                }
                override fun onResults(results: Bundle?) {
                    if (!active()) return
                    val text = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()
                    if (!text.isNullOrBlank()) onText(text)
                    finish(if (text.isNullOrBlank()) "인식한 내용이 없어요. 다시 말하거나 직접 입력해 주세요." else "인식했어요. 내용을 확인한 뒤 변경 내용 확인을 눌러 주세요.")
                }
                override fun onPartialResults(partialResults: Bundle?) {
                    if (!active()) return
                    partialResults?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()
                        ?.takeIf { it.isNotBlank() }?.let(onText)
                }
                override fun onEvent(eventType: Int, params: Bundle?) = Unit
            })
            listening = true
            speech.listening = true
            status = "마이크를 준비하고 있어요."
            val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "ko-KR")
                .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                .putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
                .putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true)
            engine.startListening(intent)
            timeout = Runnable {
                if (!closed && generation == token) finish("20초가 지나 마이크를 껐어요. 입력 내용을 확인하거나 다시 시작해 주세요.")
            }.also { main.postDelayed(it, 20_000) }
        } catch (_: RuntimeException) {
            finish("음성 인식을 시작하지 못했어요. 권한과 음성 서비스를 확인하거나 직접 입력해 주세요.")
            showSettings = true
        }
    }

    fun permissionDenied() {
        finish("마이크 권한이 꺼져 있어요. 앱 권한 설정에서 허용하거나 아래에 직접 입력해 주세요.")
        showSettings = true
    }

    fun settingsUnavailable() { status = "설정을 열지 못했어요. 기기 설정의 EYES 앱 권한을 확인하거나 직접 입력해 주세요." }

    fun stop() { finish(if (listening) "말하기를 중지했어요. 입력한 내용을 확인해 주세요." else null) }

    private fun finish(message: String?) {
        generation++
        timeout?.let(main::removeCallbacks)
        timeout = null
        val engine = recognizer
        recognizer = null
        listening = false
        speech.listening = false
        try { engine?.cancel() } catch (_: RuntimeException) { }
        try { engine?.destroy() } catch (_: RuntimeException) { }
        if (message != null) {
            status = message
            if (!closed) speech.speak(message)
        }
    }

    fun close() {
        if (!closed) {
            closed = true
            finish(null)
            speech.stop()
        }
    }
}
