import argparse
import json
import math
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parents[1]


def summary(rows, rates, live):
    totals = {k:sum(r[k] for r in rows) for k in ('inputTokens','outputTokens','cachedInputTokens','totalTokens','toolCalls','mockToolCalls')}
    cost = ((totals['inputTokens']-totals['cachedInputTokens'])*rates['input_per_million']+
            totals['cachedInputTokens']*rates['cached_input_per_million']+
            totals['outputTokens']*rates['output_per_million'])/1_000_000
    return dict(requests=len(rows), **totals,
                tokensPerAgent={a:sum(r['tokensPerAgent'][a] for r in rows) for a in rows[0]['tokensPerAgent']},
                latencyMeanMs=statistics.mean(r['latencyMs'] for r in rows),
                latencyP95Ms=sorted(r['latencyMs'] for r in rows)[math.ceil(.95*len(rows))-1],
                recursionFailures=sum(r['recursionFailure'] for r in rows),
                emptyRetrievals=sum(r['emptyRetrieval'] for r in rows),
                groundingFailures=sum(r['groundingFailure'] for r in rows),
                errors=sum(bool(r['error']) for r in rows),
                estimatedCostUsd=cost if live else None,
                simulatedCostIllustrationUsd=cost if not live else None)


def compare(faulty, fixed, pricing=ROOT/'experiments/pricing.json'):
    dirs = [Path(faulty),Path(fixed)]
    metadata = [json.loads((d/'metadata.json').read_text()) for d in dirs]
    for key in ('backend','settings','manifestSha256','corpusSha256','datasetRevision','promptsSha256','codeSha256','requirementsSha256','endpointSha256','limit','newRelicEnabled','python'):
        if metadata[0][key] != metadata[1][key]:
            raise ValueError(f'Runs are not comparable: {key} differs')
    if [m['mode'] for m in metadata] != ['faulty','fixed']:
        raise ValueError('Expected faulty then fixed run')
    data = [json.loads((d/'results.json').read_text(encoding='utf-8')) for d in dirs]
    if [r['requestId'] for r in data[0]] != [r['requestId'] for r in data[1]]:
        raise ValueError('Request IDs/order differ')
    if any(len(rows)!=metadata[i]['limit'] or any(r['error'] or not r['usageComplete'] for r in rows) for i,rows in enumerate(data)):
        raise ValueError('Incomplete run or usage; cannot compare costs')
    rates = json.loads(Path(pricing).read_text())
    if rates['model'] != metadata[0]['settings']['model']:
        raise ValueError('Pricing model differs; provide a verified --pricing file')
    import hashlib
    if hashlib.sha256(rates['endpoint'].encode()).hexdigest() != metadata[0]['endpointSha256']:
        raise ValueError('Pricing endpoint differs; provide provider-specific verified --pricing')
    live = metadata[0]['backend']=='live'
    summaries = [summary(rows,rates,live) for rows in data]
    normal = [r['totalTokens'] for r in data[0] if r['scenario']=='normal']
    threshold = math.ceil(max(normal)*1.2) if normal else None
    return dict(measurement=metadata[0]['measurement'], pricing=rates,
                faulty=summaries[0], fixed=summaries[1],
                tokenReduction=summaries[0]['totalTokens']-summaries[1]['totalTokens'],
                alert=dict(threshold=threshold, derivation='ceil(1.2 * maximum normal-request tokens)',
                           baselineRunId=metadata[0]['runId'],
                           status='candidate_from_live_baseline' if live else 'SIMULATION_ONLY_DO_NOT_DEPLOY',
                           testedInNewRelic=False),
                pairedRequests=[dict(requestId=a['requestId'],scenario=a['scenario'],
                                     faultyTokens=a['totalTokens'],fixedTokens=b['totalTokens'],
                                     faultyToolCalls=a['mockToolCalls'],fixedToolCalls=b['mockToolCalls'])
                                for a,b in zip(*data)])


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('faulty',type=Path)
    parser.add_argument('fixed',type=Path)
    parser.add_argument('--output',type=Path,default=ROOT/'results/comparison.json')
    parser.add_argument('--pricing',type=Path,default=ROOT/'experiments/pricing.json')
    args=parser.parse_args()
    result=compare(args.faulty,args.fixed,args.pricing)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='pairedRequests'},indent=2))


if __name__=='__main__':
    main()
