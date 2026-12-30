"""Normalize legacy MixinExtras Maven identities in Ars Nouveau and Visuality.
Only dependency metadata changes. Every class, asset and recipe is preserved.
"""
import io,json,zipfile
from assemble import archive

def normalize_mixinextras(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        entries={name:z.read(name) for name in z.namelist() if not name.endswith('/')}
    name='META-INF/jarjar/metadata.json'
    metadata=json.loads(entries[name]);changed=0
    for dependency in metadata['jars']:
        identifier=dependency['identifier']
        if identifier=={'group':'com.github.llamalad7.mixinextras','artifact':'mixinextras-forge'}:
            identifier['group']='io.github.llamalad7';changed+=1
    if changed!=1:
        raise ValueError('Expected exactly one legacy MixinExtras identity')
    entries[name]=(json.dumps(metadata,indent=2)+'\n').encode()
    return archive(entries)
