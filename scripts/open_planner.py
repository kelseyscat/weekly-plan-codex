import sys
import webbrowser
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'plugins/weekly-plan/server'))
from main import start_web,Store
info=start_web(Store())
print(info['url'])
webbrowser.open(info['url'])
