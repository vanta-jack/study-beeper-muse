"""List the HTTP-over-Noise RPC route table from muse.ai JS chunks.

Usage: python grep_rpc_routes.py <chunks_dir>  -> prints JSON lines {method,httpMethod,path,...}
"""
import glob, json, os, re, sys

ROUTE = re.compile(r'\{method:"([a-z][a-z0-9._]*)",httpMethod:"([A-Z]+)",path:"([^"]*)"([^}]*)\}')

def main(src):
    seen = {}
    for fn in glob.glob(os.path.join(src, '*.js')):
        for m in ROUTE.finditer(open(fn, encoding='utf-8', errors='replace').read()):
            extra = dict(re.findall(r'(\w+):(?:"([^"]*)"|!0)', m.group(4)))
            r = {'method': m.group(1), 'httpMethod': m.group(2), 'path': m.group(3),
                 'service': extra.get('service') or 'daemon',
                 'noiseOnly': 'noiseOnly' in m.group(4), 'streamMode': extra.get('streamMode') or None}
            seen[r['method']] = r
    for k in sorted(seen):
        print(json.dumps(seen[k]))

if __name__ == '__main__':
    main(sys.argv[1])
