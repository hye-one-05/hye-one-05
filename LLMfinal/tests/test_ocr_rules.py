"""Behavior checks for the OCR-only comparison extractor, using synthetic OCR."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from eyes.evidence import check_observation
from eyes.ocr_rules import extract_ocr_observation
from eyes.nutrition import compare_sugar
from eyes.personalization import Profile, describe


def row(text, y=0, x=0, width=500, confidence=.99, **extra):
    return {"id": f"{x}-{y}-{text}", "text": text, "confidence": confidence,
            "polygon": [[x, y], [x + width, y], [x + width, y + 24], [x, y + 24]], **extra}


def result(lines, **extra):
    ocr = {"lines": lines, **extra}
    observation = extract_ocr_observation(ocr)
    verified = check_observation(observation.model_dump(), ocr, "synthetic-development")
    return observation, verified, describe([verified], Profile(allergens=["우유", "땅콩", "밀", "대두"]))


class OcrRulesTests(unittest.TestCase):
    def test_empty_image_keeps_unknown_and_does_not_invent_zero(self):
        observation, verified, response = result([])
        self.assertIsNone(observation.sugar.value_g)
        self.assertEqual(verified["allergens"], [])
        self.assertTrue(all(r["decision"] == "UNKNOWN" for r in response["allergen_results"]))

    def test_contains_alias_and_precaution_stay_distinct(self):
        _, verified, _ = result([row("우유, 밀 함유"), row("땅콩을 사용한 제품과 같은 제조시설에서 제조", 80)])
        self.assertIn({"allergen": "우유", "kind": "CONTAINS"}, verified["allergens"])
        self.assertIn({"allergen": "밀", "kind": "CONTAINS"}, verified["allergens"])
        self.assertIn({"allergen": "땅콩", "kind": "MAY_CONTAIN"}, verified["allergens"])

    def test_split_list_uses_nearby_same_pass_marker(self):
        _, verified, _ = result([row("우유, 대두", 0), row("함유", 26)])
        self.assertEqual({r["allergen"] for r in verified["allergens"]}, {"우유", "대두"})

    def test_wrapped_long_precaution_list_preserves_exact_materials(self):
        observation, verified, _ = result([
            row("·밀, 달갈, 땅콩, 호두, 잣, 복숭", 0),
            row("아, 토마토, 메밀, 돼지고기, 쇠고", 26),
            row("기, 닭고기, 오칭어, 새우, 게, '고", 52),
            row("등어, 아황산류, 조개류 혼입가능", 78)])
        declarations = {(r.allergen, r.kind) for r in observation.allergen_declarations}
        self.assertIn(("땅콩", "MAY_CONTAIN"), declarations)
        self.assertIn(("밀", "MAY_CONTAIN"), declarations)
        self.assertNotIn(("달걀", "MAY_CONTAIN"), declarations)
        self.assertIn({"allergen": "땅콩", "kind": "MAY_CONTAIN"}, verified["allergens"])

    def test_long_list_does_not_cross_sections_prose_or_negation(self):
        for middle in ["원재료명: 설탕", "제품명: 다른과자", "우유 성분에 대한 설명", "함유하지 않습니다"]:
            with self.subTest(middle=middle):
                self.assertEqual(result([row("우유, 대두"), row(middle, 26), row("함유", 52)])[1]["allergens"], [])
        self.assertEqual(result([row("우유, 대두"), row("땅콩, 밀", 26),
                                 row("혼입 가능성이 없습니다", 52)])[1]["allergens"], [])

    def test_missing_separator_between_other_exact_list_names_keeps_literal_targets(self):
        for joined in ["호두 잣", "호두잣", "아황산류조개류"]:
            with self.subTest(joined=joined):
                _, verified, _ = result([row(f"·밀, 달갈, 땅콩, {joined},"),
                                         row("쇠고기 혼입가능·소비자기본법에 의한", 26)])
                facts={(r["allergen"],r["kind"]) for r in verified["allergens"]}
                self.assertIn(("밀","MAY_CONTAIN"),facts)
                self.assertIn(("땅콩","MAY_CONTAIN"),facts)
                self.assertNotIn(("달걀","MAY_CONTAIN"),facts)
                self.assertFalse(any(kind=="CONTAINS" for _,kind in facts))

    def test_joined_list_context_never_accepts_unknown_words_or_negative_marker(self):
        for other in ["호두잣설명", "우유추천", "달갈땅콩", "메밀이아님"]:
            _, verified, _ = result([row(f"밀, 땅콩, {other},"),row("혼입가능",26)])
            self.assertFalse(any(r["allergen"] in {"밀","땅콩"} for r in verified["allergens"]))
        _, verified, _ = result([row("밀, 땅콩, 호두잣,"),row("혼입 가능성이 없습니다",26)])
        self.assertEqual(verified["allergens"],[])

    def test_joined_list_context_cannot_bridge_columns_gaps_or_passes(self):
        for marker in [row("혼입가능",26,x=900),row("혼입가능",300),row("혼입가능",26,pass_id="other")]:
            self.assertEqual(result([row("밀, 땅콩, 호두잣,"),marker])[1]["allergens"],[])

    def test_wrapped_list_skips_unrelated_column_but_not_intervening_same_column(self):
        _, verified, _ = result([row("밀, 땅콩, 호두잣,"),row("영양정보",13,x=900),row("혼입가능",26)])
        self.assertTrue({"밀","땅콩"}<={r["allergen"] for r in verified["allergens"]})
        for middle in ["우유 섭취를 추천합니다", "원재료명: 설탕", "함유하지 않습니다"]:
            _, verified, _ = result([row("밀, 땅콩, 호두잣,"),row(middle,26),row("혼입가능",52)])
            self.assertFalse(any(r["allergen"] in {"밀","땅콩"} for r in verified["allergens"]))

    def test_fragmented_contains_row_cannot_join_following_precaution(self):
        _, verified, _ = result([row("우유,대두 함유",width=190)],detail_lines=[
            row("우유,",width=70,pass_id="detail"),row("대두",x=60,width=70,pass_id="detail"),
            row("함유",x=120,width=70,pass_id="detail"),row("밀, 땅콩,",50,width=250,pass_id="detail"),
            row("혼입가능",76,width=250,pass_id="detail")])
        facts={(r["allergen"],r["kind"]) for r in verified["allergens"]}
        self.assertTrue({("우유","CONTAINS"),("대두","CONTAINS")}<=facts)
        self.assertFalse({("우유","MAY_CONTAIN"),("대두","MAY_CONTAIN")}&facts)

    def test_long_list_cannot_bridge_columns_gaps_or_recognition_passes(self):
        for last in [row("밀, 땅콩 혼입가능", 78, x=900), row("밀, 땅콩 혼입가능", 300),
                     row("밀, 땅콩 혼입가능", 78, pass_id="detail")]:
            _, verified, _ = result([row("우유, 대두"), row("호두, 잣", 26), row("새우, 게", 52), last])
            self.assertFalse(any(x["allergen"] in {"우유", "대두"} for x in verified["allergens"]))

    def test_explicit_precaution_after_summary_heading_is_not_contains(self):
        observation, verified, _ = result([row("알레르기 성분"), row("우유, 땅콩", 40), row("혼입가능", 66)])
        self.assertEqual({(r.allergen,r.kind) for r in observation.allergen_declarations},
                         {("우유","MAY_CONTAIN"),("땅콩","MAY_CONTAIN")})
        self.assertTrue(all(r["kind"] == "MAY_CONTAIN" for r in verified["allergens"]))

    def test_negative_continuation_cancels_implicit_summary_claim(self):
        self.assertEqual(result([row("알레르기 성분"), row("우유, 땅콩", 40), row("함유하지 않습니다", 66)])[1]["allergens"], [])

    def test_other_material_typo_keeps_only_exact_materials_in_split_list(self):
        observation, verified, _ = result([row("우유, 달갈, 밀"), row("함유", 26)])
        self.assertEqual({r.allergen for r in observation.allergen_declarations}, {"우유", "밀"})
        self.assertEqual({r["allergen"] for r in verified["allergens"]}, {"우유", "밀"})

    def test_requested_material_spelling_is_never_repaired(self):
        observation, verified, _ = result([row("우우, 밀"), row("함유", 26)])
        self.assertEqual({r.allergen for r in observation.allergen_declarations}, {"밀"})
        self.assertEqual({r["allergen"] for r in verified["allergens"]}, {"밀"})

    def test_list_typo_tolerance_does_not_accept_arbitrary_prose(self):
        for text in ["우유 성분에 대한 설명", "우유, 단백질설명, 밀", "우유, 달갈, 밀을 사용하지 않습니다"]:
            observation, verified, _ = result([row(text), row("함유", 26)])
            self.assertEqual(observation.allergen_declarations, [])
            self.assertEqual(verified["allergens"], [])

    def test_no_joining_across_passes_columns_or_distant_rows(self):
        for lines in [
            [row("우유, 대두", pass_id="full"), row("함유", 26, pass_id="detail_0")],
            [row("우유, 대두", width=150), row("함유", 26, x=900, width=100)],
            [row("우유, 대두"), row("함유", 300)],
        ]:
            with self.subTest(lines=lines):
                self.assertEqual(result(lines)[1]["allergens"], [])

    def test_compound_ingredients_reuse_bounded_mapping(self):
        observation, verified, _ = result([row("원재료명", width=100), row("설탕, 시즈닝[탈지분유, 분리대두단백], 밀가루, 볶음땅콩분태", 40)])
        self.assertEqual({r["allergen"] for r in verified["allergens"]}, {"우유", "대두", "밀", "땅콩"})
        self.assertEqual(observation.ingredients.status, "visible")

    def test_literal_whole_egg_ingredient_has_source_and_keeps_boundaries(self):
        _, verified, _ = result([row('원재료명', width=100), row('설탕, 전란액, 식염', 40)])
        self.assertEqual([(x['allergen'], x['kind']) for x in verified['allergens']], [('달걀', 'CONTAINS')])
        source = next(x for x in verified['evidence'] if x.get('ingredient_text') == '전란액')
        self.assertIn('newsId=148759208', source['mapping_source'])
        for text in ['전란익', '전란', '전란액상상', '무전란액', '전란액 미사용', '전란액0%', '전란액 혼입가능']:
            self.assertEqual(result([row('원재료명', width=100), row(text, 40)])[1]['allergens'], [])
        self.assertEqual(result([row('제품명: 전란액맛 과자'), row('전란액', 40)])[1]['allergens'], [])
        self.assertEqual(result([row('원재료명', width=100), row('전란액', 40, confidence=.84)])[1]['allergens'], [])
        _, verified, _ = result([row('원재료명', width=100), row('설탕', 40), row('대두 함유', 80),
                                 row('전란액', 120), row('혼입가능', 146)])
        self.assertFalse(any(x['allergen'] == '달걀' for x in verified['allergens']))

    def test_wrapped_compound_ingredient_keeps_original_evidence_lines(self):
        _, verified, _ = result([row("원재료명", width=100), row("설탕, 시즈닝[탈지", 40),
                                 row("분유, 분리대두단백], 밀가루", 66)])
        self.assertEqual({r["allergen"] for r in verified["allergens"]}, {"우유", "대두", "밀"})
        milk = next(e for e in verified["evidence"] if e.get("value") == "우유" and e["status"] == "OCR_SUPPORTED")
        self.assertEqual(len(milk["lines"]), 2)

    def test_composition_ratio_split_across_rows_is_not_lost(self):
        _, verified, _ = result([row("원료구성", width=100), row("탈지분유", 40), row("17.5%, 귀리82.5%", 66)])
        fact = next(r for r in verified["allergens"] if r["allergen"] == "우유")
        self.assertEqual(fact["source_kind"], "composition_statement")
        self.assertEqual(fact["percent"], 17.5)

    def test_wrapped_ingredient_cannot_join_other_pass_column_or_negative_row(self):
        variants = [
            [row("탈지", 40), row("분유", 66, pass_id="detail")],
            [row("탈지", 40), row("분유", 66, x=900)],
            [row("탈지", 40), row("분유", 300)],
            [row("탈지", 40), row("미사용", 66), row("분유", 92)],
            [row("탈지", 40, partial_right=True), row("분유", 66)],
        ]
        for rows in variants:
            with self.subTest(rows=rows):
                self.assertFalse(any(r["allergen"] == "우유" for r in result([row("원재료명", width=100), *rows])[1]["allergens"]))

    def test_percentage_keeps_actual_source_and_never_guesses_zero(self):
        observation, verified, _ = result([row("원료구성", width=100), row("탈지분유17.5%, 귀리82.5%", 40)])
        self.assertEqual(observation.ingredient_mentions[0].percent, 17.5)
        self.assertEqual(verified["allergens"][0]["percent"], 17.5)
        for text in ["땅콩0%함유", "탈지분유0%", "탈지분유1,5%", "탈지분유125%"]:
            self.assertEqual(result([row("원재료명", width=100), row(text, 40)])[1]["allergens"], [])

    def test_negations_comparison_and_precaution_never_become_contains(self):
        for text in ["우유 미함유", "땅콩 혼입 가능성이 없습니다", "탈지분유17.5% 감소", "기존 제품 탈지분유17.5%"]:
            self.assertEqual(result([row("원료구성", width=100), row(text, 40)])[1]["allergens"], [])

    def test_marketing_names_and_missing_heading_do_not_supply_ingredients(self):
        _, verified, _ = result([row("제품명: 땅콩버터맛 과자"), row("탈지분유, 밀가루", 40)])
        self.assertEqual(verified["allergens"], [])

    def test_identity_only_low_confidence_and_partial_windows_not_ingredient_proof(self):
        for options in [{"identity_only": True}, {"confidence": .84}, {"partial_left": True}, {"partial_right": True}]:
            self.assertEqual(result([row("원재료명", width=100), row("탈지분유", 40, **options)])[1]["allergens"], [])

    def test_cocoa_butter_or_buckwheat_not_false_milk_or_wheat(self):
        _, verified, _ = result([row("원재료명", width=100), row("코코아버터, 식물성크림, 메밀가루", 40)])
        self.assertFalse(any(r["allergen"] in {"우유", "밀"} for r in verified["allergens"]))

    def test_sugar_needs_visible_number_unit_and_basis(self):
        observation, verified, _ = result([row("100g당"), row("당류 0g", 45)])
        self.assertEqual(observation.sugar.value_g, 0)
        self.assertEqual(verified["sugar"], {"value_g": 0, "basis": "100g당"})
        for text in ["당류 1,0g", "당류 10", "당류 1..0g"]:
            self.assertIsNone(result([row("100g당"), row(text, 45)])[1]["sugar"])
        self.assertIsNone(result([row("당류 10g")])[1]["sugar"])

    def test_sugar_row_split_and_serving_basis_preserved(self):
        _, verified, _ = result([row("1봉지(50 g)당"), row("당류", 50, width=90), row("10 g 10 %", 54, x=150, width=180)])
        self.assertEqual(verified["sugar"], {"value_g": 10, "basis": "1봉지(50 g)당"})

    def test_multiple_bases_and_conflicting_pass_values_abstain(self):
        self.assertIsNone(result([row("100g당 1봉지(50g)당"), row("당류 10g", 45)])[1]["sugar"])
        self.assertIsNone(result([row("100g당"), row("당류 1g", 45)], detail_lines=[row("100g당", pass_id="detail_0"), row("당류 7g", 45, pass_id="detail_0")])[1]["sugar"])

    def test_two_product_names_or_quantities_do_not_merge_allergens(self):
        for identities in [[row("제품명: 초코과자"), row("제품명: 딸기과자", 40)], [row("내용량 80g"), row("내용량 120g", 40)]]:
            observation, verified, _ = result([*identities, row("우유 함유", 90)])
            self.assertTrue(observation.identity_conflict)
            self.assertEqual(verified["allergens"], [])

    def test_flavor_specific_rows_are_not_unioned(self):
        observation, verified, _ = result([row("알레르기 성분"), row("초코맛: 우유, 대두 함유", 40), row("딸기맛: 우유, 밀 함유", 80)])
        self.assertTrue(observation.variant_ambiguous)
        self.assertEqual({r["allergen"] for r in verified["allergens"]}, {"우유"})

    def test_named_fields_keep_literal_evidence(self):
        observation, verified, _ = result([row("제품명: 테스트과자"), row("내용량: 80g", 40)])
        self.assertEqual(observation.product_name.value, "테스트과자")
        self.assertEqual(verified["values"]["net_quantity"], "80g")

    def test_product_name_stops_at_next_field_even_without_colon(self):
        observation, verified, _ = result([row('제품명시험그래놀라식품유형곡류가공품'),
                                         row('제품명: 시험그래놀라',40,pass_id='detail')])
        self.assertFalse(observation.identity_conflict)
        self.assertEqual(verified['values']['product_name'],'시험그래놀라')

    def test_separate_name_value_also_stops_at_next_field(self):
        observation, _, _ = result([row('제품명',width=100),row('시험과자 식품유형: 과자',26)])
        self.assertEqual(observation.product_name.value,'시험과자')

    def test_two_real_product_names_stay_conflicting_after_field_cleanup(self):
        observation, verified, _ = result([row('제품명초코과자식품유형과자'),
                                         row('제품명딸기과자식품유형과자',40),row('우유 함유',80)])
        self.assertTrue(observation.identity_conflict)
        self.assertEqual(verified['allergens'],[])

    def test_cut_detail_product_name_does_not_conflict_with_complete_name(self):
        observation, _, _ = result([row('제품명: 시험그래놀라'),
                                    row('제품명',40,width=100,pass_id='detail'),
                                    row('시험그래',66,partial_right=True,pass_id='detail')])
        self.assertFalse(observation.identity_conflict)
        self.assertEqual(observation.product_name.value,'시험그래놀라')

    def test_cut_inline_product_name_and_quantity_do_not_supply_identity(self):
        for side in ['left','right','top','bottom']:
            for text in ['제품명: 시험과','내용량: 50g']:
                observation,_,_=result([row(text,**{'partial_'+side:True})])
                self.assertIsNone(observation.product_name.value)
                self.assertIsNone(observation.net_quantity.value)

    def test_warning_list_after_formal_contains_is_not_ingredient_membership(self):
        observation, verified, _ = result([row('원재료명',width=100),row('설탕, 탈지분유',40),
                                         row('우유 함유',80),row('·밀, 땅콩,',120),row('호두 혼입가능',146)])
        kinds={(x['allergen'],x['kind']) for x in verified['allergens']}
        self.assertIn(('밀','MAY_CONTAIN'),kinds)
        self.assertIn(('땅콩','MAY_CONTAIN'),kinds)
        self.assertNotIn(('땅콩','CONTAINS'),kinds)
        self.assertFalse(any(x['status']=='CONFLICT' and x.get('value') in {'땅콩','밀'} for x in verified['evidence']))

    def test_separate_name_header_with_colon_keeps_following_value(self):
        observation, verified, _ = result([row("제품명:", width=100), row("테스트과자", 26)])
        self.assertEqual(observation.product_name.value, "테스트과자")
        self.assertEqual(verified["values"]["product_name"], "테스트과자")

    def test_generic_field_labels_are_not_multiple_flavors(self):
        observation, verified, _ = result([row("원재료명: 우유 함유"), row("알레르기 주의: 땅콩 혼입가능", 50)])
        self.assertFalse(observation.variant_ambiguous)
        self.assertEqual({r["allergen"] for r in verified["allergens"]}, {"우유", "땅콩"})

    def test_malformed_basis_and_added_sugar_word_do_not_supply_total_sugar(self):
        for lines in [[row("1,00g당"), row("당류 10g", 45)],
                      [row("100g당"), row("무당류 0g", 45)],
                      [row("100g당"), row("첨가당류 10g", 45)]]:
            self.assertIsNone(result(lines)[1]["sugar"])

    def test_distant_same_row_number_cannot_supply_sugar_unit(self):
        _, verified, _ = result([row("100g당"), row("당류", 50, width=120), row("5g", 50, x=900, width=120)])
        self.assertIsNone(verified["sugar"])

    def test_distant_same_row_text_cannot_supply_product_name(self):
        observation, _, _ = result([row("제품명", width=120), row("다른칸의상품", x=900, width=120)])
        self.assertIsNone(observation.product_name.value)

    def test_right_aligned_basis_of_single_nutrition_panel_is_supported(self):
        lines = [row("영양정보", 0, x=0, width=100), row("1개(50g)당", 0, x=400, width=160),
                 row("나트륨 100mg", 50, x=0, width=160), row("탄수화물 20g", 50, x=180, width=160),
                 row("지방 10g", 50, x=360, width=160), row("당류 2.4g", 90, x=0, width=150)]
        self.assertEqual(result(lines)[1]["sugar"], {"value_g": 2.4, "basis": "1개(50g)당"})

    def test_competing_bases_of_single_nutrition_panel_abstain(self):
        lines = [row("영양정보", 0, x=0, width=100), row("100g당", 0, x=150, width=100),
                 row("1개(50g)당", 0, x=400, width=160), row("나트륨 100mg", 50, x=0, width=160),
                 row("탄수화물 20g", 50, x=180, width=160), row("지방 10g", 50, x=360, width=160),
                 row("당류 2.4g", 90, x=0, width=150)]
        self.assertIsNone(result(lines)[1]["sugar"])

    def test_middle_and_split_total_headers_connect_to_the_same_table(self):
        for header in [[row('총 내용량당', 48, width=100)],
                       [row('총', 48, width=20), row('내용량당', 48, x=20, width=80)]]:
            lines = [row('영양정보', 0, width=100), *header,
                     row('나트륨 100mg', 88, width=150), row('탄수화물 20g', 114, width=150),
                     row('당류 2.8g', 140, width=150)]
            self.assertEqual(result(lines)[1]['sugar'], {'value_g': 2.8, 'basis': '총 내용량당'})

    def test_total_energy_header_requires_a_connected_single_nutrition_table(self):
        lines = [row('영양정보', 0, width=100), row('총내용량 40g /165 kcal', 0, x=350, width=220),
                 row('나트륨 100mg', 45, width=160), row('탄수화물 20g', 45, x=180, width=160),
                 row('당류 1.9g', 45, x=380, width=160)]
        self.assertEqual(result(lines)[1]['sugar'], {'value_g': 1.9, 'basis': '총내용량 40g /165 kcal'})
        for invalid in [lines[1:], lines[:2] + lines[-1:],
                        [lines[0], row('총내용량 40g', 0, x=350, width=220), *lines[2:]],
                        [lines[0], row('총내용량 40g /165 kcal', 0, x=1200, width=220), *lines[2:]],
                        [*lines, row('100g당', 0, x=180, width=120)],
                        [*lines, row('100g', 0, x=180, width=120)],
                        [*lines, row('1회분', 0, x=180, width=120)],
                        [lines[0], row('총내용량 40g /165 kcal 100g', 0, x=350, width=220), *lines[2:]],
                        [lines[0], row('총내용량 40g /165 kcal 1회분', 0, x=350, width=220), *lines[2:]],
                        [lines[0], row('총내용량 40g /165 kcal 100g당', 0, x=350, width=220), *lines[2:]],
                        [lines[0], {**lines[1], 'partial_right': True}, *lines[2:]],
                        [lines[0], row('총내용량 -40g /165 kcal', 0, x=350, width=220), *lines[2:]],
                        [*lines[:-1], row('당류 1.9g 2% 4.5g 5%', 45, x=380, width=160)]]:
            self.assertIsNone(result(invalid)[1]['sugar'])

    def test_split_total_header_cannot_bridge_passes_columns_gaps_or_bad_units(self):
        tail = [row('나트륨 100mg', 88, width=150), row('탄수화물 20g', 114, width=150),
                row('당류 2.8g', 140, width=150)]
        for second in [row('내용량당', 48, x=900, width=80), row('내용량당', 300, width=80),
                       row('내용량당', 48, x=20, width=80, pass_id='other'),
                       row('내용량당', 48, x=20, width=80, confidence=.84)]:
            self.assertIsNone(result([row('영양정보', 0, width=100), row('총', 48, width=20), second, *tail])[1]['sugar'])
        self.assertIsNone(result([row('영양정보', width=100), row('100g당', x=180, width=100),
                                 *tail[:-1], row('당류2.88', 140, width=150)])[1]['sugar'])

    def test_connected_total_volume_basis_preserves_volume_and_never_normalizes_to_mass(self):
        lines = [row('영양정보', width=100), row('총내용량 250mL /165 kcal', x=350, width=220),
                 row('나트륨 100mg', 45, width=160), row('탄수화물 20g', 45, x=180, width=160),
                 row('당류 2.8g', 45, x=380, width=160)]
        sugar = result(lines)[1]['sugar']
        self.assertEqual(sugar, {'value_g': 2.8, 'basis': '총내용량 250mL /165 kcal'})
        comparison = compare_sugar(sugar, 5, '250mL')
        self.assertEqual(comparison['reason'], 'volume_basis')
        self.assertIsNone(comparison['value_g_per_100g'])

    def test_same_crop_name_decoration_does_not_discard_verified_label_facts(self):
        observation, verified, _ = result([row('제품명', width=100), row('오!그래놀라 오트 통넛츠', x=120, width=300),
                                         row('대두 함유', 100)], detail_lines=[
                                             row('제품명', width=100, pass_id='crop'),
                                             row('오그래놀라 오트통넛츠', x=120, width=300, pass_id='crop')])
        self.assertFalse(observation.identity_conflict)
        self.assertEqual(verified['allergens'], [{'allergen': '대두', 'kind': 'CONTAINS'}])

    def test_name_decoration_equivalence_is_local_and_retains_flavor_quantity_conflicts(self):
        original = [row('제품명', width=100), row('오!그래놀라 오트 통넛츠', x=120, width=300)]
        for changed in [row('오그래놀라 오트통넛츠', 0, x=1000, width=300, pass_id='crop'),
                        row('오그래놀라 초코통넛츠', 0, x=120, width=300, pass_id='crop'),
                        row('오그래놀라 오트 통넛츠 2', 0, x=120, width=300, pass_id='crop')]:
            heading = row('제품명', x=changed['polygon'][0][0]-120,
                          width=100, pass_id='crop')
            observation, verified, _ = result([*original, row('대두 함유', 100)], detail_lines=[heading, changed])
            self.assertTrue(observation.identity_conflict)
            self.assertEqual(verified['allergens'], [])
        observation, _, _ = result([*original, row('내용량 360g', 50), row('내용량 300g', 80)])
        self.assertTrue(observation.identity_conflict)

    def test_a_different_nutrition_table_cannot_supply_missing_basis(self):
        lines = [row("영양정보", 0, width=100), row("나트륨 100mg", 50, width=140),
                 row("탄수화물 20g", 90, width=140), row("당류 2g", 130, width=140),
                 row("영양정보", 0, x=900, width=100), row("100g당", 0, x=1050, width=100),
                 row("나트륨 100mg", 50, x=900, width=140), row("탄수화물 20g", 90, x=900, width=140)]
        self.assertIsNone(result(lines)[1]["sugar"])

    def test_missing_g_is_not_repaired_from_nutrition_context(self):
        lines = [row("영양정보", width=100), row("100g당", x=150, width=100),
                 row("나트륨 100mg", 50, width=160), row("탄수화물 20g", 90, width=160),
                 row("당류18", 130, width=120)]
        self.assertIsNone(result(lines)[1]["sugar"])

    def test_explicit_absence_is_not_a_candidate_under_allergen_heading(self):
        for text in ["우유 성분이 없습니다", "우유가 들어 있지 않습니다", "우유는 불검출", "우유 미사용"]:
            observation, verified, _ = result([row("알레르기 성분"), row(text, 40)])
            self.assertEqual(observation.allergen_declarations, [])
            self.assertEqual(verified["allergens"], [])

    def test_absence_words_do_not_make_composition_candidates(self):
        for text in ["탈지분유10% 불검출", "탈지분유10% 미사용", "탈지분유10% 포함되지 않습니다"]:
            observation, verified, _ = result([row("원료구성", width=100), row(text, 40)])
            self.assertEqual(observation.ingredient_mentions, [])
            self.assertEqual(verified["allergens"], [])


if __name__ == "__main__":
    unittest.main()
