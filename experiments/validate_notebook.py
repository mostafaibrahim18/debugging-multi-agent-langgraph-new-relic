"""Execute the tutorial with this interpreter and a temporary kernel spec."""
import json
import argparse
from pathlib import Path
import sys
import tempfile
import nbformat
from nbclient import NotebookClient
from jupyter_client import KernelManager
from jupyter_client.kernelspec import KernelSpecManager

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=ROOT/'results/native_integration/tutorial.executed.ipynb')
    args=parser.parse_args()
    if args.output.exists():
        parser.error('Output already exists; choose a new path to preserve the executed notebook')
    path=ROOT/'notebooks/tutorial.ipynb'
    notebook=nbformat.read(path,as_version=4)
    nbformat.validate(notebook)
    with tempfile.TemporaryDirectory() as temporary:
        kernel=Path(temporary)/'techqa'
        kernel.mkdir()
        (kernel/'kernel.json').write_text(json.dumps({
            'argv':[sys.executable,'-m','ipykernel_launcher','-f','{connection_file}'],
            'display_name':'TechQA local validation','language':'python'}),encoding='utf-8')
        manager=KernelManager(kernel_name='techqa',kernel_spec_manager=KernelSpecManager(kernel_dirs=[temporary]))
        try:
            NotebookClient(notebook,km=manager,timeout=60,resources={'metadata':{'path':str(ROOT)}}).execute()
        finally:
            if manager.has_kernel:
                manager.shutdown_kernel(now=True)
    output=args.output
    output.parent.mkdir(parents=True,exist_ok=True)
    nbformat.write(notebook,output)
    print(f'Executed {sum(c.cell_type=="code" for c in notebook.cells)} code cells: {output}')


if __name__=='__main__':
    main()
