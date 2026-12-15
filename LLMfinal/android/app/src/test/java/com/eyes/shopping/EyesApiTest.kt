package com.eyes.shopping

import java.io.Closeable
import java.net.InetAddress
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

/** Local HTTP fixtures only: these tests never use an application account, photo or AI API. */
class EyesApiTest {
    @Test fun sessionIsRamOnlyAndGuestTokenIsExplicit() = runBlocking {
        Fixture { request ->
            when (request.path) {
                "/api/account/login" -> {
                    reply(user()).addHeader("Set-Cookie", "eyes_session=$SESSION; Path=/; HttpOnly; Max-Age=604800")
                }
                "/api/account/me" -> reply(user())
                "/api/health" -> reply(health())
                else -> reply("{}")
            }
        }.use { server ->
            EyesApi(server.url).use { api ->
                val initialGuest = api.guestToken
                api.health()
                api.login("test_fixture", "fixture_only_password")
                api.me()
                api.logout()
                assertNotEquals(initialGuest, api.guestToken)
                api.health()
                assertEquals(initialGuest, server.requests[0].guest)
                assertEquals("eyes_session=$SESSION", server.requests[2].cookie)
                assertNull(server.requests[2].guest)
                assertNull(server.requests.last().cookie)
                assertEquals(api.guestToken, server.requests.last().guest)
            }
            EyesApi(server.url).use { it.health() }
            assertNull(server.requests.last().cookie)
            assertTrue(server.requests.all { it.origin == null && it.fetchSite == null })
        }
    }

    @Test fun foreignDomainAndSecureOverHttpCookiesAreRejected() = runBlocking {
        Fixture { request ->
            reply(if (request.path == "/api/health") health() else user())
                .addHeader("Set-Cookie", "eyes_session=$SESSION; Domain=other.invalid; Path=/")
                .addHeader("Set-Cookie", "eyes_session=$SESSION; Secure; Path=/")
        }.use { server ->
            EyesApi(server.url).use { api -> api.login("fixture", "fixture_password"); api.health() }
            assertNull(server.requests.last().cookie)
            assertNotNull(server.requests.last().guest)
        }
    }

    @Test fun guestEndRotatesTokenAndMultipartKeepsRequestIdentity() = runBlocking {
        Fixture { request -> reply(if (request.path in setOf("/api/analyze","/api/confirm-product")) analysis() else "{}") }.use { server ->
            EyesApi(server.url).use { api ->
                val before = api.guestToken
                api.endGuest()
                assertEquals(before, server.requests.first().guest)
                assertNotEquals(before, api.guestToken)
                api.analyze(byteArrayOf(1, 2, 3), Preferences(listOf("밀"), configured = true), REQUEST_ID, "previous-1", true)
                val request = server.requests.last()
                assertEquals("POST", request.method)
                assertEquals(api.guestToken, request.guest)
                assertTrue(request.contentType.orEmpty().startsWith("multipart/form-data; boundary="))
                assertTrue(request.body.contains("name=\"request_id\"\r\n\r\n$REQUEST_ID"))
                assertTrue(request.body.contains("name=\"previous_id\"\r\n\r\nprevious-1"))
                assertTrue(request.body.contains("name=\"replace_additional\"\r\n\r\ntrue"))
                assertTrue(request.body.contains("name=\"visual_front\"\r\n\r\ntrue"))
                assertTrue(request.body.contains("name=\"front_mode\"\r\n\r\nquick"))
                assertFalse(request.body.contains("profile_configured"))
                assertFalse(request.body.contains("auto_voice"))
                api.confirm("analysis-1", "product-1")
                val profile = JSONObject(server.requests.last().body).getJSONObject("profile")
                assertEquals("밀", profile.getJSONArray("allergens").getString(0))
            }
        }
    }

    @Test fun healthAcceptsOnlyOkStatusAndMemoryOnlyGuestPolicy() = runBlocking {
        val payloads = listOf(
            "{}",
            "{\"status\":\"ok\"}",
            "{\"status\":\"ok\",\"privacy_mode\":\"guest_disk_v0\"}",
            "{\"status\":\"unavailable\",\"privacy_mode\":\"guest_memory_only_v1\"}"
        )
        val index = AtomicInteger(0)
        Fixture { reply(payloads.getOrElse(index.getAndIncrement()) { health() }) }.use { server ->
            EyesApi(server.url).use { api ->
                payloads.forEachIndexed { position, _ ->
                    val error = try { api.health(); fail("Incompatible health must fail"); null }
                        catch (error: ApiException) { error }
                    assertEquals(if (position in 1..2) 409 else 502, error!!.status)
                    if (position in 1..2) assertTrue(error.message.orEmpty().contains("개인정보 저장 정책"))
                    assertEquals(position + 1, server.requests.size)
                }
                assertEquals("ok", api.health().getString("status"))
                assertEquals(payloads.size + 1, server.requests.size)
                assertTrue(server.requests.all { it.path == "/api/health" })
            }
        }
    }

    @Test fun serverErrorIsReturnedOnceWithoutAutomaticRetry() = runBlocking {
        Fixture { reply("{\"detail\":\"일시적으로 사용할 수 없습니다.\"}", 503) }.use { server ->
            EyesApi(server.url).use { api ->
                val error = try {
                    api.analyze(byteArrayOf(1), Preferences(), REQUEST_ID)
                    fail("503 must fail"); null
                } catch (error: ApiException) { error }
                assertEquals(503, error!!.status)
                assertEquals("일시적으로 사용할 수 없습니다.", error.message)
                assertEquals(1, server.requests.size)
                assertTrue(server.requests.single().body.contains(REQUEST_ID))
            }
        }
    }

    @Test fun refineFrontReusesStoredImageAndTracksFullRequestWithoutUploadingAgain() = runBlocking {
        Fixture { reply(analysis()) }.use { server ->
            EyesApi(server.url).use { api ->
                val token=api.guestToken
                api.refineFront("previous-1",Preferences(allergens=listOf("우유")),REQUEST_ID)
                val request=server.requests.single()
                assertEquals("POST",request.method)
                assertEquals("/api/restart-from-image",request.path)
                assertEquals(token,request.guest)
                val body=JSONObject(request.body)
                assertEquals(setOf("analysis_id","image_index","profile","front_mode","request_id"),body.keys().asSequence().toSet())
                assertEquals("previous-1",body.getString("analysis_id"))
                assertEquals(0,body.getInt("image_index"))
                assertEquals("full",body.getString("front_mode"))
                assertEquals(REQUEST_ID,body.getString("request_id"))
                assertEquals("우유",body.getJSONObject("profile").getJSONArray("allergens").getString(0))
                assertFalse(request.body.contains("profile_configured"))
            }
        }
    }

    @Test fun refineFrontRejectsInvalidRequestIdAndDoesNotRetryServerFailure() = runBlocking {
        Fixture { reply("{\"detail\":\"fixture unavailable\"}",503) }.use { server ->
            EyesApi(server.url).use { api ->
                try { api.refineFront("previous-1",Preferences(),"invalid");fail("Invalid request ID must fail") }
                catch(_:IllegalArgumentException) { }
                assertTrue(server.requests.isEmpty())
                try { api.refineFront("previous-1",Preferences(),REQUEST_ID);fail("503 must fail") }
                catch(error:ApiException) { assertEquals(503,error.status) }
                assertEquals(1,server.requests.size)
            }
        }
    }

    @Test fun redirectsAreNotFollowed() = runBlocking {
        val redirected = AtomicInteger(0)
        Fixture { request ->
            if (request.path == "/redirect-target") {
                redirected.incrementAndGet(); reply("{}")
            } else {
                reply("{}", 302).addHeader("Location", "/redirect-target")
            }
        }.use { server ->
            EyesApi(server.url).use { api ->
                try { api.health(); fail("302 must fail") } catch (error: ApiException) { assertEquals(302, error.status) }
            }
            assertEquals(0, redirected.get())
            assertEquals(1, server.requests.size)
        }
    }

    @Test fun closeCancelsInFlightRequest() = runBlocking {
        val entered = CountDownLatch(1)
        val release = CountDownLatch(1)
        Fixture { entered.countDown(); release.await(5, TimeUnit.SECONDS); reply("{}") }.use { server ->
            val api = EyesApi(server.url)
            try {
                val pending = async(Dispatchers.Default) { api.health() }
                assertTrue(entered.await(3, TimeUnit.SECONDS))
                api.close()
                withTimeout(3000) {
                    try { pending.await(); fail("Closed request must cancel") } catch (_: CancellationException) { }
                }
                assertTrue(pending.isCancelled)
            } finally { release.countDown(); api.close() }
        }
    }

    @Test fun cameraCheckDoesNotChangeGuestOrAnalyzeIdentity() = runBlocking {
        Fixture { reply("{\"ready\":false,\"message\":\"조금 가까이 놓아 주세요.\"}") }.use { server ->
            EyesApi(server.url).use { api ->
                val token = api.guestToken
                assertFalse(api.cameraCheck(byteArrayOf(1), additional = true).getBoolean("ready"))
                assertEquals(token, api.guestToken)
                assertEquals("/api/camera-check", server.requests.single().path)
                assertTrue(server.requests.single().body.contains("name=\"additional\"\r\n\r\ntrue"))
                assertFalse(server.requests.single().body.contains("request_id"))
            }
        }
    }

    @Test fun frontRetakeUsesFrontCameraCheckAndKeepsPreviousAnalysisRequest() = runBlocking {
        val previous = AnalysisResult(JSONObject().put("analysis_id", "previous-1").put("speech", "앞면을 다시 비춰 주세요.")
            .put("needs_additional_image", true).put("source_mode", "capture_request")
            .put("identification_status", "recognition_failed").put("requested_region", "앞면의 제품명·맛·용량"))
        val state = EyesState(additional = true, result = previous)
        Fixture { request -> reply(if (request.path == "/api/analyze") analysis() else "{\"ready\":true}") }.use { server ->
            EyesApi(server.url).use { api ->
                val token = api.guestToken
                api.cameraCheck(byteArrayOf(1), additional = state.checkingAdditionalLabel)
                assertTrue(server.requests.single().body.contains("name=\"additional\"\r\n\r\nfalse"))
                assertTrue(state.additional)
                api.analyze(byteArrayOf(1), Preferences(), REQUEST_ID, state.result!!.analysisId)
                val request = server.requests.last()
                assertTrue(request.body.contains("name=\"previous_id\"\r\n\r\nprevious-1"))
                assertTrue(request.body.contains("name=\"replace_additional\"\r\n\r\nfalse"))
                assertEquals(token, request.guest)
                assertEquals(listOf("/api/camera-check", "/api/analyze"), server.requests.map { it.path })
            }
        }
    }

    private data class Request(val path: String, val method: String, val body: String, val cookie: String?,
                               val guest: String?, val origin: String?, val fetchSite: String?, val contentType: String?)

    private class Fixture(handler: (RecordedRequest) -> MockResponse) : Closeable {
        val requests = CopyOnWriteArrayList<Request>()
        private val server = MockWebServer().apply {
            dispatcher = object : Dispatcher() {
                override fun dispatch(request: RecordedRequest): MockResponse {
                    requests.add(Request(request.path.orEmpty(), request.method.orEmpty(), request.body.clone().readUtf8(),
                        request.getHeader("Cookie"), request.getHeader("X-Eyes-Guest"), request.getHeader("Origin"),
                        request.getHeader("Sec-Fetch-Site"), request.getHeader("Content-Type")))
                    return handler(request)
                }
            }
            start(InetAddress.getByName("127.0.0.1"), 0)
        }
        val url = "http://127.0.0.1:${server.port}"
        override fun close() { server.shutdown() }
    }

    companion object {
        private const val SESSION = "fixture_session_1234567890abcdefgh"
        private const val REQUEST_ID = "0123456789abcdef0123456789abcdef"
        private fun user() = JSONObject().put("user", JSONObject().put("id", "member-1").put("username", "fixture")
            .put("display_name", "테스트 회원").put("role", "user").put("preferences", Preferences().toSavedJson())).toString()
        private fun analysis() = "{\"analysis_id\":\"analysis-1\",\"speech\":\"확인된 표시정보를 안내합니다.\"}"
        private fun health() = "{\"status\":\"ok\",\"privacy_mode\":\"guest_memory_only_v1\"}"
        private fun reply(text: String, status: Int = 200) = MockResponse().setResponseCode(status)
            .setHeader("Content-Type", "application/json; charset=utf-8").setBody(text)
    }
}
