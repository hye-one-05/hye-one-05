"""Generate a local provisional report from actual completed evaluation logs.

Authoring-only dependency: reportlab (available in bundled runtime).
No model calls, source downloads or credentials are used.
"""
from pathlib import Path
import csv
import json
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Image

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/reports'
OUT.mkdir(parents=True,exist_ok=True)
latest=json.loads((ROOT/'experiments/evaluation/latest.json').read_text(encoding='utf-8'))
RUN=ROOT/latest['directory']
summary=json.loads((RUN/'summary.json').read_text(encoding='utf-8'))
catalog=json.loads((ROOT/'data/manifests/catalog.json').read_text(encoding='utf-8'))
pdfmetrics.registerFont(TTFont('Malgun','C:/Windows/Fonts/malgun.ttf'))
pdfmetrics.registerFont(TTFont('MalgunBold','C:/Windows/Fonts/malgunbd.ttf'))
pdfmetrics.registerFontFamily('Malgun',normal='Malgun',bold='MalgunBold')
ink=colors.HexColor('#191c22');muted=colors.HexColor('#59616d');yellow=colors.HexColor('#ffc400')
styles={
 'title':ParagraphStyle('title',fontName='MalgunBold',fontSize=26,leading=36,textColor=ink,wordWrap='CJK',spaceAfter=16),
 'h1':ParagraphStyle('h1',fontName='MalgunBold',fontSize=17,leading=24,textColor=ink,spaceAfter=12,wordWrap='CJK'),
 'h2':ParagraphStyle('h2',fontName='MalgunBold',fontSize=12,leading=18,textColor=ink,spaceBefore=13,spaceAfter=7,wordWrap='CJK'),
 'body':ParagraphStyle('body',fontName='Malgun',fontSize=10,leading=16,textColor=ink,spaceAfter=9,wordWrap='CJK'),
 'small':ParagraphStyle('small',fontName='Malgun',fontSize=8.5,leading=13,textColor=muted,spaceAfter=7,wordWrap='CJK'),
 'cell':ParagraphStyle('cell',fontName='Malgun',fontSize=9,leading=14,textColor=ink,wordWrap='CJK'),
}
story=[]; md=[]
def para(text,style='body'):
 story.append(Paragraph(escape(text).replace('\n','<br/>'),styles[style]));md.append(text+'\n')
def heading(text):para(text,'h1');md[-1]='## '+text+'\n'
def table(rows,widths):
 converted=[[Paragraph(escape(str(c)),styles['cell']) for c in row] for row in rows]
 t=Table(converted,colWidths=widths,hAlign='LEFT',repeatRows=1)
 t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),yellow),('VALIGN',(0,0),(-1,-1),'TOP'),('LINEBELOW',(0,0),(-1,0),.8,ink),('LINEBELOW',(0,1),(-1,-1),.35,colors.HexColor('#d9dee5')),('TOPPADDING',(0,0),(-1,-1),8),('BOTTOMPADDING',(0,0),(-1,-1),8),('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8)]))
 story.extend([t,Spacer(1,12)])
 md.extend(['| '+' | '.join(map(str,row))+' |\n' for row in rows[:1]])
 md.append('| '+' | '.join('---' for _ in rows[0])+' |\n')
 md.extend(['| '+' | '.join(map(str,row))+' |\n' for row in rows[1:]])
def page():story.append(PageBreak())
def pct(v):return 'N/A' if v is None else f'{int(v*1000+.5)/10:.1f}%'

story.append(Image(str(ROOT/'assets/branding/eyes_logo_original.png'),width=145,height=72.5,hAlign='LEFT'))
story.append(Spacer(1,18))
para('EYES\n개인화 상품정보 음성 안내','title')
para('LLM 기말 프로젝트 | 20243671 권혜원\n로컬 구현·예비 실험 보고서 초안','small')
heading('1. 문제와 구현 목표')
para('EYES(Eyes for Your Everyday Shopping)는 시각장애인·저시력자가 상품 표시정보 중 자신에게 중요한 내용을 먼저 들을 수 있도록 돕는 VLM 기반 프로토타입이다. 가상 프로필의 알레르기, 기피 성분, 당류 확인 기준을 받아 사진에 보이는 정보와 비교하고, 부족한 항목은 미확인으로 남긴다.')
para('이번 구현은 새 모델 학습 대신 구조화 추출, 한국어 OCR, 근거 검사, 개인화 우선순위와 선택적 추가 입력을 한 흐름으로 연결했다. 사용자 조건인 7일·하루 최대 6시간·API 예산 1만원 이내를 기준으로 노트북 CPU와 외부 이미지 API를 사용했다. 학교 GPU 서버에는 접속하지 않았다.')
para('현재 검증 범위','h2')
para('실제 제조사 상품정보 화면을 입력한 로컬 데모와 비교 실험이다. 포장 뒷면 표시사진 부족으로 공식 화면 일부→전체 재확인 모의실험을 채택했다. 실제 포장 촬영 성능, 독립된 사람 검토 정답, 실제 시각장애인 사용성 및 섭취 안전은 검증하지 않았다.')
para('확인한 서비스 동작','h2')
para('사진 업로드·카메라 선택 입력, 프로필 선택, 구조화 결과와 OCR 영역 표시, 한국어 브라우저 음성 재생·중지, 추가 이미지 1장, 프로필 변경 시 추출 캐시 재사용, 다른 상품 병합 거부를 구현했다. PC와 모바일 뷰포트를 확인했으며 실제 안드로이드·TalkBack 점검은 남아 있다.')

page();heading('2. 처리 구조와 데이터')
table([['단계','구현과 판단 원칙'],['이미지·OCR','크기 제한, EXIF 회전, 최대 2048픽셀 정규화. PaddleOCR의 한국어 모바일 인식기로 원문·좌표 수집.'],['VLM 추출','Gemini 3.1 Flash-Lite, 온도 0, Pydantic JSON 스키마. 사용자 프로필·정답·상품 출처는 추출 입력에서 제외.'],['근거 검사','문구·OCR 영역 일치, 함유/제조시설 혼입/부정 문맥, 숫자·기준량·맛·용량 충돌 검사. 미확인 당류는 null.'],['개인화·재확인','알레르기 우선 규칙과 한국어 템플릿. 최초 1장+추가 1장 제한. 동일 상품 확인이 안 되면 병합 거부.']],[90,413])
para('데이터 구성','h2')
para('오리온 공식 페이지 12개 상품군의 실제 요약 화면(980×446)과 앞면 영역 crop(446×446)을 수집했다. 출처 URL, 수집 시각, 해시, 원본 HTML, 영역 좌표와 전사 참조값을 보존했다. 도우미가 화면을 시각 검토했지만 사용자 검수는 대기 중이며 human_gold=false이다.')
table([['분리','상품군'],['개발 4개','꼬북칩, 오징어땅콩, 치킨팝, 뉴룽지'],['평가 8개','포카칩, 썬, 스윙칩, 오!감자, 눈을 감자, 무뚝뚝감자칩, 도도한 나쵸, 땅콩강정']],[90,413])
para('동일 상품군의 맛·용량·전체·부분 이미지를 한 분리에 두었다. 꼬북칩은 이전 모델 시험에 사용되어 개발용으로 고정했다. 평가 8개 × 가상 프로필 3종(우유/땅콩/밀+당류 100g당 10g 기준) × 입력 2종으로 방법별 48건이다. 독립 상품은 8개다.')
para('모든 화면에서 당류와 혼입 주의문구는 확보하지 못했다. 이 두 항목의 수치·인식 성능은 N/A다. 전체 원재료 목록도 없으므로 화면에서 성분을 못 찾았다는 이유로 미함유를 확정하지 않는다. 제조사 원본의 재배포 권한은 미확인이며 로컬로 보존한다.','small')

page();heading('3. 비교 실험과 예비 결과')
para(f"실험 ID: {summary['run_id']}\n실험 설정·프롬프트·소스 스냅샷·192개 출력·수동 검토표를 보존했다.",'small')
para('B0는 프로필 없는 일반설명, B1은 가상 프로필을 직접 넣는 VLM, P1은 프로필과 분리한 OCR/VLM 근거 검사+규칙, P2는 P1에서 필요할 때 전체 화면을 추가한 방법이다. 단일 추출의 VLM은 동일하다. P2는 추가 정보 효과를 포함한다. B0는 본래 개인화를 수행하지 않으므로 개인화 지표에서 불리한 조건이다.')
rows=[['방법','판정 일치','중요정보 회수','정확한 확정','실패 출력']]
for name,m in summary['methods'].items():rows.append([name,pct(m['decision_accuracy']),pct(m['critical_recall']),pct(m['correct_decision_coverage']),m['failed_cases']])
table(rows,[60,100,120,120,103])
para('지표 해석','h2')
para('판정 일치율은 프로필 알레르기 상태가 전사 참조와 일치한 비율이다. 중요정보 회수는 상태 일치 및 발화의 관련 항목·불확실성 언급을 자동 검사한다. 정확한 확정 비율은 전체 판정 중 참조와 일치하는 비UNKNOWN 판정의 비율이다. 발화 전체를 사람이 검토한 지표가 아니다.')
para('P2는 부분 입력 24건 모두 동일상품 확인에 실패해 병합을 거부했다. 따라서 추가확인이 개선되지 않았고 판정 일치율이 P1보다 낮았다. 제품명 OCR 근거 누락·맛/용량 충돌이 후속 개선 대상이다. B1은 오류 출력 2건을 포함한다. 미확인 참조가 많고 독립 상품은 8개뿐이므로 일치율만으로 우수성을 주장하지 않는다. 수동 UCR/FRR은 미측정이다.')
para('비용과 실행 실패','h2')
b=summary['budget']
para(f"전체 로컬 장부의 유료단가 기반 누적 추정은 {b['estimated_krw']:.0f}원이며, 미정산 요청 예약은 {b['reserved_krw']:.0f}원이다. 실제 청구액이 아니다. 환산은 달러당 2,000원과 10% 여유의 공학적 가정이며 현재 환율이 아니다. 요청 전 100원을 예약하고 사용 토큰으로 정산하며, 예약 포함 8,000원을 넘으면 새 요청을 차단한다.")
para('외부 API 시간 초과가 발생해 이전 중단 로그를 보존했다. 최종 평가 실행기만 시간 초과에 1회 재시도하며 별도 예약을 기록했다. 재실패는 오류 출력으로 남기고 판정·중요정보 회수 점수에서 실패로 처리한다. 재실행은 성공 캐시를 재사용하므로 지연을 독립적인 반복 측정으로 해석할 수 없다.','small')

page();heading('4. 실패 분석, 재현과 남은 검증')
para('보류해야 하는 사례','h2')
para('포카칩(S005)은 한 화면의 알레르기 필드에 오리지널과 어니언의 서로 다른 목록이 있다. 단일 맛을 특정하지 않고 공통 함유 목록으로 합치지 않는다. 땅콩강정(S012)은 요약과 앞면의 용량·열량이 다르다. 앞면의 “땅콩 30% 함유”는 부분 입력에서도 보이는 positive 근거이므로 부분 입력 전체를 미확인으로 채점하지 않는다.')
para('로컬 검증과 재현','h2')
para('Windows Python 3.12.14 CPU 환경에서 정책·스키마·근거·프로필·API·예산 테스트 22개를 통과했다. PC 1280×900과 모바일 뷰포트 390×844에서 업로드, 재확인, 프로필 변경, 근거 영역, 음성 상태·중지, 키보드 조작을 확인했다. Android 실기기 음성 청취와 TalkBack은 미확인이다.')
para('현재 노트북은 start.cmd로 실행한다. 새 Windows 환경은 setup.ps1 → scripts/set_api_key.ps1 → start.cmd 순서다. 정확한 의존성은 requirements-lock.txt에 있다. 비교 실험은 .venv/Scripts/python.exe scripts/evaluate.py로 재실행하며 캐시 없는 호출은 예산을 사용한다. 원본 이미지의 재수집은 README와 수집 스크립트를 따른다.')
para('다음 검증','h2')
para('① 안드로이드·TalkBack ② 사용자 참조/출력 검수 ③ 개발자료에서 동일상품 확인 개선 후 새 자료로 검증 ④ 실제 포장 촬영 평가·녹화 ⑤ 정답 확정 후 재채점 ⑥ GitHub 공개 범위 확인·제출. 현재 평가값에 맞춰 규칙을 바꾸고 같은 값을 최종 성능으로 재사용하지 않는다.')
para('참고 자료','h2')
sources=[('Google Gemini 모델 문서','https://aistudio.google.com/docs/models/gemini-3.1-flash-lite'),('Google API 단가(입력/출력 100만 토큰당 $0.25/$1.50)','https://ai.google.dev/gemini-api/docs/pricing'),('PaddleOCR 텍스트 인식 문서','https://www.paddleocr.ai/latest/en/version3.x/module_usage/text_recognition.html'),('오리온 상품정보 예시(S001)',catalog[0]['source_url']),('오리온 맛별 예외(S005)',catalog[4]['source_url'])]
for title,url in sources:
 story.append(Paragraph(f'{escape(title)}<br/><link href="{escape(url)}" color="#2453a6">{escape(url)}</link>',styles['small']))
 md.append(f'- [{title}]({url})\n')
para('모든 상품 출처·전사·수집 해시는 data/manifests/catalog.json에, 상세 결과·수동 검토표는 experiments/evaluation/latest.json이 가리키는 실행 폴더에 있다.','small')

def footer(canvas,doc):
 canvas.setStrokeColor(yellow);canvas.setLineWidth(2);canvas.line(46,43,91,43)
 canvas.setFont('Malgun',8);canvas.setFillColor(muted)
 canvas.drawString(104,39,'EYES | 로컬 구현·예비 실험 보고서 초안')
 canvas.drawRightString(A4[0]-46,39,str(doc.page))
pdf=OUT/'EYES_로컬구현_예비보고서.pdf'
SimpleDocTemplate(str(pdf),pagesize=A4,rightMargin=46,leftMargin=46,topMargin=43,bottomMargin=60,title='EYES 로컬 구현·예비 실험 보고서',author='권혜원').build(story,onFirstPage=footer,onLaterPages=footer)
(OUT/'EYES_로컬구현_예비보고서.md').write_text('\n'.join(md),encoding='utf-8')
review=ROOT/'data/annotations/사용자_참조검수표.csv'
review.parent.mkdir(parents=True,exist_ok=True)
if not review.exists():
 with review.open('w',encoding='utf-8-sig',newline='') as f:
  writer=csv.writer(f);writer.writerow(['id','name','image_path','contains_reference','source_issue','reviewer','review_date','approved','correction'])
  for x in catalog:writer.writerow([x['id'],x['name'],x['image_path'],json.dumps(x['visible_reference']['allergens'],ensure_ascii=False),x.get('source_consistency_note',''),'','','',''])
print(json.dumps({'pdf':str(pdf),'evaluation':str(RUN),'pages_expected':4},ensure_ascii=False))
