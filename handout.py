# Лансере Даниил Петрович
# Автоматизированная система поддержки студентов и абитуриентов на основе генеративного искусственного интеллекта в Telegram-боте
"""Памятка по открытым справкам. Файл формируется целиком в памяти."""
from dataclasses import dataclass
from io import BytesIO
import json
import secrets
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED

from catalog import period


@dataclass(frozen=True)
class Handout:
    data: bytes


def paragraph(text, size=24, bold=False, color='203746'):
    prefix = '<w:b/>' if bold else ''
    return ('<w:p><w:pPr><w:spacing w:after="150"/></w:pPr><w:r><w:rPr>'
            f'{prefix}<w:color w:val="{color}"/><w:sz w:val="{size}"/></w:rPr>'
            f'<w:t>{escape(text)}</w:t></w:r></w:p>')


def create(rows):
    parts = [paragraph('WitteBot • справка для пользователя', 34, True),
             paragraph('Учебный проект. Уточняйте действующие условия в университете.', 21)]
    for card in rows:
        parts.append(paragraph(card['название'], 28, True, '106D68'))
        parts.extend(paragraph(line) for line in card['ответ'].splitlines())
        if period(card):
            parts.append(paragraph('Действует ' + period(card), 22))
        parts.append(paragraph('Источник — ' + card['источник'], 21))
    buffer = BytesIO()
    with ZipFile(buffer, 'w', ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml',
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                   '</Types>')
        z.writestr('_rels/.rels',
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                   '</Relationships>')
        z.writestr('word/document.xml',
                   '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   '<w:body>'+''.join(parts)+'</w:body></w:document>')
    return Handout(buffer.getvalue())


def multipart(payload):
    tag = secrets.token_hex(18)
    data = bytearray()
    for key, value in payload.items():
        header = f'--{tag}\r\nContent-Disposition: form-data; name="{key}"'
        if isinstance(value, Handout):
            data.extend((header+'; filename="WitteBot.docx"\r\n'
                         'Content-Type: application/vnd.openxmlformats-officedocument.wordprocessingml.document\r\n\r\n').encode())
            data.extend(value.data)
        else:
            data.extend((header+'\r\n\r\n'+json.dumps(value)).encode())
        data.extend(b'\r\n')
    data.extend(f'--{tag}--\r\n'.encode())
    return bytes(data), 'multipart/form-data; boundary='+tag
