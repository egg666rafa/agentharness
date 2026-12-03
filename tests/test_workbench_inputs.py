import pytest
from agentharness.workbench_inputs import validate_files

@pytest.mark.parametrize('name',['.env','.env.local.txt','id_rsa.txt','passwords.md','key.pem','../test.md','root/ok.txt','a\\b.txt','C:ok.txt'])
def test_sensitive_or_path_names_are_rejected(name):
    with pytest.raises(ValueError):validate_files([{'name':name,'text':'ordinary'}])

@pytest.mark.parametrize('text',['\x00','-----BEGIN OPENSSH PRIVATE KEY-----','sk-'+'A'*28,'a'*65537,'\ud800'],ids=['control','private-key','api-key','large','invalid-unicode'])
def test_invalid_text_is_rejected(text):
    with pytest.raises(ValueError):validate_files([{'name':'sample.txt','text':text}])


def test_attach_boundary_and_aggregate():
    values=[{'name':n,'text':'a'*65536} for n in ('test.py','README.md')]
    assert validate_files(values)==values
    with pytest.raises(ValueError):validate_files(values+[{'name':'x.json','text':'a'}])
    with pytest.raises(ValueError):validate_files(values+[{'name':'TEST.PY','text':''}])
