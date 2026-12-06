from dataclasses import asdict, dataclass
from contextlib import contextmanager
from contextvars import ContextVar
import json
import math
import os
from pathlib import Path

LOCAL_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config.local.json"
CHAT_CONFIG_PATH = LOCAL_CONFIG_PATH.with_name('config.local.chat.json')


def load_wiki_dir():
    """Read the terminal-only Wiki setting, independently of provider credentials."""
    path = CHAT_CONFIG_PATH
    try:
        override = os.environ.get('AGENTHARNESS_WIKI_DIR')
        if override is not None:
            return Path(override).expanduser() if override.strip() else None
        if any(p.is_symlink() or p.is_junction() for p in (path, *path.parents)):
            raise ValueError()
        if not path.exists():
            return None
        if not path.is_file():
            raise ValueError()
        with path.open('rb') as source:
            raw = source.read(4097)
        if len(raw) > 4096:
            raise ValueError()
        data = json.loads(raw.decode('utf-8-sig'))
        if (not isinstance(data, dict) or set(data) - {'wiki_dir'}
                or (data.get('wiki_dir') is not None and not isinstance(data['wiki_dir'], str))):
            raise ValueError()
        setting = data.get('wiki_dir')
        return path.parent / Path(setting).expanduser() if setting and setting.strip() else None
    except (OSError, ValueError, RuntimeError):
        raise ValueError('Invalid terminal Wiki configuration; check AGENTHARNESS_WIKI_DIR or config.local.chat.json') from None


PROFILE_DEFAULTS = {
    'relay': {'base_url': 'https://api.yunsuisui.top/v1', 'model': 'gpt-6.1-sol'},
    'deepseek': {'base_url': 'https://api.deepseek.com', 'model': 'deepseek-flash'},
}
_CONFIG_SOURCE = ContextVar("agentharness_config_source", default=None)


@contextmanager
def use_config_file(path=None):
    """Bind an explicit read-only private source to this invocation and its tasks."""
    token = _CONFIG_SOURCE.set(Path(path).absolute() if path is not None else _CONFIG_SOURCE.get())
    try:
        if path is not None:
            load_local_config()  # Fail before the service starts, never echo file contents.
        yield
    finally:
        _CONFIG_SOURCE.reset(token)


PROFILE_KEYS = {'relay': 'AGENTHARNESS_RELAY_API_KEY', 'deepseek': 'DEEPSEEK_API_KEY'}


def load_local_config():
    """Read only the explicitly authorized project config. Never log parser bodies."""
    path = _CONFIG_SOURCE.get() or LOCAL_CONFIG_PATH
    try:
        for part in [path, *path.parents]:
            if part.is_symlink() or part.is_junction():
                raise ValueError()
        if not path.exists():
            if _CONFIG_SOURCE.get() is not None:
                raise ValueError()
            return {}
        if not path.is_file() or path.stat().st_size > 16384:
            raise ValueError()
        data = json.loads(path.read_bytes().decode('utf-8-sig'))
        def valid(entry):
            if (not isinstance(entry, dict) or not {'base_url', 'model', 'api_key'} <= set(entry)
                    or set(entry) - {'base_url', 'model', 'api_key', 'reasoning_effort', 'reasoning_protocol'}
                    or not all(isinstance(v, str) and v.strip() for v in entry.values())
                    or ('reasoning_effort' in entry) != ('reasoning_protocol' in entry)):
                return False
            ModelConfig(model=entry['model'], base_url=entry['base_url'],
                        reasoning_effort=entry.get('reasoning_effort', 'off'),
                        reasoning_protocol=entry.get('reasoning_protocol', 'none'))
            return True
        if valid(data):
            return data  # Existing single-endpoint configuration remains supported.
        if not isinstance(data, dict) or set(data) != {'default_profile', 'profiles'}:
            raise ValueError()
        profiles = data['profiles']
        if (not isinstance(profiles, dict) or not profiles or set(profiles) - PROFILE_DEFAULTS.keys()
                or data['default_profile'] not in profiles):
            raise ValueError()
        for name, entry in profiles.items():
            if not valid(entry):
                raise ValueError()
            if ModelConfig(model=entry['model'], base_url=entry['base_url']).base_url != PROFILE_DEFAULTS[name]['base_url']:
                raise ValueError()
        return data
    except (OSError, UnicodeError, ValueError, RecursionError, TypeError):
        raise ValueError('Invalid config.local.json; expected endpoint/model/api_key or named relay/deepseek profiles; contents are not logged') from None


def local_profiles(data):
    if not data:
        return {}, None
    if 'profiles' in data:
        return data['profiles'], data['default_profile']
    config = ModelConfig(model=data['model'], base_url=data['base_url'])
    name = 'deepseek' if config.base_url == PROFILE_DEFAULTS['deepseek']['base_url'] else 'relay'
    return {name: data}, name


def save_profile(name, key, *, model=None, make_default=False):
    if _CONFIG_SOURCE.get() is not None:
        raise ValueError('Explicit configuration sources are read-only; configure the standard project profile separately')
    if name not in PROFILE_DEFAULTS or not isinstance(key, str) or not key.strip():
        raise ValueError('Choose relay/deepseek and enter a nonempty API key')
    profiles, default = local_profiles(load_local_config())
    config = ModelConfig(model=model or PROFILE_DEFAULTS[name]['model'], base_url=PROFILE_DEFAULTS[name]['base_url'])
    old=profiles.get(name,{})
    reasoning={k:old[k] for k in ('reasoning_effort','reasoning_protocol') if k in old and old.get('model')==config.model}
    profiles[name] = {'base_url':config.base_url, 'model':config.model, 'api_key':key.strip(), **reasoning}
    data = {'default_profile': name if make_default or default is None else default, 'profiles': profiles}
    # Atomic replacement, never a command-line key or a printed configuration body.
    pending = LOCAL_CONFIG_PATH.with_name('config.local.pending')
    created = False
    try:
        for path in (LOCAL_CONFIG_PATH, pending):
            if path.is_symlink() or path.is_junction():
                raise ValueError('Private configuration must not traverse links')
        with pending.open('x', encoding='utf-8') as stream:
            created = True
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        pending.replace(LOCAL_CONFIG_PATH)
    finally:
        if created and pending.is_file() and not pending.is_symlink():
            pending.unlink()
    return {'profile': name, 'base_url': config.base_url, 'model': config.model,
            'default_profile': data['default_profile'], 'key_saved': True}


@dataclass(frozen=True)
class Limits:
    max_steps: int = 12
    max_model_calls: int = 12
    max_tool_calls: int = 40
    max_seconds: float = 180
    request_timeout: float = 45
    max_output_tokens: int = 4000
    total_output_tokens: int = 16000
    max_context_estimated_tokens: int = 24000
    # Legacy field name retained: now bounds equivalent failure fingerprints, not all consecutive errors.
    max_consecutive_tool_errors: int = 3
    max_repair_attempts: int = 12

    def __post_init__(self):
        for name, value in asdict(self).items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be finite and positive")
            if name not in {"max_seconds", "request_timeout"} and not isinstance(value, int):
                raise ValueError(f"{name} must be an integer")


@dataclass(frozen=True)
class ModelConfig:
    model: str = "deepseek-flash"
    # Explicitly authorized endpoints only; never derive destinations from task data.
    base_url: str = "https://api.deepseek.com"

    reasoning_effort: str = "off"
    reasoning_protocol: str = "none"

    def __post_init__(self):
        if not isinstance(self.reasoning_effort,str) or self.reasoning_effort not in {"off", "low", "high", "max"}:
            raise ValueError("Invalid reasoning effort")
        if not isinstance(self.reasoning_protocol,str) or self.reasoning_protocol not in {"none", "deepseek", "responses"}:
            raise ValueError("Choose an explicitly supported reasoning protocol")
        if self.reasoning_effort != "off" and self.reasoning_protocol == "none":
            raise ValueError("Thinking requires an explicit reasoning protocol for this exact endpoint/model")
        if not isinstance(self.base_url, str):
            raise ValueError("Invalid base URL")
        url = self.base_url.rstrip('/')
        if url == "https://api.yunsuisui.top":
            url += "/v1"
        if url not in {"https://api.deepseek.com", "https://api.yunsuisui.top/v1"}:
            raise ValueError("Endpoint not authorized; use official DeepSeek or the user-authorized Yunsuisui /v1 endpoint")
        object.__setattr__(self, "base_url", url)
        if not isinstance(self.model, str) or not self.model.strip() or len(self.model) > 120 or self.model != self.model.strip():
            raise ValueError("Invalid model name; copy the exact model ID from the provider")
        if self.reasoning_protocol == "responses" and (url, self.model, self.reasoning_effort) != (
                PROFILE_DEFAULTS['relay']['base_url'], 'gpt-6.2-sol', 'high'):
            raise ValueError("This Responses route requires the verified Yunsuisui gpt-6.2-sol high configuration")

    @classmethod
    def from_environment(cls, *, model=None, base_url=None, profile=None):
        local = load_local_config()
        profiles, default = local_profiles(local)

        def select(entry, chosen_model=None, chosen_url=None):
            config = cls(model=chosen_model or entry['model'], base_url=chosen_url or entry['base_url'])
            # Keep constructor defaults historical/off; only new known official Flash requests default high.
            official = config.base_url == PROFILE_DEFAULTS['deepseek']['base_url'] and config.model == PROFILE_DEFAULTS['deepseek']['model']
            entry_url = cls(model=entry['model'], base_url=entry['base_url']).base_url
            exact_route = config.model == entry['model'] and config.base_url == entry_url
            # Transport settings belong to the selected endpoint/model, not arbitrary CLI model overrides.
            configured = entry if exact_route or entry.get('reasoning_protocol') != 'responses' else {}
            return cls(model=config.model, base_url=config.base_url,
                       reasoning_effort=configured.get('reasoning_effort', 'high' if official else 'off'),
                       reasoning_protocol=configured.get('reasoning_protocol', 'deepseek' if official else 'none'))

        if profile is None and 'profiles' in local:
            profile = default
        if profile is not None:
            if profile not in PROFILE_DEFAULTS:
                raise ValueError('Unknown profile; choose relay or deepseek')
            entry = profiles.get(profile, PROFILE_DEFAULTS[profile])
            config = select(entry, model, base_url)
            if config.base_url != PROFILE_DEFAULTS[profile]['base_url']:
                raise ValueError('Profile and endpoint do not match')
            return config  # Explicit profile ignores stale generic endpoint/model variables.
        entry = profiles.get(default, PROFILE_DEFAULTS['deepseek'])
        explicit = _CONFIG_SOURCE.get() is not None
        return select(entry, model if model is not None else entry['model'] if explicit else os.environ.get('AGENTHARNESS_MODEL', entry['model']),
                      base_url if base_url is not None else entry['base_url'] if explicit else os.environ.get('AGENTHARNESS_BASE_URL', entry['base_url']))

    def key(self, *, profile=None):
        selected = 'deepseek' if self.base_url == PROFILE_DEFAULTS['deepseek']['base_url'] else 'relay'
        if profile is not None and profile != selected:
            raise ValueError('Profile and credential endpoint do not match')
        # Explicit profile never borrows the generic API key from another terminal setup.
        local = load_local_config()
        value = os.environ.get(PROFILE_KEYS[selected]) if _CONFIG_SOURCE.get() is None else None
        if _CONFIG_SOURCE.get() is None and not value and profile is None and 'profiles' not in local:
            value = os.environ.get('AGENTHARNESS_API_KEY')
        if value and value.strip():
            return value.strip()
        profiles, _ = local_profiles(local)
        if selected in profiles:
            return profiles[selected]['api_key'].strip()
        if profiles and profile is None:
            raise ValueError('Local key belongs to a different endpoint; configure the selected profile or set its dedicated key')
        raise ValueError('Missing AGENTHARNESS_API_KEY or dedicated API key for ' + selected + '; use configure --profile ' + selected + ' or ' + PROFILE_KEYS[selected] + '; Live NOT_RUN')
