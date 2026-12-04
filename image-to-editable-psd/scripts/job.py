"""File/state and read-only image QA for image-to-editable-psd. Never edits pixels."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import uuid

import numpy as np
from PIL import Image

SCHEMA_VERSION = 1


class JobError(ValueError):
    pass


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temp.replace(path)


def plan_hash(data):
    fields={key:data[key] for key in ['source','canvas','elements']}
    fields['assets']={key:{k:value.get(k) for k in ['path','sha256','width','height']} for key,value in data['assets'].items()}
    return hashlib.sha256(json.dumps(fields,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()


def _bounds(mask):
    ys, xs = np.nonzero(mask)
    return [int(xs.min()), int(ys.min()), int(xs.max() + 1), int(ys.max() + 1)] if len(xs) else None


def inspect_image(path):
    path = Path(path).resolve()
    with Image.open(path) as im:
        info = {'path': str(path), 'sha256': sha256(path), 'width': im.width,
                'height': im.height, 'mode': im.mode, 'iccPresent': bool(im.info.get('icc_profile')), 'alpha': None}
        if 'A' in im.getbands():
            alpha = np.asarray(im.getchannel('A'))
            info['alpha'] = {'nonzeroBounds': _bounds(alpha > 0), 'coreBounds': _bounds(alpha >= 250),
                             'transparentPixels': int((alpha == 0).sum()),
                             'partialPixels': int(((alpha > 0) & (alpha < 255)).sum()),
                             'opaquePixels': int((alpha == 255).sum())}
        return info


def _numbers(values, length):
    if not isinstance(values,(list,tuple)) or len(values) != length or any(isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(v) for v in values):
        raise JobError('invalid finite geometry')


def fit_transform(source_size, destination_box):
    _numbers(source_size, 2); _numbers(destination_box, 4)
    width, height = source_size
    left, top, right, bottom = destination_box
    if min(width, height, right - left, bottom - top) <= 0:
        raise JobError('empty geometry')
    return [(right-left)/width, 0, 0, (bottom-top)/height, left, top]


def transform_point(matrix, point):
    _numbers(matrix, 6); _numbers(point, 2)
    a, b, c, d, e, f = matrix
    if abs(a*d-b*c) < 1e-12:
        raise JobError('singular transform')
    x, y = point
    return a*x+c*y+e, b*x+d*y+f


def transform_bbox(matrix, box):
    _numbers(box, 4)
    l, t, r, b = box
    points = [transform_point(matrix, (x, y)) for x, y in [(l,t),(r,t),(r,b),(l,b)]]
    return [min(p[0] for p in points), min(p[1] for p in points),
            max(p[0] for p in points), max(p[1] for p in points)]


def next_version(path):
    path = Path(path)
    if not path.exists():
        return path
    for number in range(2, 100000):
        candidate = path.with_name(f'{path.stem}-v{number:02d}{path.suffix}')
        if not candidate.exists():
            return candidate
    raise JobError('too many versions')


def initialize(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    path = destination / 'job.json'
    if path.exists():
        raise JobError(f'job already exists; resume with validate/emit: {path}')
    if source.suffix.lower() not in {'.png', '.jpg', '.jpeg'}:
        raise JobError('input must be PNG/JPG')
    destination.mkdir(parents=True, exist_ok=True)
    for name in ['inputs', 'assets', 'stages', 'previews', 'qa']:
        (destination / name).mkdir(exist_ok=True)
    preserved = destination / 'inputs' / source.name
    if source != preserved:
        if preserved.exists() and sha256(preserved) != sha256(source):
            raise JobError('preserved input conflict')
        shutil.copy2(source, preserved)
    info = inspect_image(preserved)
    data = {'schemaVersion': SCHEMA_VERSION, 'jobId': uuid.uuid4().hex,
            'source': {'path': str(preserved), 'sha256': info['sha256'], 'originalPath': str(source)},
            'canvas': {'width': info['width'], 'height': info['height'], 'colorProfile': 'preserve-source', 'mode': info['mode']},
            'outputDirectory': str(destination), 'elements': [], 'assets': {}, 'stages': {}, 'errors': [],
            'limitations': [], 'operations': [], 'status': 'planned'}
    write_json(path, data)
    return path


def validate(data, verify_files=True):
    if data.get('schemaVersion') != SCHEMA_VERSION:
        raise JobError('unsupported schemaVersion')
    for key in ['jobId', 'source', 'canvas', 'elements', 'assets', 'stages', 'outputDirectory']:
        if key not in data:
            raise JobError(f'missing {key}')
    if verify_files:
        source = Path(data['source']['path'])
        if not source.is_file() or sha256(source) != data['source']['sha256']:
            raise JobError('source hash changed or source missing; create a new job')
        with Image.open(source) as image:
            if image.size != (data['canvas']['width'], data['canvas']['height']):
                raise JobError('canvas disagrees with source')
        if data.get('resumePsd'):
            resume=Path(data['resumePsd'])
            if not data.get('resumeHash') or not resume.is_file() or sha256(resume)!=data['resumeHash']:
                raise JobError('resume PSD changed or missing')
            verify_resume(data,resume)
    ids = set()
    for element in walk_elements(data['elements']):
        eid = element.get('id', '')
        if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]*', eid):
            raise JobError(f'invalid element id {eid!r}')
        if eid in ids:
            raise JobError(f'duplicate element id {eid}')
        ids.add(eid)
        if element.get('kind') not in {'group','text','solidColor','smartObject','pixel'}:
            raise JobError(f'unsupported layer kind: {eid}')
        required={'text':['text','font','bbox','color'],'solidColor':['geometry'],'group':['children']}.get(element['kind'],[])
        for key in required:
            if key not in element:
                raise JobError(f'missing {key}: {eid}')
        if 'bbox' in element:
            _numbers(element['bbox'], 4); l, t, r, b = element['bbox']
            if r <= l or b <= t:
                raise JobError(f'empty bbox: {eid}')
        if 'transform' in element:
            transform_point(element['transform'], [0, 0])
            if element['transform'][1] or element['transform'][2]:
                raise JobError('executor supports only axis-aligned transforms')
        if element.get('asset') and element['asset'] not in data['assets']:
            raise JobError(f'unknown asset: {element["asset"]}')
        if element.get('export'):
            export=Path(element['export'])
            if export.is_absolute() or '..' in export.parts or export.suffix.lower()!='.png':
                raise JobError(f'export must be a relative PNG inside the run directory: {eid}')
        if element.get('clipTo') and element['kind']=='group':
            raise JobError(f'group cannot be clipped; use vectorMask: {eid}')
        if element.get('outerMask') and (element['kind']!='smartObject' or not element.get('children')):
            raise JobError(f'outerMask requires smartObject children: {eid}')
        for mask in [element.get('mask', {}),element.get('outerMask', {})]:
            if mask.get('regions') and mask['regions'][0].get('mode') in {'subtract','intersect'} and not (mask.get('subject') or mask.get('all')):
                raise JobError(f'first mask operation requires an initial selection: {eid}')
        if element.get('vectorMask'):
            vector=element['vectorMask']
            if vector.get('points'):
                if len(vector['points'])<3:raise JobError(f'empty vector mask: {eid}')
                for point in vector['points']:_numbers(point,2)
            else:
                _numbers(vector.get('bbox',[]),4)
                l,t,r,b=vector['bbox']
                if r<=l or b<=t:raise JobError(f'empty vector mask: {eid}')
        if element['kind']=='solidColor':
            geometry=element['geometry']
            if geometry not in {'path','ellipse','rectangle'}:
                raise JobError(f'unsupported geometry: {eid}')
            if geometry=='path' and not (element.get('paths') or element.get('points')):
                raise JobError(f'empty path: {eid}')
            if geometry!='path' and 'bbox' not in element:
                raise JobError(f'missing bbox: {eid}')
    for element in walk_elements(data['elements']):
        for dependency in dependencies(element):
            if dependency and dependency not in ids:
                raise JobError(f'unknown element dependency: {dependency}')
    seen=set()
    parents={e['id']:parent for e,parent in elements_with_parents(data['elements'])}
    for element,parent in elements_with_parents(data['elements']):
        for dependency in dependencies(element):
            if dependency and dependency not in seen:
                raise JobError(f'dependency must be built first: {dependency}')
        if element.get('clipTo') and parents[element['clipTo']]!=parent:
            raise JobError(f'clipping base must have same parent: {element["id"]}')
        seen.add(element['id'])
    for asset in data['assets'].values():
        if len(asset.get('attempts',[]))>2:
            raise JobError('generated asset retry budget exceeded')
        if verify_files and asset.get('status') == 'ready':
            path = Path(asset['path'])
            if not path.is_file() or sha256(path) != asset['sha256']:
                raise JobError(f'asset changed or missing: {path}')
    return True


def dependencies(element):
    return [element.get('clipTo')]+[element.get(key,{}).get(field) for key in ['mask','outerMask'] for field in ['subject','intersectSubject']]


def walk_elements(elements, visible_only=False):
    """Composite children become embedded PSB layers, not parent PSD layers."""
    for element in elements:
        yield element
        if not (visible_only and element.get('kind') == 'smartObject'):
            yield from walk_elements(element.get('children', []), visible_only)


def elements_with_parents(elements, parent=None, visible_only=False):
    for element in elements:
        yield element,parent
        if not (visible_only and element.get('kind')=='smartObject'):
            yield from elements_with_parents(element.get('children',[]),element['id'],visible_only)


def start_attempt(data, asset_id, prompt):
    asset = data['assets'].setdefault(asset_id, {'status': 'pending', 'attempts': []})
    attempts = asset.setdefault('attempts', [])
    if len(attempts) >= 2:
        raise JobError(f'retry budget exhausted: {asset_id}')
    attempts.append({'number': len(attempts)+1, 'prompt': prompt, 'status': 'requested'})
    asset['status'] = 'generating'
    return attempts[-1]


def reconcile_elements(expected, live):
    by_id = {}
    for layer in live:
        match = re.match(r'^\[([^\]]+)\]', layer.get('name', ''))
        if match:
            by_id.setdefault(match.group(1), []).append(layer)
    result = {}
    for element,parent in elements_with_parents(expected, visible_only=True):
        layers = by_id.get(element['id'], [])
        status = 'missing' if not layers else 'conflict' if len(layers) > 1 else 'present'
        if status == 'present' and layers[0].get('kind') != element['kind']:
            status = 'wrong-type'
        if status == 'present':
            expected_parent=by_id.get(parent,[])
            parent_id=expected_parent[0]['id'] if len(expected_parent)==1 else None
            if layers[0].get('parent')!=parent_id or (parent and len(expected_parent)!=1):
                status='wrong-parent'
        result[element['id']] = {'status': status}
        if status in {'present', 'wrong-type','wrong-parent'}:
            result[element['id']]['layerId'] = layers[0]['id']
    return result


def prepare_run(job_path, resume=None):
    """Reserve an unused run directory; leave previous outputs intact."""
    path=Path(job_path).resolve(); data=read_json(path)
    data.pop('resumePsd',None);data.pop('resumeHash',None);data.pop('resumeArtifacts',None)
    validate(data)
    resume_info=None
    if resume:
        resume=Path(resume).resolve()
        resume_info=verify_resume(data,resume)
    root=Path(data['outputDirectory'])
    number=1
    while (root/f'run-v{number:02d}').exists():
        number+=1
    run=root/f'run-v{number:02d}'
    for folder in ['assets','previews','qa']:
        (run/folder).mkdir(parents=True,exist_ok=True)
    if resume:
        data['resumePsd']=str(resume)
        data['resumeHash']=resume_info['sha256']
        artifacts=resume_info.get('artifacts',[]);copied=[]
        for relative in embedded_exports(data['elements'], built=set(resume_info.get('smartObjects',[]))):
            matches=[a for a in artifacts if Path(a['path']).as_posix().endswith('/'+relative)]
            if not matches:continue  # Incomplete composites are rebuilt from the specification.
            artifact=matches[-1];source=Path(artifact['path'])
            if not source.is_file() or sha256(source)!=artifact['sha256']:
                raise JobError(f'resume exported asset changed: {source}')
            destination=run/relative;destination.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,destination)
            copied.append({'path':str(destination),'sha256':artifact['sha256'],'role':'asset','reusedFrom':str(source)})
        data['resumeArtifacts']=copied
    else:
        data.pop('resumePsd',None);data.pop('resumeHash',None)
    data['runDirectory']=str(run);data['psdOutput']=str(run/'editable.psd')
    write_json(path,data)
    return {'runDirectory':str(run),'psdOutput':data['psdOutput']}


def embedded_exports(elements, embedded=False, built=None):
    for e in elements:
        if embedded and e.get('export'):yield e['export']
        yield from embedded_exports(e.get('children',[]),embedded or (e['kind']=='smartObject' and (built is None or e['id'] in built)),built)


def verify_resume(data, psd):
    psd=Path(psd).resolve(); receipt=Path(str(psd)+'.job.json')
    if not psd.is_file() or psd.suffix.lower()!='.psd' or not receipt.is_file():
        raise JobError('unverified resume PSD; merge its generating stage first')
    record=read_json(receipt)
    expected={'jobId':data['jobId'],'sourceHash':data['source']['sha256'],'specHash':plan_hash(data)}
    if any(record.get(k)!=v for k,v in expected.items()):
        raise JobError('resume PSD belongs to a different job/source/specification')
    if record.get('sha256')!=sha256(psd):
        raise JobError('resume PSD changed since verification')
    return record


def seal_stage_psds(data, stage):
    """Call only after apply_stage_result validates a Photoshop result."""
    if not stage.get('specHash') or not stage.get('jobSnapshot'):
        return
    for output in stage.get('outputs',[]):
        path=Path(output['path'])
        if path.suffix.lower()=='.psd' and output.get('sha256'):
            layers={l['id']:l for l in stage.get('layers',[])}
            def retained(layer):
                visited=set()
                while layer:
                    if layer['id'] in visited or not re.match(r'^\[([a-zA-Z0-9_.-]+)\]',layer.get('name','')):return False
                    visited.add(layer['id'])
                    parent=layer.get('parent')
                    if parent is None:return True
                    layer=layers.get(parent)
                return False
            smart_objects=[m.group(1) for layer in layers.values() if layer.get('kind')=='smartObject' and retained(layer) and (m:=re.match(r'^\[([a-zA-Z0-9_.-]+)\]',layer.get('name','')))]
            write_json(str(path)+'.job.json',{'schemaVersion':1,'jobId':data['jobId'],'sourceHash':data['source']['sha256'],'specHash':stage['specHash'],'sha256':output['sha256'],'artifacts':[a for a in stage.get('outputs',[]) if a.get('role')=='asset'],'smartObjects':smart_objects})


def apply_stage_result(data, result):
    validate(data)
    if result.get('schemaVersion') != SCHEMA_VERSION or result.get('jobId') != data['jobId'] or result.get('sourceHash') != data['source']['sha256']:
        raise JobError('stage result belongs to a different job/source/schema')
    if result.get('specHash') and result['specHash']!=plan_hash(data):
        raise JobError('stage result belongs to an older element/asset specification')
    if result.get('jobSnapshot') and (not Path(result['jobSnapshot']).is_file() or sha256(result['jobSnapshot'])!=result.get('jobHash')):
        raise JobError('frozen job snapshot changed or missing')
    stage, status = result['stage'], result['status']
    if status not in {'complete', 'failed', 'partial'}:
        raise JobError('invalid stage status')
    if status == 'complete':
        if not all(result.get(k) for k in ['specHash','jobSnapshot','jobHash']):
            raise JobError('complete stage requires frozen specification evidence')
        if not result.get('outputs'):
            raise JobError('complete stage requires persisted output evidence')
    if result.get('jobSnapshot'):
        for output in result.get('outputs',[]):
            path = Path(output['path'])
            if not path.is_file() or not output.get('sha256') or sha256(path) != output['sha256']:
                raise JobError(f'output missing or hash mismatch: {path}')
    record = {k: v for k, v in result.items() if k not in {'schemaVersion', 'jobId', 'sourceHash'}}
    if data['stages'].get(stage) == record:
        return data
    if stage in data['stages']:
        data.setdefault('stageHistory',[]).append(data['stages'][stage])
    data['stages'][stage] = record
    if result.get('error'):
        data['errors'].append({'stage': stage, 'message': result['error']})
    if 'layers' in result:
        data['layerReconciliation'] = reconcile_elements(data['elements'], result['layers'])
    return data


def compare_pixels(original, rendered, mask):
    """Read-only comparison. Caller exports same-profile RGB and mask through Photoshop."""
    with Image.open(original) as im: a = np.asarray(im.convert('RGB'), dtype=np.int16)
    with Image.open(rendered) as im: b = np.asarray(im.convert('RGB'), dtype=np.int16)
    with Image.open(mask) as im: m = np.asarray(im.getchannel('A') if 'A' in im.getbands() else im.convert('L')) == 255
    if a.shape != b.shape or a.shape[:2] != m.shape:
        raise JobError('QA dimensions disagree')
    if not m.any():
        raise JobError('protection mask has no opaque core pixels')
    delta = np.abs(a-b)[m]
    return {'protectedPixels': int(m.sum()), 'differentPixels': int((delta.max(axis=1)>0).sum()),
            'maxChannelDifference': int(delta.max()), 'meanAbsoluteDifference': float(delta.mean())}


def emit_runner(job_path, output=None):
    job_path = Path(job_path).resolve(); data = read_json(job_path); validate(data)
    root = Path(data['outputDirectory']); stages = root/'stages'; stages.mkdir(exist_ok=True)
    snapshot=next_version(stages/'job-frozen.json')
    write_json(snapshot,data)
    result_path = stages/('result-'+snapshot.stem+'.json')
    output = Path(output).resolve() if output else next_version(stages/'run.psjs')
    if output.exists():
        raise JobError('runner destination already exists')
    template = Path(__file__).parent.parent/'photoshop'/'executor.psjs'
    config = {'jobPath': snapshot.as_posix(), 'resultPath': result_path.as_posix(), 'jobHash': sha256(snapshot),'specHash':plan_hash(data)}
    code=template.read_text(encoding='utf-8').replace('__CONFIG__', json.dumps(config))
    code=code.replace('__HASH_IMPLEMENTATION__',(template.parent/'sha256.js').read_text(encoding='utf-8'))
    output.write_text(code, encoding='utf-8')
    return {'script': str(output), 'result': str(result_path)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    p=subs.add_parser('init'); p.add_argument('inputs', nargs='+'); p.add_argument('--output', default='output/image-to-editable-psd')
    p=subs.add_parser('inspect'); p.add_argument('image')
    p=subs.add_parser('validate'); p.add_argument('job')
    p=subs.add_parser('emit'); p.add_argument('job'); p.add_argument('--output')
    p=subs.add_parser('prepare'); p.add_argument('job'); p.add_argument('--resume')
    p=subs.add_parser('merge'); p.add_argument('job'); p.add_argument('result')
    p=subs.add_parser('compare'); p.add_argument('original'); p.add_argument('rendered'); p.add_argument('mask')
    args=parser.parse_args()
    if args.command=='init': result={'jobs':[str(initialize(s,Path(args.output)/Path(s).stem)) for s in args.inputs]}
    elif args.command=='inspect': result=inspect_image(args.image)
    elif args.command=='validate': result={'valid':validate(read_json(args.job))}
    elif args.command=='emit': result=emit_runner(args.job,args.output)
    elif args.command=='prepare': result=prepare_run(args.job,args.resume)
    elif args.command=='compare': result=compare_pixels(args.original,args.rendered,args.mask)
    else:
        data=read_json(args.job); stage=read_json(args.result)
        # Photoshop seals outputs at execution time; the host independently verifies them.
        known={out['path']:out['sha256'] for record in [*data['stages'].values(),*data.get('stageHistory',[])] for out in record.get('outputs',[]) if out.get('sha256')}
        for output in stage.get('outputs',[]):
            if Path(output['path']).is_file():
                current=sha256(output['path'])
                expected=output.get('sha256')
                if stage.get('jobSnapshot') and not expected:raise JobError('output lacks execution-time hash')
                expected=expected or known.get(output['path'])
                if expected and current!=expected:raise JobError('previously verified output changed')
                output['sha256']=current
        apply_stage_result(data,stage);seal_stage_psds(data,stage); write_json(args.job,data); result={'merged':stage['stage'],'status':stage['status']}
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    try: main()
    except (JobError,OSError,KeyError) as error:
        raise SystemExit(f'ERROR: {error}')
