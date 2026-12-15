import json,unittest
from eyes.observation_parsing import parse_observation
from eyes.evidence import check_observation


def observation():
    absent={'status':'not_visible','value':None,'evidence_text':None}
    return {'product_name':absent.copy(),'net_quantity':absent.copy(),'ingredients':absent.copy(),
            'allergen_label_status':'not_visible','allergen_declarations':[], 'ingredient_mentions':[],
            'sugar':{'status':'not_visible','value_g':None,'basis':None,'evidence_text':None},
            'needs_additional_image':True,'requested_region':'표시사항'}

def parse(value):return parse_observation(json.dumps(value,ensure_ascii=False))


class ConservativeParsingTests(unittest.TestCase):
    def test_valid_observation_unchanged(self):
        original=observation();parsed,notes=parse(original)
        self.assertEqual(notes,[]);self.assertEqual(parsed['ingredients'],original['ingredients'])

    def test_unseen_declarations_are_discarded_not_promoted(self):
        o=observation();o['allergen_declarations']=[{'allergen':'우유','kind':'CONTAINS','evidence_text':'우유 함유'}]
        parsed,notes=parse(o);self.assertEqual(parsed['allergen_declarations'],[]);self.assertEqual(len(notes),1)
        self.assertEqual(check_observation(parsed,{'lines':[]},'test')['allergens'],[])

    def test_bad_component_does_not_remove_other_valid_component(self):
        o=observation();good={'ingredient_text':'탈지분유','source_kind':'ingredient_table','evidence_text':'탈지분유','percent':None}
        o['ingredient_mentions']=[good,{**good,'source_kind':'composition_statement','percent':None}]
        parsed,notes=parse(o);self.assertEqual(parsed['ingredient_mentions'],[good]);self.assertEqual(len(notes),1)

    def test_missing_confirmation_forces_follow_up_without_claims(self):
        o=observation();o.update(needs_additional_image=False,requested_region=None)
        parsed,notes=parse(o);self.assertTrue(parsed['needs_additional_image']);self.assertTrue(parsed['requested_region'])
        self.assertEqual(parsed['allergen_declarations'],[]);self.assertEqual(len(notes),2)

    def test_unreadable_sugar_value_is_never_repaired_to_number_or_null(self):
        o=observation();o['sugar']['value_g']=0
        with self.assertRaises(ValueError):parse(o)

    def test_invalid_visible_ingredient_core_is_not_fabricated(self):
        o=observation();o['ingredients']['status']='visible'
        with self.assertRaises(ValueError):parse(o)

    def test_unknown_fields_and_broken_json_still_fail(self):
        o=observation();o['unsupported']=True
        with self.assertRaises(ValueError):parse(o)
        with self.assertRaises(ValueError):parse_observation('{bad')

    def test_zero_percent_optional_claim_is_discarded(self):
        o=observation();o['ingredient_mentions']=[{'ingredient_text':'호두','source_kind':'composition_statement','evidence_text':'호두0%','percent':0}]
        parsed,notes=parse(o);self.assertEqual(parsed['ingredient_mentions'],[]);self.assertEqual(len(notes),1)

    def test_grouped_literal_allergens_split_without_changing_kind_or_quote(self):
        for delimiter in [',','，','·','/',';']:
            o=observation();o['allergen_label_status']='readable'
            entry={'allergen':f'밀{delimiter} 우유{delimiter} 대두{delimiter} 땅콩','kind':'MAY_CONTAIN','evidence_text':'밀, 우유, 대두, 땅콩 혼입가능'}
            o['allergen_declarations']=[entry]
            parsed,notes=parse(o)
            self.assertEqual([x['allergen'] for x in parsed['allergen_declarations']],['밀','우유','대두','땅콩'])
            self.assertTrue(all(x['kind']==entry['kind'] and x['evidence_text']==entry['evidence_text'] for x in parsed['allergen_declarations']))
            self.assertEqual(notes[0]['action'],'split_literal_allergen_list')

    def test_shellfish_parenthesis_and_official_aliases_are_not_split_internally(self):
        o=observation();o['allergen_label_status']='readable'
        o['allergen_declarations']=[{'allergen':'계란, 조개류(굴, 전복, 홍합 포함), 우유','kind':'CONTAINS','evidence_text':'계란, 조개류(굴, 전복, 홍합 포함), 우유 함유'}]
        parsed,_=parse(o)
        self.assertEqual([x['allergen'] for x in parsed['allergen_declarations']],['달걀','조개류','우유'])

    def test_unknown_or_malformed_list_is_not_partially_repaired(self):
        for value in ['우유, 우우, 밀','우유, 다른성분','우유,','우유, 조개류(미상)','우유(대두, 밀','우유·달갈','우유와 대두']:
            o=observation();o['allergen_label_status']='readable'
            entry={'allergen':value,'kind':'CONTAINS','evidence_text':'우유, 밀 함유'}
            o['allergen_declarations']=[entry]
            parsed,notes=parse(o)
            self.assertEqual(parsed['allergen_declarations'],[entry]);self.assertEqual(notes,[])

    def test_split_items_still_need_literal_ocr_evidence(self):
        o=observation();o['allergen_label_status']='readable'
        o['allergen_declarations']=[{'allergen':'우유, 땅콩','kind':'CONTAINS','evidence_text':'우유, 땅콩 함유'}]
        parsed,_=parse(o)
        line={'id':'test','text':'우유 함유','confidence':.99,'polygon':[[0,0],[200,0],[200,30],[0,30]]}
        verified=check_observation(parsed,{'lines':[line]},'test')
        self.assertEqual(verified['allergens'],[{'allergen':'우유','kind':'CONTAINS'}])

    def test_split_negative_quote_cannot_create_positive_claims(self):
        o=observation();o['allergen_label_status']='readable'
        o['allergen_declarations']=[{'allergen':'우유, 땅콩','kind':'CONTAINS','evidence_text':'우유, 땅콩 함유하지 않음'}]
        parsed,_=parse(o)
        line={'id':'test','text':'우유, 땅콩 함유하지 않음','confidence':.99,'polygon':[[0,0],[400,0],[400,30],[0,30]]}
        self.assertEqual(check_observation(parsed,{'lines':[line]},'test')['allergens'],[])


if __name__=='__main__':unittest.main()
