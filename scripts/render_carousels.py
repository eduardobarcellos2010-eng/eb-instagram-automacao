from __future__ import annotations
import os, subprocess, tempfile, shutil
from pathlib import Path
from urllib.parse import quote
from PIL import Image
ROOT = Path(__file__).resolve().parents[1]
CHROME = os.environ.get('CHROME_BIN', r'C:\Program Files\Google\Chrome\Application\chrome.exe')
CAROUSELS = {6: ('roteiro-06-voce-nao-precisa-aprender-milhas', 6), 7: ('roteiro-07-milhas-nao-sao-produto', 6), 8: ('roteiro-08-problema-nao-e-emitir', 6)}
def main():
    import argparse
    parser=argparse.ArgumentParser(description='Render approved carousel HTML to Instagram PNG slides.')
    parser.add_argument('ids', nargs='*', type=int, default=[6,7,8])
    args=parser.parse_args()
    for pid in args.ids:
        folder, count=CAROUSELS[pid]
        html=(ROOT/'dashboard'/'carrosseis'/folder/'index.html').resolve()
        dest=ROOT/'dashboard'/'instagram-assets'/folder
        dest.mkdir(parents=True, exist_ok=True)
        for n in range(1,count+1):
            target=dest/f'slide-{n:02d}.png'
            url=html.as_uri()+f'?export={n}'
            with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as tmp: tmp_path=Path(tmp.name)
            try:
                subprocess.run([CHROME,'--headless=new','--disable-gpu','--hide-scrollbars','--force-device-scale-factor=1','--window-size=1080,1350','--virtual-time-budget=2000',f'--screenshot={tmp_path}',url],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45)
                with Image.open(tmp_path) as image:
                    image.load()
                    if image.size != (1080,1350): raise RuntimeError(f'{folder} slide {n}: got {image.size}, expected 1080x1350')
                    image.convert('RGB').save(target, format='PNG', optimize=True)
            finally:
                tmp_path.unlink(missing_ok=True)
            print(f'RENDERED {target.relative_to(ROOT)}')
if __name__=='__main__': main()
