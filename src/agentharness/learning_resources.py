"""Submission-time immutable skill/knowledge views shared by Runtime and tools."""
import copy
from .project_memory import packed, sha
from .skills import validate as validate_skills, read_snapshot as read_skill
from .semantic_knowledge import validate as validate_knowledge, read_snapshot as read_knowledge
from .tools import ToolFailure


def freeze(manager,session,options,query):
    skills=manager.skills.freeze() if options.get('skills') else None
    knowledge=manager.knowledge.freeze(session,query) if options.get('knowledge') else None
    index=(skills['index'] if skills else '')+(knowledge['index'] if knowledge else '')
    base={'version':1,'skills':skills,'knowledge':knowledge,'index':index}
    return validate({**base,'sha256':sha(base)})


def validate(value):
    if not isinstance(value,dict) or set(value)!={'version','skills','knowledge','index','sha256'} or value['version']!=1 or len(packed(value))>140000:
        raise ValueError('Invalid learning resource snapshot')
    skills=validate_skills(value['skills']) if value['skills'] is not None else None
    knowledge=validate_knowledge(value['knowledge']) if value['knowledge'] is not None else None
    if value['index']!=(skills['index'] if skills else '')+(knowledge['index'] if knowledge else '') or sha({k:v for k,v in value.items() if k!='sha256'})!=value['sha256']:
        raise ValueError('Learning resource snapshot changed')
    return copy.deepcopy(value)


def read_snapshot(snapshot,path):
    frozen=validate(snapshot)
    from .skills import PREFIX as SKILLS
    from .semantic_knowledge import PREFIX as KNOWLEDGE
    if path.startswith(SKILLS) and frozen['skills'] is not None:return read_skill(frozen['skills'],path)
    if path.startswith(KNOWLEDGE) and frozen['knowledge'] is not None:return read_knowledge(frozen['knowledge'],path)
    raise ToolFailure('path_denied','Learning resource not granted to this task')
