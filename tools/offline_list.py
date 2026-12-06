"""Write offline.json: the pictures, fonts and pages the app saves for offline play.
Voice clips are listed separately in voice/index.json. Run: python tools/offline_list.py ."""
import json, os, sys
root = sys.argv[1] if len(sys.argv) > 1 else '.'
files = ['icon-192.png', 'icon-512.png', 'icon-maskable-512.png', 'apple-touch-icon.png']
for d, ext in (('em', '.webp'), ('fonts', '.woff2'), ('fonts', '.css')):
    files += sorted(f'{d}/{f}' for f in os.listdir(os.path.join(root, d)) if f.endswith(ext))
files = [f for f in files if os.path.exists(os.path.join(root, f))]
json.dump({'files': files}, open(os.path.join(root, 'offline.json'), 'w'), indent=0)
print(len(files), 'files')
