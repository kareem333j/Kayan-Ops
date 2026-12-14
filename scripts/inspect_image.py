from pathlib import Path
from PIL import Image
from io import BytesIO
import base64, sys
im=Image.open(sys.argv[1])
im.thumbnail((1500,1500))
buf=BytesIO()
im.convert('RGB').save(buf,format='JPEG',quality=78)
print(base64.b64encode(buf.getvalue()).decode())
