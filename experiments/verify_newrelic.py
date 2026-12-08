"""Read-only NerdGraph schema discovery. No alert or account mutations."""
import argparse
import json
import os
from pathlib import Path
import urllib.request
from dotenv import load_dotenv

ROOT=Path(__file__).resolve().parents[1]


def query_nrql(nrql):
    region=os.getenv('NEW_RELIC_REGION','US').upper()
    if region not in ('US','EU'):
        raise ValueError('NEW_RELIC_REGION must be US or EU')
    endpoint='https://api.eu.newrelic.com/graphql' if region=='EU' else 'https://api.newrelic.com/graphql'
    account=int(os.environ['NEW_RELIC_ACCOUNT_ID'])
    query='query($account: Int!, $nrql: Nrql!) { actor { account(id: $account) { nrql(query: $nrql) { results } } } }'
    body=json.dumps({'query':query,'variables':{'account':account,'nrql':nrql}}).encode()
    request=urllib.request.Request(endpoint,data=body,headers={
        'Content-Type':'application/json','API-Key':os.environ['NEW_RELIC_USER_KEY']})
    with urllib.request.urlopen(request,timeout=45) as response:
        result=json.load(response)
    if result.get('errors'):
        raise RuntimeError('NerdGraph rejected the query; check account access and query syntax')
    return result['data']['actor']['account']['nrql']['results']


def main():
    load_dotenv(ROOT/'.env')
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=ROOT/'results/live_schema.json')
    args=parser.parse_args()
    if not all(os.getenv(k) for k in ('NEW_RELIC_USER_KEY','NEW_RELIC_ACCOUNT_ID')):
        parser.error('Requires NEW_RELIC_USER_KEY and NEW_RELIC_ACCOUNT_ID')
    results=[]
    for query in (ROOT/'queries/discover_schema.nrql').read_text().splitlines():
        if query.strip():
            results.append({'query':query,'results':query_nrql(query)})
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps({'status':'live_query_executed_inspect_nonempty_keysets',
                                     'queries':results},indent=2),encoding='utf-8')
    print(f'Wrote schema discovery to {args.output}. Empty results do not verify instrumentation.')


if __name__=='__main__':
    main()
