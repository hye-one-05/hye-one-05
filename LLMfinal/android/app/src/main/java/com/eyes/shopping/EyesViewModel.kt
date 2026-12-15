package com.eyes.shopping

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import android.os.SystemClock
import java.io.IOException
import java.util.UUID
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONArray
import org.json.JSONObject

enum class Screen { ENTRY, LOGIN, REGISTER, PROFILE, CAMERA, PROCESSING, RESULT, SETTINGS, ADMIN }

data class EyesState(
    val screen: Screen = Screen.ENTRY,
    val voiceMode: Boolean? = null,
    val highContrast: Boolean = false,
    val largeText: Boolean = false,
    val serverUrl: String = "http://127.0.0.1:8796",
    val connected: Boolean? = null,
    val offlineDemo: Boolean = false,
    val account: Account? = null,
    val active: Boolean = false,
    val preferences: Preferences = Preferences(),
    val displayName: String = "게스트",
    val allergens: List<String> = DEFAULT_ALLERGENS,
    val busy: Boolean = false,
    val status: String = "",
    val error: String? = null,
    val result: AnalysisResult? = null,
    val resultNeedsRephrase: Boolean = false,
    val photo: ByteArray? = null,
    val additional: Boolean = false,
    val framingReady: Boolean = false,
    val framingAt: Long = 0,
    val guidance: String = "상품 앞면이 카메라를 향하도록 놓아 주세요.",
    val samples: JSONArray = JSONArray(),
    val adminTab: String = "overview",
    val adminPage: Int = 1,
    val adminQuery: String = "",
    val adminData: JSONObject = JSONObject(),
    val identityEpoch: Int = 0,
) {
    val checkingAdditionalLabel: Boolean get() = additional && result?.frontCaptureRequested != true
}

/** Account cookies, guest preferences, images and transcripts are RAM-only. */
class EyesViewModel : ViewModel() {
    var state by mutableStateOf(EyesState())
        private set
    private var api: EyesApi? = null
    private var work: Job? = null
    private var poll: Job? = null
    private var frameWork: Job? = null
    private var initialized = false
    private var settingsReturnScreen = Screen.ENTRY
    private var profileReturnScreen = Screen.CAMERA
    private var pendingId: String? = null
    private var frameGeneration = 0L
    private var foreground = true

    val waitingRequest: Boolean get() = pendingId != null

    fun initialize(baseUrl: String, voice: Boolean?, contrast: Boolean, large: Boolean) {
        if (initialized) return
        initialized = true
        state = state.copy(voiceMode=voice, highContrast=contrast, largeText=large)
        connect(baseUrl)
    }

    fun connect(baseUrl: String) {
        val next = try { EyesApi(baseUrl.trim()) } catch (e: IllegalArgumentException) {
            state=state.copy(error=e.message ?: "서버 주소를 확인해 주세요."); return
        }
        val old=api
        if (old!=null) viewModelScope.launch { try { old.endGuest(); old.logout() } catch (_: Exception) {} finally { old.close() } }
        resetSensitive()
        api=next
        state=state.copy(serverUrl=baseUrl.trim().trimEnd('/'),connected=null,error=null)
        checkConnection()
    }

    fun checkConnection() {
        val client=api ?: return; val epoch=state.identityEpoch
        viewModelScope.launch {
            try {
                val health=client.health()
                val samples=try { client.samples() } catch (_: Exception) { JSONArray() }
                if(epoch!=state.identityEpoch) return@launch
                val values=health.optJSONArray("allergens")
                state=state.copy(connected=true,offlineDemo=health.optBoolean("offline_demo"),
                    allergens=if(values!=null) (0 until values.length()).map{values.getString(it)} else DEFAULT_ALLERGENS,
                    samples=samples,error=null)
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) {
                if(epoch==state.identityEpoch) state=state.copy(connected=false,offlineDemo=false,samples=JSONArray(),
                    error=if(e is ApiException)e.message else "노트북 서버에 연결하지 못했어요. 연결 설정을 확인해 주세요.")
            }
        }
    }

    fun setMode(voice: Boolean) { state=state.copy(voiceMode=voice,preferences=state.preferences.copy(autoVoice=voice),error=null) }
    fun setDisplay(contrast:Boolean,large:Boolean) { state=state.copy(highContrast=contrast,largeText=large) }
    fun clearError() { state=state.copy(error=null) }
    fun showError(message:String) { state=state.copy(error=message) }

    fun navigate(screen: Screen) {
        if(state.busy || screen==state.screen) return
        if(pendingId!=null && screen==Screen.PROFILE){showError("기존 분석의 결과를 확인하거나 새 상품 확인을 선택해 주세요.");return}
        if(screen==Screen.ADMIN && state.account?.role!="admin") return
        if(screen==Screen.RESULT && state.result==null) return
        if(screen==Screen.SETTINGS) settingsReturnScreen=state.screen
        if(screen==Screen.PROFILE) {
            val origin=if(state.screen==Screen.SETTINGS)settingsReturnScreen else state.screen
            if(origin!=Screen.PROFILE)profileReturnScreen=origin
        }
        invalidateFrame()
        val destination=availableScreen(screen)
        state=state.copy(screen=destination,error=null)
        if(destination==Screen.ADMIN) loadAdmin("overview",1,"")
    }

    fun back() {
        if(state.screen==Screen.PROCESSING) { stopWaiting();return }
        if(state.busy) return
        if(state.screen==Screen.CAMERA && pendingId!=null){showError("기존 분석의 결과를 확인하거나 새 상품 확인을 선택해 주세요.");return}
        if(state.screen==Screen.PROFILE && !state.preferences.configured){endSession();return}
        val next=when(state.screen) {
            Screen.LOGIN,Screen.REGISTER -> Screen.ENTRY
            Screen.SETTINGS -> settingsReturnScreen
            Screen.PROFILE -> profileReturnScreen
            Screen.RESULT,Screen.ADMIN -> Screen.CAMERA
            Screen.CAMERA -> Screen.PROFILE
            else -> Screen.ENTRY
        }
        invalidateFrame()
        state=state.copy(screen=availableScreen(next),error=null)
    }

    private fun availableScreen(screen:Screen):Screen {
        if(screen in listOf(Screen.PROFILE,Screen.CAMERA,Screen.PROCESSING,Screen.RESULT,Screen.ADMIN)) {
            if(!state.active)return Screen.ENTRY
            if(screen!=Screen.PROFILE && !state.preferences.configured)return Screen.PROFILE
        }
        if(screen==Screen.RESULT && state.result==null)return Screen.CAMERA
        return screen
    }

    fun guest() {
        val old=api ?: return
        resetSensitive()
        val next=EyesApi(state.serverUrl);api=next
        viewModelScope.launch { try { old.endGuest(); old.logout() } catch (_:Exception) {} finally { old.close() } }
        state=state.copy(active=true,screen=Screen.PROFILE,preferences=Preferences(autoVoice=state.voiceMode!=false),displayName="게스트")
    }

    fun authenticate(username:String,password:String,name:String?=null) {
        if(state.busy) return
        runTask("로그인 정보를 확인하고 있어요.", request={client->
            client.endGuest()
            if(name==null) client.login(username.trim(),password) else client.register(username.trim(),password,name.trim())
        }) { account ->
            state=state.copy(active=true,account=account,preferences=account.preferences,
                displayName=account.displayName,screen=if(account.preferences.configured) Screen.CAMERA else Screen.PROFILE,
                result=null,resultNeedsRephrase=false,photo=null,additional=false)
        }
    }

    fun saveProfile(name:String,preferences:Preferences) {
        if(state.busy)return
        val checked=try { preferences.copy(configured=true,autoVoice=state.voiceMode!=false).validate() }
        catch(e:IllegalArgumentException){showError(e.message ?: "프로필 내용을 확인해 주세요.");return}
        if(state.account==null) {
            state=state.copy(preferences=checked,displayName=name.trim().ifEmpty{"게스트"},error=null)
            afterProfileSaved();return
        }
        val account=state.account ?: return
        runTask("프로필을 저장하고 있어요.",{it.saveProfile(account.id,name.trim(),checked)}) { user->
            state=state.copy(account=user,preferences=user.preferences,displayName=user.displayName)
            afterProfileSaved()
        }
    }

    private fun afterProfileSaved() {
        invalidateFrame()
        val result=state.result
        if(result!=null) {
            val destination=if(profileReturnScreen==Screen.RESULT)Screen.RESULT else Screen.CAMERA
            state=state.copy(screen=destination,resultNeedsRephrase=true)
            retryProfileRephrase()
        } else state=state.copy(screen=Screen.CAMERA,resultNeedsRephrase=false,guidance="상품 앞면을 보여 주세요.",framingReady=false)
    }

    fun retryProfileRephrase() {
        val result=state.result ?: return
        if(!state.resultNeedsRephrase || state.busy)return
        val preferences=state.preferences
        runTask("저장된 표시를 새 프로필과 다시 비교하고 있어요.",{it.rephrase(result.analysisId,preferences)}) {
            state=state.copy(result=it,resultNeedsRephrase=false,framingReady=false,guidance="상품 앞면을 보여 주세요.")
        }
    }

    fun newProduct() {
        work?.cancel();poll?.cancel();pendingId=null
        invalidateFrame()
        state=state.copy(identityEpoch=state.identityEpoch+1,result=null,resultNeedsRephrase=false,photo=null,additional=false,
            busy=false,screen=Screen.CAMERA,framingReady=false,error=null,status="",guidance="새 상품의 앞면을 카메라에 보여 주세요.")
    }

    fun additionalPhoto() {
        if(state.busy) return
        if(pendingId!=null){navigate(Screen.CAMERA);return}
        if(state.resultNeedsRephrase){navigate(Screen.RESULT);return}
        val result=state.result ?: return
        invalidateFrame()
        state=state.copy(screen=Screen.CAMERA,additional=true,framingReady=false,
            guidance=result.nextCaptureInstruction,error=null)
    }

    fun analyzePhoto(image:ByteArray) {
        if(state.busy || pendingId!=null) return
        val prefs=state.preferences;val previous=if(state.additional)state.result?.analysisId else null
        val replace=previous!=null && (state.result?.raw?.optJSONArray("images")?.length() ?: 0)>=2
        state=state.copy(photo=image)
        beginAnalysis { client,id->client.analyze(image,prefs,id,previous,replace) }
    }

    fun analyzeSample(sampleId:String) {
        if(state.busy || pendingId!=null) return
        val prefs=state.preferences
        state=state.copy(photo=null,additional=false)
        beginAnalysis {client,id->client.analyzeSample(sampleId,prefs,id)}
    }

    private fun beginAnalysis(request:suspend(EyesApi,String)->AnalysisResult) {
        val client=api ?: return;val epoch=state.identityEpoch
        val id=UUID.randomUUID().toString().replace("-","");pendingId=id
        invalidateFrame()
        state=state.copy(screen=Screen.PROCESSING,busy=true,status="상품 정보를 확인하고 있어요.",error=null,framingReady=false,
            result=if(state.additional)state.result else null,resultNeedsRephrase=state.additional && state.resultNeedsRephrase)
        work=viewModelScope.launch {
            try { deliver(request(client,id),id,epoch) }
            catch(e:CancellationException){throw e}
            catch(e:ApiException){if(e.status==0){if(current(id,epoch))state=state.copy(status="연결을 확인하며 기존 분석 결과를 기다리고 있어요.")}
                else failAnalysis(e.message ?: "분석을 완료하지 못했어요.",id,epoch,e.status)}
            catch(_:IOException){if(current(id,epoch))state=state.copy(status="연결 상태를 확인하며 기존 분석 결과를 기다리고 있어요.")}
            catch(_:Exception){failAnalysis("분석 응답을 확인하지 못했어요.",id,epoch)}
        }
        poll=viewModelScope.launch {
            val deadline=SystemClock.elapsedRealtime()+360_000L
            while(SystemClock.elapsedRealtime()<deadline) {
                delay(1000)
                if(!current(id,epoch) || !state.busy) return@launch
                try {
                    val remaining=(deadline-SystemClock.elapsedRealtime()).coerceAtLeast(1)
                    val value=withTimeoutOrNull(remaining){client.progress(id)} ?: break
                    handleProgress(value,id,epoch)
                }
                catch(e:ApiException) { if(e.status==401 || e.status==403) {failAnalysis(e.message ?: "접근 권한을 확인해 주세요.",id,epoch,e.status);return@launch} }
                catch(_:IOException) {}
                catch(e:CancellationException){throw e}
                catch(_:Exception) {}
            }
            if(current(id,epoch))state=state.copy(busy=false,screen=Screen.CAMERA,error="응답을 오래 기다렸어요. 같은 분석의 결과 확인을 눌러 주세요.")
        }
    }

    private fun current(id:String,epoch:Int)=pendingId==id && state.identityEpoch==epoch

    private fun handleProgress(value:JSONObject,id:String,epoch:Int) {
        if(!current(id,epoch)) return
        when(value.optString("state")) {
            "complete" -> value.optJSONObject("result")?.let{
                val result=AnalysisResult(it)
                if(result.analysisId.isNotBlank() && result.speech.isNotBlank())deliver(result,id,epoch)
                else failAnalysis("분석 결과 형식을 확인하지 못했어요.",id,epoch,502)
            }
            "failed" -> failAnalysis(value.optString("error","분석을 완료하지 못했어요."),id,epoch,value.optInt("status_code",500))
            else -> value.optString("message").takeIf{it.isNotBlank()}?.let{state=state.copy(status=it)}
        }
    }

    private fun deliver(result:AnalysisResult,id:String,epoch:Int) {
        if(!current(id,epoch)) return
        pendingId=null;poll?.cancel();work?.cancel()
        state=state.copy(result=result,resultNeedsRephrase=false,busy=false,status="",screen=Screen.RESULT,additional=false,error=null)
    }

    private fun failAnalysis(message:String,id:String,epoch:Int,status:Int=500) {
        if(!current(id,epoch)) return
        pendingId=null;poll?.cancel();work?.cancel()
        val destination=if(state.screen==Screen.RESULT && state.result?.canRefineFront==true)Screen.RESULT else Screen.CAMERA
        state=state.copy(busy=false,screen=destination,error=message,status="")
        if(status==401) expireAccount(message)
    }

    fun stopWaiting() {
        work?.cancel();poll?.cancel()
        state=state.copy(busy=false,screen=Screen.CAMERA,status="",error="기다리기를 멈췄어요. 분석은 계속될 수 있어요. '기존 분석 결과 확인'이나 '새 상품 확인'을 눌러 주세요.")
    }

    fun recoverResult() {
        val id=pendingId ?: return;val epoch=state.identityEpoch
        runTask("기존 분석의 결과를 확인하고 있어요.",{it.progress(id)},requestId=id) {value->handleProgress(value,id,epoch)}
    }

    fun refineFront() {
        val result=state.result ?: return
        if(api==null || state.busy || pendingId!=null || state.resultNeedsRephrase || !result.canRefineFront)return
        val epoch=state.identityEpoch;val preferences=state.preferences
        val id=UUID.randomUUID().toString().replace("-","");pendingId=id
        invalidateFrame()
        runTask("같은 사진에서 상품을 정밀하게 다시 찾고 있어요.",
            {it.refineFront(result.analysisId,preferences,id)},requestId=id) {deliver(it,id,epoch)}
    }

    fun confirmProduct(productId:String) {
        if(state.busy || pendingId!=null)return
        if(state.resultNeedsRephrase){navigate(Screen.RESULT);return}
        val id=state.result?.analysisId ?: return
        runTask("선택한 상품의 표시정보를 확인하고 있어요.",{it.confirm(id,productId)}) {
            state=state.copy(result=it,screen=Screen.RESULT)
        }
    }

    fun localGuidance(message:String) {
        if(!foreground || state.screen!=Screen.CAMERA || state.busy || message.isBlank())return
        val steady=message=="상품의 글자 면을 가운데 비추고 잠시 고정해 주세요."
        if(!steady){invalidateFrame();state=state.copy(guidance=message)}
        else if(!state.framingReady)state=state.copy(guidance=message)
    }

    fun setForeground(active:Boolean) {
        foreground=active
        if(!active)invalidateFrame()
    }

    private fun invalidateFrame() {
        frameGeneration++
        frameWork?.cancel();frameWork=null
        state=state.copy(framingReady=false,framingAt=0)
    }

    fun checkFrame(bytes:ByteArray) {
        if(!foreground || state.screen!=Screen.CAMERA || state.busy || frameWork?.isActive==true || pendingId!=null) return
        val client=api ?: return;val epoch=state.identityEpoch;val generation=frameGeneration
        val additional=state.checkingAdditionalLabel;val started=SystemClock.elapsedRealtime()
        fun currentFrame()=epoch==state.identityEpoch && generation==frameGeneration && foreground &&
            state.screen==Screen.CAMERA && !state.busy && pendingId==null && additional==state.checkingAdditionalLabel
        frameWork=viewModelScope.launch {
            try {
                val result=client.cameraCheck(bytes,additional)
                if(!currentFrame()) return@launch
                val fresh=SystemClock.elapsedRealtime()-started<15000
                val message=result.optString("message")
                state=state.copy(guidance=if(message.isBlank())state.guidance else message,
                    framingReady=result.optBoolean("ready") && fresh,framingAt=System.currentTimeMillis())
            } catch(e:CancellationException){throw e}
            catch(_:Exception) {
                if(currentFrame())
                    state=state.copy(framingReady=false,guidance="실시간 확인이 어려워요. 상품을 고정하고 직접 촬영해 주세요.")
            }
        }
    }

    fun loadAdmin(tab:String,page:Int=1,query:String=state.adminQuery) {
        if(state.account?.role!="admin") return
        val safeTab=if(tab in listOf("products","members"))tab else "overview"
        val path=if(safeTab=="overview")"/api/admin/overview" else "/api/admin/$safeTab?page=${page.coerceAtLeast(1)}&q=${java.net.URLEncoder.encode(query,"UTF-8")}"
        runTask("관리 현황을 불러오고 있어요.",{it.adminGet(path)}) {
            state=state.copy(screen=Screen.ADMIN,adminTab=safeTab,adminPage=page,adminQuery=query,adminData=it)
        }
    }

    fun setAdminControl(id:String,disabled:Boolean,note:String="") {
        val tab=state.adminTab;if(tab !in listOf("products","members"))return
        val body=JSONObject().put("disabled",disabled)
        if(tab=="products")body.put("note",note)
        runTask("관리 변경을 저장하고 있어요.",{it.adminPut("/api/admin/$tab/${java.net.URLEncoder.encode(id,"UTF-8")}",body)}) {
            loadAdmin(tab,state.adminPage,state.adminQuery)
        }
    }

    fun endSession() {
        val old=api
        resetSensitive();api=EyesApi(state.serverUrl)
        state=state.copy(screen=Screen.ENTRY,error=null)
        if(old!=null)viewModelScope.launch {try{old.endGuest();old.logout()}catch(_:Exception){}finally{old.close()}}
    }

    private fun resetSensitive() {
        work?.cancel();poll?.cancel();frameWork?.cancel();pendingId=null
        settingsReturnScreen=Screen.ENTRY;profileReturnScreen=Screen.CAMERA
        invalidateFrame()
        state=state.copy(identityEpoch=state.identityEpoch+1,active=false,account=null,
            preferences=Preferences(),displayName="게스트",result=null,resultNeedsRephrase=false,photo=null,additional=false,
            busy=false,status="",framingReady=false,adminData=JSONObject(),adminQuery="")
    }

    private fun expireAccount(message:String) {
        resetSensitive();api?.close();api=EyesApi(state.serverUrl)
        state=state.copy(screen=Screen.LOGIN,error=message)
    }

    private fun <T> runTask(label:String,request:suspend(EyesApi)->T,requestId:String?=null,success:(T)->Unit) {
        val client=api ?: return;if(state.busy)return
        val epoch=state.identityEpoch
        state=state.copy(busy=true,status=label,error=null)
        work=viewModelScope.launch {
            try {
                val result=request(client)
                if(epoch==state.identityEpoch && (requestId==null || current(requestId,epoch))){state=state.copy(busy=false,status="");success(result)}
            } catch(e:CancellationException){throw e}
            catch(e:Exception) {
                if(epoch==state.identityEpoch && (requestId==null || current(requestId,epoch))) {
                    val message=e.message?.takeIf{e is ApiException || e is IllegalArgumentException} ?: "연결을 확인한 뒤 다시 시도해 주세요."
                    val uncertain=requestId!=null && (e is IOException || e is ApiException && e.status==0)
                    if(requestId!=null && !uncertain)pendingId=null
                    state=state.copy(busy=false,status="",error=if(uncertain)"응답을 확인하지 못했어요. 기존 분석 결과 확인을 눌러 주세요." else message)
                    if(e is ApiException && e.status==401)expireAccount(message)
                }
            }
        }
    }

    override fun onCleared() {api?.close();super.onCleared()}
}
