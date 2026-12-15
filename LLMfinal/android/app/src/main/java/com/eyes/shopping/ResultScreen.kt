package com.eyes.shopping

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp
import org.json.JSONArray
import org.json.JSONObject

internal fun JSONObject.text(key:String):String=if(isNull(key))"" else optString(key,"")
internal fun JSONArray?.objects():List<JSONObject> = if(this==null)emptyList()else(0 until length()).mapNotNull{optJSONObject(it)}

@Composable fun ResultScreen(result:AnalysisResult,state:EyesState,vm:EyesViewModel,speech:SpeechController){
    var details by remember{mutableStateOf(false)}
    val raw=result.raw
    ScrollPage {
        Text(result.productName ?: if(result.candidates.isNotEmpty())"상품 후보를 확인해 주세요" else "상품 확인이 필요해요",
            Modifier.semantics{heading()},style=MaterialTheme.typography.headlineSmall)
        raw.text("net_quantity").takeIf{it.isNotBlank()}?.let{Text(it)}
        VlmSourceHighlight(result.vlmProcessing)
        if(raw.optBoolean("replay_mode"))Text("저장 분석 재생 · 실제 촬영 아님",style=MaterialTheme.typography.bodySmall)
        if(vm.waitingRequest) {
            Text("분석 결과를 기다리고 있어요.")
            Action("기존 분석 결과 확인",!state.busy,vm::recoverResult)
        }
        val lookup=raw.optJSONObject("catalog_lookup")?.text("status")
        if(lookup in listOf("not_found","identity_incomplete","ambiguous","conflict","unavailable"))Text(when(lookup){
            "not_found"->"상품 DB에 일치하는 상품이 없어요."
            "identity_incomplete"->"제품명이나 종류를 더 확인해야 해요."
            "ambiguous"->"비슷한 상품이 여러 개 있어요."
            "conflict"->"촬영한 표시와 DB 정보가 달라 연결을 보류했어요."
            else->"DB 연결이 어려워 촬영한 표시를 확인해요."
        })
        if(result.candidates.isNotEmpty()){
            SectionTitle("사진과 맞는 상품을 선택해 주세요")
            result.candidates.forEach{candidate->
                Column(Modifier.fillMaxWidth(),verticalArrangement=Arrangement.spacedBy(8.dp)) {
                        Text(candidate.name,style=MaterialTheme.typography.titleMedium)
                        listOf(candidate.quantity,candidate.manufacturer).filter{it.isNotBlank()}.joinToString(" / ").takeIf{it.isNotBlank()}?.let{Text(it)}
                        if(candidate.variantUnconfirmed)Text("맛·종류를 추가로 확인해 주세요.")
                        Action("${candidate.name} 선택",!state.busy && !vm.waitingRequest){speech.stop();vm.confirmProduct(candidate.id)}
                    HorizontalDivider(Modifier.padding(vertical=4.dp))
                }
            }
            if(result.canRefineFront)Secondary("정밀하게 다시 찾기",!state.busy && !vm.waitingRequest){speech.stop();vm.refineFront()}
            Secondary(if(result.frontCaptureRequested)"목록에 없어요 · 앞면 다시 촬영" else "목록에 없어요 · 표시 촬영",!state.busy && !vm.waitingRequest){speech.stop();vm.additionalPhoto()}
        }
        if(result.allergenResults.isNotEmpty()){
            SectionTitle("나의 알레르기 확인")
            result.allergenResults.forEach{value->
                Surface(color=if(value.decision=="CONTAINS")MaterialTheme.colorScheme.errorContainer else MaterialTheme.colorScheme.surfaceVariant,
                    modifier=Modifier.fillMaxWidth()){
                    Column(Modifier.padding(12.dp)){
                        Text(value.allergen,style=MaterialTheme.typography.titleMedium)
                        Text(value.label)
                    }
                }
            }
            if(result.allergenResults.any{it.decision in listOf("UNKNOWN","NOT_DECLARED_IN_READ_LABEL")})
                Text("미확인 성분은 포함 여부를 판단할 수 없으니 주의해 주세요.",style=MaterialTheme.typography.bodySmall)
        }
        raw.optJSONArray("avoid_results").objects().forEach{value->
            val name=value.text("ingredient").ifBlank{value.text("name")}
            if(name.isNotBlank())Text("$name: ${when(value.text("decision")){"FOUND","CONTAINS"->"포함 표시 확인";"NOT_FOUND_IN_READ_LABEL","NOT_DECLARED_IN_READ_LABEL"->"읽은 표시에서 확인되지 않음";else->"정보 부족"}}")
        }
        raw.optJSONObject("sugar_comparison")?.let{value->
            SectionTitle("당류 기준 확인")
            val amount=value.text("source_value_g");val basis=value.text("source_basis")
            if(amount.isNotBlank())Text("표시 당류 ${amount}g / $basis")
            Text(when(value.text("decision")){
                "WITHIN_LIMIT"->"100g당 ${value.text("value_g_per_100g")}g · 설정한 ${value.text("limit_g_per_100g")}g 이하"
                "EXCEEDS_LIMIT"->"100g당 ${value.text("value_g_per_100g")}g · 설정한 ${value.text("limit_g_per_100g")}g 초과"
                else->if(value.text("reason")=="volume_basis")"부피 표시여서 100g 기준으로 비교하지 않았어요." else "비교할 당류 수치나 중량 기준을 확인하지 못했어요."
            })
        }
        if(result.needsAdditionalImage){
            Text(result.nextCaptureInstruction)
        }
        Row(horizontalArrangement=Arrangement.spacedBy(8.dp)){
            Button(onClick={speech.speak(result.speech,force=true)},shape=RectangleShape,modifier=Modifier.weight(1f).heightIn(min=52.dp)){Text("안내 듣기")}
            OutlinedButton(onClick=speech::stop,shape=RectangleShape,modifier=Modifier.weight(1f).heightIn(min=52.dp)){Text("음성 중지")}
        }
        if(!speech.isReady)Text(speech.availability,style=MaterialTheme.typography.bodySmall)
        if(result.candidates.isEmpty())Secondary(if(result.frontCaptureRequested)"상품 앞면 다시 촬영" else "표시정보 추가 촬영",!state.busy && !vm.waitingRequest){speech.stop();vm.additionalPhoto()}
        Action("다른 상품 확인",!state.busy){speech.stop();vm.newProduct()}
        Secondary("프로필 변경",!state.busy && !vm.waitingRequest){speech.stop();vm.navigate(Screen.PROFILE)}
        TextButton(onClick={details=!details}){Text(if(details)"근거 닫기" else "확인 근거 보기")}
        if(details){
            result.vlmProcessing?.let { processing->
                SectionTitle("사진 분석 처리")
                processing.detailLines.forEach { Text(it,style=MaterialTheme.typography.bodySmall) }
            }
            raw.optJSONArray("catalog_sources").objects().forEach{source->
                Text("상품 DB 출처: ${source.text("name").ifBlank{"제공 자료"}}",style=MaterialTheme.typography.bodySmall)
                source.text("retrieved_at").takeIf{it.isNotBlank()}?.let{Text("조회일 ${it.take(10)}",style=MaterialTheme.typography.bodySmall)}
            }
            val evidence=raw.optJSONArray("evidence").objects()
            if(evidence.isEmpty())Text("근거 문구를 확인하지 못했어요.")
            evidence.forEach{value->
                Column(Modifier.fillMaxWidth(),verticalArrangement=Arrangement.spacedBy(6.dp)){
                        Text(if(raw.optBoolean("replay_mode"))when(value.text("status")){"OCR_SUPPORTED"->"저장 OCR 문구 대조";"CATALOG_SUPPORTED"->"저장 DB 문구";else->"저장 관측의 근거 미확인"} else when(value.text("status")){"OCR_SUPPORTED"->"촬영 표시 OCR 근거";"CATALOG_SUPPORTED"->"상품 DB 근거";"CONFLICT"->"표시 문맥 재확인 필요";else->"근거 미확인"},style=MaterialTheme.typography.titleSmall)
                        value.text("quote").takeIf{it.isNotBlank()}?.let{Text(it)}
                        value.optJSONObject("source")?.let{it.text("name").ifBlank{it.text("title")}}?.takeIf{it.isNotBlank()}?.let{Text(it,style=MaterialTheme.typography.bodySmall)}
                    HorizontalDivider(Modifier.padding(vertical=4.dp))
                }
            }
            raw.optJSONObject("product_details")?.text("ingredients")?.takeIf{it.isNotBlank()}?.let{SectionTitle(if(raw.optBoolean("replay_mode"))"저장된 원재료 표시 문구" else "원재료 표시");Text(it)}
        }
    }
}

@Composable internal fun VlmSourceHighlight(processing:VlmProcessing?) {
    if(processing==null)return
    Text(processing.title,style=MaterialTheme.typography.bodySmall)
}
