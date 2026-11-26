"""S1 capabilities: immutable inputs + explicit per-run output namespace.

No shell; path containment is not a shell sandbox. Local concurrent hostile
filesystem replacement is outside S1's single-user threat model.
"""
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
from jsonschema import Draft202012Validator, validators
from .policy import PermissionPolicy, beneath

MAX_FILE_BYTES = 262144
MAX_FILES = 200
MAX_WRITE_BYTES = 65536
TEXT_SUFFIXES = {".md", ".txt", ".csv", ".json", ".py", ".toml", ".yaml", ".yml", ".js", ".ts", ".html", ".css"}


class ToolFailure(Exception):
    def __init__(self, code, message, *, rule=None):
        self.code, self.message, self.rule = code, message, rule
        super().__init__(message)

    def receipt(self):
        return {"code": self.code, "message": self.message, **({"rule": self.rule} if self.rule else {})}


def harmless_output_spelling(parts, policy):
    """Recognize a local typo, not an alternate resolution of a forbidden path."""
    if (len(parts) < 2 or parts[0] != 'outputs' or parts[-1] in ('', '.', '..')
            or any(beneath('/'.join(parts), denied) for denied in policy.denied_roots)):
        return None
    clean = parts
    if '.' in parts:
        clean = [p for p in parts if p != '.']
        rule = 'dot_path_segment'
    elif parts[-1].startswith('.'):
        clean = [*parts[:-1], 'tmp_' + parts[-1][1:]]
        rule = 'dot_prefixed_output'
    else:
        return None
    # Do not offer correction for protected names, nesting through dot dirs,
    # traversal, or a spelling whose suggested form would be outside the grant.
    if any(not p or p in {'.', '..'} or p.startswith('.') or p.endswith((' ', '.'))
           or PureWindowsPath(p).is_reserved() or p.casefold().startswith('config.local.')
           or any(word in p.casefold() for word in ('secret','credential','private_key'))
           for p in clean[1:]):
        return None
    if rule == 'dot_prefixed_output' and (parts[-1].casefold().startswith('.config.local.')
            or parts[-1].casefold() in {'.ssh','.codex','.aws','.azure','.env','.git'}):
        return None
    return rule if policy.allows_path('/'.join(clean), write=True) else None


def _linked(path):
    if path.is_symlink():
        return True
    return os.name == "nt" and (path.is_junction() or bool(path.lstat().st_file_attributes & 0x400))


def safe_tree(root: Path, *, allow_binary=False):
    """Reject reparse points before traversal; no secret files in the capability."""
    found, entries = [], 0
    def visit(folder, depth=0):
        nonlocal entries
        if depth > 12:
            raise ToolFailure("input_limit", "Input tree too deep")
        for path in sorted(folder.iterdir()):
            entries += 1
            if entries > MAX_FILES * 2:
                raise ToolFailure("input_limit", "Too many input entries")
            if _linked(path):
                raise ToolFailure("path_denied", "Links/reparse points are not allowed")
            if path.name.startswith('.') or path.name.lower().startswith('config.local.') or any(x in path.name.lower() for x in ("secret", "credential", "private_key")):
                raise ToolFailure("path_denied", "Hidden/secret-like files are not allowed in inputs")
            if path.is_dir():
                visit(path, depth + 1)
            elif path.is_file():
                if path.suffix.lower() not in (TEXT_SUFFIXES | ({".pdf", ".docx", ".xlsx", ".png", ".jpg", ".jpeg", ".webp"} if allow_binary else set())) or path.stat().st_size > MAX_FILE_BYTES:
                    raise ToolFailure("input_limit", "Only bounded text input files are allowed")
                found.append(path)
                if len(found) > MAX_FILES:
                    raise ToolFailure("input_limit", "Too many input files")
            else:
                raise ToolFailure("path_denied", "Non-regular files are not allowed")
    visit(root)
    return found


def check_no_links(path: Path):
    path = path.absolute()
    for part in [path, *path.parents]:
        if part.exists() and _linked(part):
            raise ToolFailure("path_denied", "Capability roots cannot traverse links", rule='link_path')
    return path


def check_root(path: Path):
    path = check_no_links(path)
    if not path.is_dir():
        raise ToolFailure("not_found", "Input/output root must be a directory")
    return path.resolve(strict=True)


def snapshot(root, *, allow_binary=False):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in safe_tree(root, allow_binary=allow_binary)}


def spec(name, description, props, required):
    return {"type": "function", "function": {"name": name, "description": description,
        "parameters": {"type": "object", "properties": props, "required": required, "additionalProperties": False}}}


STR = {"type": "string", "minLength": 1, "maxLength": 200}
SPECS = [
    spec("list_directory", "List immediate entries under inputs or outputs. These are virtual paths, not OS paths.", {"path": STR}, ["path"]),
    spec("read_file", "Read UTF-8 text with original 1-based source line numbers. Use next_line for further pages.",
         {"path": STR, "start_line": {"type": "integer", "minimum": 1}, "max_lines": {"type": "integer", "minimum": 1, "maximum": 80}}, ["path", "start_line", "max_lines"]),
    spec("search_text", "Literal case-insensitive text search in bounded inputs; returns file and source line.", {"query": {"type": "string", "minLength": 1, "maxLength": 120}}, ["query"]),
    spec("write_file", "Create a UTF-8 report under outputs. Inputs are read-only; existing output files cannot be overwritten.",
         {"path": STR, "content": {"type": "string", "maxLength": 60000}}, ["path", "content"]),
]
StrictValidator = validators.extend(Draft202012Validator, type_checker=Draft202012Validator.TYPE_CHECKER.redefine(
    "integer", lambda checker, value: type(value) is int))
VALIDATORS = {s["function"]["name"]: StrictValidator(s["function"]["parameters"]) for s in SPECS}


def argument_feedback(validator, args):
    """Schema constraints only; never echo submitted values or raw validation messages."""
    notes=[]
    for error in validator.iter_errors(args):
        path='.'.join(str(p) for p in error.absolute_path)[:80] or 'arguments'
        rule=error.validator
        value=error.validator_value
        if rule in {'minimum','maximum','minItems','maxItems','minLength','maxLength','type','pattern','enum','required'}:
            detail=json.dumps(value,ensure_ascii=True)[:180]
        elif rule=='additionalProperties':detail='allowed fields: '+','.join(error.schema.get('properties',{}))[:150]
        else:detail='see advertised schema'
        notes.append(path+': '+str(rule)+'='+detail)
        if len(notes)>=3:break
    return 'Arguments do not match schema. '+'; '.join(notes)


class FileTools:
    def __init__(self, inputs: Path, outputs: Path, policy=None):
        self.policy = policy or PermissionPolicy()
        self.inputs = check_root(inputs)
        self.outputs = check_root(outputs)
        if self.inputs == self.outputs or self.inputs in self.outputs.parents or self.outputs in self.inputs.parents:
            raise ToolFailure("path_denied", "Input and output roots must not overlap")
        safe_tree(self.inputs)

    def resolve(self, virtual, *, write=False):
        if not isinstance(virtual, str) or "\\" in virtual or "\x00" in virtual or ':' in virtual or PureWindowsPath(virtual).drive:
            raise ToolFailure("path_denied", "Use relative inputs/... or outputs/... paths", rule='path_shape')
        parts = virtual.split('/')
        if any(p in {"", ".", ".."} or p.endswith((' ', '.')) or p.startswith('.') or p.lower().startswith('config.local.') for p in parts):
            rule = harmless_output_spelling(parts, self.policy) if write else None
            message = {'dot_path_segment': 'Standalone dot segment is not allowed',
                       'dot_prefixed_output': 'Dot-prefixed output filenames are not allowed'}.get(rule, 'Invalid path segment')
            raise ToolFailure("path_denied", message, rule=rule or 'unsafe_path_segment')
        if write and parts[0] == 'inputs' and len(parts) > 1 and self.policy.allows_path(virtual):
            self.resolve(virtual)  # preserve a harder path/link denial if present
            raise ToolFailure('path_denied', 'Inputs are read-only', rule='readonly_write_target')
        if parts[0] not in {"inputs", "outputs"} or (write and parts[0] != "outputs"):
            raise ToolFailure("path_denied", "Outside allowed capability", rule='path_scope')
        if not self.policy.allows_path(virtual, write=write):
            raise ToolFailure("path_denied", "Path is not authorized by run policy", rule='path_scope')
        root = self.inputs if parts[0] == "inputs" else self.outputs
        # Revalidate roots on every action, including root-only listing.
        check_root(root)
        path = root
        for segment in parts[1:]:
            if PureWindowsPath(segment).is_reserved():
                raise ToolFailure("path_denied", "Reserved path", rule='unsafe_path_segment')
            path = path / segment
            if path.exists() or path.is_symlink():
                if _linked(path):
                    raise ToolFailure("path_denied", "Links/reparse points are not allowed", rule='link_path')
        if not path.resolve().is_relative_to(root):
            raise ToolFailure("path_denied", "Resolved path outside capability")
        return path

    def execute(self, name, arguments):
        try:
            if name not in VALIDATORS:
                raise ToolFailure("unknown_tool", "Tool is not available")
            if not isinstance(arguments, str) or len(arguments) > 70000:
                raise ToolFailure("invalid_arguments", "Arguments must be bounded JSON text")
            try:
                args = json.loads(arguments)
            except (ValueError, RecursionError):
                raise ToolFailure("invalid_arguments", "Arguments are not valid JSON") from None
            if not VALIDATORS[name].is_valid(args):
                raise ToolFailure("invalid_arguments", argument_feedback(VALIDATORS[name],args))
            data = getattr(self, name)(**args)
            return {"ok": True, "data": data}
        except ToolFailure as exc:
            return {"ok": False, "error": exc.receipt()}
        except (OSError, UnicodeError, ValueError):
            return {"ok": False, "error": {"code": "file_error", "message": "File operation failed; no automatic retry"}}

    def list_directory(self, path):
        target = self.resolve(path)
        if not target.is_dir():
            raise ToolFailure("not_found", "Directory not found")
        entries = []
        for p in sorted(target.iterdir()):
            if not self.policy.allows_path(path + '/' + p.name):
                continue
            self.resolve(path + '/' + p.name)
            entries.append({"name": p.name, "type": "directory" if p.is_dir() else "file"})
            if len(entries) > MAX_FILES:
                raise ToolFailure("input_limit", "Directory too large")
        return {"entries": entries}

    def _lines(self, path):
        target = self.resolve(path)
        if not target.is_file():
            raise ToolFailure("not_found", "File not found")
        if target.suffix.lower() not in TEXT_SUFFIXES or target.stat().st_size > MAX_FILE_BYTES:
            raise ToolFailure("input_limit", "Only bounded text files may be read")
        raw = target.read_bytes()
        if len(raw) > MAX_FILE_BYTES:
            raise ToolFailure("input_limit", "File grew beyond read limit")
        return raw.decode('utf-8-sig').splitlines()

    def read_file(self, path, start_line, max_lines):
        lines = self._lines(path)
        if start_line > len(lines) + 1:
            raise ToolFailure("invalid_arguments", "start_line is past EOF")
        result, size = [], 0
        for n in range(start_line - 1, min(len(lines), start_line - 1 + max_lines)):
            if len(lines[n]) > 8000:
                raise ToolFailure("result_limit", "Source line too long; no implicit truncation")
            size += len(lines[n])
            if size > 12000:
                break
            result.append({"line": n + 1, "text": lines[n]})
        next_line = start_line + len(result)
        return {"path": path, "lines": result, "total_lines": len(lines), "next_line": next_line if next_line <= len(lines) else None}

    def search_text(self, query):
        matches, result_chars = [], 0
        for file in safe_tree(self.inputs):
            path = 'inputs/' + file.relative_to(self.inputs).as_posix()
            if not self.policy.allows_path(path):
                continue
            for i, line in enumerate(self._lines(path), 1):
                if query.casefold() in line.casefold():
                    if len(line) > 8000:
                        raise ToolFailure("result_limit", "Matching line too long")
                    if result_chars + len(line) > 12000:
                        return {"matches": matches, "truncated": True}
                    result_chars += len(line)
                    matches.append({"path": path, "line": i, "text": line})
                    if len(matches) == 30:
                        return {"matches": matches, "truncated": True}
        return {"matches": matches, "truncated": False}

    def write_file(self, path, content):
        target = self.resolve(path, write=True)
        raw = content.encode('utf-8')
        if len(raw) > MAX_WRITE_BYTES or target.suffix.lower() not in {'.md', '.json', '.txt'}:
            raise ToolFailure("output_limit", "Only bounded text reports may be written")
        if len(list(self.outputs.rglob('*'))) >= 50:
            raise ToolFailure("output_limit", "Too many output entries")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with target.open('xb') as stream:
                stream.write(raw)
        except FileExistsError:
            raise ToolFailure("already_exists", "Output exists; overwrite is not allowed") from None
        return {"path": path, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
