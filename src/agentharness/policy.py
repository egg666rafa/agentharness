"""Operator-owned capability policy. Task documents cannot grant permissions."""
from dataclasses import asdict, dataclass

FILE_TOOL_NAMES = ('list_directory', 'read_file', 'search_text', 'write_file')
EXTENDED_TOOL_NAMES = ('glob_files', 'list_artifacts', 'read_artifact', 'edit_file',
                       'make_directory', 'move_path', 'delete_path', 'restore_path', 'purge_trash',
                       'apply_patch', 'update_plan', 'ask_user', 'read_image',
                       'web_fetch', 'web_search', 'git_status', 'git_diff', 'git_log',
                       'read_document', 'export_document', 'read_table', 'write_table',
                       'browser_navigate', 'browser_snapshot', 'browser_click', 'browser_fill', 'browser_screenshot', 'browser_close',
                       'start_process', 'process_status', 'read_process_output', 'stop_process', 'list_processes',
                       'respond_to_observation', 'check_skill_output')
SUPPORTED_TOOLS = (*FILE_TOOL_NAMES, 'read_context', 'run_command', *EXTENDED_TOOL_NAMES)
ROOT_NAMESPACES = ('inputs', 'outputs', 'workspace', 'artifacts', 'work')


def beneath(path, prefix):
    # Windows case-insensitive containment; FileTools separately checks real paths.
    path, prefix = path.casefold(), prefix.casefold()
    return path == prefix or path.startswith(prefix + '/')


@dataclass(frozen=True)
class PermissionPolicy:
    allowed_tools: tuple[str, ...] = (*FILE_TOOL_NAMES, 'read_context')
    read_roots: tuple[str, ...] = ('inputs', 'outputs')
    write_roots: tuple[str, ...] = ('outputs',)
    denied_roots: tuple[str, ...] = ('inputs/restricted',)

    def __post_init__(self):
        if len(set(self.allowed_tools)) != len(self.allowed_tools) or any(t not in SUPPORTED_TOOLS for t in self.allowed_tools):
            raise ValueError('Unsupported capability')
        for roots, namespace in [(self.read_roots, ROOT_NAMESPACES), (self.write_roots, ('outputs', 'work')), (self.denied_roots, ROOT_NAMESPACES)]:
            for path in roots:
                parts = path.split('/')
                if parts[0] not in namespace or any(not p or p in {'.', '..'} or ':' in p or '\\' in p or p.endswith((' ', '.')) for p in parts):
                    raise ValueError('Invalid capability prefix')

    def allows_path(self, path, *, write=False):
        if any(beneath(path, p) for p in self.denied_roots):
            return False
        roots = self.write_roots if write else self.read_roots
        return any(beneath(path, p) for p in roots)

    def public(self):
        return asdict(self)
