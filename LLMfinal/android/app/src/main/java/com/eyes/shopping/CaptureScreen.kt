package com.eyes.shopping

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import androidx.exifinterface.media.ExifInterface
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@Composable fun CaptureScreen(state:EyesState,vm:EyesViewModel,speech:SpeechController){
    val context=LocalContext.current
    var granted by remember{mutableStateOf(ContextCompat.checkSelfPermission(context,Manifest.permission.CAMERA)==PackageManager.PERMISSION_GRANTED)}
    var requested by remember{mutableStateOf(false)}
    val permission=rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()){granted=it;requested=true}
    val scope=rememberCoroutineScope()
    var importing by remember{mutableStateOf(false)}
    val picker=rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()){uri->if(uri!=null){
        importing=true
        scope.launch{try{val image=withContext(Dispatchers.IO){readPhoto(context,uri)};vm.analyzePhoto(image)}
        catch(e:CancellationException){throw e}
        catch(e:Exception){vm.showError(e.message ?: "사진을 열지 못했어요.")}finally{importing=false}}
    }}
    var request by remember{mutableIntStateOf(0)}
    var stable by remember{mutableStateOf(false)}
    var guideFinished by remember{mutableStateOf(false)}
    var auto by remember{mutableStateOf(state.voiceMode==true && !speech.talkBackEnabled)}
    var captured by remember{mutableStateOf(false)}
    var samplesOpen by remember{mutableStateOf(false)}
    var resumeCount by remember{mutableIntStateOf(0)}
    val owner=LocalLifecycleOwner.current
    DisposableEffect(owner){
        val observer=LifecycleEventObserver{_,event->
            if(event==Lifecycle.Event.ON_RESUME){granted=ContextCompat.checkSelfPermission(context,Manifest.permission.CAMERA)==PackageManager.PERMISSION_GRANTED;resumeCount++}
            if(event==Lifecycle.Event.ON_STOP){guideFinished=false;stable=false;speech.stop()}
        }
        owner.lifecycle.addObserver(observer);onDispose{owner.lifecycle.removeObserver(observer);speech.stop()}
    }
    LaunchedEffect(granted,state.additional,state.voiceMode,resumeCount){
        guideFinished=false
        val instruction=if(state.additional)state.guidance else "상품 앞면을 화면 가운데 놓고 잠시 고정해 주세요. 아래 사진 촬영 또는 사진 선택을 눌러 주세요."
        if(granted)speech.speak(instruction,onDone={guideFinished=true})
        else speech.speak("카메라 사용을 허용해 주세요. 화면 아래 카메라 허용 버튼이 있어요. 사진 선택으로도 이용할 수 있어요.")
    }
    LaunchedEffect(state.guidance){
        if(granted && guideFinished && state.guidance.isNotBlank())speech.speak(state.guidance)
    }
    LaunchedEffect(auto,stable,guideFinished,state.framingReady,state.framingAt){
        if(auto && !captured && guideFinished && stable && state.framingReady &&
            System.currentTimeMillis()-state.framingAt<15000 && !vm.waitingRequest && !importing){
            captured=true;speech.speak("촬영할게요.");request++
        }
    }
    val height=(LocalConfiguration.current.screenHeightDp*.50f).coerceIn(240f,540f).dp
    ScrollPage {
        if(vm.waitingRequest){
            SectionTitle("분석 결과 대기 중")
            Action("기존 분석 결과 확인",!state.busy,vm::recoverResult)
            Secondary("새 상품 확인",!state.busy,vm::newProduct)
        }else{
            if(state.additional)Text(if(state.result?.frontCaptureRequested==true)"상품 앞면 다시 촬영" else "표시정보 추가 촬영",style=MaterialTheme.typography.headlineSmall)
            Box(Modifier.fillMaxWidth().height(if(granted)height else 140.dp).background(Color(0xFF151515)),contentAlignment=Alignment.Center){
                if(granted)CameraFeed(request,{vm.analyzePhoto(it)},vm::checkFrame,{stable=it},
                    {captured=false;vm.showError(it)},Modifier.fillMaxSize(),vm::localGuidance)
                else Text("카메라를 허용하거나\n사진을 선택해 주세요",color=Color.White)
            }
            Text(state.guidance,if(speech.talkBackEnabled)Modifier.semantics{liveRegion=LiveRegionMode.Polite} else Modifier)
            if(!granted){
                Action("카메라 허용"){permission.launch(Manifest.permission.CAMERA)}
                if(requested)Secondary("앱 권한 설정"){openAppSettings(context)}
            }else{
                if(state.voiceMode==true && !speech.talkBackEnabled && speech.isReady)
                    ToggleRow("안정되면 자동 촬영",auto){auto=it;captured=false}
                Row(horizontalArrangement=Arrangement.spacedBy(8.dp)){
                    Button(onClick={speech.stop();captured=true;request++},enabled=!state.busy && !importing,shape=RectangleShape,
                        colors=ButtonDefaults.buttonColors(containerColor=MaterialTheme.colorScheme.primaryContainer,contentColor=MaterialTheme.colorScheme.onPrimaryContainer),
                        modifier=Modifier.weight(1f).heightIn(min=52.dp)){Text(if(importing)"사진 준비 중" else "사진 촬영")}
                    OutlinedButton(onClick={speech.stop();picker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))},enabled=!state.busy && !importing,shape=RectangleShape,
                        modifier=Modifier.weight(1f).heightIn(min=52.dp)){Text("사진 선택")}
                }
            }
            if(!granted)Secondary("사진 선택",!state.busy && !importing){speech.stop();picker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))}
            if(state.samples.length()>0){
                TextButton(onClick={samplesOpen=!samplesOpen}){Text(if(samplesOpen)"저장 예시 닫기" else "저장 예시 체험")}
                if(samplesOpen){
                    state.samples.objects().forEach{item->
                        val id=item.text("id").ifBlank{item.text("sample_id")}
                        if(id.isNotBlank())Secondary(item.text("name").ifBlank{item.text("product_name").ifBlank{id}},!importing){vm.analyzeSample(id)}
                    }
                }
            }
        }
    }
}

@Composable fun ProcessingScreen(state:EyesState,stop:()->Unit){
    ScrollPage {
        CircularProgressIndicator(Modifier.size(48.dp))
        Text(state.status.ifBlank{"상품 정보를 확인하고 있어요."},Modifier.semantics{liveRegion=LiveRegionMode.Polite},style=MaterialTheme.typography.titleLarge)
        Secondary("대기 그만하기",onClick=stop)
    }
}

/** Decode bounded input, apply EXIF to pixels, and send an upright JPEG without location metadata. */
internal fun readPhoto(context:Context,uri:Uri):ByteArray {
    val bytes=context.contentResolver.openInputStream(uri)?.use{input->
        ByteArrayOutputStream().use{output->
            val buffer=ByteArray(8192)
            var count=input.read(buffer)
            while(count!=-1){require(output.size()+count<=12*1024*1024){"12MB 이하의 사진을 선택해 주세요."};output.write(buffer,0,count);count=input.read(buffer)}
            output.toByteArray()
        }
    }
        ?:throw IllegalArgumentException("사진을 열지 못했어요.")
    require(bytes.size<=12*1024*1024){"12MB 이하의 사진을 선택해 주세요."}
    val bounds=BitmapFactory.Options().apply{inJustDecodeBounds=true}
    BitmapFactory.decodeByteArray(bytes,0,bytes.size,bounds)
    require(bounds.outWidth>0 && bounds.outHeight>0 && bounds.outWidth.toLong()*bounds.outHeight<=25_000_000){"2500만 화소 이하의 사진을 선택해 주세요."}
    var sample=1
    while(maxOf(bounds.outWidth,bounds.outHeight)/sample>4096)sample*=2
    val bitmap=BitmapFactory.decodeByteArray(bytes,0,bytes.size,BitmapFactory.Options().apply{inSampleSize=sample})
        ?:throw IllegalArgumentException("사진 형식을 확인해 주세요.")
    val orientation=try{ExifInterface(ByteArrayInputStream(bytes)).getAttributeInt(ExifInterface.TAG_ORIENTATION,1)}catch(_:Exception){1}
    val matrix=Matrix().apply{when(orientation){2->setScale(-1f,1f);3->setRotate(180f);4->setScale(1f,-1f);5->{setRotate(90f);postScale(-1f,1f)};6->setRotate(90f);7->{setRotate(-90f);postScale(-1f,1f)};8->setRotate(-90f)}}
    val upright=Bitmap.createBitmap(bitmap,0,0,bitmap.width,bitmap.height,matrix,true)
    val scale=minOf(1f,2048f/maxOf(upright.width,upright.height))
    val output=if(scale<1f)Bitmap.createScaledBitmap(upright,(upright.width*scale).toInt().coerceAtLeast(1),(upright.height*scale).toInt().coerceAtLeast(1),true)else upright
    return try{ByteArrayOutputStream().use{output.compress(Bitmap.CompressFormat.JPEG,92,it);it.toByteArray()}}
        finally{if(output!==upright)output.recycle();if(upright!==bitmap)upright.recycle();bitmap.recycle()}
}
