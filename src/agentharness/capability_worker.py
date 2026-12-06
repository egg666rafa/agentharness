"""Fixed-format parser worker. Never a shell, plugin runner, or arbitrary command API.
Input/output are bounded JSON on pipes; caller owns deadline/termination and file grants.
"""
import base64
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

LIMIT = 262144
TEXT_LIMIT = 120000


class Reject(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message


def reject(code, message):
    raise Reject(code, message)


def archive_guard(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members = archive.infolist()
        if len(members) > 3000 or sum(m.file_size for m in members) > 16 * 1024 * 1024:
            reject('input_limit', 'Office archive exceeds expanded size or member limit')
        for m in members:
            if m.file_size > 8 * 1024 * 1024 or m.file_size > max(1, m.compress_size) * 200:
                reject('input_limit', 'Office archive member exceeds expansion limits')
            if m.filename.lower().endswith(('.xml', '.rels')):
                content = archive.read(m).upper()
                if b'<!DOCTYPE' in content or b'<!ENTITY' in content:
                    reject('invalid_document', 'DTD and entity declarations are forbidden')


def document(request, raw):
    suffix = request['suffix']
    pieces, pages, size, truncated = [], [], 0, False
    if suffix == '.pdf':
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            reject('invalid_document', 'Encrypted PDFs are not supported; no passwords are read')
        total_pages = len(reader.pages)
        for number, page in enumerate(reader.pages[:100], 1):
            text = page.extract_text() or ''
            start = size
            value = text[:max(0, TEXT_LIMIT-size)]
            pieces.append(value)
            size += len(value)
            pages.append({'page':number, 'start':start, 'end':size})
            if len(value) < len(text) or size >= TEXT_LIMIT:
                truncated = True
                break
            pieces.append('\n'); size += 1
        truncated = truncated or total_pages > len(pages)
        scope = 'PDF text layer; OCR not performed'
    else:
        from docx import Document
        from docx.table import Table
        archive_guard(raw)
        doc = Document(io.BytesIO(raw))
        total_pages = None
        for item in doc.iter_inner_content():
            text = ('\n'.join('\t'.join(c.text for c in row.cells) for row in item.rows)
                    if isinstance(item, Table) else item.text)
            value = (text+'\n')[:max(0,TEXT_LIMIT-size)]
            pieces.append(value); size += len(value)
            if size >= TEXT_LIMIT:
                truncated = True
                break
        scope = 'DOCX main body paragraphs and tables; headers/footnotes not included'
    text = ''.join(pieces)
    if not text.strip():
        reject('document_no_text', 'No text layer/body found; scanned PDFs require OCR (not enabled)')
    offset, maximum = request.get('offset', 0), request.get('max_chars', 12000)
    end = min(len(text), offset + maximum)
    return {'text':text[offset:end], 'offset':offset,
            'next_offset':end if end < len(text) else None,
            'truncated':truncated or end < len(text), 'extraction_truncated':truncated,
            'extracted_chars':len(text), 'total_pages':total_pages, 'scope':scope,
            'page_numbers':[p['page'] for p in pages if p['end'] > offset and p['start'] < end]}


def scalar(value):
    if value is None or type(value) in (str,int,float,bool):
        return value
    if hasattr(value, 'isoformat'):
        return value.isoformat()
    return str(value)


def read_table(request, raw):
    suffix = request['suffix']; sheets = []; formula_count = 0
    if suffix == '.csv':
        csv.field_size_limit(16000)
        source = csv.reader(io.StringIO(raw.decode('utf-8-sig'), newline=''))
        chosen = None
    else:
        from openpyxl import load_workbook
        archive_guard(raw)
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)
        sheets = book.sheetnames
        chosen = request.get('sheet') or sheets[0]
        if chosen not in sheets:
            reject('not_found', 'Worksheet name not found')
        sheet = book[chosen]
        if (sheet.max_column or 0) > 40:
            reject('input_limit', 'Worksheet has more than 40 columns')
        def cells():
            nonlocal formula_count
            for row in sheet.iter_rows():
                formula_count += sum(c.data_type == 'f' for c in row)
                yield [scalar(c.value) for c in row]
        source = cells()
    rows = []; incomplete = False
    try:
        for row in source:
            if len(rows) >= 5000 + int(request.get('header', True)):
                incomplete = True
                break
            if len(row) > 40 or any(len(str(c)) > 16000 for c in row):
                reject('input_limit', 'Table cell/column limit exceeded')
            rows.append(row)
    finally:
        if suffix == '.xlsx':
            book.close()
    headers = rows.pop(0) if rows and request.get('header', True) else None
    if headers is not None and len(json.dumps(headers,ensure_ascii=False))>16000:
        reject('result_limit','Table header exceeds result budget')
    calculation = None
    aggregate = request.get('aggregate')
    if aggregate:
        if incomplete:
            reject('input_limit', 'Cannot aggregate an incomplete table')
        column = aggregate['column']; values = []; non_numeric = 0
        for row in rows:
            value = row[column] if column < len(row) else None
            if value is None or value == '':
                continue
            try:
                if type(value) is bool or (isinstance(value,str) and value.startswith('=')):
                    raise InvalidOperation
                numeric = Decimal(str(value))
                if not numeric.is_finite():
                    raise InvalidOperation
                values.append(numeric)
            except InvalidOperation:
                non_numeric += 1
        operation = aggregate['operation']
        if non_numeric:
            reject('invalid_arguments', 'Aggregation column contains non-numeric values or unevaluated formulas')
        if not values and operation != 'count':
            reject('invalid_arguments', 'Aggregation column contains no numeric values')
        result = (len(values) if operation == 'count' else sum(values, Decimal(0)) if operation == 'sum'
                  else min(values) if operation == 'min' else max(values) if operation == 'max'
                  else sum(values,Decimal(0))/len(values))
        calculation = {'column':column,'operation':operation,'value':str(result),
                       'numeric_rows':len(values),'engine':'Python Decimal; no Excel formula evaluation'}
    offset, limit = request.get('offset',0), request.get('limit',50)
    selected = []; chars = 0
    for row in rows[offset:offset+limit]:
        chars += len(json.dumps(row, ensure_ascii=False))
        if chars > 16000:
            if not selected:
                reject('result_limit', 'First row exceeds result budget; reduce cell size')
            break
        selected.append(row)
    end = offset+len(selected)
    return {'headers':headers, 'rows':selected,'offset':offset,'total_rows':len(rows),
            'next_offset':end if end<len(rows) else None,'truncated':incomplete or end<len(rows),
            'incomplete':incomplete,'sheets':sheets,'sheet':chosen,'calculation':calculation,
            'formula_count':formula_count,'formulas_evaluated':False}


def export_document(request):
    from docx import Document
    doc = Document()
    if request.get('title'):
        doc.add_heading(request['title'],0)
    for paragraph in request['paragraphs']:
        doc.add_paragraph(paragraph)
    out = io.BytesIO(); doc.save(out)
    return {'raw':base64.b64encode(out.getvalue()).decode('ascii')}


def write_table(request):
    rows = request['rows']
    if request.get('headers') is not None:
        rows = [request['headers'], *rows]
    if request['suffix'] != '.xlsx':
        reject('invalid_arguments', 'Worker table export requires XLSX')
    from openpyxl import Workbook
    book = Workbook(); sheet=book.active; sheet.title='Data'
    for row in rows:
        sheet.append(row)
    for row in sheet:
        for cell in row:
            if isinstance(cell.value,str):
                cell.data_type='s'
    out=io.BytesIO(); book.save(out); book.close(); raw=out.getvalue()
    return {'raw':base64.b64encode(raw).decode('ascii'),'row_count':len(request['rows'])}


def html_text(request, raw):
    from trafilatura import extract
    from lxml import html
    try:
        decoded=raw.decode(request.get('encoding') or 'utf-8')
    except (LookupError,UnicodeError):
        from charset_normalizer import from_bytes
        match=from_bytes(raw).best()
        if match is None:reject('unsupported_format','Webpage character encoding could not be determined')
        decoded=str(match)
    root=html.fromstring(decoded.encode('utf-8'),parser=html.HTMLParser(encoding='utf-8'))
    title=' '.join(root.xpath('//title/text()'))[:300]
    text=extract(decoded, include_comments=False, include_tables=True, favor_precision=True)
    if not text:
        reject('document_no_text', 'No readable webpage body extracted')
    return {'text':text[:TEXT_LIMIT], 'title':title,'extraction_truncated':len(text)>TEXT_LIMIT}


def read_image(request):
    from PIL import Image, ImageOps, UnidentifiedImageError
    import warnings
    raw=base64.b64decode(request['raw'],validate=True)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as image:
                if image.format not in {'PNG','JPEG','WEBP'}:raise Reject('unsupported_format','Only PNG/JPEG/WebP images are supported')
                if image.width*image.height>4000000:raise Reject('input_limit','Image exceeds four million pixels')
                image.verify()
            with Image.open(io.BytesIO(raw)) as image:
                dimensions=list(image.size);frames=getattr(image,'n_frames',1)
                image=ImageOps.exif_transpose(image)
                # All frames/metadata/embedded payloads are excluded from the normalized image.
                image.thumbnail((512,512))
                if image.mode in {'RGBA','LA'} or 'transparency' in image.info:
                    rgba=image.convert('RGBA')
                    clean=Image.new('RGB',image.size,'white');clean.paste(rgba,mask=rgba.getchannel('A'))
                else:
                    image=image.convert('RGB')
                    clean=Image.new('RGB',image.size);clean.paste(image)
                output=io.BytesIO();clean.save(output,format='PNG',optimize=True)
                encoded=output.getvalue()
                if len(encoded)>262144:raise Reject('input_limit','Normalized PNG exceeds attachment limit')
                return {'raw':base64.b64encode(encoded).decode('ascii'),'width':clean.width,'height':clean.height,
                        'original_dimensions':dimensions,'frames':frames,'selected_frame':0,'metadata_removed':True,
                        'resized':dimensions!=list(clean.size),'format':'png'}
    except (Image.DecompressionBombError,Image.DecompressionBombWarning):
        raise Reject('input_limit','Image decompression size exceeds limit') from None
    except (UnidentifiedImageError,OSError,ValueError,SyntaxError):
        raise Reject('unsupported_format','Invalid or damaged image; no content inferred') from None


def main():
    data=sys.stdin.buffer.read(2*1024*1024+1)
    if len(data)>2*1024*1024:
        reject('input_limit','Worker request exceeds limit')
    request=json.loads(data)
    raw=base64.b64decode(request.get('raw',''),validate=True)
    if len(raw)>LIMIT:
        reject('input_limit','File exceeds 256 KiB capability limit')
    op=request['operation']
    if op=='read_image': result=read_image(request)
    elif op=='read_document': result=document(request,raw)
    elif op=='read_table': result=read_table(request,raw)
    elif op=='export_document': result=export_document(request)
    elif op=='write_table': result=write_table(request)
    elif op=='html_text': result=html_text(request,raw)
    elif op in {'git_status','git_diff','git_log'}:
        from capability_git_worker import git_action
        result=git_action(request)
    else: reject('invalid_arguments','Worker operation not permitted')
    return {'ok':True,'data':result}


if __name__=='__main__':
    # -I deliberately excludes script directory; only this fixed sibling is added.
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    sys.modules['capability_worker']=sys.modules[__name__]
    try: result=main()
    except Reject as exc: result={'ok':False,'error':{'code':exc.code,'message':exc.message}}
    except Exception: result={'ok':False,'error':{'code':'invalid_document','message':'Parser rejected malformed or unsupported data; raw exceptions suppressed'}}
    encoded=json.dumps(result,ensure_ascii=True,allow_nan=False).encode('ascii')
    if len(encoded)>1024*1024:
        encoded=b'{"ok":false,"error":{"code":"result_limit","message":"Parser result exceeds limit"}}'
    sys.stdout.buffer.write(encoded)
