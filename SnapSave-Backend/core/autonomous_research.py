"""Order-triggered public requests; blocked/unverified results explicitly need takeover."""
import time
import os
from threading import Lock
from core.catalog_research import PublicCatalogClient, ResearchUnavailable, sources
from core.order_research import research_basket

_blocked={}
_lock=Lock()

class AutonomousCatalogClient(PublicCatalogClient):
    def fetch(self,url,store):
        with _lock:
            previous=_blocked.get((store,url))
        if previous and time.monotonic()<previous[0]:
            raise ResearchUnavailable('Retailer temporarily unavailable; retry cooldown: '+previous[1])
        try:
            return super().fetch(url,store)
        except ResearchUnavailable as error:
            reason=str(error)
            if any(marker in reason for marker in ('HTTP 202','HTTP 403','HTTP 429','disallows')):
                with _lock:
                    if len(_blocked)>=256:_blocked.clear()
                    _blocked[(store,url)]=(time.monotonic()+90,reason)
            raise


class SearchCatalogClient(AutonomousCatalogClient):
    """Discover product URLs, then use the unchanged robots-aware retailer fetch."""
    def __init__(self,*args,search_session=None,**kwargs):
        super().__init__(*args,**kwargs)
        from core.searxng import SearxNGClient
        self.search=None;self.search_diagnostics=[]
        try:self.search=SearxNGClient(deadline=self.deadline,session=search_session)
        except ResearchUnavailable as error:
            self.search_diagnostics.append({'store':'search','status':'unavailable','reason':str(error)})

    def sources_for(self,query):
        fallback=sources()
        if self.search is None:return fallback
        try:records=self.search.search(query)
        except ResearchUnavailable as error:
            diagnostic={'store':'search','status':'unavailable','reason':str(error)}
            if diagnostic not in self.search_diagnostics:self.search_diagnostics.append(diagnostic)
            return fallback
        found={}
        for record in records:found.setdefault(record['store'],[]).append(record['source_url'])
        # Give indexed product pages priority; keep fixed sources when discovery finds none.
        return {store:list(dict.fromkeys(found.get(store,[])+urls))[:3] for store,urls in fallback.items()}

    def close(self):
        if self.search is not None:self.search.close()
        super().close()


def research(items,postal_code):
    # One client shares request/time budgets and page cache across all 100 items.
    client_type=SearchCatalogClient if os.getenv('ENABLE_SEARCH_DISCOVERY','false').lower()=='true' else AutonomousCatalogClient
    client=client_type(timeout=30,max_requests=12)
    try:
        draft=research_basket(items,postal_code,client)
    finally:
        client.close()
    if isinstance(client,SearchCatalogClient):
        draft['search_discovery']=list({record['source_url']:record for record in client.search.records}.values()) if client.search is not None else []
        draft['diagnostics']=client.search_diagnostics+(client.search.diagnostics if client.search is not None else [])+draft['diagnostics']
        draft.setdefault('warnings',[]).append('Search snippets may be stale. Only freshly fetched retailer markup can provide a price candidate; local stock and fees remain unverified.')
    # Repeated failed URLs affect many basket items; one source diagnostic suffices.
    unique={}
    for diagnostic in draft['diagnostics']:
        unique.setdefault((diagnostic.get('store'),diagnostic.get('url'),diagnostic.get('status')),diagnostic)
    draft['diagnostics']=list(unique.values())
    found=sum(bool(item['candidates']) for item in draft['items'])
    draft.update(autonomous_attempt=True, handover_reason=(
        'Automatic retailer requests returned no matching product evidence. See retailer diagnostics.' if not found else
        'Public prices found, but delivery postcode, stock, exact packs and checkout fees could not all be verified automatically.'
    ))
    return draft
