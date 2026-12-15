package com.eyes.shopping

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.unit.dp
import org.json.JSONObject

@Composable fun AdminScreen(state:EyesState,vm:EyesViewModel){
    var query by remember{mutableStateOf(state.adminQuery)}
    var change by remember{mutableStateOf<JSONObject?>(null)}
    var note by remember{mutableStateOf("")}
    if(state.account?.role!="admin")return
    ScrollPage {
        Row(horizontalArrangement=Arrangement.spacedBy(8.dp)){
            listOf("overview" to "현황","products" to "상품 DB","members" to "회원").forEach{(tab,label)->
                FilterChip(selected=state.adminTab==tab,onClick={vm.loadAdmin(tab,1,"");query=""},enabled=!state.busy,
                    label={Text(label)},modifier=Modifier.heightIn(min=52.dp))
            }
        }
        val data=state.adminData
        if(state.adminTab=="overview"){
            SectionTitle("상품과 회원")
            Text("상품 ${data.optInt("products")}개 / 활성 ${data.optInt("active_products")}개")
            Text("회원 ${data.optInt("members")}명 / 이용 제한 ${data.optInt("disabled_members")}명")
            SectionTitle("분석 현황")
            val records=data.optJSONArray("analysis_totals").objects()
            if(records.isEmpty())Text("집계된 분석이 없어요.")
            records.forEach{item->
                Column(Modifier.fillMaxWidth(),verticalArrangement=Arrangement.spacedBy(8.dp)){
                        Text("${item.text("day")} / ${item.text("status")} / ${item.text("source")}")
                        Text("${item.optInt("count")}건 · 평균 ${"%.1f".format(item.optDouble("average_seconds",0.0))}초")
                    HorizontalDivider(Modifier.padding(vertical=4.dp))
                }
            }
            Text(data.text("analytics_scope"),style=MaterialTheme.typography.bodySmall)
            Secondary("새로고침",!state.busy){vm.loadAdmin("overview",1,"")}
        }else{
            OutlinedTextField(query,{query=it.take(100)},label={Text(if(state.adminTab=="products")"상품명·제조사 검색" else "회원 검색")},singleLine=true,modifier=Modifier.fillMaxWidth())
            Action("검색",!state.busy){vm.loadAdmin(state.adminTab,1,query)}
            Text("총 ${data.optInt("total")}개 / ${state.adminPage}페이지")
            data.optJSONArray("items").objects().forEach{item->
                val disabled=item.optBoolean("disabled",item.optInt("disabled",0)==1)
                Column(Modifier.fillMaxWidth(),verticalArrangement=Arrangement.spacedBy(8.dp)){
                        Text(item.text(if(state.adminTab=="products")"name" else "display_name"),style=MaterialTheme.typography.titleMedium)
                        Text(if(state.adminTab=="products")item.text("manufacturer").ifBlank{item.text("brand")}else"${item.text("username")} / ${item.text("role")}")
                        Text(if(disabled)"이용 제한" else "활성")
                        Secondary(if(disabled)"다시 활성화" else "이용 제한",!state.busy){change=item;note=item.text("admin_note")}
                    HorizontalDivider(Modifier.padding(vertical=4.dp))
                }
            }
            Row(horizontalArrangement=Arrangement.spacedBy(8.dp)){
                OutlinedButton(onClick={vm.loadAdmin(state.adminTab,state.adminPage-1)},shape=RectangleShape,enabled=!state.busy && state.adminPage>1,modifier=Modifier.weight(1f).heightIn(min=52.dp)){Text("이전")}
                OutlinedButton(onClick={vm.loadAdmin(state.adminTab,state.adminPage+1)},shape=RectangleShape,enabled=!state.busy && state.adminPage*data.optInt("page_size",4)<data.optInt("total"),modifier=Modifier.weight(1f).heightIn(min=52.dp)){Text("다음")}
            }
        }
    }
    change?.let{item->
        val disabled=item.optBoolean("disabled",item.optInt("disabled",0)==1)
        AlertDialog(onDismissRequest={change=null},title={Text(if(disabled)"활성화할까요?" else "이용을 제한할까요?")},
            text={Column(verticalArrangement=Arrangement.spacedBy(12.dp)){
                Text(item.text(if(state.adminTab=="products")"name" else "display_name"))
                if(state.adminTab=="products")OutlinedTextField(note,{note=it.take(500)},label={Text("관리 메모")})
            }},confirmButton={TextButton(onClick={vm.setAdminControl(item.text("id"),!disabled,note);change=null}){Text("변경")}},
            dismissButton={TextButton(onClick={change=null}){Text("취소")}})
    }
}
