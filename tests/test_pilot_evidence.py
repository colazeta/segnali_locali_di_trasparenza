import sys
import io
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from pilot_evidence import signals
from validate_attachments import extract


def test_missing_document():
    assert extract(b"\r\nErrore download allegato S3", "")[0][0] == "errore_fonte"


def test_content():
    assert signals("Mappatura dei processi e misure di prevenzione")[1]
    assert not signals("obblighi di pubblicazione")[1]
    assert not signals("rischi corruttivi")[1]


def test_docx_in_zip():
    def archive(name, content):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr(name, content)
        return b.getvalue()

    data = archive("piano.docx", archive("word/document.xml", b"<p>rischi</p>"))
    assert extract(data, "") == [("docx", "piano.docx", "rischi")]
