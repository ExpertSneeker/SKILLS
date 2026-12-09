import copy
import importlib.util
import json
import base64
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

spec = importlib.util.spec_from_file_location('job', Path(__file__).with_name('job.py'))
job = importlib.util.module_from_spec(spec)
spec.loader.exec_module(job)


def sample(tmp_path):
    source = tmp_path / 'original.png'
    Image.new('RGB', (40, 30), (30, 60, 90)).save(source)
    path = job.initialize(source, tmp_path / 'out')
    return path, json.loads(path.read_text(encoding='utf-8'))


def frozen(data,tmp_path):
    path=tmp_path/'frozen.json';job.write_json(path,data)
    return dict(specHash=job.plan_hash(data),jobSnapshot=str(path),jobHash=job.sha256(path))


def receipt(data,psd):
    job.write_json(str(psd)+'.job.json',dict(schemaVersion=1,jobId=data['jobId'],sourceHash=data['source']['sha256'],specHash=job.plan_hash(data),sha256=job.sha256(psd)))


def test_initialization_copies_and_hashes_source_without_reusing_temp(tmp_path):
    path, data = sample(tmp_path)
    (tmp_path / 'original.png').unlink()
    job.validate(data)
    assert Path(data['source']['path']).is_file()
    assert data['canvas']['width'] == 40
    assert data['schemaVersion'] == 1


def test_source_change_blocks_resume(tmp_path):
    _, data = sample(tmp_path)
    Image.new('RGB', (40, 30), 'red').save(data['source']['path'])
    with pytest.raises(job.JobError, match='source hash'):
        job.validate(data)


def test_affine_mapping_uses_full_canvas_not_trimmed_alpha():
    matrix = job.fit_transform((1000, 800), [100, 200, 600, 600])
    assert job.transform_point(matrix, (0, 0)) == (100, 200)
    assert job.transform_point(matrix, (1000, 800)) == (600, 600)
    assert job.transform_bbox(matrix, [200, 100, 900, 750]) == [200, 250, 550, 575]


def test_rotated_bounds_include_all_corners():
    assert job.transform_bbox([0, 1, -1, 0, 50, 20], [10, 5, 30, 15]) == [35, 30, 45, 50]


def test_empty_or_singular_geometry_is_rejected():
    with pytest.raises(job.JobError):
        job.fit_transform((0, 80), [0, 0, 10, 10])
    with pytest.raises(job.JobError):
        job.transform_point([0, 0, 0, 0, 0, 0], [1, 2])


def test_alpha_reports_faint_fringe_separately_from_opaque_core(tmp_path):
    image = Image.new('RGBA', (20, 20), (0, 0, 0, 0))
    image.putpixel((0, 0), (255, 255, 255, 1))
    for y in range(5, 15):
        for x in range(4, 12):
            image.putpixel((x, y), (100, 100, 100, 255))
    path = tmp_path / 'alpha.png'
    image.save(path)
    actual = job.inspect_image(path)
    assert actual['alpha']['nonzeroBounds'] == [0, 0, 12, 15]
    assert actual['alpha']['coreBounds'] == [4, 5, 12, 15]
    assert actual['alpha']['transparentPixels'] == 319
    assert actual['alpha']['partialPixels'] == 1


def test_rgb_is_not_reported_as_a_transparent_cutout(tmp_path):
    path, data = sample(tmp_path)
    assert job.inspect_image(data['source']['path'])['alpha'] is None


def test_reconcile_uses_stable_id_and_type_not_stale_photoshop_id():
    expected = [{'id': 'copy.title', 'kind': 'text', 'layerId': 4}, {'id': 'photo.main', 'kind': 'smartObject'}]
    live = [{'id': 981, 'name': '[copy.title] Title', 'kind': 'text'}]
    actual = job.reconcile_elements(expected, live)
    assert actual['copy.title'] == {'status': 'present', 'layerId': 981}
    assert actual['photo.main']['status'] == 'missing'


def test_duplicate_semantic_id_is_a_conflict_not_success():
    live = [{'id': n, 'name': '[x] object', 'kind': 'text'} for n in [1, 2]]
    assert job.reconcile_elements([{'id': 'x', 'kind': 'text'}], live)['x']['status'] == 'conflict'


def test_wrong_layer_type_does_not_pass_editability():
    actual = job.reconcile_elements([{'id': 'copy.title', 'kind': 'text'}], [{'id': 1, 'name': '[copy.title] title', 'kind': 'pixel'}])
    assert actual['copy.title']['status'] == 'wrong-type'


def test_generated_asset_allows_only_initial_and_one_targeted_retry(tmp_path):
    _, data = sample(tmp_path)
    job.start_attempt(data, 'fill', 'Initial fill')
    job.start_attempt(data, 'fill', 'Correct edge mismatch')
    with pytest.raises(job.JobError, match='retry budget'):
        job.start_attempt(data, 'fill', 'Third try')


def test_missing_or_changed_saved_psd_does_not_mark_stage_done(tmp_path):
    _, data = sample(tmp_path)
    result = {'schemaVersion': 1, 'jobId': data['jobId'], 'sourceHash': data['source']['sha256'], 'stage': 'assembly', 'status': 'complete', 'outputs': [{'path': str(tmp_path / 'missing.psd'), 'sha256': '0' * 64}]}
    result.update(frozen(data,tmp_path))
    with pytest.raises(job.JobError, match='output'):
        job.apply_stage_result(data, result)
    assert data['stages'].get('assembly', {}).get('status') != 'complete'


def test_failed_stage_persists_errors_and_success_is_idempotent(tmp_path):
    _, data = sample(tmp_path)
    result = {'schemaVersion': 1, 'jobId': data['jobId'], 'sourceHash': data['source']['sha256'], 'stage': 'assembly', 'status': 'failed', 'error': 'Photoshop closed'}
    job.apply_stage_result(data, result)
    assert data['stages']['assembly']['status'] == 'failed'
    assert data['errors'][-1]['message'] == 'Photoshop closed'
    psd = tmp_path / 'result.psd'; psd.write_bytes(b'8BPS-test')
    result.update(status='complete', error=None, outputs=[{'path': str(psd), 'sha256': job.sha256(psd)}])
    result.update(frozen(data,tmp_path))
    job.apply_stage_result(data, result)
    once = copy.deepcopy(data)
    job.apply_stage_result(data, result)
    assert data == once


def test_next_version_never_overwrites_existing_outputs(tmp_path):
    path = tmp_path / 'result.psd'; path.write_bytes(b'old')
    second = job.next_version(path); second.write_bytes(b'new')
    assert second.name == 'result-v02.psd'
    assert job.next_version(path).name == 'result-v03.psd'
    assert path.read_bytes() == b'old'


def test_duplicate_element_or_invalid_box_is_rejected(tmp_path):
    _, data = sample(tmp_path)
    data['elements'] = [{'id': 'x', 'kind': 'smartObject', 'bbox': [0, 0, 10, 10]}] * 2
    with pytest.raises(job.JobError, match='duplicate'):
        job.validate(data)


def test_nested_duplicate_is_rejected_and_embedded_children_not_missing(tmp_path):
    _, data=sample(tmp_path)
    data['elements']=[{'id':'g','kind':'group','children':[{'id':'x','kind':'smartObject'},{'id':'x','kind':'smartObject'}]}]
    with pytest.raises(job.JobError,match='duplicate'):
        job.validate(data)
    expected=[{'id':'photo','kind':'smartObject','children':[{'id':'inner','kind':'smartObject'}]}]
    assert set(job.reconcile_elements(expected,[{'id':1,'name':'[photo] A','kind':'smartObject'}])) == {'photo'}


def test_prepare_run_versions_and_resume_requires_real_psd(tmp_path):
    path,data=sample(tmp_path)
    one=job.prepare_run(path)
    psd=Path(one['psdOutput']);psd.write_bytes(b'8BPS-preserved')
    receipt(data,psd)
    two=job.prepare_run(path,psd)
    assert one['runDirectory']!=two['runDirectory']
    assert job.read_json(path)['resumeHash']==job.sha256(psd)
    assert psd.read_bytes()==b'8BPS-preserved'


def test_unknown_clipping_base_and_unsupported_executor_rotation_rejected(tmp_path):
    _, data=sample(tmp_path)
    data['elements']=[{'id':'x','kind':'smartObject','clipTo':'missing'}]
    with pytest.raises(job.JobError,match='dependency'):
        job.validate(data)


def test_resume_hash_change_is_rejected(tmp_path):
    path,data=sample(tmp_path)
    psd=tmp_path/'checkpoint.psd';psd.write_bytes(b'8BPS-before')
    receipt(data,psd)
    job.prepare_run(path,psd)
    psd.write_bytes(b'8BPS-after')
    with pytest.raises(job.JobError,match='resume PSD'):
        job.validate(job.read_json(path))


def test_emitted_runner_uses_frozen_snapshot_and_unique_result(tmp_path):
    path,data=sample(tmp_path)
    one=job.emit_runner(path);two=job.emit_runner(path)
    data['limitations']=['Changed after emit'];job.write_json(path,data)
    script=Path(one['script']).read_text(encoding='utf-8')
    assert 'job-frozen.json' in script
    frozen=job.read_json(Path(one['script']).parent/'job-frozen.json')
    assert frozen['limitations']==[]
    assert one['result']!=two['result']


def test_clipping_dependency_cannot_reparent_or_reorder_silently(tmp_path):
    _,data=sample(tmp_path)
    data['elements']=[{'id':'g','kind':'group','children':[{'id':'base','kind':'smartObject'}]},{'id':'texture','kind':'smartObject','clipTo':'base'}]
    with pytest.raises(job.JobError,match='same parent'):
        job.validate(data)
    data['elements']=[{'id':'texture','kind':'smartObject','clipTo':'base'},{'id':'base','kind':'smartObject'}]
    with pytest.raises(job.JobError,match='built first'):
        job.validate(data)


def test_mask_subtract_requires_initial_selection(tmp_path):
    _,data=sample(tmp_path)
    data['elements']=[{'id':'x','kind':'smartObject','mask':{'regions':[{'type':'rect','box':[0,0,10,10],'mode':'subtract'}]}}]
    with pytest.raises(job.JobError,match='initial selection'):
        job.validate(data)


def test_reconciliation_flags_actual_wrong_parent():
    expected=[{'id':'group','kind':'group','children':[{'id':'x','kind':'text'}]}]
    live=[{'id':2,'name':'[group] G','kind':'group','parent':None},{'id':8,'name':'[x] X','kind':'text','parent':None}]
    assert job.reconcile_elements(expected,live)['x']['status']=='wrong-parent'


def test_unsupported_executor_rotation_is_rejected(tmp_path):
    _,data=sample(tmp_path)
    data['elements']=[{'id':'x','kind':'smartObject','transform':[0,1,-1,0,50,20]}]
    with pytest.raises(job.JobError,match='axis-aligned'):
        job.validate(data)


def test_old_spec_stage_result_cannot_complete_changed_job(tmp_path):
    _,data=sample(tmp_path)
    result={'schemaVersion':1,'jobId':data['jobId'],'sourceHash':data['source']['sha256'],'specHash':job.plan_hash(data),'stage':'assembly','status':'failed','error':'interrupted'}
    data['elements']=[{'id':'new-element','kind':'smartObject'}]
    with pytest.raises(job.JobError,match='older element'):
        job.apply_stage_result(data,result)


def test_photoshop_sha256_matches_python_for_utf8_binary_and_padding_boundaries():
    node=shutil.which('node')
    if not node:pytest.skip('Node required to verify standalone UXP hashing')
    source=(Path(__file__).parent.parent/'photoshop/sha256.js').read_text(encoding='utf-8')
    values=[b'',b'abc','中文α'.encode('utf-8')]+[bytes(range(256))*n+b'\x00\xfftail' for n in [1,10,1000]]+[b'x'*n for n in [55,56,63,64,65,127,128]]
    encoded=[base64.b64encode(value).decode('ascii') for value in values]
    code=source+'\nprocess.stdout.write(JSON.stringify('+json.dumps(encoded)+'.map(v=>sha256Bytes(Buffer.from(v,"base64")))));'
    run=subprocess.run([node],input=code,text=True,capture_output=True,check=True)
    assert json.loads(run.stdout)==[hashlib.sha256(value).hexdigest() for value in values]


def test_resume_rejects_unrelated_or_old_spec_psd_even_with_matching_canvas(tmp_path):
    path,data=sample(tmp_path);psd=tmp_path/'other.psd';psd.write_bytes(b'8BPS')
    with pytest.raises(job.JobError,match='unverified'):
        job.prepare_run(path,psd)
    receipt(data,psd)
    data['elements']=[{'id':'replacement','kind':'smartObject'}];job.write_json(path,data)
    with pytest.raises(job.JobError,match='different job/source/specification'):
        job.prepare_run(path,psd)


def test_native_crop_and_outer_replacement_masks_are_validated(tmp_path):
    _,data=sample(tmp_path)
    data['elements']=[{'id':'base','kind':'smartObject'},{'id':'g','kind':'group','children':[],'clipTo':'base'}]
    with pytest.raises(job.JobError,match='group.*vectorMask'):
        job.validate(data)
    data['elements']=[{'id':'g','kind':'group','children':[],'vectorMask':{'bbox':[0,0,0,10]}}]
    with pytest.raises(job.JobError,match='vector mask'):
        job.validate(data)
    data['elements']=[{'id':'x','kind':'smartObject','outerMask':{'all':True}}]
    with pytest.raises(job.JobError,match='outerMask.*children'):
        job.validate(data)
    data['elements'][0]['children']=[{'id':'child','kind':'smartObject'}]
    data['elements'][0]['outerMask']={'regions':[{'type':'rect','box':[0,0,10,10],'mode':'subtract'}]}
    with pytest.raises(job.JobError,match='initial selection'):
        job.validate(data)
    data['elements'][0]['outerMask']={'all':True}
    assert job.validate(data)


def test_fresh_run_clears_previous_resume_before_validating_new_spec(tmp_path):
    path,data=sample(tmp_path);psd=tmp_path/'checkpoint.psd';psd.write_bytes(b'8BPS')
    receipt(data,psd);job.prepare_run(path,psd)
    data=job.read_json(path);data['elements']=[{'id':'new','kind':'smartObject'}];job.write_json(path,data)
    job.prepare_run(path)
    assert 'resumePsd' not in job.read_json(path)


def test_prepare_resume_carries_only_verified_embedded_exports(tmp_path):
    path,data=sample(tmp_path)
    data['elements']=[{'id':'object','kind':'smartObject','children':[{'id':'pixels','kind':'smartObject','export':'assets/protected.png'}]}]
    job.write_json(path,data);psd=tmp_path/'checkpoint.psd';psd.write_bytes(b'8BPS');receipt(data,psd)
    artifact=tmp_path/'old/assets/protected.png';artifact.parent.mkdir(parents=True);artifact.write_bytes(b'png-evidence')
    record=job.read_json(str(psd)+'.job.json');record['smartObjects']=['object'];record['artifacts']=[{'path':str(artifact),'role':'asset','sha256':job.sha256(artifact)}];job.write_json(str(psd)+'.job.json',record)
    run=job.prepare_run(path,psd)
    assert (Path(run['runDirectory'])/'assets/protected.png').read_bytes()==b'png-evidence'
    assert len(job.read_json(path)['resumeArtifacts'])==1
    assert list(job.embedded_exports(data['elements'],built=set()))==[]


def test_first_merge_requires_execution_time_output_hash(tmp_path):
    path,data=sample(tmp_path);runner=job.emit_runner(path)
    snapshot=Path(runner['script']).parent/'job-frozen.json';output=tmp_path/'changed.psd';output.write_bytes(b'changed after execution')
    stage={'schemaVersion':1,'jobId':data['jobId'],'sourceHash':data['source']['sha256'],'specHash':job.plan_hash(data),'jobSnapshot':str(snapshot),'jobHash':job.sha256(snapshot),'stage':'assembly','status':'complete','outputs':[{'path':str(output),'role':'psd'}]}
    result=tmp_path/'result.json';job.write_json(result,stage)
    run=subprocess.run([sys.executable,str(Path(job.__file__)),'merge',str(path),str(result)],capture_output=True,text=True)
    assert run.returncode!=0 and 'execution-time hash' in run.stderr
    assert not Path(str(output)+'.job.json').exists()


def test_resume_receipt_does_not_reuse_objects_inside_pending_ancestors(tmp_path):
    _,data=sample(tmp_path);psd=tmp_path/'recovery.psd';psd.write_bytes(b'8BPS')
    stage={'specHash':job.plan_hash(data),'jobSnapshot':'frozen','outputs':[{'path':str(psd),'role':'recovery','sha256':job.sha256(psd)}],'layers':[{'id':1,'name':'[pending:scene]','kind':'group','parent':None},{'id':2,'name':'[cushion] pad','kind':'smartObject','parent':1}]}
    job.seal_stage_psds(data,stage)
    assert job.read_json(str(psd)+'.job.json')['smartObjects']==[]
    stage['layers'][0]['name']='[scene] kept'
    job.seal_stage_psds(data,stage)
    assert job.read_json(str(psd)+'.job.json')['smartObjects']==['cushion']


def test_pending_group_cleanup_removes_descendants_even_when_group_delete_ungroups():
    """Photoshop can dissolve a group; partial children must not escape reconciliation."""
    node=shutil.which('node')
    if not node:pytest.skip('Node required for executor recovery contract')
    source=(Path(__file__).parent.parent/'photoshop/executor.psjs').read_text(encoding='utf-8')
    start=source.index('function removePartialTree(')
    helper=source[start:source.index('\nasync function ',start)]
    script=helper+'''\nconst live=new Set([1,2,3,99]);
const child={id:3,kind:'smartObject',delete(){live.delete(this.id);}};
const nested={id:2,kind:'group',layers:[child],delete(){live.delete(this.id);}};
const parent={id:1,kind:'group',layers:[nested],delete(){live.delete(this.id);}};
removePartialTree(parent);
if(JSON.stringify([...live])!=='[99]')throw Error('Escaped partial descendants or unrelated deletion');
'''
    subprocess.run([node],input=script,text=True,capture_output=True,check=True)


def test_to_file_url_encodes_windows_unicode_spaces_and_special_chars():
    node=shutil.which('node')
    if not node:pytest.skip('Node required to verify UXP file URL encoding')
    source=(Path(__file__).parent.parent/'photoshop/executor.psjs').read_text(encoding='utf-8')
    start=source.index('function toFileUrl(')
    helper=source[start:source.index('\nasync function ',start)]
    script=helper+r'''
const cases=[
 ['C:\\Users\\测试 路径\\主图 #1 (100%).png','file:/C:/Users/%E6%B5%8B%E8%AF%95%20%E8%B7%AF%E5%BE%84/%E4%B8%BB%E5%9B%BE%20%231%20(100%25).png'],
 ['/Users/demo/my file #2.png','file:///Users/demo/my%20file%20%232.png'],
 ['file:/C:/already/encoded.png','file:/C:/already/encoded.png']
];
for(const [inp,exp] of cases){
 const got=toFileUrl(inp);
 if(got!==exp)throw Error('Mismatch for '+inp+': '+got+' !== '+exp);
}
'''
    subprocess.run([node],input=script,text=True,capture_output=True,check=True)


def test_zero_copy_sha256_handles_subarray_offset_and_large_payload():
    node=shutil.which('node')
    if not node:pytest.skip('Node required to verify zero-copy sha256')
    source=(Path(__file__).parent.parent/'photoshop/sha256.js').read_text(encoding='utf-8')
    payload=bytes((i*31+7)%256 for i in range(131072+129))
    sliced=payload[13:-17]
    b64=base64.b64encode(payload).decode('ascii')
    code=source+f'''
const raw=Buffer.from("{b64}","base64");
const sub=new Uint8Array(raw.buffer,raw.byteOffset+13,raw.byteLength-30);
process.stdout.write(JSON.stringify([sha256Bytes(raw),sha256Bytes(sub)]));
'''
    run=subprocess.run([node],input=code,text=True,capture_output=True,check=True)
    assert json.loads(run.stdout)==[hashlib.sha256(payload).hexdigest(),hashlib.sha256(sliced).hexdigest()]


def test_validate_rejects_cross_psb_scope_dependency_and_pixel_asset(tmp_path):
    _,data=sample(tmp_path)
    data['elements']=[
        {'id':'composite','kind':'smartObject','children':[{'id':'inner.helper','kind':'smartObject'}]},
        {'id':'outside','kind':'smartObject','mask':{'subject':'inner.helper'}}
    ]
    with pytest.raises(job.JobError,match='visible in scope'):
        job.validate(data)
    # Same-composite internal dependency before encapsulation is allowed.
    data['elements']=[
        {'id':'composite','kind':'smartObject','children':[
            {'id':'inner.helper','kind':'smartObject'},
            {'id':'inner.masked','kind':'smartObject','mask':{'subject':'inner.helper'}}
        ]}
    ]
    assert job.validate(data)
    # Pixel layer cannot place an asset.
    asset=tmp_path/'a.png';Image.new('RGBA',(10,10),(1,2,3,255)).save(asset)
    data['assets']={'a':{'status':'ready','path':str(asset),'sha256':job.sha256(asset),'width':10,'height':10}}
    data['elements']=[{'id':'p','kind':'pixel','asset':'a'}]
    with pytest.raises(job.JobError,match='pixel layer cannot place asset'):
        job.validate(data)
    # Explicit null mask does not crash validation.
    data['elements']=[{'id':'ok','kind':'smartObject','mask':None,'outerMask':None}]
    assert job.validate(data)


def test_validate_text_typography_and_native_ops(tmp_path):
    _,data=sample(tmp_path)
    data['elements']=[
        {'id':'t1','kind':'text','text':'Hello','font':'Arial-BoldMT','bbox':[0,0,20,10],'color':[0,0,0],'align':'center','fitMode':'proportional','tracking':20,'dropShadow':{'color':[0,0,0],'opacity':30,'angle':120,'distance':4,'blur':6}},
        {'id':'caf','kind':'smartObject','nativeOp':'contentAwareFill','fillMask':{'regions':[{'type':'rect','box':[1,1,10,10]}]}},
        {'id':'patch','kind':'smartObject','nativeOp':'sourcePatch','crop':[0,0,10,10],'offset':[5,-3],'sourceElement':'caf'}
    ]
    data['qa']={'alphaProofs':'auto','replacementOutput':'qa/custom-replaced.png','isolateEditChecks':[{'target':'patch','changedBox':[5,0,15,10],'unchangedBoxes':[[20,0,30,10]]}]}
    assert job.validate(data)
    # Invalid align rejected
    bad=copy.deepcopy(data);bad['elements'][0]['align']='justify'
    with pytest.raises(job.JobError,match='align'):
        job.validate(bad)
    # Invalid fitMode rejected
    bad=copy.deepcopy(data);bad['elements'][0]['fitMode']='warp'
    with pytest.raises(job.JobError,match='fitMode'):
        job.validate(bad)
    # contentAwareFill missing fillMask rejected
    bad=copy.deepcopy(data);del bad['elements'][1]['fillMask']
    with pytest.raises(job.JobError,match='fillMask'):
        job.validate(bad)
    # sourcePatch missing offset rejected
    bad=copy.deepcopy(data);del bad['elements'][2]['offset']
    with pytest.raises(job.JobError,match='crop and offset'):
        job.validate(bad)


def test_cli_start_attempt_fit_transform_compare_diff_and_set_status(tmp_path):
    path,data=sample(tmp_path)
    cli=lambda *args: subprocess.run([sys.executable,str(Path(job.__file__)),*args],capture_output=True,text=True)
    # start-attempt enforces retry cap of 2
    assert cli('start-attempt',str(path),'bg','--prompt','p1').returncode==0
    assert cli('start-attempt',str(path),'bg','--prompt','p2').returncode==0
    third=cli('start-attempt',str(path),'bg','--prompt','p3')
    assert third.returncode!=0 and 'retry budget' in third.stderr
    # fit-transform CLI
    ft=cli('fit-transform','100','50','10','20','210','120')
    assert ft.returncode==0 and json.loads(ft.stdout)['transform']==[2.0,0,0,2.0,10.0,20.0]
    # compare-diff verifies isolated change
    before=tmp_path/'before.png';after=tmp_path/'after.png'
    img1=Image.new('RGB',(40,40),(10,20,30));img1.save(before)
    img2=img1.copy()
    for y in range(2,10):
        for x in range(2,10):
            img2.putpixel((x,y),(200,50,60))
    img2.save(after)
    diff_ok=cli('compare-diff',str(before),str(after),'--changed-box','0,0,12,12','--unchanged-box','20,20,38,38')
    assert diff_ok.returncode==0 and json.loads(diff_ok.stdout)['passed'] is True
    diff_fail=cli('compare-diff',str(before),str(after),'--changed-box','20,20,38,38','--unchanged-box','0,0,12,12')
    assert diff_fail.returncode==0 and json.loads(diff_fail.stdout)['passed'] is False
    # set-status accepted blocked before complete assembly, allowed after
    denied=cli('set-status',str(path),'accepted')
    assert denied.returncode!=0 and 'completed assembly' in denied.stderr
    assert cli('set-status',str(path),'partial','--note','pending review').returncode==0
    assert job.read_json(path)['status']=='partial'
    # Add completed stage and accept
    data=job.read_json(path)
    psd=tmp_path/'out.psd';psd.write_bytes(b'8BPS')
    stage={'schemaVersion':1,'jobId':data['jobId'],'sourceHash':data['source']['sha256'],'stage':'assembly','status':'complete','outputs':[{'path':str(psd),'sha256':job.sha256(psd)}]}
    stage.update(frozen(data,tmp_path))
    job.apply_stage_result(data,stage);job.write_json(path,data)
    ok=cli('set-status',str(path),'accepted','--note','all checks green')
    assert ok.returncode==0 and job.read_json(path)['status']=='accepted'


def test_emit_batch_and_emit_probe_generate_valid_js_scripts(tmp_path):
    node=shutil.which('node')
    src1=tmp_path/'img1.png';src2=tmp_path/'img2.png'
    Image.new('RGB',(40,30),(10,20,30)).save(src1)
    Image.new('RGB',(50,40),(40,50,60)).save(src2)
    j1=job.initialize(src1,tmp_path/'batch/case1')
    j2=job.initialize(src2,tmp_path/'batch/case2')
    batch=job.emit_batch([j1,j2])
    assert Path(batch['script']).is_file() and len(batch['jobs'])==2
    assert '"batch": true' in Path(batch['script']).read_text(encoding='utf-8')
    cap=job.emit_probe('capability',tmp_path/'probes/cap',source=src1)
    assert Path(cap['script']).is_file() and cap['fonts'].endswith('fonts.json')
    boxes=tmp_path/'boxes.json';job.write_json(boxes,[{'id':'obj1','box':[0,0,20,20]}])
    subj=job.emit_probe('subjects',tmp_path/'probes/subj',source=src1,boxes_path=boxes)
    assert Path(subj['script']).is_file()
    if node:
        for script_file in [batch['script'],cap['script'],subj['script']]:
            # Wrap top-level await in async IIFE for Node --check compatibility (UXP scripts allow top-level await).
            wrapped='(async()=>{\n'+Path(script_file).read_text(encoding='utf-8')+'\n})();'
            tmp_js=tmp_path/(Path(script_file).stem+'.check.js')
            tmp_js.write_text(wrapped,encoding='utf-8')
            subprocess.run([node,'--check',str(tmp_js)],check=True)


def test_executor_proportional_fit_text_and_safe_font_behavior():
    node=shutil.which('node')
    if not node:pytest.skip('Node required to verify executor JS helpers')
    source=(Path(__file__).parent.parent/'photoshop/executor.psjs').read_text(encoding='utf-8')
    font_start=source.index('function resolveSafeFont(')
    font_fn=source[font_start:source.index('\nfunction removePartialTree(',font_start)]
    fit_start=source.index('async function fitText(')
    fit_fn=source[fit_start:source.index('\n async function nativeContentAwareFill(',fit_start)]
    script=font_fn+'\n'+fit_fn+r'''
const constants={AnchorPosition:{TOPLEFT:'TL'}};
const app={fonts:[{postScriptName:'CustomFont-Regular'}]};
if(resolveSafeFont()!=='CustomFont-Regular')throw Error('Expected fallback to first installed font');
app.fonts.push({postScriptName:'Arial-BoldMT'});
if(resolveSafeFont()!=='Arial-BoldMT')throw Error('Expected preferred safe font');

let cur=[0,0,100,50];
const bounds=()=>cur;
const select=async()=>{};
const layer={
 async scale(sx,sy){
  if(Math.abs(sx-sy)>1e-6)layer.stretched=true;
  cur=[cur[0],cur[1],cur[0]+(cur[2]-cur[0])*sx/100,cur[1]+(cur[3]-cur[1])*sy/100];
 },
 async translate(dx,dy){cur=[cur[0]+dx,cur[1]+dy,cur[2]+dx,cur[3]+dy];}
};
(async()=>{
 // Proportional center alignment inside a 400x100 box (aspect 2:1 -> fits 200x100 centered at x=[100..300])
 await fitText(layer,[0,0,400,100],'proportional','center');
 if(layer.stretched)throw Error('Proportional fitText must not distort aspect ratio');
 if(Math.abs(cur[0]-100)>1e-6||Math.abs(cur[2]-300)>1e-6||Math.abs(cur[1]-0)>1e-6||Math.abs(cur[3]-100)>1e-6){
  throw Error('Unexpected proportional center bounds: '+JSON.stringify(cur));
 }
 // Stretch mode fills both axes
 cur=[0,0,100,50];layer.stretched=false;
 await fitText(layer,[10,20,410,120],'stretch','left');
 if(!layer.stretched)throw Error('Stretch mode should scale axes independently');
 if(Math.abs(cur[0]-10)>1e-6||Math.abs(cur[2]-410)>1e-6||Math.abs(cur[3]-120)>1e-6){
  throw Error('Unexpected stretch bounds: '+JSON.stringify(cur));
 }
})();
'''
    subprocess.run([node],input=script,text=True,capture_output=True,check=True)
