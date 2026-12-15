package com.eyes.shopping

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.compose.LocalLifecycleOwner

internal const val USB_SERVER_URL = "http://127.0.0.1:8796"
internal const val USB_LAUNCH_EXTRA = "eyes_usb"

internal fun launchServerAddress(savedServer: String?, usbLaunch: Boolean): String =
    if (usbLaunch) USB_SERVER_URL else savedServer ?: USB_SERVER_URL

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val storage = getSharedPreferences("display_settings", Context.MODE_PRIVATE)
        val vm = ViewModelProvider(this)[EyesViewModel::class.java]
        vm.initialize(launchServerAddress(storage.getString("server", null), intent.getBooleanExtra(USB_LAUNCH_EXTRA, false)),
            if (storage.contains("voice")) storage.getBoolean("voice", true) else null,
            storage.getBoolean("contrast", false), storage.getBoolean("large", false))
        setContent { EyesApp(vm) }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        if (intent.getBooleanExtra(USB_LAUNCH_EXTRA, false)) {
            val vm = ViewModelProvider(this)[EyesViewModel::class.java]
            vm.connect(USB_SERVER_URL)
            vm.navigate(Screen.ENTRY)
        }
    }
}

@Composable
fun EyesApp(vm: EyesViewModel) {
    val context = LocalContext.current
    val storage = remember { context.getSharedPreferences("display_settings", Context.MODE_PRIVATE) }
    val state=vm.state
    val speech=remember { SpeechController(context) }
    val owner=LocalLifecycleOwner.current
    var foreground by remember{mutableStateOf(owner.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED))}
    if(speech.enabled!=(state.voiceMode==true && foreground))speech.enabled=state.voiceMode==true && foreground
    DisposableEffect(owner) {
        vm.setForeground(foreground)
        val observer=LifecycleEventObserver { _,event ->
            if(event==Lifecycle.Event.ON_START){foreground=true;vm.setForeground(true)}
            if(event==Lifecycle.Event.ON_STOP){foreground=false;vm.setForeground(false);speech.stop()}
        }
        owner.lifecycle.addObserver(observer)
        onDispose {owner.lifecycle.removeObserver(observer);speech.close()}
    }
    LaunchedEffect(state.voiceMode,state.highContrast,state.largeText,state.serverUrl) {
        storage.edit().putString("server",state.serverUrl).putBoolean("contrast",state.highContrast)
            .putBoolean("large",state.largeText).apply {
                state.voiceMode?.let { putBoolean("voice",it) }
            }.apply()
    }
    LaunchedEffect(state.screen,state.identityEpoch,state.voiceMode,foreground) {
        speech.stop()
        if(!foreground)return@LaunchedEffect
        if(state.screen!=Screen.CAMERA && state.screen!=Screen.RESULT)
            speech.speak(screenGuidance(state.screen),force=state.screen==Screen.ENTRY && state.voiceMode==null && !speech.talkBackEnabled)
    }
    LaunchedEffect(state.result,state.resultNeedsRephrase,state.screen,foreground) {
        if(state.resultNeedsRephrase)speech.stop()
        if(foreground && state.screen==Screen.RESULT && !state.resultNeedsRephrase) state.result?.speech?.let{speech.speak(it)}
    }
    LaunchedEffect(state.status,foreground) {if(foreground && state.status.isNotBlank())speech.speak(state.status)}
    LaunchedEffect(state.error,foreground) {if(foreground)state.error?.let{speech.speak(it)}}
    BackHandler(state.screen!=Screen.ENTRY) {speech.stop();vm.back()}
    val colors=if(state.highContrast) darkColorScheme(
        primary=Color(0xFFFFDF00),onPrimary=Color.Black,primaryContainer=Color(0xFFFFDF00),onPrimaryContainer=Color.Black,background=Color.Black,onBackground=Color.White,
        surface=Color.Black,onSurface=Color.White,surfaceVariant=Color(0xFF202020),onSurfaceVariant=Color.White,
        secondaryContainer=Color(0xFF403900),onSecondaryContainer=Color.White,
        error=Color(0xFFFFB4AB),onError=Color.Black,outline=Color(0xFFE0E0E0))
    else lightColorScheme(primary=Color(0xFF655100),onPrimary=Color.White,primaryContainer=Color(0xFFFFD000),onPrimaryContainer=Color(0xFF191919),
        secondary=Color(0xFF615000),background=Color(0xFFFFFCF4),surface=Color.White,
        onSurface=Color(0xFF222222),onBackground=Color(0xFF222222),
        secondaryContainer=Color(0xFFFFF0B1),onSecondaryContainer=Color(0xFF302700))
    val density=LocalDensity.current
    CompositionLocalProvider(LocalDensity provides Density(density.density,if(state.largeText)maxOf(2f,density.fontScale) else density.fontScale)) {
        MaterialTheme(colorScheme=colors,shapes=Shapes(
            extraSmall=RoundedCornerShape(0.dp),small=RoundedCornerShape(0.dp),medium=RoundedCornerShape(0.dp),
            large=RoundedCornerShape(0.dp),extraLarge=RoundedCornerShape(0.dp))) {
            Scaffold(
                topBar={Column(Modifier.statusBarsPadding().padding(horizontal=16.dp,vertical=4.dp)) {
                    Row(verticalAlignment=Alignment.CenterVertically) {
                        Image(painterResource(R.drawable.eyes_logo),"EYES",Modifier.size(56.dp,36.dp))
                        Spacer(Modifier.width(12.dp))
                        Text(screenTitle(state.screen),Modifier.weight(1f).semantics{heading()},style=MaterialTheme.typography.titleLarge)
                        TextButton(onClick={vm.navigate(Screen.SETTINGS)},enabled=!state.busy){Text("설정")}
                    }
                    if(state.active)Text("${state.displayName} · ${if(state.account==null)"이번 이용만 사용" else "로그인 이용"}",style=MaterialTheme.typography.labelMedium)
                    HorizontalDivider(Modifier.padding(top=8.dp))
                }},
                bottomBar={if(state.active && state.screen !in listOf(Screen.ENTRY,Screen.LOGIN,Screen.REGISTER,Screen.PROCESSING)) {
                    NavigationBar {
                        listOf(Screen.CAMERA to "촬영",Screen.PROFILE to "프로필",Screen.RESULT to "결과").forEach{(screen,label)->
                            NavigationBarItem(selected=state.screen==screen,colors=NavigationBarItemDefaults.colors(indicatorColor=Color.Transparent),enabled=!state.busy &&
                                (screen!=Screen.CAMERA || state.preferences.configured) &&
                                (screen!=Screen.PROFILE || !vm.waitingRequest) && (screen!=Screen.RESULT || state.result!=null),
                                onClick={speech.stop();vm.navigate(screen)},icon={Text(when(screen){Screen.CAMERA->"◎";Screen.PROFILE->"☺";else->"✓"},Modifier.clearAndSetSemantics{})},label={Text(label,textDecoration=if(state.screen==screen)TextDecoration.Underline else TextDecoration.None)})
                        }
                        if(state.account?.role=="admin") NavigationBarItem(selected=state.screen==Screen.ADMIN,colors=NavigationBarItemDefaults.colors(indicatorColor=Color.Transparent),enabled=!state.busy,
                            onClick={vm.navigate(Screen.ADMIN)},icon={Text("⚙",Modifier.clearAndSetSemantics{})},label={Text("관리",textDecoration=if(state.screen==Screen.ADMIN)TextDecoration.Underline else TextDecoration.None)})
                    }
                }}
            ) {insets-> Column(Modifier.fillMaxSize().padding(insets).imePadding()) {
                state.error?.let{error->Surface(color=MaterialTheme.colorScheme.errorContainer){
                    Row(Modifier.fillMaxWidth().padding(12.dp),verticalAlignment=Alignment.CenterVertically){
                        Text(error,Modifier.weight(1f).semantics{liveRegion=LiveRegionMode.Polite})
                        TextButton(onClick=vm::clearError){Text("닫기")}
                    }
                }}
                if(state.busy && state.screen!=Screen.PROCESSING)LinearProgressIndicator(Modifier.fillMaxWidth())
                Box(Modifier.weight(1f).fillMaxWidth().semantics{paneTitle=screenTitle(state.screen)}) {
                    key(state.identityEpoch,state.screen) {
                        when(state.screen) {
                            Screen.ENTRY -> EntryScreen(state,vm::setMode,vm::guest,{vm.navigate(it)},vm::checkConnection)
                            Screen.LOGIN,Screen.REGISTER -> AuthScreen(state,vm::authenticate,{vm.navigate(it)})
                            Screen.PROFILE -> ProfileScreen(state,speech,vm::saveProfile)
                            Screen.CAMERA -> CaptureScreen(state,vm,speech)
                            Screen.PROCESSING -> ProcessingScreen(state,vm::stopWaiting)
                            Screen.RESULT -> if(state.resultNeedsRephrase) {
                                ScrollPage {
                                    Text("프로필이 바뀌어 저장된 표시를 다시 확인해야 해요.")
                                    Action("새 프로필로 다시 확인",!state.busy,vm::retryProfileRephrase)
                                    Secondary("프로필 변경",!state.busy){vm.navigate(Screen.PROFILE)}
                                    Secondary("다른 상품 확인",!state.busy,vm::newProduct)
                                }
                            } else state.result?.let{ResultScreen(it,state,vm,speech)}
                            Screen.SETTINGS -> SettingsScreen(state,speech,vm)
                            Screen.ADMIN -> AdminScreen(state,vm)
                        }
                    }
                }
            }}
        }
    }
}

@Composable fun ScrollPage(content:@Composable ColumnScope.()->Unit) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
        verticalArrangement=Arrangement.spacedBy(16.dp),content=content)
}
@Composable fun Action(label:String,enabled:Boolean=true,onClick:()->Unit) {
    Button(onClick=onClick,enabled=enabled,shape=RectangleShape,colors=ButtonDefaults.buttonColors(containerColor=MaterialTheme.colorScheme.primaryContainer,contentColor=MaterialTheme.colorScheme.onPrimaryContainer),modifier=Modifier.fillMaxWidth().heightIn(min=52.dp)) {Text(label)}
}
@Composable fun Secondary(label:String,enabled:Boolean=true,onClick:()->Unit) {
    OutlinedButton(onClick=onClick,enabled=enabled,shape=RectangleShape,modifier=Modifier.fillMaxWidth().heightIn(min=52.dp)){Text(label)}
}
@Composable fun SectionTitle(text:String){Text(text,Modifier.semantics{heading()},style=MaterialTheme.typography.titleMedium)}

@Composable private fun EntryScreen(state:EyesState,mode:(Boolean)->Unit,guest:()->Unit,nav:(Screen)->Unit,retry:()->Unit) {
    ScrollPage {
        Spacer(Modifier.height(12.dp))
        if(state.connected!=true)Text(if(state.connected==false)"서버 연결을 확인해 주세요" else "서버에 연결하고 있어요",Modifier.semantics{liveRegion=LiveRegionMode.Polite})
        SectionTitle("안내 방식")
        ModeChoices(state.voiceMode,mode)
        if(state.voiceMode!=null){
            Action("로그인 없이 이용",enabled=state.connected==true && !state.busy,onClick=guest)
            Secondary("로그인",enabled=state.connected==true && !state.busy){nav(Screen.LOGIN)}
            TextButton(onClick={nav(Screen.REGISTER)},enabled=state.connected==true){Text("회원가입")}
            Text("로그인: 프로필 저장 / 게스트: 종료 시 삭제",style=MaterialTheme.typography.bodySmall)
        }
        if(state.connected!=true){Secondary("다시 연결",onClick=retry);Secondary("서버 연결 설정"){nav(Screen.SETTINGS)}}
    }
}
@Composable fun ModeChoices(value:Boolean?,choose:(Boolean)->Unit) {
    Row(horizontalArrangement=Arrangement.spacedBy(8.dp)) {
        FilterChip(selected=value==true,onClick={choose(true)},label={Text("음성 중심")},modifier=Modifier.weight(1f).heightIn(min=52.dp))
        FilterChip(selected=value==false,onClick={choose(false)},label={Text("화면 중심")},modifier=Modifier.weight(1f).heightIn(min=52.dp))
    }
}
@Composable private fun SettingsScreen(state:EyesState,speech:SpeechController,vm:EyesViewModel) {
    var url by remember{mutableStateOf(state.serverUrl)}
    val context=LocalContext.current
    ScrollPage {
        SectionTitle("안내 방식");ModeChoices(state.voiceMode,vm::setMode)
        ToggleRow("고대비",state.highContrast){vm.setDisplay(it,state.largeText)}
        ToggleRow("큰 글씨 200%",state.largeText){vm.setDisplay(state.highContrast,it)}
        SectionTitle("음성 설정")
        Text(speech.availability)
        Secondary("안내 음성 시험"){speech.speak("안녕하세요. EYES 음성 안내입니다.",force=true)}
        Secondary("기기 음성 설정"){context.startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))}
        SectionTitle("분석 서버")
        OutlinedTextField(url,{url=it},label={Text("서버 주소")},singleLine=true,modifier=Modifier.fillMaxWidth())
        Text("USB: 기본 주소 / Wi-Fi: 노트북 IP",style=MaterialTheme.typography.bodySmall)
        Action("연결 확인",!state.busy){vm.connect(url)}
        Text("서버 변경 시 이용 정보가 초기화돼요.",style=MaterialTheme.typography.bodySmall)
        if(state.active)Secondary(if(state.account==null)"게스트 이용 끝내기" else "로그아웃"){speech.stop();vm.endSession()}
        Secondary("돌아가기",onClick=vm::back)
    }
}
@Composable fun ToggleRow(label:String,value:Boolean,enabled:Boolean=true,onChange:(Boolean)->Unit){
    Surface(modifier=Modifier.fillMaxWidth().heightIn(min=52.dp).toggleable(value=value,enabled=enabled,role=Role.Switch,onValueChange=onChange)){
        Row(Modifier.padding(horizontal=4.dp),verticalAlignment=Alignment.CenterVertically){
            Text(label,Modifier.weight(1f));Switch(value,onCheckedChange=null,enabled=enabled)
        }
    }
}
fun openAppSettings(context:Context){context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,Uri.parse("package:${context.packageName}")))}
private fun screenTitle(screen:Screen)=when(screen){Screen.ENTRY->"시작하기";Screen.LOGIN->"로그인";Screen.REGISTER->"회원가입";Screen.PROFILE->"나의 확인 항목";Screen.CAMERA->"상품 촬영";Screen.PROCESSING->"상품 분석";Screen.RESULT->"확인 결과";Screen.SETTINGS->"설정";Screen.ADMIN->"서비스 관리"}
private fun screenGuidance(screen:Screen)=when(screen){
    Screen.ENTRY->"EYES입니다. 음성 중심은 조작 방법과 결과를 자동으로 안내해요. 화면 중심은 듣기 버튼을 누르면 읽어 드려요. 안내 방식을 고른 뒤 로그인 없이 이용 또는 로그인을 선택해 주세요."
    Screen.LOGIN->"로그인 화면이에요. 위에서부터 아이디와 비밀번호를 입력한 뒤 아래 로그인 버튼을 눌러 주세요. 비밀번호는 읽지 않아요."
    Screen.REGISTER->"회원가입 화면이에요. 이름과 아이디, 비밀번호를 입력한 뒤 회원가입 버튼을 눌러 주세요."
    Screen.PROFILE->"나의 확인 항목이에요. 알레르기와 기피 성분, 당류 기준을 설정할 수 있어요. 항목을 선택하거나 말로 입력한 뒤 아래 완료하고 촬영하기를 눌러 주세요."
    Screen.PROCESSING->"상품 정보를 확인하고 있어요. 잠시 기다려 주세요."
    Screen.SETTINGS->"설정 화면이에요. 안내 방식과 고대비, 큰 글씨, 분석 서버를 바꿀 수 있어요."
    Screen.ADMIN->"관리 화면이에요. 현황과 상품, 회원 탭으로 구성돼 있어요."
    else->""
}
