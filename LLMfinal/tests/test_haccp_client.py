import io,json,unittest,urllib.error
from unittest.mock import patch,MagicMock
from eyes.haccp_client import fetch_products,fetch_catalog_page,HaccpError,NoRedirect


class HaccpClientTests(unittest.TestCase):
    def test_category_pagination_is_bounded_and_uses_no_product_name(self):
        response=MagicMock();response.__enter__.return_value=io.BytesIO(b'{"body":{"items":[]}}')
        opener=MagicMock();opener.open.return_value=response
        with patch('eyes.haccp_client.load_haccp_api_key',return_value='fixture'),patch('eyes.haccp_client.urllib.request.build_opener',return_value=opener):fetch_catalog_page(product_kind='과자',page=3,rows=100)
        from urllib.parse import urlparse,parse_qs
        params=parse_qs(urlparse(opener.open.call_args.args[0].full_url).query)
        self.assertEqual(params['prdkind'],['과자']);self.assertEqual(params['pageNo'],['3']);self.assertEqual(params['numOfRows'],['100']);self.assertNotIn('prdlstNm',params)
        with patch('eyes.haccp_client.load_haccp_api_key') as key:
            for kwargs in [{'rows':101},{'page':0},{'product_kind':' '}]:
                with self.assertRaises(ValueError):fetch_catalog_page(**kwargs)
        key.assert_not_called()

    def test_key_is_url_encoded_once_and_never_returned_in_payload(self):
        body=json.dumps({'header':{'resultCode':'OK'},'body':{'items':[]},'unexpected_echo':'fixture+key/test'}).encode()
        response=MagicMock();response.__enter__.return_value=io.BytesIO(body)
        opener=MagicMock();opener.open.return_value=response
        with patch('eyes.haccp_client.load_haccp_api_key',return_value='fixture+key/test'),patch('eyes.haccp_client.urllib.request.build_opener',return_value=opener):result=fetch_products('꼬북칩',2)
        request=opener.open.call_args.args[0];self.assertIn('ServiceKey=fixture%2Bkey%2Ftest',request.full_url);self.assertNotIn('%252B',request.full_url);self.assertNotIn('fixture+key/test',json.dumps(result));self.assertEqual(opener.open.call_args.kwargs['timeout'],20)

    def test_http_errors_do_not_echo_the_keyed_url(self):
        opener=MagicMock();opener.open.side_effect=urllib.error.HTTPError('https://example.test/?ServiceKey=fixture-secret',403,'private key fixture-secret',None,None)
        with patch('eyes.haccp_client.load_haccp_api_key',return_value='fixture-secret'),patch('eyes.haccp_client.urllib.request.build_opener',return_value=opener):
            with self.assertRaises(HaccpError) as result:fetch_products('제품')
        self.assertIn('403',str(result.exception));self.assertNotIn('fixture-secret',str(result.exception))

    def test_bounds_and_redirects_stop_before_disclosing_key(self):
        with patch('eyes.haccp_client.load_haccp_api_key') as key:
            with self.assertRaises(ValueError):fetch_products('제품',21)
        key.assert_not_called()
        with self.assertRaises(HaccpError):NoRedirect().redirect_request(None,None,None,None,None,None)


if __name__=='__main__':unittest.main()
