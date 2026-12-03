"""Extract protobuf FileDescriptors embedded (base64) in muse.ai JS chunks.

Usage: python extract_protos.py <chunks_dir> <out_dir>
Writes <name>.desc (raw FileDescriptorProto) and <name> (readable .proto).
"""
import base64, glob, os, re, sys
from google.protobuf import descriptor_pb2 as d

T = {v: k[5:].lower() for k, v in d.FieldDescriptorProto.Type.items()}

def render(fd):
    out = [f'// Recovered from muse.ai web bundle. Do not edit.', 'syntax = "proto3";', f'package {fd.package};', '']
    for e in fd.enum_type:
        out += [f'enum {e.name} {{'] + [f'  {v.name} = {v.number};' for v in e.value] + ['}', '']
    for m in fd.message_type:
        out.append(f'message {m.name} {{')
        for e in m.enum_type:
            out += [f'  enum {e.name} {{'] + [f'    {v.name} = {v.number};' for v in e.value] + ['  }']
        oneofs = {}
        for f in m.field:
            if f.HasField('oneof_index') and not f.proto3_optional:
                oneofs.setdefault(f.oneof_index, []).append(f)
        for f in m.field:
            if f.HasField('oneof_index') and not f.proto3_optional:
                continue
            ty = f.type_name.split('.')[-1] if f.type_name else T[f.type]
            lab = 'repeated ' if f.label == 3 else ('optional ' if f.proto3_optional else '')
            out.append(f'  {lab}{ty} {f.name} = {f.number};')
        for i, fs in oneofs.items():
            out.append(f'  oneof {m.oneof_decl[i].name} {{')
            for f in fs:
                ty = f.type_name.split('.')[-1] if f.type_name else T[f.type]
                out.append(f'    {ty} {f.name} = {f.number};')
            out.append('  }')
        out += ['}', '']
    return '\n'.join(out)

def main(src, dst):
    os.makedirs(dst, exist_ok=True)
    seen = set()
    for fn in glob.glob(os.path.join(src, '*.js')):
        s = open(fn, encoding='utf-8', errors='replace').read()
        for m in re.finditer(r'"(Ch[A-Za-z0-9+/_-]{30,}?)"', s):
            b = m.group(1).replace('-', '+').replace('_', '/')
            try:
                raw = base64.b64decode(b + '=' * (-len(b) % 4))
                fd = d.FileDescriptorProto(); fd.ParseFromString(raw)
            except Exception:
                continue
            if not fd.name.endswith('.proto') or fd.name in seen:
                continue
            seen.add(fd.name)
            open(os.path.join(dst, fd.name + '.desc'), 'wb').write(raw)
            open(os.path.join(dst, fd.name), 'w').write(render(fd))
            print(fd.name, os.path.basename(fn))

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
