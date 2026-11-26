"""Advisory repeat detection. No retries, tool vetoes, or untrusted argument echo."""
import hashlib
import json


class RepeatToolReminder:
    thresholds = (3, 5, 8)
    excluded = {'process_status', 'read_process_output', 'list_processes'}

    def __init__(self, enabled=False, state=None):
        if type(enabled) is not bool:
            raise ValueError('repeat_tool_reminder must be boolean')
        self.enabled = enabled
        self.state = state or {'key':None, 'observation':None, 'count':0, 'note':None}
        if (not isinstance(self.state,dict) or set(self.state)!={'key','observation','count','note'}
                or type(self.state['count']) is not int or self.state['count']<0
                or any(self.state[k] is not None and (not isinstance(self.state[k],str) or len(self.state[k])>1000)
                       for k in ('key','observation','note'))):
            raise ValueError('Invalid repeat reminder checkpoint')

    def reset(self):
        self.state = {'key':None, 'observation':None, 'count':0, 'note':None}

    @staticmethod
    def digest(value):
        raw=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
        return hashlib.sha256(raw.encode('utf-8')).hexdigest()

    def observe(self, name, arguments, result):
        if not self.enabled or name in self.excluded:
            return None
        if not result.get('ok'):
            self.reset()
            return None
        try:
            key=self.digest([name,json.loads(arguments)])
            observation=self.digest(result)
        except (ValueError,TypeError,RecursionError):
            self.reset()
            return None
        same=key==self.state['key'] and observation==self.state['observation']
        count=self.state['count']+1 if same else 1
        note=self.state['note'] if same else None
        if count in self.thresholds:
            note=(f'[宿主重复调用提醒] 同一工具及参数已连续 {count} 次得到相同观察。'
                  '这不证明任务失败，也不撤销已完成操作。请检查已有结果，说明还缺少什么信息，'
                  '并选择能推进当前用户要求的下一步；确需再次调用时可继续。')
        self.state={'key':key,'observation':observation,'count':count,'note':note}
        return {'tool':name,'count':count,'message':note} if count in self.thresholds else None
