"""Small opt-in controls -> frozen host contract. No hidden planning request."""
import re

DEFAULTS={'memory':True,'observer':False,'review':False,'versions':False}


def message_arguments(value):
    """One accepted HTTP message contract for chat and task views."""
    fields={'message','request_id','profile','mode','delivery','observer','options'}
    if not isinstance(value,dict) or set(value)-fields:
        raise ValueError('消息只接受 message、request_id、profile、mode、delivery、observer、options')
    return {'text':value.get('message'),'request_id':value.get('request_id'),
            **{key:value.get(key) for key in ('profile','mode','delivery','observer','options')}}

def validate_options(value):
    if value is None:return None
    if not isinstance(value,dict) or set(value)-(set(DEFAULTS)|{'project_memory','skills','knowledge'}) or any(type(v) is not bool for v in value.values()):
        raise ValueError('任务选项仅接受 memory、observer、review、versions、project_memory、skills、knowledge 布尔值')
    return {**DEFAULTS,**value}

def prepare(text,options):
    """Defaults are labelled as derived; never invent user requirements or executable tests."""
    options=validate_options(options)
    if options is None:return None,None,None
    goal=text.strip() if len(text.strip())<=2000 else text.strip()[:1900]+'…（完整需求见本轮用户原文；本观察目标有长度限制，不承诺覆盖被省略部分）'
    criteria=['按当前用户原话完成任务；不擅自增加范围或更改目标',
              '结论区分实际读取/执行证据、未验证项和推测；不得将口头声明当作执行成功']
    observation={'goal':goal,'criteria':criteria,'non_goals':'不擅自扩大任务范围；技术路线可根据实际情况调整'} if options['observer'] else None
    # Review is explicitly a Markdown delivery, not arbitrary code acceptance.
    delivery=None
    if options['review']:
        paths=re.findall(r'outputs/[\w\-/]+\.md',text)
        delivery={'kind':'reviewed_markdown','path':paths[0] if paths else 'outputs/delivery.md',
                  'headings':[],'criteria':criteria,'repair_attempts':2}
    metadata={'options':options,'source':'host_default_from_user_message','user_request':text,
              'derived_criteria':criteria,'note':'系统整理的基础条件，不是用户逐项指定的业务验收；不自动运行测试'}
    return observation,delivery,metadata
