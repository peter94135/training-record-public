"""比照記帳管家（Claude 橘 #d97757 底、象牙白 #faf9f5 啞鈴）：Pillow 四倍尺寸繪製後縮小。開發依賴，不需 Node。"""
from pathlib import Path
from PIL import Image, ImageDraw
OUT=Path(__file__).resolve().parent.parent/'web'/'icons'
OUT.mkdir(parents=True,exist_ok=True)

def draw(size,scale=1,rounded=True):
    n=size*4;image=Image.new('RGBA',(n,n),(0,0,0,0));d=ImageDraw.Draw(image)
    d.rounded_rectangle((0,0,n-1,n-1),radius=int(n*.22) if rounded else 0,fill='#d97757')
    def rect(box,r=0.035):
        coords=[n*(.5+(v-.5)*scale) for v in box]
        d.rounded_rectangle(coords,radius=n*r*scale,fill='#faf9f5')
    rect((.21,.31,.31,.69));rect((.13,.39,.21,.61));rect((.69,.31,.79,.69));rect((.79,.39,.87,.61));rect((.29,.465,.71,.535))
    return image.resize((size,size),Image.Resampling.LANCZOS)

draw(192).save(OUT/'icon-192.png');draw(512).save(OUT/'icon-512.png')
draw(512,.75,False).save(OUT/'icon-maskable-512.png');draw(180,1,False).convert('RGB').save(OUT/'apple-touch-icon.png')
