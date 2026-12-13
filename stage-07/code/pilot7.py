from pathlib import Path
import sys
sys.path.insert(0,'code')
S=Path('input')
pilot=(S/'pilot.py').read_text(encoding='utf8').replace("next(Path('.').glob('*3*.json'))","Path('input/fixture.json')").replace('andromeda_stage4','andromeda_stage7')
exec(compile(pilot.split("if __name__")[0],'input/pilot.py','exec'))
bench=(S/'bench.py').read_text(encoding='utf8').replace('from pilot import *','').replace('andromeda_stage4','andromeda_stage7')
exec(compile(bench.split('async def main():')[0],'input/bench.py','exec'))
async def suite():
 out=Path('raw/pilot');out.mkdir(exist_ok=True)
 for rep in range(1,4):
  for size,rate in [(100,20),(1000,20),(100,100)]:
   await run('A',size,rate,rep,60,300,out)
if __name__=='__main__':asyncio.run(suite())
