"""Probe the private JSON endpoint; optionally run one permitted retailer research basket."""
import argparse
import json
import os
import sys
from settings import BASE_DIR # Load the existing .env without printing it.
from core.catalog_research import ResearchUnavailable
from core.searxng import SearxNGClient


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--query',default='Amul Taaza milk 1 L')
    parser.add_argument('--research',action='store_true',help='Also fetch discovered retailer pages through the existing robots-aware client')
    parser.add_argument('--postal-code',default='382421')
    args=parser.parse_args()
    if args.research:
        from core.autonomous_research import research
        previous=os.environ.get('ENABLE_SEARCH_DISCOVERY')
        os.environ['ENABLE_SEARCH_DISCOVERY']='true'
        try:result=research([{'item_id':'research-probe','name':args.query,'quantity':1}],args.postal_code)
        except ResearchUnavailable as error:print(json.dumps({'ready':False,'reason':str(error)}));return 2
        finally:
            if previous is None:os.environ.pop('ENABLE_SEARCH_DISCOVERY',None)
            else:os.environ['ENABLE_SEARCH_DISCOVERY']=previous
        links=bool(result.get('search_discovery'));candidates=any(item.get('candidates') for item in result.get('items',[]))
        print(json.dumps({'search_ready':links,'retailer_candidates_found':candidates,'prices_verified':False,'draft':result},indent=2,ensure_ascii=False))
        return 0 if links and candidates else 3 if links else 2
    client=None
    try:
        client=SearxNGClient()
        rows=client.search(args.query)
        print(json.dumps({'ready':bool(rows),'transport':'searxng_json','discovery':rows,'diagnostics':client.diagnostics,'prices_verified':False},indent=2,ensure_ascii=False))
        return 0 if rows else 2
    except ResearchUnavailable as error:
        print(json.dumps({'ready':False,'reason':str(error)},indent=2));return 2
    finally:
        if client is not None:client.close()

if __name__=='__main__':sys.exit(main())
