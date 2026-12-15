package com.eyes.shopping

import android.os.SystemClock
import androidx.lifecycle.ViewModelStore
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import java.io.Closeable
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

/** All requests terminate at this test's loopback socket; no device camera, account or AI service. */
@RunWith(AndroidJUnit4::class)
class EyesViewModelFlowTest {
    @Test fun delayedReadyFromMovingSceneCannotAuthorizeNextScene() = cameraInvalidation { vm ->
        vm.localGuidance("화면이 움직이고 있어요. 상품과 카메라를 잠시 고정해 주세요.")
        vm.localGuidance(STEADY)
    }

    @Test fun delayedReadyCannotSurviveLeavingAndReturningToCamera() = cameraInvalidation { vm ->
        vm.navigate(Screen.SETTINGS)
        vm.back()
    }

    @Test fun delayedReadyCannotSurviveBackgroundAndResume() = cameraInvalidation { vm ->
        vm.setForeground(false)
        vm.checkFrame(byteArrayOf(2))
        vm.setForeground(true)
    }

    @Test fun delayedFrontReadyCannotAuthorizeAdditionalLabelCapture() {
        val first = HeldReply()
        val cameraBodies = CopyOnWriteArrayList<String>()
        Fixture { path, body ->
            if(path=="/api/camera-check") {
                cameraBodies += body
                if(cameraBodies.size==1)first.reply() else Reply(ready("new label scene"))
            } else null
        }.use { server ->
            withModel(server) { vm ->
                configure(vm)
                analyze(vm)
                main { vm.navigate(Screen.CAMERA);vm.checkFrame(byteArrayOf(1)) }
                first.awaitRequest()
                main { vm.additionalPhoto() }
                first.release()
                first.awaitResponse()
                assertNoReady(vm)
                main { assertTrue(vm.state.checkingAdditionalLabel);vm.checkFrame(byteArrayOf(2)) }
                waitUntil { vm.state.framingReady }
                assertTrue(cameraBodies[0].contains("name=\"additional\"\r\n\r\nfalse"))
                assertTrue(cameraBodies[1].contains("name=\"additional\"\r\n\r\ntrue"))
            }
        }
    }

    @Test fun settingsReturnsToUnconfiguredProfileAndCannotBypassIt() {
        Fixture().use { server ->
            withModel(server) { vm ->
                main { vm.guest();vm.navigate(Screen.SETTINGS);vm.navigate(Screen.SETTINGS);vm.back() }
                main {
                    assertEquals(Screen.PROFILE,vm.state.screen)
                    assertFalse(vm.state.preferences.configured)
                    vm.navigate(Screen.CAMERA)
                    assertEquals(Screen.PROFILE,vm.state.screen)
                    vm.navigate(Screen.SETTINGS)
                    vm.back()
                    assertEquals(Screen.PROFILE,vm.state.screen)
                }
            }
        }
    }

    @Test fun settingsRestoresLoginResultAndProfileOriginIndependently() {
        Fixture().use { server ->
            withModel(server) { vm ->
                main { vm.navigate(Screen.LOGIN);vm.navigate(Screen.SETTINGS);vm.back();assertEquals(Screen.LOGIN,vm.state.screen) }
                configure(vm)
                analyze(vm)
                main {
                    val old=vm.state.result
                    vm.navigate(Screen.SETTINGS)
                    vm.back()
                    assertEquals(Screen.RESULT,vm.state.screen)
                    assertSame(old,vm.state.result)
                    vm.navigate(Screen.PROFILE)
                    vm.navigate(Screen.SETTINGS)
                    vm.back()
                    assertEquals(Screen.PROFILE,vm.state.screen)
                    vm.back()
                    assertEquals(Screen.RESULT,vm.state.screen)
                }
            }
        }
    }

    @Test fun failedProfileRephraseKeepsAnalysisForRetryAndMarksDecisionStale() {
        val requests=CopyOnWriteArrayList<JSONObject>()
        Fixture { path, body ->
            if(path=="/api/rephrase") {
                requests += JSONObject(body)
                if(requests.size==1)Reply("{\"detail\":\"fixture retry\"}",503)
                else Reply(analysis("fixture-new","NEW PROFILE DECISION"))
            } else null
        }.use { server ->
            withModel(server) { vm ->
                configure(vm)
                analyze(vm)
                val old=main { vm.state.result!! }
                main { vm.navigate(Screen.PROFILE);vm.saveProfile("게스트",Preferences(allergens=listOf("땅콩"))) }
                waitUntil { !vm.state.busy && vm.state.error!=null }
                main {
                    assertSame(old,vm.state.result)
                    assertEquals("fixture-old",vm.state.result!!.analysisId)
                    assertEquals(Screen.RESULT,vm.state.screen)
                    assertTrue(vm.state.resultNeedsRephrase)
                    assertEquals(listOf("땅콩"),vm.state.preferences.allergens)
                    vm.navigate(Screen.SETTINGS)
                    vm.back()
                    assertTrue(vm.state.resultNeedsRephrase)
                    vm.retryProfileRephrase()
                }
                waitUntil { !vm.state.busy && !vm.state.resultNeedsRephrase }
                main { assertEquals("fixture-new",vm.state.result!!.analysisId);assertEquals("NEW PROFILE DECISION",vm.state.result!!.speech) }
                assertEquals(2,requests.size)
                requests.forEach { request ->
                    assertEquals("fixture-old",request.getString("analysis_id"))
                    assertEquals("땅콩",request.getJSONObject("profile").getJSONArray("allergens").getString(0))
                }
            }
        }
    }

    @Test fun lateProfileRephraseCannotReplaceNewProductState() {
        val held=HeldReply(analysis("fixture-late","LATE PROFILE DECISION"))
        Fixture { path, _ -> if(path=="/api/rephrase")held.reply() else null }.use { server ->
            withModel(server) { vm ->
                configure(vm)
                analyze(vm)
                main { vm.navigate(Screen.PROFILE);vm.saveProfile("게스트",Preferences(allergens=listOf("땅콩"))) }
                held.awaitRequest()
                main { vm.newProduct() }
                held.release()
                held.awaitResponse()
                assertNoReady(vm)
                main {
                    assertNull(vm.state.result)
                    assertFalse(vm.state.resultNeedsRephrase)
                    assertFalse(vm.state.busy)
                    assertEquals(Screen.CAMERA,vm.state.screen)
                }
            }
        }
    }

    @Test fun refineFailureKeepsCandidatesBlocksDuplicateTapAndCanRetry() {
        val first=HeldReply("{\"detail\":\"fixture full scan unavailable\"}",503)
        val requests=CopyOnWriteArrayList<JSONObject>()
        Fixture { path, body -> when(path) {
            "/api/analyze-sample"->Reply(quickAnalysis())
            "/api/restart-from-image"->{
                requests += JSONObject(body)
                if(requests.size==1)first.reply() else Reply(analysis("fixture-full","FULL RESULT"))
            }
            else->null
        } }.use { server ->
            withModel(server) { vm ->
                configure(vm);analyze(vm)
                val old=main { vm.state.result!! }
                main { vm.refineFront();vm.refineFront() }
                first.awaitRequest()
                main { assertTrue(vm.state.busy);assertSame(old,vm.state.result);vm.refineFront() }
                assertEquals(1,requests.size)
                first.release();first.awaitResponse()
                waitUntil { !vm.state.busy && vm.state.error!=null }
                main {
                    assertSame(old,vm.state.result)
                    assertEquals("candidate-1",vm.state.result!!.candidates.single().id)
                    assertEquals(Screen.RESULT,vm.state.screen)
                    assertFalse(vm.waitingRequest)
                    vm.refineFront()
                }
                waitUntil { !vm.state.busy && vm.state.result?.analysisId=="fixture-full" }
                main { assertFalse(vm.state.result!!.canRefineFront);assertFalse(vm.waitingRequest) }
                assertEquals(2,requests.size)
                assertNotEquals(requests[0].getString("request_id"),requests[1].getString("request_id"))
                requests.forEach {
                    assertEquals("fixture-quick",it.getString("analysis_id"))
                    assertEquals("full",it.getString("front_mode"))
                    assertEquals(0,it.getInt("image_index"))
                }
            }
        }
    }

    @Test fun lostRefineResponseRecoversSameRequestWithoutPostingFullScanAgain() {
        val requests=CopyOnWriteArrayList<JSONObject>()
        Fixture { path, body -> when {
            path=="/api/analyze-sample"->Reply(quickAnalysis())
            path=="/api/restart-from-image"->{ requests += JSONObject(body);Reply("",0) }
            path.startsWith("/api/analysis-progress/")->{
                assertEquals(requests.single().getString("request_id"),path.substringAfterLast('/'))
                Reply(JSONObject().put("state","complete").put("result",JSONObject(analysis("fixture-recovered","RECOVERED FULL RESULT"))).toString())
            }
            else->null
        } }.use { server ->
            withModel(server) { vm ->
                configure(vm);analyze(vm)
                val old=main { vm.state.result!! }
                main { vm.refineFront() }
                waitUntil { !vm.state.busy && vm.state.error!=null }
                main {
                    assertTrue(vm.waitingRequest)
                    assertSame(old,vm.state.result)
                    vm.refineFront()
                    vm.confirmProduct("candidate-1")
                }
                assertEquals(1,requests.size)
                main { vm.recoverResult() }
                waitUntil { !vm.state.busy && vm.state.result?.analysisId=="fixture-recovered" }
                main { assertFalse(vm.waitingRequest);assertEquals(Screen.RESULT,vm.state.screen) }
                assertEquals(1,requests.size)
            }
        }
    }

    @Test fun changedProfileMustBeRephrasedBeforeRefiningOldCandidates() {
        val count=AtomicInteger()
        Fixture { path, _ -> when(path) {
            "/api/analyze-sample"->Reply(quickAnalysis())
            "/api/rephrase"->Reply("{\"detail\":\"fixture retry\"}",503)
            "/api/restart-from-image"->{count.incrementAndGet();Reply(analysis("unexpected","unexpected"))}
            else->null
        } }.use { server ->
            withModel(server) { vm ->
                configure(vm);analyze(vm)
                main { vm.navigate(Screen.PROFILE);vm.saveProfile("게스트",Preferences(allergens=listOf("땅콩"))) }
                waitUntil { !vm.state.busy && vm.state.resultNeedsRephrase }
                main { assertTrue(vm.state.result!!.canRefineFront);vm.refineFront();assertFalse(vm.state.busy) }
                assertEquals(0,count.get())
            }
        }
    }

    @Test fun lateFullScanCannotReplaceNewProductState() {
        val held=HeldReply(analysis("fixture-late-full","LATE FULL RESULT"))
        Fixture { path, _ -> when(path) {
            "/api/analyze-sample"->Reply(quickAnalysis())
            "/api/restart-from-image"->held.reply()
            else->null
        } }.use { server ->
            withModel(server) { vm ->
                configure(vm);analyze(vm)
                main { vm.refineFront() }
                held.awaitRequest()
                main { vm.newProduct() }
                held.release();held.awaitResponse()
                assertNoReady(vm)
                main { assertNull(vm.state.result);assertFalse(vm.waitingRequest);assertEquals(Screen.CAMERA,vm.state.screen) }
            }
        }
    }

    private fun cameraInvalidation(invalidate:(EyesViewModel)->Unit) {
        val held=HeldReply()
        val count=AtomicInteger()
        Fixture { path, _ ->
            if(path=="/api/camera-check") {
                if(count.incrementAndGet()==1)held.reply() else Reply(ready("new scene"))
            } else null
        }.use { server ->
            withModel(server) { vm ->
                configure(vm)
                main { vm.checkFrame(byteArrayOf(1)) }
                held.awaitRequest()
                main { invalidate(vm) }
                held.release()
                held.awaitResponse()
                assertNoReady(vm)
                assertEquals(1,count.get())
                main { vm.checkFrame(byteArrayOf(2)) }
                waitUntil { vm.state.framingReady }
                main { assertEquals("new scene",vm.state.guidance) }
                assertEquals(2,count.get())
            }
        }
    }

    private fun configure(vm:EyesViewModel) = main {
        vm.guest()
        vm.saveProfile("게스트",Preferences(allergens=listOf("우유")))
        assertEquals(Screen.CAMERA,vm.state.screen)
    }

    private fun analyze(vm:EyesViewModel) {
        main { vm.analyzeSample("fixture") }
        waitUntil { vm.state.screen==Screen.RESULT && !vm.state.busy }
    }

    private fun withModel(server:Fixture,block:(EyesViewModel)->Unit) {
        val store=ViewModelStore()
        val vm=main { EyesViewModel().also { store.put("fixture",it);it.initialize(server.url,false,false,false) } }
        try { waitUntil { vm.state.connected==true };block(vm) }
        finally { main { store.clear() } }
    }

    private fun assertNoReady(vm:EyesViewModel) {
        val deadline=SystemClock.elapsedRealtime()+350
        do {
            main { assertFalse("A delayed response must not authorize the changed scene",vm.state.framingReady) }
            SystemClock.sleep(10)
        } while(SystemClock.elapsedRealtime()<deadline)
    }

    private fun waitUntil(condition:()->Boolean) {
        val deadline=SystemClock.elapsedRealtime()+10_000
        while(!main(condition)) {
            assertTrue("Timed out waiting for local fixture state",SystemClock.elapsedRealtime()<deadline)
            SystemClock.sleep(10)
        }
    }

    private fun <T> main(action:()->T):T {
        var result:Result<T>?=null
        InstrumentationRegistry.getInstrumentation().runOnMainSync { result=runCatching(action) }
        return result!!.getOrThrow()
    }

    private class HeldReply(private val body:String=ready("old scene"),private val status:Int=200) {
        private val arrived=CountDownLatch(1)
        private val released=CountDownLatch(1)
        private val responded=CountDownLatch(1)
        fun reply():Reply {
            arrived.countDown()
            check(released.await(10,TimeUnit.SECONDS)) { "Fixture response was never released" }
            return Reply(body,status,finished=responded)
        }
        fun awaitRequest() { assertTrue("Fixture did not receive the request",arrived.await(10,TimeUnit.SECONDS)) }
        fun release() { released.countDown() }
        fun awaitResponse() { assertTrue("Fixture did not release the response",responded.await(10,TimeUnit.SECONDS)) }
    }

    private data class Reply(val body:String,val status:Int=200,val finished:CountDownLatch?=null)

    private class Fixture(private val custom:(String,String)->Reply?={ _,_->null }):Closeable {
        private val server=ServerSocket(0,16,InetAddress.getByName("127.0.0.1"))
        private val executor=Executors.newCachedThreadPool()
        private val sockets=CopyOnWriteArrayList<Socket>()
        val url="http://127.0.0.1:${server.localPort}"
        init {
            executor.execute {
                while(!server.isClosed) {
                    val socket=try { server.accept() } catch(_:Exception) { break }
                    sockets += socket
                    executor.execute { handle(socket) }
                }
            }
        }
        private fun handle(socket:Socket) {
            var response:Reply?=null
            try {
                socket.soTimeout=10_000
                val input=socket.getInputStream().buffered()
                fun line():String = buildString {
                    while(true) {
                        val value=input.read()
                        if(value==-1 || value==10)break
                        if(value!=13)append(value.toChar())
                    }
                }
                val path=line().split(' ').getOrElse(1){""}
                var length=0
                while(true) {
                    val header=line()
                    if(header.isEmpty())break
                    if(header.startsWith("Content-Length:",ignoreCase=true))length=header.substringAfter(':').trim().toInt()
                }
                require(length in 0..1_000_000)
                val body=ByteArray(length)
                var offset=0
                while(offset<length) {
                    val read=input.read(body,offset,length-offset)
                    check(read>0)
                    offset+=read
                }
                val selected=custom(path,body.toString(Charsets.UTF_8)) ?: Reply(when {
                    path=="/api/health"->"{\"status\":\"ok\",\"privacy_mode\":\"guest_memory_only_v1\",\"offline_demo\":true}"
                    path=="/api/samples"->"[]"
                    path=="/api/analyze-sample"->analysis("fixture-old","OLD PROFILE DECISION")
                    path.startsWith("/api/analysis-progress/")->"{\"state\":\"running\"}"
                    else->"{}"
                })
                response=selected
                if(selected.status==0)return
                val bytes=selected.body.toByteArray(Charsets.UTF_8)
                socket.getOutputStream().use { output ->
                    output.write("HTTP/1.1 ${selected.status} Fixture\r\nContent-Type: application/json\r\nContent-Length: ${bytes.size}\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII))
                    output.write(bytes)
                    output.flush()
                }
            } catch(_:Exception) {
                // Cancelling an obsolete request intentionally closes its socket.
            } finally {
                response?.finished?.countDown()
                sockets.remove(socket)
                socket.close()
            }
        }
        override fun close() {
            server.close()
            sockets.forEach { it.close() }
            executor.shutdownNow()
            executor.awaitTermination(5,TimeUnit.SECONDS)
        }
    }

    companion object {
        private const val STEADY="상품의 글자 면을 가운데 비추고 잠시 고정해 주세요."
        private fun ready(message:String)="{\"ready\":true,\"message\":\"$message\"}"
        private fun analysis(id:String,speech:String)=JSONObject().put("analysis_id",id).put("speech",speech)
            .put("product_name","fixture product").put("needs_additional_image",true).put("requested_region","원재료 표시").toString()
        private fun quickAnalysis()=JSONObject(analysis("fixture-quick","사진과 맞는 후보를 선택해 주세요."))
            .put("source_mode","capture_request").put("front_scan_deferred",true)
            .put("front_candidates",org.json.JSONArray().put(JSONObject().put("id","candidate-1").put("name","fixture candidate"))).toString()
    }
}
