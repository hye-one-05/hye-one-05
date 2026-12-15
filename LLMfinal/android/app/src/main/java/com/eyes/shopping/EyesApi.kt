package com.eyes.shopping

import java.io.ByteArrayOutputStream
import java.io.Closeable
import java.io.IOException
import java.io.InputStream
import java.net.HttpCookie
import java.net.HttpURLConnection
import java.net.URI
import java.net.URL
import java.util.Locale
import java.util.UUID
import kotlin.coroutines.EmptyCoroutineContext
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import kotlinx.coroutines.CancellableContinuation
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

class ApiException(val status: Int, message: String) : Exception(message)

fun validateBaseUrl(input: String): String {
    val uri = try { URI(input.trim()) } catch (_: Exception) {
        throw IllegalArgumentException("서버 주소 형식을 확인해 주세요.")
    }
    val scheme = uri.scheme?.lowercase(Locale.ROOT)
    val host = uri.host?.lowercase(Locale.ROOT)
    require(scheme in setOf("https", "http") && !host.isNullOrBlank()) { "http 또는 https 서버 주소를 입력해 주세요." }
    require(uri.rawUserInfo == null && uri.rawQuery == null && uri.rawFragment == null &&
        uri.rawPath.orEmpty() in setOf("", "/")) { "서버 주소에는 아이디·경로·물음표·샵을 넣지 마세요." }
    require(uri.port == -1 || uri.port in 1..65535) { "서버 포트 번호를 확인해 주세요." }
    require(scheme == "https" || host == "localhost" || privateIpv4(host!!)) {
        "http 연결은 USB·에뮬레이터 또는 사설 IPv4 주소만 사용할 수 있어요. 외부 서버는 https를 사용해 주세요."
    }
    return URI(scheme, null, host, uri.port, null, null, null).toASCIIString()
}

private fun privateIpv4(host: String): Boolean {
    val pieces = host.split('.')
    if (pieces.size != 4 || pieces.any { !it.matches(Regex("0|[1-9][0-9]{0,2}")) }) return false
    val values = pieces.map { it.toInt() }
    if (values.any { it !in 0..255 }) return false
    return values[0] == 127 || values[0] == 10 ||
        (values[0] == 192 && values[1] == 168) || (values[0] == 172 && values[1] in 16..31)
}

class EyesApi(baseUrl: String) : Closeable {
    val baseUrl: String = validateBaseUrl(baseUrl)
    private val origin = URI(this.baseUrl)
    private val lock = Any()
    private var closed = false
    private var sessionCookie: String? = null
    private var cookieExpires = 0L
    private var token = randomId()
    private var lastPreferences = Preferences()
    private val active = mutableMapOf<HttpURLConnection, CancellableContinuation<String>>()
    val guestToken: String get() = synchronized(lock) { token }

    suspend fun health(): JSONObject = json("GET", "/api/health").also { health ->
        if (health.optString("status") != "ok")
            throw ApiException(502, "서버 상태를 확인하지 못했어요. EYES 서버와 연결 주소를 확인해 주세요.")
        if (health.optString("privacy_mode") != "guest_memory_only_v1")
            throw ApiException(409, "이 주소는 이전 실행 버전입니다. EYES 폴더의 start.cmd로 최신 서비스를 실행해 주세요. 개인정보 저장 정책이 다른 버전에서는 촬영을 시작하지 않습니다.")
    }

    suspend fun me(): Account? {
        val user = json("GET", "/api/account/me").optJSONObject("user")
        if (user == null) {
            synchronized(lock) { sessionCookie = null; cookieExpires = 0; lastPreferences = Preferences() }
            return null
        }
        return parseAccount(user)
    }

    suspend fun login(username: String, password: String): Account = accountRequest("/api/account/login",
        JSONObject().put("username", username.trim()).put("password", password))

    suspend fun register(username: String, password: String, displayName: String): Account {
        require(username.trim().matches(Regex("[A-Za-z0-9_]{3,24}"))) { "아이디는 영문·숫자·밑줄 3~24자로 입력해 주세요." }
        require(password.length in 10..128 && password.isNotBlank()) { "비밀번호는 공백만 제외하고 10~128자로 입력해 주세요." }
        require(displayName.trim().length in 1..24) { "이름은 1~24자로 입력해 주세요." }
        return accountRequest("/api/account/register", JSONObject().put("username", username.trim())
            .put("password", password).put("display_name", displayName.trim()).put("preferences", Preferences().toSavedJson()))
    }

    suspend fun logout() {
        try { json("POST", "/api/account/logout", JSONObject()) }
        finally { synchronized(lock) { sessionCookie = null; cookieExpires = 0; lastPreferences = Preferences(); token = randomId() } }
    }

    suspend fun endGuest() {
        val ended = guestToken
        try { json("POST", "/api/guest/end", JSONObject(), forceGuestToken = ended) }
        finally { synchronized(lock) { if (!closed && token == ended) token = randomId(); lastPreferences = Preferences() } }
    }

    suspend fun saveProfile(accountId: String, displayName: String, prefs: Preferences): Account {
        require(displayName.trim().length in 1..24) { "이름은 1~24자로 입력해 주세요." }
        val payload = JSONObject().put("account_id", accountId).put("display_name", displayName.trim())
            .put("preferences", prefs.toSavedJson())
        return parseUser(json("PUT", "/api/account/profile", payload))
    }

    suspend fun analyze(image: ByteArray, preferences: Preferences, requestId: String,
                        previousId: String? = null, replaceAdditional: Boolean = false): AnalysisResult {
        require(image.isNotEmpty() && image.size <= 12 * 1024 * 1024) { "12MB 이하의 상품 사진을 선택해 주세요." }
        requireRequestId(requestId)
        val prefs = remember(preferences)
        val fields = linkedMapOf("profile" to prefs.toAnalysisJson().toString(), "request_id" to requestId,
            "replace_additional" to replaceAdditional.toString(), "visual_front" to "true", "front_mode" to "quick")
        if (previousId != null) fields["previous_id"] = safeId(previousId)
        val body = multipart(image, fields)
        return result(parseObject(requestText("POST", "/api/analyze", body.second, body.first, 120_000)))
    }

    suspend fun progress(id: String): JSONObject {
        requireRequestId(id)
        return json("GET", "/api/analysis-progress/$id")
    }

    suspend fun confirm(analysisId: String, productId: String,
                        preferences: Preferences = synchronized(lock) { lastPreferences }): AnalysisResult = result(
        json("POST", "/api/confirm-product", JSONObject().put("analysis_id", safeId(analysisId))
            .put("product_id", productId).put("profile", remember(preferences).toAnalysisJson())))

    suspend fun rephrase(analysisId: String, prefs: Preferences): AnalysisResult = result(
        json("POST", "/api/rephrase", JSONObject().put("analysis_id", safeId(analysisId))
            .put("profile", remember(prefs).toAnalysisJson())))

    suspend fun refineFront(analysisId: String, prefs: Preferences, requestId: String): AnalysisResult {
        requireRequestId(requestId)
        return result(json("POST", "/api/restart-from-image", JSONObject().put("analysis_id", safeId(analysisId))
            .put("image_index", 0).put("profile", remember(prefs).toAnalysisJson())
            .put("front_mode", "full").put("request_id", requestId), 120_000))
    }

    suspend fun cameraCheck(bytes: ByteArray, additional: Boolean = false): JSONObject {
        require(bytes.isNotEmpty() && bytes.size <= 750_000) { "촬영 안내 화면이 너무 커요. 다시 촬영해 주세요." }
        val body = multipart(bytes, mapOf("additional" to additional.toString()))
        return parseObject(requestText("POST", "/api/camera-check", body.second, body.first, 30_000))
    }

    suspend fun samples(): JSONArray = try { JSONArray(requestText("GET", "/api/samples")) }
        catch (error: JSONException) { throw ApiException(502, "예시 목록을 확인하지 못했어요.") }

    suspend fun analyzeSample(sampleId: String, prefs: Preferences, requestId: String): AnalysisResult {
        requireRequestId(requestId)
        return result(json("POST", "/api/analyze-sample", JSONObject().put("sample_id", safeId(sampleId))
            .put("view", "partial").put("profile", remember(prefs).toAnalysisJson()).put("request_id", requestId), 120_000))
    }

    suspend fun adminGet(path: String): JSONObject = json("GET", adminPath(path))
    suspend fun adminPut(path: String, value: JSONObject): JSONObject = json("PUT", adminPath(path), value)

    private suspend fun accountRequest(path: String, payload: JSONObject): Account = parseUser(json("POST", path, payload))

    private fun parseUser(value: JSONObject): Account = parseAccount(value.optJSONObject("user")
        ?: throw ApiException(502, "회원 정보를 확인하지 못했어요."))

    private fun parseAccount(value: JSONObject): Account = try {
        Account.fromJson(value).also { remember(it.preferences) }
    } catch (_: IllegalArgumentException) { throw ApiException(502, "회원 정보를 확인하지 못했어요.") }
      catch (_: JSONException) { throw ApiException(502, "회원 정보를 확인하지 못했어요.") }

    private fun remember(value: Preferences): Preferences = value.validate().also { checked ->
        synchronized(lock) { lastPreferences = checked }
    }

    private fun result(value: JSONObject): AnalysisResult {
        val answer = AnalysisResult(value)
        if (answer.analysisId.isBlank() || answer.speech.isBlank()) throw ApiException(502, "분석 응답을 확인하지 못했어요. 진행 상태를 다시 확인해 주세요.")
        return answer
    }

    private suspend fun json(method: String, path: String, payload: JSONObject? = null,
                             timeout: Int = 20_000, forceGuestToken: String? = null): JSONObject = parseObject(
        requestText(method, path, payload?.toString()?.toByteArray(Charsets.UTF_8), "application/json; charset=utf-8", timeout, forceGuestToken))

    private fun parseObject(text: String): JSONObject = try { JSONObject(text) }
        catch (_: JSONException) { throw ApiException(502, "서버 응답 형식을 확인하지 못했어요.") }

    private suspend fun requestText(method: String, path: String, body: ByteArray? = null,
                                    contentType: String? = null, timeout: Int = 20_000,
                                    forceGuestToken: String? = null): String = withContext(Dispatchers.IO) {
        require(path.startsWith("/api/") && !path.contains('\r') && !path.contains('\n') && !path.contains('#'))
        suspendCancellableCoroutine { continuation ->
            val connection = URL(baseUrl + path).openConnection() as HttpURLConnection
            continuation.invokeOnCancellation { disconnectAsync(connection) }
            val headers = synchronized(lock) {
                if (closed || !continuation.isActive) null else {
                    active[connection] = continuation
                    if (cookieExpires <= System.currentTimeMillis()) sessionCookie = null
                    Pair(sessionCookie, forceGuestToken ?: if (sessionCookie == null) token else null)
                }
            }
            if (headers == null) {
                continuation.cancel(CancellationException("Connection closed"))
                return@suspendCancellableCoroutine
            }
            try {
                connection.requestMethod = method
                connection.instanceFollowRedirects = false
                connection.connectTimeout = 10_000
                connection.readTimeout = timeout
                connection.useCaches = false
                connection.setRequestProperty("Accept", "application/json")
                headers.first?.let { connection.setRequestProperty("Cookie", "eyes_session=$it") }
                headers.second?.let { connection.setRequestProperty("X-Eyes-Guest", it) }
                if (body != null) {
                    connection.doOutput = true
                    connection.setRequestProperty("Content-Type", contentType)
                    connection.setFixedLengthStreamingMode(body.size)
                    if (!continuation.isActive) throw CancellationException()
                    connection.outputStream.use { it.write(body) }
                }
                if (!continuation.isActive) throw CancellationException()
                val status = connection.responseCode
                val bytes = (if (status in 200..299) connection.inputStream else connection.errorStream)?.use { readBounded(it) } ?: ByteArray(0)
                val text = bytes.toString(Charsets.UTF_8)
                if (continuation.isActive) storeCookie(connection)
                if (status !in 200..299) throw ApiException(status, errorMessage(status, text))
                if (continuation.isActive) continuation.resume(text)
            } catch (error: CancellationException) {
                continuation.cancel(error)
            } catch (error: ApiException) {
                if (continuation.isActive) continuation.resumeWithException(error)
            } catch (_: IOException) {
                if (continuation.isActive) continuation.resumeWithException(ApiException(0, "서버 연결이 끊겼거나 응답이 늦어지고 있어요. 주소와 진행 상태를 확인해 주세요."))
            } catch (_: Exception) {
                if (continuation.isActive) continuation.resumeWithException(ApiException(0, "요청을 완료하지 못했어요. 서버 연결을 확인해 주세요."))
            } finally {
                synchronized(lock) { active.remove(connection) }
                connection.disconnect()
            }
        }
    }

    private fun storeCookie(connection: HttpURLConnection) {
        val headers = connection.headerFields.entries.filter { it.key?.equals("Set-Cookie", true) == true }.flatMap { it.value.orEmpty() }
        for (header in headers) {
            val cookies = try { HttpCookie.parse(header) } catch (_: IllegalArgumentException) { continue }
            for (cookie in cookies) {
                if (cookie.name != "eyes_session" || (cookie.domain != null && !cookie.domain.removePrefix(".").equals(origin.host, true)) ||
                    (cookie.secure && origin.scheme != "https")) continue
                synchronized(lock) {
                    if (!closed) {
                        if (cookie.maxAge == 0L) { sessionCookie = null; cookieExpires = 0 }
                        else if (cookie.value.matches(Regex("[A-Za-z0-9_-]{16,200}"))) {
                            sessionCookie = cookie.value
                            cookieExpires = System.currentTimeMillis() + (if (cookie.maxAge < 0) 604800L else cookie.maxAge.coerceAtMost(604800L)) * 1000
                        }
                    }
                }
            }
        }
    }

    override fun close() {
        val requests = synchronized(lock) {
            closed = true; sessionCookie = null; cookieExpires = 0; lastPreferences = Preferences(); token = ""
            active.values.toList().also { active.clear() }
        }
        requests.forEach { it.cancel(CancellationException("Connection closed")) }
    }

    private fun adminPath(value: String): String {
        val uri = try { URI(value) } catch (_: Exception) { throw IllegalArgumentException("관리자 요청 경로를 확인해 주세요.") }
        require(!uri.isAbsolute && uri.rawAuthority == null && uri.rawFragment == null)
        val path = uri.rawPath.removePrefix("/").removePrefix("api/admin/")
        require(path.matches(Regex("(?:overview|products|members)(?:/[a-zA-Z0-9_-]{1,80})?"))) { "관리자 요청 경로를 확인해 주세요." }
        return "/api/admin/$path" + (uri.rawQuery?.let { "?$it" } ?: "")
    }

    private fun multipart(image: ByteArray, fields: Map<String, String>): Pair<String, ByteArray> {
        val boundary = "EyesBoundary${randomId()}"
        val stream = ByteArrayOutputStream()
        fun write(text: String) = stream.write(text.toByteArray(Charsets.UTF_8))
        fields.forEach { (name, value) -> write("--$boundary\r\nContent-Disposition: form-data; name=\"$name\"\r\n\r\n$value\r\n") }
        write("--$boundary\r\nContent-Disposition: form-data; name=\"image\"; filename=\"product.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n")
        stream.write(image); write("\r\n--$boundary--\r\n")
        return Pair("multipart/form-data; boundary=$boundary", stream.toByteArray())
    }

    private fun readBounded(stream: InputStream): ByteArray {
        val output = ByteArrayOutputStream(); val buffer = ByteArray(8192)
        while (true) {
            val count = stream.read(buffer)
            if (count < 0) return output.toByteArray()
            if (output.size() + count > 8 * 1024 * 1024) throw ApiException(502, "서버 응답이 너무 커서 확인하지 못했어요.")
            output.write(buffer, 0, count)
        }
    }

    private fun errorMessage(status: Int, body: String): String {
        val detail = try { JSONObject(body).opt("detail") } catch (_: JSONException) { null }
        if (detail is String && detail.isNotBlank()) return detail.take(400)
        return when (status) {
            in 300..399 -> "서버가 다른 주소로 이동했어요. 설정의 서버 주소를 확인해 주세요."
            400, 422 -> "입력값이나 상품 사진을 다시 확인해 주세요."
            401 -> "로그인이 만료됐어요. 다시 로그인해 주세요."
            403 -> "이 요청의 사용 권한을 확인해 주세요."
            404 -> "요청한 정보가 만료됐거나 없어요. 새 확인을 시작해 주세요."
            409 -> "처리 상태가 바뀌었어요. 진행 상태를 다시 확인해 주세요."
            413 -> "사진 용량이 너무 커요. 더 작은 사진을 선택해 주세요."
            429 -> "사용 한도에 도달했어요. 자동으로 다시 요청하지 않아요."
            else -> "서버에서 요청을 완료하지 못했어요. 잠시 후 다시 확인해 주세요."
        }
    }

    private fun safeId(value: String): String {
        require(value.matches(Regex("[a-zA-Z0-9_-]{1,128}"))) { "분석 정보를 다시 확인해 주세요." }
        return value
    }

    private fun requireRequestId(value: String) {
        require(value.matches(Regex("[a-f0-9]{32}"))) { "분석 요청 번호를 다시 확인해 주세요." }
    }
}

private fun randomId(): String = UUID.randomUUID().toString().replace("-", "")
private fun disconnectAsync(connection: HttpURLConnection) = Dispatchers.IO.dispatch(EmptyCoroutineContext) {
    runCatching { connection.disconnect() }
}
