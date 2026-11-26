import json

import pytest

from agentharness.policy import PermissionPolicy
from agentharness.workspace import WorkspaceTools


@pytest.mark.parametrize('mount,roots,denied,expected',[
    (False,('workspace','inputs','outputs'),(),'outputs'),
    (True,('workspace','outputs'),(),'workspace'),
    (True,('workspace/allowed','outputs'),(),'workspace/allowed'),
    (True,('workspace','outputs'),('workspace',),'outputs'),
    (False,('inputs','outputs/allowed'),(),'outputs/allowed'),
    (False,('workspace','inputs','outputs'),('outputs',),None),
])
def test_only_authorized_search_default(tmp_path,mount,roots,denied,expected):
    w,i,o=[tmp_path/n for n in ('work','in','out')]
    for d in (w,i,o):
        d.mkdir();(d/'allowed').mkdir()
        (d/'allowed'/'good.txt').write_text('needle',encoding='utf8')
    (i/'outside.txt').write_text('needle forbidden',encoding='utf8')
    p=PermissionPolicy(allowed_tools=('search_text','glob_files','list_directory'),read_roots=roots,denied_roots=denied)
    t=WorkspaceTools(i,o,p,w if mount else None)
    assert t.search_default()==expected
    specs={item['function']['name']: item['function']['parameters'] for item in t.specs}
    assert specs['list_directory']['required']==['path']
    assert t.execute('list_directory','{}')['error']['code']=='invalid_arguments'
    glob=t.execute('glob_files',json.dumps({'pattern':'*.txt'}));search=t.execute('search_text',json.dumps({'query':'needle'}))
    if expected:
        path=expected+('' if expected.endswith('/allowed') else '/allowed')+'/good.txt'
        assert all(specs[name]['properties']['path']['default']==expected for name in ('glob_files','search_text'))
        assert glob['data']['paths']==[path] and [m['path'] for m in search['data']['matches']]==[path]
    else:
        assert all('path' in specs[name]['required'] for name in ('glob_files','search_text'))
        assert glob['error']['code']==search['error']['code']=='invalid_arguments'
    assert t.execute('search_text',json.dumps({'query':'needle','path':'inputs'}))['error']['code']=='path_denied'
    if not mount or 'workspace' not in roots or 'workspace' in denied:
        assert t.execute('glob_files',json.dumps({'pattern':'*.txt','path':'workspace'}))['error']['code']=='path_denied'
