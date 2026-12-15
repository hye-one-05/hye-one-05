package com.eyes.shopping

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp

@Composable fun AuthScreen(state:EyesState,submit:(String,String,String?)->Unit,nav:(Screen)->Unit){
    var username by remember{mutableStateOf("")};var password by remember{mutableStateOf("")};var name by remember{mutableStateOf("")}
    val register=state.screen==Screen.REGISTER
    ScrollPage {
        if(register)OutlinedTextField(name,{name=it.take(24)},enabled=!state.busy,label={Text("이름")},singleLine=true,modifier=Modifier.fillMaxWidth())
        OutlinedTextField(username,{username=it.take(24)},enabled=!state.busy,label={Text("아이디")},singleLine=true,
            keyboardOptions=KeyboardOptions(keyboardType=KeyboardType.Ascii),modifier=Modifier.fillMaxWidth())
        OutlinedTextField(password,{password=it.take(128)},enabled=!state.busy,label={Text("비밀번호")},singleLine=true,visualTransformation=PasswordVisualTransformation(),
            keyboardOptions=KeyboardOptions(keyboardType=KeyboardType.Password),modifier=Modifier.fillMaxWidth())
        if(register)Text("아이디: 영문·숫자·밑줄 3~24자\n비밀번호: 10~128자",style=MaterialTheme.typography.bodySmall)
        Action(if(register)"회원가입" else "로그인",!state.busy && username.isNotBlank() && password.isNotBlank() && (!register || name.isNotBlank())){
            submit(username,password,if(register)name else null)
        }
        Secondary("시작 화면으로",!state.busy){nav(Screen.ENTRY)}
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable fun ProfileScreen(state:EyesState,speech:SpeechController,save:(String,Preferences)->Unit){
    var draft by remember{mutableStateOf(state.preferences)}
    var name by remember{mutableStateOf(state.displayName)}
    var tab by remember{mutableIntStateOf(0)}
    var avoid by remember{mutableStateOf("")}
    var sugar by remember{mutableStateOf(draft.sugarLimit?.toString().orEmpty())}
    var voiceTarget by remember{mutableStateOf<VoiceTarget?>(null)}
    var error by remember{mutableStateOf<String?>(null)}
    ScrollPage {
        OutlinedTextField(name,{name=it.take(24)},enabled=!state.busy,label={Text("이름")},singleLine=true,modifier=Modifier.fillMaxWidth())
        Row(horizontalArrangement=Arrangement.spacedBy(6.dp)) {
            listOf("알레르기","기피 성분","선호도").forEachIndexed{index,label->
                FilterChip(selected=tab==index,onClick={tab=index;error=null},enabled=!state.busy,label={Text(label)},modifier=Modifier.weight(1f).heightIn(min=52.dp))
            }
        }
        when(tab){
            0->{
                SectionTitle("알레르기 ${draft.allergens.size}/10")
                FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp),verticalArrangement=Arrangement.spacedBy(4.dp)) {
                    state.allergens.forEach { name-> FilterChip(selected=name in draft.allergens,onClick={
                        if(name in draft.allergens)draft=draft.copy(allergens=draft.allergens-name)
                        else if(draft.allergens.size<10)draft=draft.copy(allergens=draft.allergens+name)
                        else error="알레르기는 10개까지 선택할 수 있어요."
                    },enabled=!state.busy,label={Text(name)},modifier=Modifier.heightIn(min=48.dp))}
                }
                Secondary("알레르기 말로 입력",!state.busy){voiceTarget=VoiceTarget.ALLERGEN}
            }
            1->{
                SectionTitle("기피 성분 ${draft.avoidIngredients.size}/5")
                draft.avoidIngredients.forEach{item->Secondary("$item · 삭제",!state.busy){draft=draft.copy(avoidIngredients=draft.avoidIngredients-item)}}
                OutlinedTextField(avoid,{avoid=it.take(40)},enabled=!state.busy,label={Text("추가할 성분")},singleLine=true,modifier=Modifier.fillMaxWidth())
                Secondary("성분 추가",!state.busy && avoid.isNotBlank() && draft.avoidIngredients.size<5){draft=draft.copy(avoidIngredients=(draft.avoidIngredients+avoid.trim()).distinct());avoid=""}
                Secondary("기피 성분 말로 입력",!state.busy){voiceTarget=VoiceTarget.AVOID}
            }
            else->{
                ToggleRow("당류 기준 사용",draft.sugarLimit!=null,enabled=!state.busy){draft=draft.copy(sugarLimit=if(it)10.0 else null);sugar=if(it)"10" else ""}
                if(draft.sugarLimit!=null)OutlinedTextField(sugar,{sugar=it.take(8);draft=draft.copy(sugarLimit=it.toDoubleOrNull() ?: Double.NaN)},
                    enabled=!state.busy,label={Text("100g당 당류 기준(g)")},keyboardOptions=KeyboardOptions(keyboardType=KeyboardType.Decimal),modifier=Modifier.fillMaxWidth())
                Secondary("당류 기준 말로 입력",!state.busy){voiceTarget=VoiceTarget.SUGAR}
                SectionTitle("안내 길이")
                Row(horizontalArrangement=Arrangement.spacedBy(8.dp)) {
                    listOf("short" to "간단히","standard" to "자세히").forEach{(value,label)->
                        FilterChip(selected=draft.explanationLength==value,onClick={draft=draft.copy(explanationLength=value)},enabled=!state.busy,label={Text(label)},modifier=Modifier.heightIn(min=52.dp))
                    }
                }
            }
        }
        error?.let{Text(it,color=MaterialTheme.colorScheme.error)}
        Action("완료하고 촬영하기",!state.busy){
            try{save(name,draft.validate())}catch(e:IllegalArgumentException){error=e.message}
        }
    }
    voiceTarget?.let{target-> VoiceProfileDialog(target,draft,speech,
        onApply={draft=it;sugar=it.sugarLimit?.toString().orEmpty();voiceTarget=null},onClose={voiceTarget=null})}
}
