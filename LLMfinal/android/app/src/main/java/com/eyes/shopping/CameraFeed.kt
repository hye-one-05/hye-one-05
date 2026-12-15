package com.eyes.shopping

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageFormat
import android.graphics.Matrix
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Size
import android.view.Surface
import android.view.View
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import java.io.ByteArrayOutputStream
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.abs
import kotlin.math.max

/** Only the rear camera is used. Neither capture nor analysis requests audio. */
@Composable
fun CameraFeed(
    captureRequest: Int,
    onCaptured: (ByteArray) -> Unit,
    onPreview: (ByteArray) -> Unit,
    onStable: (Boolean) -> Unit,
    onError: (String) -> Unit,
    modifier: Modifier = Modifier,
    onGuidance: (String) -> Unit = {}
) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    val captured by rememberUpdatedState(onCaptured)
    val previewCallback by rememberUpdatedState(onPreview)
    val stableCallback by rememberUpdatedState(onStable)
    val errorCallback by rememberUpdatedState(onError)
    val guidanceCallback by rememberUpdatedState(onGuidance)
    val main = remember { Handler(Looper.getMainLooper()) }
    val executor = remember(context, owner) { Executors.newSingleThreadExecutor() }
    val disposed = remember(context, owner) { AtomicBoolean(false) }
    val captureSession = remember(context, owner) { CaptureSession(owner.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) }
    val tracker = remember(context, owner) { FrameStabilityTracker() }
    val previewView = remember(context) {
        PreviewView(context).apply {
            scaleType = PreviewView.ScaleType.FIT_CENTER
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            contentDescription = "후면 카메라 미리보기"
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        }
    }
    var capture by remember(context, owner) { mutableStateOf<ImageCapture?>(null) }
    var lastRequest by remember(context, owner) { mutableIntStateOf(captureRequest) }
    var capturing by remember(context, owner) { mutableStateOf(false) }

    DisposableEffect(context, owner) {
        disposed.set(false)
        var provider: ProcessCameraProvider? = null
        var boundPreview: Preview? = null
        var boundAnalysis: ImageAnalysis? = null
        var boundCapture: ImageCapture? = null
        var lastMeasure = 0L
        var lastPreview = -8000L
        var lastGuidance = ""
        var lastGuidanceAt = 0L
        val active = AtomicBoolean(owner.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED))
        val wasStable = AtomicBoolean(false)
        fun report(action: () -> Unit) { main.post { if (!disposed.get() && active.get()) action() } }

        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_START) {
                captureSession.start()
                tracker.reset()
                active.set(true)
            }
            if (event == Lifecycle.Event.ON_STOP) {
                captureSession.stop()
                capturing = false
                active.set(false)
                tracker.reset()
                wasStable.set(false)
                stableCallback(false)
            }
        }
        owner.lifecycle.addObserver(observer)
        val future = ProcessCameraProvider.getInstance(context)
        future.addListener({
            if (!disposed.get()) {
                try {
                    val cameras = future.get()
                    provider = cameras
                    check(cameras.hasCamera(CameraSelector.DEFAULT_BACK_CAMERA))
                    val rotation = previewView.display?.rotation ?: Surface.ROTATION_0
                    val photoSize = ResolutionSelector.Builder().setResolutionStrategy(
                        ResolutionStrategy(Size(1600, 1200), ResolutionStrategy.FALLBACK_RULE_CLOSEST_LOWER_THEN_HIGHER)
                    ).build()
                    val live = Preview.Builder().setResolutionSelector(photoSize).setTargetRotation(rotation).build()
                    live.surfaceProvider = previewView.surfaceProvider
                    val still = ImageCapture.Builder().setResolutionSelector(photoSize)
                        .setTargetRotation(rotation).setCaptureMode(ImageCapture.CAPTURE_MODE_MINIMIZE_LATENCY)
                        .setJpegQuality(92).build()
                    val analysis = ImageAnalysis.Builder().setResolutionSelector(
                        ResolutionSelector.Builder().setResolutionStrategy(
                            ResolutionStrategy(Size(640, 480), ResolutionStrategy.FALLBACK_RULE_CLOSEST_LOWER_THEN_HIGHER)
                        ).build()
                    ).setTargetRotation(rotation)
                        .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
                        .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST).build()
                    analysis.setAnalyzer(executor) { image ->
                        var bitmap: Bitmap? = null
                        try {
                            if (disposed.get() || !active.get()) return@setAnalyzer
                            val now = SystemClock.elapsedRealtime()
                            if (now - lastMeasure < 700) return@setAnalyzer
                            lastMeasure = now
                            bitmap = image.toBitmap()
                            val sample = Bitmap.createScaledBitmap(bitmap, 192, 144, false)
                            val pixels = IntArray(192 * 144)
                            sample.getPixels(pixels, 0, 192, 0, 0, 192, 144)
                            if (sample !== bitmap) sample.recycle()
                            val gray = IntArray(pixels.size) { index ->
                                val p = pixels[index]
                                ((p shr 16 and 255) * .299 + (p shr 8 and 255) * .587 + (p and 255) * .114).toInt()
                            }
                            val quality = tracker.observe(gray, 192, 144)
                            val stable = tracker.steadyFrames >= 4
                            if (stable != wasStable.getAndSet(stable)) report { stableCallback(stable) }
                            if (quality.message != lastGuidance || now - lastGuidanceAt >= 8000) {
                                lastGuidance = quality.message; lastGuidanceAt = now
                                report { guidanceCallback(quality.message) }
                            }
                            if (quality.ready && tracker.steadyFrames >= 3 && now - lastPreview >= 8000) {
                                lastPreview = now
                                val upright = rotateBitmap(bitmap, image.imageInfo.rotationDegrees)
                                try {
                                    val bytes = jpegWithin(upright, 960, 750_000)
                                    report { previewCallback(bytes) }
                                } finally { if (upright !== bitmap) upright.recycle() }
                            }
                        } catch (_: Exception) {
                            tracker.reset(); wasStable.set(false)
                            report {
                                stableCallback(false)
                                guidanceCallback("사진의 글자 상태를 확인하지 못했어요. 상품을 고정하고 직접 촬영해 주세요.")
                            }
                        } finally {
                            bitmap?.recycle()
                            image.close()
                        }
                    }
                    cameras.bindToLifecycle(owner, CameraSelector.DEFAULT_BACK_CAMERA, live, still, analysis)
                    boundPreview = live; boundCapture = still; boundAnalysis = analysis
                    capture = still
                } catch (_: Exception) {
                    report { stableCallback(false); errorCallback("후면 카메라를 열지 못했어요. 카메라 권한과 다른 앱의 사용 상태를 확인해 주세요.") }
                }
            }
        }, ContextCompat.getMainExecutor(context))

        onDispose {
            captureSession.close()
            disposed.set(true)
            capture = null
            owner.lifecycle.removeObserver(observer)
            try {
                boundAnalysis?.clearAnalyzer()
                val cases = listOfNotNull(boundPreview, boundCapture, boundAnalysis).toTypedArray()
                if (cases.isNotEmpty()) provider?.unbind(*cases)
            } finally {
                tracker.reset()
                stableCallback(false)
                // Drain queued callbacks so each already-delivered ImageProxy closes.
                executor.shutdown()
            }
        }
    }

    LaunchedEffect(captureRequest, capture) {
        if (captureRequest == 0) { lastRequest = 0; return@LaunchedEffect }
        if (captureRequest <= lastRequest) return@LaunchedEffect
        val still = capture ?: return@LaunchedEffect
        lastRequest = captureRequest
        if (capturing || disposed.get() || !owner.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) return@LaunchedEffect
        val token = captureSession.begin() ?: return@LaunchedEffect
        capturing = true
        still.targetRotation = previewView.display?.rotation ?: Surface.ROTATION_0
        try { still.takePicture(ContextCompat.getMainExecutor(context), object : ImageCapture.OnImageCapturedCallback() {
            override fun onCaptureSuccess(image: ImageProxy) {
                if (!captureSession.isCurrent(token)) { image.close(); return }
                try {
                    executor.execute {
                        var bitmap: Bitmap? = null
                        try {
                            if (captureSession.isCurrent(token)) {
                                bitmap = captureBitmap(image)
                                val upright = rotateBitmap(bitmap, image.imageInfo.rotationDegrees)
                                try {
                                    val bytes = jpegWithin(upright, 2048, 12 * 1024 * 1024)
                                    main.post { if (captureSession.isCurrent(token)) { capturing = false; captured(bytes) } }
                                } finally { if (upright !== bitmap) upright.recycle() }
                            }
                        } catch (_: Exception) {
                            main.post { if (captureSession.isCurrent(token)) { capturing = false; errorCallback("사진을 준비하지 못했어요. 다시 촬영하거나 사진 선택을 이용해 주세요.") } }
                        } finally { bitmap?.recycle(); image.close() }
                    }
                } catch (_: RejectedExecutionException) {
                    image.close()
                    if (captureSession.isCurrent(token)) capturing = false
                }
            }
            override fun onError(exception: ImageCaptureException) {
                if (captureSession.isCurrent(token)) { capturing = false; errorCallback("촬영하지 못했어요. 상품을 고정한 뒤 다시 촬영해 주세요.") }
            }
        }) } catch (_: RuntimeException) {
            if (captureSession.isCurrent(token)) {
                capturing = false
                errorCallback("카메라 상태가 바뀌었어요. 권한을 확인하고 다시 촬영해 주세요.")
            }
        }
    }

    AndroidView(factory = { previewView }, modifier = modifier)
}

/** A stopped, replaced or disposed capture can never deliver into a later session. */
internal class CaptureSession(started: Boolean) {
    private var generation = 0L
    private var active = started
    private var closed = false

    @Synchronized fun start() { if (!closed) { generation++; active = true } }
    @Synchronized fun stop() { generation++; active = false }
    @Synchronized fun close() { closed = true; stop() }
    @Synchronized fun begin(): Long? = if (active && !closed) ++generation else null
    @Synchronized fun isCurrent(token: Long): Boolean = active && !closed && token == generation
}

private fun captureBitmap(image: ImageProxy): Bitmap {
    if (image.format != ImageFormat.JPEG) return image.toBitmap()
    val buffer = image.planes[0].buffer.duplicate()
    require(buffer.remaining() <= 32 * 1024 * 1024)
    val bytes = ByteArray(buffer.remaining()); buffer.get(bytes)
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
    require(bounds.outWidth > 0 && bounds.outHeight > 0)
    var sample = 1
    while (max(bounds.outWidth, bounds.outHeight) / sample > 2048) sample *= 2
    return BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = sample })
        ?: throw IllegalArgumentException("Unreadable camera image")
}

private fun rotateBitmap(bitmap: Bitmap, degrees: Int): Bitmap {
    if (degrees % 360 == 0) return bitmap
    return Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, Matrix().apply { postRotate(degrees.toFloat()) }, true)
}

private fun jpegWithin(bitmap: Bitmap, maxDimension: Int, maxBytes: Int): ByteArray {
    val ratio = minOf(1.0, maxDimension.toDouble() / max(bitmap.width, bitmap.height))
    var working = if (ratio < 1.0) Bitmap.createScaledBitmap(bitmap,
        max(1, (bitmap.width * ratio).toInt()), max(1, (bitmap.height * ratio).toInt()), true) else bitmap
    var quality = 92
    try {
        while (true) {
            val stream = ByteArrayOutputStream()
            check(working.compress(Bitmap.CompressFormat.JPEG, quality, stream))
            val bytes = stream.toByteArray()
            if (bytes.size <= maxBytes) return bytes
            if (quality > 60) quality -= 10 else {
                require(max(working.width, working.height) > 320)
                val reduced = Bitmap.createScaledBitmap(working, max(1, (working.width * .8).toInt()), max(1, (working.height * .8).toInt()), true)
                if (working !== bitmap) working.recycle()
                working = reduced; quality = 82
            }
        }
    } finally { if (working !== bitmap) working.recycle() }
}

internal data class CameraQuality(val code: String, val message: String, val ready: Boolean)

/** Guidance heuristics only. Backend text readiness is independently required. */
internal class FrameStabilityTracker {
    private var previous: IntArray? = null
    @Volatile var steadyFrames: Int = 0
        private set
    @Synchronized
    fun reset() { previous = null; steadyFrames = 0 }
    @Synchronized
    fun observe(gray: IntArray, width: Int, height: Int): CameraQuality {
        require(width > 2 && height > 2 && gray.size == width * height)
        var sum = 0.0; var squares = 0.0; var motion = 0.0; var laplacian = 0.0
        val before = previous?.takeIf { it.size == gray.size }
        for (i in gray.indices) {
            val v = gray[i].toDouble(); sum += v; squares += v * v
            if (before != null) motion += abs(v - before[i])
        }
        val mean = sum / gray.size
        val variance = squares / gray.size - mean * mean
        for (y in 1 until height - 1) for (x in 1 until width - 1) {
            val i = y * width + x
            val value = 4.0 * gray[i] - gray[i-1] - gray[i+1] - gray[i-width] - gray[i+width]
            laplacian += value * value
        }
        previous = gray.copyOf()
        val quality = when {
            mean < 35 -> CameraQuality("dark", "화면이 어두워요. 조명이 있는 곳으로 옮기고 카메라를 가리지 않았는지 확인해 주세요.", false)
            mean > 238 -> CameraQuality("bright", "화면이 너무 밝아요. 빛이 직접 비치지 않도록 상품을 조금 기울여 주세요.", false)
            before != null && motion / gray.size > 12 -> CameraQuality("motion", "화면이 움직이고 있어요. 상품과 카메라를 잠시 고정해 주세요.", false)
            variance < 140 || laplacian / ((width-2)*(height-2)) < 25 -> CameraQuality("unclear", "글자 윤곽을 확인하기 어려워요. 글자 면을 카메라와 평행하게 놓고 거리를 조금 바꾼 뒤 고정해 주세요.", false)
            else -> CameraQuality("steady", "상품의 글자 면을 가운데 비추고 잠시 고정해 주세요.", true)
        }
        steadyFrames = if (quality.ready) steadyFrames + 1 else 0
        return quality
    }
}
