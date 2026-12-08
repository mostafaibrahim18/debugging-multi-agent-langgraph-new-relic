"""Initialize instrumentation before importing graph/LLM libraries."""
import argparse
from pathlib import Path
import os
from dotenv import load_dotenv


def main(mode):
    root = Path(__file__).resolve().parents[1]
    load_dotenv(root/'.env')
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', help='Explicitly permit paid LLM calls')
    parser.add_argument('--new-relic', action='store_true', help='Send live telemetry to New Relic')
    parser.add_argument('--limit', type=int, default=30)
    parser.add_argument('--tool-safety-limit', type=int, default=12)
    parser.add_argument('--fixed-tool-limit', type=int, default=2)
    parser.add_argument('--worker-recursion-limit', type=int, default=10)
    parser.add_argument('--max-llm-calls', type=int, default=24)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.new_relic and not args.live:
        parser.error('--new-relic requires --live; simulated telemetry must remain local')
    if args.live and not os.getenv('OPENAI_API_KEY'):
        parser.error('--live requires OPENAI_API_KEY (or provider-compatible key)')
    from src.monitoring import initialize
    nr, app = initialize(args.new_relic, root/'newrelic.ini')
    try:
        from src.config import Settings
        from src.experiment import run
        settings = Settings(model=os.getenv('LLM_MODEL','gpt-5.4-mini-2026-03-17'),
                            reasoning_effort=os.getenv('LLM_REASONING_EFFORT','none') or None,
                            tool_safety_limit=args.tool_safety_limit, fixed_tool_limit=args.fixed_tool_limit,
                            worker_recursion_limit=args.worker_recursion_limit, max_llm_calls=args.max_llm_calls)
        result = run(mode, args.output or root/'results'/f'{"live" if args.live else "offline"}_{mode}',
                     settings, args.live, args.limit, nr, app)
        print(f'{len(result)} {mode} requests completed ({"live" if args.live else "SIMULATED"}).')
    finally:
        if nr:
            nr.shutdown_agent(timeout=15)

