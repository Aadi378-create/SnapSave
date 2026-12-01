"""Bounded JSON discovery from a private local SearXNG instance.

Search snippets are index excerpts, never current retailer price observations.
Only allowlisted retailer links are returned for the existing HTTP extractor.
"""
import ipaddress
import json
import os
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

import requests
from core.catalog_research import HOSTS, ResearchUnavailable, safe_url

DEFAULT_ENDPOINT='http://127.0.0.1:8088/search'
DOMAINS=('bigbasket.com','zepto.com','blinkit.com','swiggy.com')


def private_endpoint(value):
    try:
        if not isinstance(value,str) or any(ord(char)<33 for char in value) or '\\' in value:raise ValueError()
        url=urlsplit(value)
        local=ipaddress.ip_address(url.hostname).is_loopback
        valid=(url.scheme=='http' and local and url.port is not None and 1024<=url.port<=65535
               and url.path=='/search' and not url.query and not url.fragment
               and not url.username and not url.password)
    except (ValueError,TypeError):valid=False
    if not valid:raise ResearchUnavailable('SearXNG must use a numeric loopback HTTP endpoint on a dedicated port, ending in /search')
    return value


def search_query(product):
    if (not isinstance(product,str) or not 1<=len(product.strip())<=200
        or re.search(r'[@:/\\<>\r\n]|\d{10,}|(?<!\w)\d{6}(?!\w)',product)
        or any(sum(char.isdecimal() for char in match[0])>=10 for match in re.finditer(r'(?<!\w)[+]?\d[\d\s().-]{7,}\d(?!\w)',product))):
        raise ResearchUnavailable('Search accepts a short product name, without URLs or contact details')
    # Strip metasearch bang/category/operator syntax supplied in a grocery name.
    name=' '.join(re.findall(r'[\w]+(?:[.][0-9]+)?',product,flags=re.UNICODE))
    if not name:raise ResearchUnavailable('A product name is required for search')
    return name+' ('+' OR '.join('site:'+domain for domain in DOMAINS)+')'


def retailer_link(value):
    try:
        safe_url(value)
        parsed=urlsplit(value)
        store=next(store for store,hosts in HOSTS.items() if parsed.hostname in hosts)
        if store=='instamart' and not parsed.path.startswith('/instamart/'):
            return None # A restaurant/food result is not an Instamart product source.
        if len(parsed.path)<2:return None
        return store,value
    except (ResearchUnavailable,StopIteration,ValueError):return None


def plain_text(value,limit):
    if not isinstance(value,str):return ''
    return re.sub(r'<[^>]*>',' ',value[:limit*4]).strip()[:limit]


class SearxNGClient:
    def __init__(self,endpoint=None,deadline=None,max_queries=4,session=None):
        self.endpoint=private_endpoint(endpoint or os.getenv('SEARXNG_URL',DEFAULT_ENDPOINT))
        self.deadline=deadline if deadline is not None else time.monotonic()+20
        self.max_queries=max(1,min(6,int(max_queries)))
        self.requests=0;self.cache={};self.records=[];self.record_urls=set();self.diagnostics=[];self.unavailable=None
        self.session=session or requests.Session()
        self.session.trust_env=False # Never route local queries through environment proxies.
        self.session.headers.clear();self.session.cookies.clear()

    def close(self):self.session.close()

    def search(self,product):
        query=search_query(product)
        if query in self.cache:return self.cache[query]
        if self.unavailable:raise ResearchUnavailable(self.unavailable)
        remaining=self.deadline-time.monotonic()
        if remaining<=0 or self.requests>=self.max_queries:
            raise ResearchUnavailable('Search discovery time/query budget exhausted')
        self.requests+=1
        self.session.cookies.clear()
        request_deadline=min(self.deadline,time.monotonic()+6)
        try:
            # No postcode, address, identity, order ID, cookies or browser session is sent.
            with self.session.get(self.endpoint,params={'q':query,'format':'json','categories':'general','language':'en','safesearch':1,'pageno':1},
                    headers={'Accept':'application/json','User-Agent':'SnapSaveResearch/0.1'},
                    timeout=(min(2,remaining),min(5,remaining)),allow_redirects=False,stream=True) as response:
                if response.status_code!=200:
                    raise ResearchUnavailable(f'SearXNG HTTP {response.status_code}; no search data accepted')
                if 'application/json' not in response.headers.get('Content-Type','').lower():
                    raise ResearchUnavailable('SearXNG did not return JSON; enable its JSON search format')
                body=bytearray()
                for chunk in response.iter_content(16384):
                    if len(body)+len(chunk)>512000 or time.monotonic()>request_deadline:
                        raise ResearchUnavailable('Search response exceeded size/time budget')
                    body.extend(chunk)
                try:data=json.loads(body)
                except (ValueError,RecursionError):raise ResearchUnavailable('SearXNG returned invalid JSON') from None
                if not isinstance(data,dict) or not isinstance(data.get('results'),list):
                    raise ResearchUnavailable('SearXNG JSON is missing its results list')
        except requests.RequestException as error:
            # Never include exception URLs, server bodies, queries or secret-like data in errors.
            self.unavailable='Private SearXNG is unavailable ('+type(error).__name__+'); start the local search service'
            raise ResearchUnavailable(self.unavailable) from None
        except ResearchUnavailable as error:
            self.unavailable=str(error);raise
        stamp=datetime.now(timezone.utc).isoformat();rows=[];seen=set()
        for result in data['results'][:50]:
            if not isinstance(result,dict):continue
            link=retailer_link(result.get('url'))
            if not link or link[1] in seen:continue
            store,url=link;seen.add(url)
            record={'store':store,'source_url':url,'title':plain_text(result.get('title'),220),
                    'snippet':plain_text(result.get('content'),500),'retrieved_at':stamp,
                    'evidence_type':'search_index','price_verified':False,'index_age_known':False}
            rows.append(record)
            if len(rows)>=10:break
        for record in rows:
            if record['source_url'] not in self.record_urls:
                self.records.append(record);self.record_urls.add(record['source_url'])
        self.cache[query]=rows
        # Engines may fail independently, even when the aggregate endpoint returns HTTP 200.
        failures=data.get('unresponsive_engines',[])
        partial=isinstance(failures,list) and bool(failures)
        self.diagnostics.append({'store':'search','status':'discovered' if rows else 'no_retailer_results',
            'count':len(rows),'reason':('Search returned partial results; one or more upstream engines were unavailable' if partial else 'Search returned retailer links; snippets are not verified prices' if rows else 'Search returned no supported retailer links')})
        return rows
