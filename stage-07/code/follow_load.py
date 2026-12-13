from pathlib import Path
src=Path('code/load7.py').read_text(encoding='utf8')
src=src.replace("Path('raw')/mode","Path('raw/retest')/mode").replace('exec(compile(t,','t=t.replace("[1,8,32]","[32]").replace("clients*100+rep","clients*100+rep+7000")\nexec(compile(t,')
exec(compile(src,'repeat32','exec'))