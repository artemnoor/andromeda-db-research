from pilot7 import *
folder=Path('raw/recheck')
folder.mkdir(exist_ok=True)
asyncio.run(run('A',1000,20,4,60,300,folder))