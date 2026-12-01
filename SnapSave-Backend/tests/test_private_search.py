"""Private-search protocol, extraction and pricing-boundary regressions; no live search engine."""
import importlib.util
import json
import os
from pathlib import Path
import time

import pytest
import requests
from core.searxng import SearxNGClient,private_endpoint,search_query,retailer_link
from core.catalog_research import ResearchUnavailable,PublicCatalogClient
from core.autonomous_research import SearchCatalogClient,research
from core.order_research import research_basket
from tests.test_browser import browser,open_app
from tests.test_ai_concierge import ai_order
from api.ai_concierge import AI_CONCIERGE_PROVIDER as AI
import models

URL='https://www.bigbasket.com/pd/123/amul-taaza-milk-1-l/'
PRODUCT={'item_id':'product-one','name':'Amul Taaza milk 1 L','quantity':2}
HTML='<script type="application/ld+json">'+json.dumps({'@type':'Product','name':'Amul Taaza milk 1 L','sku':'123','offers':{'price':'61','priceCurrency':'INR','availability':'https://schema.org/InStock','url':URL}})+'</script>'

class Response:
    def __init__(self,payload=None,status=200,body=None,content_type='application/json'):
        self.status_code=status;self.headers={'Content-Type':content_type};self.encoding='utf-8'
        self.body=body if body is not None else json.dumps(payload).encode()
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def iter_content(self,size):
        for offset in range(0,len(self.body),size):yield self.body[offset:offset+size]

class Session(requests.Session):
    def __init__(self,response):
        super().__init__();self.response=response;self.calls=[];self.closed=False
    def get(self,url,**kwargs):
        self.calls.append((url,kwargs))
        if isinstance(self.response,Exception):raise self.response
        return self.response
    def close(self):self.closed=True;super().close()


def session(results=None,**kwargs):
    return Session(Response({'results':results if results is not None else [{'url':URL,'title':'Amul Taaza milk 1 L','content':'Old index price ₹999; not a current observation'}]},**kwargs))

@pytest.mark.parametrize('url',['http://169.254.169.254:8088/search','http://192.168.1.1:8088/search','https://untrusted.example/search','http://localhost:8088/search','http://user:secret@127.0.0.1:8088/search','http://127.0.0.1:8088/search?q=x','http://127.0.0.1:8088/search#x','http://127.0.0.1:8000/api/admin','file:///tmp/search','http://127.0.0.1:80/search'])
def test_search_endpoint_is_loopback_only(url):
    with pytest.raises(ResearchUnavailable):private_endpoint(url)
    assert private_endpoint('http://127.0.0.1:8088/search')


def test_json_protocol_limits_links_and_keeps_snippets_separate():
    transport=session([{'url':URL,'title':'<b>Amul</b>','content':'Price ₹999','price':999,'observed_at':'2099-01-01'},
        {'url':URL,'title':'Duplicate'}, {'url':'https://evil.example/redirect?url='+URL},
        {'url':'http://127.0.0.1/private'}, {'url':'https://www.swiggy.com/restaurants/milk'},
        {'url':'https://www.zepto.com/pn/milk/pvid/one','title':'Zepto milk 1 L'}])
    client=SearxNGClient(session=transport)
    rows=client.search('Amul Taaza milk 1 L')
    assert len(rows)==2 and {row['store'] for row in rows}=={'bigbasket','zepto'}
    assert all(row['price_verified'] is False and row['evidence_type']=='search_index' for row in rows)
    assert all('price' not in row and 'observed_at' not in row for row in rows)
    assert rows[0]['title']=='Amul' and rows[0]['snippet']=='Price ₹999'
    url,options=transport.calls[0]
    assert url=='http://127.0.0.1:8088/search'
    assert options['params']['format']=='json' and options['params']['categories']=='general'
    assert '382421' not in json.dumps(options) and 'Cookie' not in options['headers']
    assert transport.trust_env is False and options['allow_redirects'] is False and options['stream'] is True
    assert client.search('Amul Taaza milk 1 L')==rows and len(transport.calls)==1
    client.close();assert transport.closed

@pytest.mark.parametrize('product',['email@example.com','call 9876543210','https://example.com/milk','milk\nprivate','call 98765 43210','call +91 (98765)-43210','milk 382421','x'*201])
def test_search_does_not_transmit_contact_details_or_urls(product):
    transport=session();client=SearxNGClient(session=transport)
    with pytest.raises(ResearchUnavailable):client.search(product)
    assert not transport.calls
    query=search_query('milk !google ?images 1 L')
    assert '!google' not in query and '?images' not in query and 'site:bigbasket.com' in query

@pytest.mark.parametrize('response',[
    Response(status=403),Response(status=429),Response(status=302),
    Response(body=b'<html>challenge</html>',content_type='text/html'),
    Response(body=b'not json'),Response([]),Response({'results':'invalid'}),
    Response(body=b'x'*512001)
])
def test_invalid_denied_or_oversized_search_stops_without_retries(response):
    transport=Session(response);client=SearxNGClient(session=transport)
    with pytest.raises(ResearchUnavailable):client.search('milk 1 L')
    with pytest.raises(ResearchUnavailable):client.search('bread')
    assert len(transport.calls)==1


def test_search_connection_failure_is_sanitized_and_budget_is_shared():
    transport=Session(requests.Timeout('secret query and http://private.invalid'))
    client=SearxNGClient(session=transport)
    with pytest.raises(ResearchUnavailable,match='Timeout') as error:client.search('milk')
    assert 'secret query' not in str(error.value) and 'private.invalid' not in str(error.value)
    transport=session();client=SearxNGClient(session=transport,max_queries=2)
    client.search('milk');client.search('bread')
    with pytest.raises(ResearchUnavailable,match='budget'):client.search('rice')
    assert len(transport.calls)==2
    expired=SearxNGClient(session=transport,deadline=time.monotonic()-1)
    with pytest.raises(ResearchUnavailable,match='budget'):expired.search('milk')
    assert len(transport.calls)==2


def test_discovered_page_becomes_candidate_only_after_retailer_fetch(monkeypatch):
    monkeypatch.setattr('core.autonomous_research.sources',lambda:{'bigbasket':['https://www.bigbasket.com/pc/milk/']})
    transport=session();retailer=Session(Response(body=HTML.encode(),content_type='text/html'))
    client=SearchCatalogClient(search_session=transport,session=retailer)
    monkeypatch.setattr(client,'allowed',lambda *_:True)
    from core.catalog_research import RobotsPolicy
    client.policies['https://www.bigbasket.com']=RobotsPolicy('User-agent: *\nAllow: /')
    result=research_basket([PRODUCT],'382421',client)
    candidate=result['items'][0]['candidates'][0]
    assert retailer.calls[0][0]==URL and candidate['price']==61
    assert candidate['observed_at'] and candidate['location_context']['status']=='needs_location'
    assert result['verified'] is False and result['requires_human_review'] is True
    assert 'payable_total' not in result and 'delivery_fee' not in result
    assert candidate['price']!=999
    client.close()


def test_search_success_does_not_override_retailer_robots(monkeypatch):
    monkeypatch.setattr('core.autonomous_research.sources',lambda:{'bigbasket':['https://www.bigbasket.com/pc/milk/']})
    transport=session();retailer=Session(Response(body=b'User-agent: *\nDisallow: /',content_type='text/plain'))
    client=SearchCatalogClient(search_session=transport,session=retailer)
    result=research_basket([PRODUCT],'382421',client)
    assert not result['items'][0]['candidates']
    assert len(retailer.calls)==1 and retailer.calls[0][0].endswith('/robots.txt')
    assert client.search.records and all('price' not in r for r in client.search.records)
    client.close()


def test_hundred_items_share_four_search_queries_and_endpoint_failure_falls_back(monkeypatch):
    monkeypatch.setattr('core.autonomous_research.sources',lambda:{'bigbasket':['https://www.bigbasket.com/pc/milk/']})
    transport=session();client=SearchCatalogClient(search_session=transport)
    monkeypatch.setattr(client,'fetch',lambda *_:('<html>No evidence</html>',URL))
    items=[{**PRODUCT,'item_id':str(index),'name':'milk '+str(index)} for index in range(100)]
    result=research_basket(items,'382421',client)
    assert len(result['items'])==100 and len(transport.calls)==4
    assert len(client.search_diagnostics)==1
    assert not any(row['candidates'] for row in result['items'])
    client.close()
    failed=SearchCatalogClient(search_session=Session(Response(status=403)))
    assert failed.sources_for('milk')=={'bigbasket':['https://www.bigbasket.com/pc/milk/']}
    failed.close()


def test_automatic_order_keeps_search_snippets_out_of_payable_quote(db,ai_order,monkeypatch):
    monkeypatch.setenv('ENABLE_SEARCH_DISCOVERY','true')
    monkeypatch.setattr('core.autonomous_research.sources',lambda:{'bigbasket':['https://www.bigbasket.com/pc/milk/']})
    monkeypatch.setattr('core.searxng.requests.Session',lambda:session())
    def blocked(*_):raise ResearchUnavailable('HTTP 403; no catalogue data accepted')
    monkeypatch.setattr(SearchCatalogClient,'fetch',blocked)
    monkeypatch.setattr(AI,'research',staticmethod(research))
    AI.process_ticket(ai_order.id,db);db.refresh(ai_order)
    assert ai_order.status=='pending_review' and float(ai_order.final_price)==0
    draft=json.loads(ai_order.manual_prices)['research_draft']
    assert draft['search_discovery'] and all(not row['candidates'] for row in draft['items'])
    assert ai_order.assigned_worker_type=='HUMAN'
    assert db.query(models.Message).filter_by(order_id=ai_order.id,kind='quote').count()==0


def test_private_setup_is_pinned_loopback_only_and_idempotent(tmp_path):
    path=Path(__file__).resolve().parents[1]/'tools/private-search/prepare.py'
    spec=importlib.util.spec_from_file_location('private_search_setup',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    runtime=module.prepare(tmp_path/'runtime');secret=(runtime/'.env').read_text()
    assert len(secret.split('=',1)[1].strip())==64
    config=runtime/'config/settings.yml';config.write_text(config.read_text()+'\n# Custom setting\n')
    module.prepare(runtime)
    assert (runtime/'.env').read_text()==secret and '# Custom setting' in config.read_text()
    compose=json.loads((runtime/'compose.yaml').read_text())['services']['searxng']
    assert '@sha256:' in compose['image'] and compose['ports']==['127.0.0.1:8088:8080']
    assert compose['security_opt']==['no-new-privileges:true'] and 'json' in config.read_text()


def test_search_discovery_panel_is_labelled_and_text_safe(browser,client,actors,order,db):
    row=db.get(models.Order,order['id']);row.mode='HUMAN';row.manual_prices=json.dumps({'research_draft':{'autonomous_attempt':True,'items':[],'diagnostics':[],
        'search_discovery':[{'store':'bigbasket','source_url':URL,'title':'<img src=x onerror="window.searchInjected=true">','snippet':'Index excerpt ₹999'},
        {'store':'evil','source_url':'javascript:alert(1)','title':'Unsafe link'}]}});db.commit()
    page,errors=open_app(browser,client,actors['admin'],db,'admin.html')
    try:
        page.locator('.queue-card').first.click()
        panel=page.locator('#research-evidence-panel')
        page.wait_for_function("document.querySelector('#research-evidence-panel')?.textContent.includes('Search discovery')")
        assert 'prices unverified' in panel.inner_text()
        panel.locator('summary').click()
        assert 'Index excerpt ₹999' in panel.inner_text()
        assert panel.locator('a[href^="javascript:"]').count()==0 and panel.locator('img').count()==0
        assert page.get_by_role('button',name='Use this observed price').count()==0
        assert page.evaluate('window.searchInjected') is None and not errors
    finally:page.close()


def test_partial_search_engine_failures_are_visible():
    transport=Session(Response({'results':[],'unresponsive_engines':[['bing','CAPTCHA']]}))
    client=SearxNGClient(session=transport)
    assert client.search('milk')==[]
    assert 'upstream engines were unavailable' in client.diagnostics[0]['reason']


def test_different_pack_from_fresh_page_is_not_a_match(monkeypatch):
    monkeypatch.setattr('core.autonomous_research.sources',lambda:{'bigbasket':[URL]})
    client=SearchCatalogClient(search_session=session())
    monkeypatch.setattr(client,'fetch',lambda *_:(HTML.replace('milk 1 L','milk 500 ml'),URL))
    result=research_basket([PRODUCT],'382421',client)
    assert not result['items'][0]['candidates']
    client.close()


def test_record_urls_are_deduplicated_across_distinct_queries():
    client=SearxNGClient(session=session())
    assert client.search('milk') and client.search('Amul milk')
    assert client.requests==2 and len(client.records)==1


@pytest.mark.parametrize('has_candidates,exit_code',[(False,3),(True,0)])
def test_research_probe_distinguishes_links_from_extracted_candidates(monkeypatch,capsys,has_candidates,exit_code):
    import check_search
    monkeypatch.setattr('sys.argv',['check_search.py','--research'])
    monkeypatch.setattr('core.autonomous_research.research',lambda *_:{'search_discovery':[{'source_url':URL}],'verified':False,'items':[{'candidates':[{'price':61}] if has_candidates else []}]})
    previous=os.environ.get('ENABLE_SEARCH_DISCOVERY')
    assert check_search.main()==exit_code
    assert os.environ.get('ENABLE_SEARCH_DISCOVERY')==previous
    data=json.loads(capsys.readouterr().out)
    assert data['search_ready'] is True and data['retailer_candidates_found'] is has_candidates
    assert data['prices_verified'] is False
